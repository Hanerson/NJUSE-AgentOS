# AgentOS 演示手册

> 适用版本：**v1.0.0**
> 本文档给出从零跑通全部演示的最短路径：4 个验收场景 + 1 组固定种子实验。每条演示都包含命令、**实际输出**（2026-12-03 在本仓库实测）、观察点、讲解词和常见追问。

---

## 0. 五分钟上手

### 0.1 环境

| 项目 | 要求 |
| --- | --- |
| Python | 3.11 及以上（CI 覆盖 3.11 / 3.12 / 3.13） |
| 依赖 | **运行时零第三方依赖**，只用标准库 |
| 测试依赖 | `pytest>=8`（仅跑测试需要） |
| 网络 | 演示与实验**完全离线**，不访问任何模型服务 |

### 0.2 安装

```bash
git clone https://github.com/Hanerson/NJUSE-AgentOS.git
cd NJUSE-AgentOS
pip install -e ".[dev]"     # 只为了跑测试；不做这步也能直接跑演示
```

### 0.3 一条命令自检

```bash
python -m pytest -q
```

预期输出（本机实测）：

```text
91 passed in 12.21s
```

看到 `91 passed` 就可以开始演示了。任何一个用例红灯，先看 [第 9 节 故障排查](#9-故障排查)。

### 0.4 演示产物去哪了

所有命令都以当前工作目录为根，把运行时数据写进 `var/`（已在 `.gitignore` 中）：

```text
var/
├── demo_preempt/trace/<run_id>.jsonl      # 每次运行的 JSONL 轨迹
├── demo_overlap/…
├── demo_fail/fifo/… , demo_fail/fail/…
├── demo_confirm/tool_root/reports/1.txt   # 确认后才写出的报告
└── results/20261103-fail.json             # 实验结果 JSON
```

`var/` 可以随时删除，重跑命令会重新生成；**重复演示前建议先删掉它**，避免看到上一次的旧文件（见 [9.3](#93-反复演示后输出看起来没变)）。

---

## 1. 演示清单

| # | 场景 | 命令 | 实测耗时 | 讲的是什么 |
| --- | --- | --- | --- | --- |
| 1 | RR 量子抢占与上下文恢复 | `python -m agentos.workloads.demo_preempt` | < 0.5 s | 量子是**步边界**记账，不是步内抢占；被抢占的任务恢复后上下文还在 |
| 2 | 工具阻塞与虚拟时间重叠 | `python -m agentos.workloads.demo_overlap` | < 0.5 s | 单线程下"并发"= 显式事件；500 ms 服务时间不占用墙钟 |
| 3 | 失败感知降权与 K=3 终止 | `python -m agentos.workloads.demo_fail` | < 0.5 s | 失败可见、只有失败感知策略降权、K 是内核规则 |
| 4 | 确认唤醒 | `python -m agentos.workloads.demo_confirm` | < 0.5 s | 危险系统调用阻塞在两个 `run()` 之间，由外部显式确认解除 |
| 5 | 固定种子调度实验 | `python -m agentos.experiments.run_sched …` | < 2 s | 40 任务混合负载、5 种配置、指标可复现 |

**12 分钟答辩版**：0.3 自检（30 s）→ 演示 1（2 min）→ 演示 2（2 min）→ 演示 3（2.5 min）→ 演示 4（1.5 min）→ 演示 5（2 min）→ 留 1.5 min 机动。
**5 分钟精简版**：演示 1 → 演示 3 → 演示 5，其余作为附件备用。

一次跑完全部（Windows PowerShell）：

```powershell
python -m pytest -q
python -m agentos.workloads.demo_preempt
python -m agentos.workloads.demo_overlap
python -m agentos.workloads.demo_fail
python -m agentos.workloads.demo_confirm
python -m agentos.experiments.run_sched --seed 20261103 --policy fail
```

---

## 2. 演示一：RR 量子抢占后上下文恢复

### 2.1 命令

```bash
python -m agentos.workloads.demo_preempt
```

### 2.2 实际输出

```text
L state=DONE step=5 exit=GOAL_DONE
S state=DONE exit=GOAL_DONE
t=160 queue=[2, 1] yielded=[]
```

### 2.3 场景设定

- 长任务 **L**（pid 1）：`arrival_ms=0`，`max_steps=8`，计划三步：`read_local` → `think`(200 token) → `think`。
- 短任务 **S**（pid 2）：`arrival_ms=160`，`max_steps=2`，计划**一条** `finish`（64 token / 50 ms）。
- 策略 `rr`，量子 `QUANTUM_TOKENS = 256`。
- S 故意设成 t=160 才到达：否则它会在 L 的 `BLOCKED_TOOL` 期间被插进来，演示就退化成"工具重叠"了。

### 2.4 时间线（照着这张表讲）

| 虚拟时刻 | 发生的事 | 就绪队列 |
| --- | --- | --- |
| 0 | `arrive` L，`next` 摘下 L | `[]` |
| 40 | 第 1 步返回 `read_local` 请求（80 token），累计 token 80 < 256，回队头再摘下 L | `[]` |
| 40 | 第 2 步发出 `read_local`，`cpu_ms=0`，`tool_done` 定在 t=60，L 进 `BLOCKED_TOOL` | `[]` |
| 60 | 无就绪任务，主循环**空闲跳到** 60；`tool_done` 唤醒 L 并尾插 | `[L]` |
| 160 | 第 3 步 `think` 用掉 200 token，**累计 280 ≥ 256**，`sched_yield reason=quantum`，L 进 `yielded` | `[]` |
| 160 | 循环顶部先 `dispatch`：`arrive` S；再 `flush_yielded`：L 尾插 | **`[S, L]`** |
| 160 | 摘下 S | `[L]` |
| 210 | S `task_terminal`，`GOAL_DONE` | `[]` |
| 210 | 摘下 L → `context_restore`（`snapshot_id=4`）→ 第 5 步计划耗尽，`plan-done` 收尾 | `[]` |

`queue=[2, 1]` 即 `[S, L]`：pid 2 是 S，pid 1 是 L。

### 2.5 观察点

1. **`t=160 queue=[2, 1]`** —— 抢占发生在 L 的第 3 步**结束之后**，队列里 L 排在 S 后面。这就是"量子是步边界记账"的可视证据：内核从不打断一次 `llm_generate`。
2. **`L state=DONE step=5`** —— L 被抢占后没有重跑，而是从第 4 步接着跑到第 5 步。若上下文丢失，这里会重新从第 1 步开始，`step` 会明显小于 4。
3. **`yielded=[]`** —— 打完日志时被抢占任务已经回到就绪队列，没有"幽灵任务"卡在 `yielded` 里。
4. 想加码：把 `Policy` 换成 `fifo` 跑同一场景，S 会一直等到 L 全部结束——这就是第 5 节 `short_held_selections` 的由来。

### 2.6 三十秒讲解词

> 这个内核的调度粒度是**系统调用**，不是时间片。L 的第三步用掉了 280 个 token，超过量子 256，于是它在**这一步返回之后**被让出，进入 `yielded`；同一时刻短任务 S 到达。循环顶部先派发到达事件、再冲刷 `yielded`，所以 t=160 队列是 `[S, L]`。S 用 50 ms 跑完，L 被唤醒前它的快照 `snapshot_id=4` 被恢复，第 4 步继续——注意输出里 L 走到第 5 步，说明它是**接着**跑的不是重跑。

### 2.7 常见追问

| 追问 | 回答 |
| --- | --- |
| 为什么不让时钟中断打断 L？ | 单线程协作式内核里，一次 `llm_generate` 在 `step` 内部同步执行完；打断它需要第二个执行流，会破坏"单线程 + 显式事件"的并发模型。设计文档有专节论证这一点。 |
| 量子按什么算？ | `tokens_this_quantum`，每次 `apply` 累加这一步的 token；≥ 256 就在步边界让出。 |
| 上下文恢复怎么保证不串味？ | 每个 pid 一份 `ContextSnapshot`；`restore` 时校验 `snap.pid`，不匹配就 `context_mismatch += 1` 并抛 `KernelError`。实验跑完会断言 `context_mismatch == 0`。 |
| 工具消息的 `step_index` 会不会错位？ | 不会。工具观测以发起步的 `step_index` 写入快照（这里是 2），恢复后仍在。 |

---

## 3. 演示二：工具阻塞与虚拟时间重叠

### 3.1 命令

```bash
python -m agentos.workloads.demo_overlap
```

### 3.2 实际输出

```text
A=DONE B=DONE tool_done.ts_ms=540
```

### 3.3 场景设定

- 策略 **FCFS**，A、B 都 `arrival_ms=0`，提交顺序 A → B，基优先级都是 2。
- A：第 1 步请求 `search`（64 token / 40 ms），服务时间 `SEARCH_SERVICE_MS = 500`，`tool_forces={2: "ok"}` 保证这次搜索成功。
- B：只有一条 `finish`（64 token / 50 ms）。

### 3.4 真实轨迹（`var/demo_overlap/trace/<run_id>.jsonl` 节选）

```json
{"ts_ms": 40, "event": "syscall_exit", "pid": 1, "name": "search", "next_state": "BLOCKED_TOOL", "tokens": 0, "cpu_ms": 0}
{"ts_ms": 40, "event": "sched_block", "pid": 1, "chan": "tool:1:2", "state": "BLOCKED_TOOL", "waiting_reason": "tool"}
{"ts_ms": 40, "event": "sched_switch", "prev_pid": 1, "next_pid": 2, "reason": "pick"}
{"ts_ms": 40, "event": "syscall_enter", "pid": 2, "name": "llm_generate", "step_index": 1}
{"ts_ms": 90, "event": "task_terminal", "pid": 2, "state": "DONE", "exit_reason": "GOAL_DONE"}
{"ts_ms": 540, "event": "sched_idle", "now_ms": 540, "jump_to_ms": 540}
{"ts_ms": 540, "event": "tool_done", "pid": 1, "at_ms": 540, "ok": true, "issued_step": 2}
{"ts_ms": 540, "event": "sched_wakeup", "pid": 1, "chan": "tool:1:2", "from_state": "BLOCKED_TOOL"}
```

### 3.5 观察点

1. **`540 = 40 + 500`** —— A 在 t=40 发起搜索，服务 500 ms，`tool_done` 落在 t=540。这是纯算术，不是睡眠：整条演示（含解释器启动）的墙钟不到 1 秒，`tests/test_tool_overlap.py` 对"完整场景墙钟 `< 1.0 s`"有断言。
2. **B 的 `llm_generate` 夹在 A 的 `sched_block`(t=40) 和 `tool_done`(t=540) 之间** —— 这就是单线程内核里"并发"的严格定义：慢工具已经记账为 `BLOCKED_TOOL`，完成事件还没到，主循环调度了另一个任务的模型步。
3. **`sched_idle` 记录了一次时钟跳跃** —— 没有就绪任务时主循环把虚拟时钟直接推到下一个事件，而不是 `time.sleep`。
4. **测试守护**：`tests/test_tool_overlap.py` 用 `time.perf_counter()` 断言整个场景墙钟 `< 1.0 s`；如果实现里偷偷 `time.sleep(0.5)`，这条测试立刻红。

### 3.6 三十秒讲解词

> A 在 t=40 发起一次耗时 500 ms 的搜索，内核只把它记成 `BLOCKED_TOOL` 并挂到 `tool:1:2` 这个显式等待通道上，然后**立刻**返回主循环——注意 `issue` 返回的 `cpu_ms` 是 0，时钟在这期间不动。于是 B 在 t=40 到 t=90 之间占用了"模型"。t=540 完成事件到点，A 被唤醒并接着跑。整个过程墙钟不到半秒，因为那 540 ms 是虚拟时间。

### 3.7 常见追问

| 追问 | 回答 |
| --- | --- |
| 为什么 `tool_done` 不在 500 而在这 540？ | 500 是服务时长，从**发起时刻** 40 起算。 |
| 工具失败会怎样？ | 不唤醒，改为 400 ms（`TOOL_BACKOFF_MS`）后重试，连续失败计入 `consecutive_tool_failures`；这就是演示三。 |
| FCFS 不会"饿死"短任务吗？ | 会。这正是失败感知策略 + 老化的动机，见第 6 节 `short_held_selections`。 |

---

## 4. 演示三：失败感知降权与 K=3 终止

### 4.1 命令

```bash
python -m agentos.workloads.demo_fail
```

### 4.2 实际输出

```text
fifo: flaky state=FAILED exit=TOOL_FAIL decays=[]
fail: flaky state=FAILED exit=TOOL_FAIL decays=[(2, 1, 'tool_fail'), (1, 0, 'tool_fail')]
```

### 4.3 场景设定

- 三个任务都 `arrival_ms=0`，提交顺序：short-a、short-b、flaky。
- 两个 short 各一条 `finish`（64 token / 50 ms）。
- flaky 的 `tool_forces={2,4,6: "fail"}`：它的第 2、4、6 **步**发出的 `search` 必然失败。取值是**工具发出步**，不是第几次失败。

### 4.4 真实轨迹（`var/demo_fail/fail/trace/` 中与 flaky 相关的行）

```json
{"ts_ms": 1080, "event": "priority_decay", "pid": 3, "old": 2, "new": 1, "cause": "tool_fail", "consecutive_tool_failures": 1}
{"ts_ms": 2060, "event": "priority_decay", "pid": 3, "old": 1, "new": 0, "cause": "tool_fail", "consecutive_tool_failures": 2}
{"ts_ms": 3040, "event": "task_terminal", "pid": 3, "state": "FAILED", "exit_reason": "TOOL_FAIL"}
```

### 4.5 观察点

1. **只有 `fail` 策略发 `priority_decay`** —— `fifo` 的 `decays=[]`，但同样在第三次失败后变成 `FAILED`。结论：**K=3 是内核规则，降权只是策略层**。
2. **两次降权 `2→1`、`1→0`，相隔 980 ms** —— 一次失败周期 = 搜索服务 500 ms + 退避 400 ms + 一次模型步 80 ms（第一次 `tool_done ok=false` 落在 t=680，降权落在 t=1080，第二次落在 t=2060）。`new` 没有反弹，因为其间没有成功的工具返回，不会触发 I/O 加分。
3. **第三次失败不发降权** —— 达到 `K=3` 直接 `task_terminal`，该 pid 不再入队。轨迹里 `task_terminal` 之后没有任何属于 pid 3 的事件。
4. **第一次降权没有老化加成** —— 两个 short 合计 100 ms 服务时间，加退避仍不足以让 flaky 在 READY 上等满 500 ms，所以 `old=2` 是干净的基优先级。

### 4.6 三十秒讲解词

> 同一个场景跑两遍，FCFS 一遍、失败感知一遍。FCFS 轨迹里一条 `priority_decay` 都没有，但 flaky 第三次失败照样被判死——说明截断是内核规则。失败感知策略在第一次、第二次失败后各降一档，从 2 到 1 再到 0，让位给别的任务；第三次失败不再降权，直接终止。计数和截断都在内核里，调度器只读 PCB 上的计数器，它**不看**模型原文，也不看 goal。

### 4.7 常见追问

| 追问 | 回答 |
| --- | --- |
| 资源不足（429/超时）也算失败吗？ | 不算惩罚。`LLM_RESOURCE` 走 `BLOCKED_RESOURCE` + 200 ms 退避，不发 `priority_decay`，也不计入失败计数。 |
| 权限拒绝呢？ | `PERM_DENY` 直接 `FAILED`，同样不发降权、不计失败。 |
| 为什么用 `tool_forces` 而不是 0.5 概率？ | 验收要求确定性。随机 p=0.5 只留给 40 任务实验，且不消耗同一个随机流。 |
| 降权后会不会永远起不来？ | 会靠老化兜底：READY 且排队中每 500 ms +1，封顶 +2。 |

---

## 5. 演示四：确认唤醒（危险调用的人机闸门）

### 5.1 命令

```bash
python -m agentos.workloads.demo_confirm
```

### 5.2 实际输出

```text
before confirmation: BLOCKED_CONFIRM; other task: DONE
after confirmation: DONE; report=approved report
```

### 5.3 场景设定

- `reporter` 第 2 步请求 `write_report`，权限表里 `write_report` 的决策是 **CONFIRM**（`read_local`/`search`/`recall` 是 ALLOW，`delete_data` 是 DENY）。
- 内核把它置为 `BLOCKED_CONFIRM` 并挂到 `confirm:<pid>` 通道；脚本第一次 `run()` 结束后**显式**调用 `kernel.confirm(pid, True)`，第二次 `run()` 才真正发出工具调用。

### 5.4 观察点

1. **第一次 `run()` 返回时报告文件不存在** —— 脚本自己做了断言：`report_path.exists()` 为真就抛错。确认之前没有任何副作用。
2. **另一个独立任务在闸门期间跑完了** —— 阻塞一个任务不会冻结整个内核，这正是把确认做成**事件**而不是**阻塞等待**的意义。
3. **`confirm(pid, False)` 的路径** —— 直接 `FAILED / PERM_DENY`，不发降权、不计失败，测试覆盖在 `tests/test_syscall_perm.py`。
4. **确认通道会被清理** —— 第二次 `run()` 发出工具时 `detach_wait` 掉了旧的 `confirm:` 通道，不会残留僵尸等待项。

### 5.5 三十秒讲解词

> 写报告是危险动作，权限表给的是 CONFIRM。任务被挂起到 `BLOCKED_CONFIRM`，第一次 `run()` 就结束了，文件没被创建；同时另一个任务自己跑完，说明确认不是把内核卡死。外部代码在两轮 `run()` 之间调用 `confirm(pid, True)`，内核才真正发起 `write_report`，第二次 `run()` 里任务到达 DONE 并写出报告。这是"把审批建模成事件而不是阻塞调用"的最小样例。

---

## 6. 演示五：固定种子实验与指标

### 6.1 命令矩阵

```bash
python -m agentos.experiments.run_sched --seed 20261103 --policy fifo
python -m agentos.experiments.run_sched --seed 20261103 --policy rr
python -m agentos.experiments.run_sched --seed 20261103 --policy fail
python -m agentos.experiments.run_sched --seed 20261103 --policy fail --no-fail-penalty
python -m agentos.experiments.run_sched --seed 20261103 --policy fail --no-io-boost
```

也可以换任务数：`--n 8`（默认 40）、换输出目录：`--output-root var/role-d-results`。

### 6.2 混合负载

`build_mix(seed=20261103, n=40)`：16 个 short、12 个 long、8 个 io、4 个 flaky，按 `i * 30 ms` 到达。随机顺序固定——先抽形状（`rng_shape`），再洗一次牌（`rng_order`），搜索成败用内核自己的 `rng_search`。三条随机流互不共享状态，所以同 seed 同结果。

### 6.3 实测对比（seed=20261103，n=40，虚拟毫秒）

| 配置 | short 均值 | long 均值 | io 均值 | flaky 均值 | `short_held_selections` |
| --- | ---: | ---: | ---: | ---: | ---: |
| `fifo` | 11370.0 | 8937.5 | 19880.0 | 19735.0 | 135 |
| `rr` | 3315.0 | 18380.8 | 17175.0 | 14605.0 | 36 |
| `fail` | 5279.4 | 18114.2 | 12795.0 | 17492.5 | 50 |
| `fail --no-fail-penalty` | 5339.4 | 18600.8 | 13350.0 | 12382.5 | 52 |
| `fail --no-io-boost` | 5229.4 | 18074.2 | 13725.0 | 17545.0 | 49 |

所有配置：`context_mismatch=0`、`wasted_llm_tokens=0`、`retry_llm_tokens=480`、`retry_llm_ms=400`。

### 6.4 怎么读这张表

| 指标 | 定义 | 这张表说明了什么 |
| --- | --- | --- |
| `mean_response_ms` | `terminal_ms - arrival_ms` 的均值，按类分组 | FCFS 的 short 均值是 RR 的 3.4 倍：队头阻塞的代价 |
| `p95_ms` | 最近秩 p95（`ceil(0.95n)`，1 起） | 同一个 JSON 里有，答辩时按需展开 |
| `done_n` / `done_mean_ms` | 只统计 `DONE` 的样本 | 本例 40/40 全部 DONE，两组均值相同 |
| `wasted_llm_tokens` | `error_class=llm_parse` 的模型步 token | 本负载不产生解析失败，故为 0 |
| `retry_llm_tokens` | 模型步**开始时**已有失败计数的 token | 480 = flaky 失败后 5 次 96 token 的重试步 |
| `short_held_selections` | 摘下 long/flaky 时队列里还有 short 的次数 | 135 → 50：失败感知策略确实把 short 让到了前面 |
| `context_mismatch` | 快照 pid 校验失败次数 | 必须为 0，否则内核抛错 |

> ⚠️ `wasted_llm_tokens` 与 `retry_llm_tokens` **禁止相加**：第二次解析失败同时属于两个集合，相加会重复计数。代码与文档都按这个口径写。

### 6.5 结果 JSON

每次运行写出 `var/results/<seed>-<policy>[-ablation].json`：

```json
{
  "run_id": "45becf258cb14ca1a7c28093f07f2968",
  "seed": 20261103,
  "n": 40,
  "policy": "fail",
  "enable_fail_penalty": true,
  "enable_io_boost": true,
  "metrics": { "clock": "virtual", "by_class": { "...": {} }, "wasted_llm_tokens": 0, "retry_llm_tokens": 480, "retry_llm_ms": 400, "short_held_selections": 50, "context_mismatch": 0 },
  "trace_path": "var\\results\\trace\\20261103-fail\\45becf258cb14ca1a7c28093f07f2968.jsonl",
  "result_path": "var\\results\\20261103-fail.json"
}
```

`run_id` 与轨迹文件名一致，可以按 id 反查整条轨迹。

### 6.6 四十五秒讲解词

> 40 个任务的混合负载，固定 seed 跑五种配置。FCFS 下 short 的平均响应是 11370，因为长任务占着队头；RR 把它压到 3315，代价是 long 从 8937 涨到 18380——典型的公平性换吞吐。失败感知策略给出第三条路：short 5279、io 12795，比 FCFS 的 io 快了 36%，而 `short_held_selections` 从 135 降到 50。两个消融开关分别关掉惩罚和 I/O 加分：关掉惩罚后 flaky 均值从 17492 降到 12382，因为没人把它往后推了。所有运行 `context_mismatch` 都是 0。

### 6.7 表述纪律（别说过头）

- 这是**固定种子的一次确定性运行**，用于证明负载、消融和指标口径可跑通；不要宣称"某条调度假设被证伪/证实"。
- 全部时间是**虚拟毫秒**，不是墙钟；不要与外部的毫秒指标直接比较。
- 关闭 `enable_fail_penalty` 后轨迹里仍可能出现 `priority_decay`，但 `old == new`（公式里的 A/B 项为 0）。不能把它读成"仍在降权"。
- 两个开关都关 ≠ RR：仍然有五个优先级带、老化、带内量子轮转。

---

## 7. 轨迹文件怎么读

每个 `Kernel` 实例写一份 JSONL，一行一个事件，`ts_ms` 是虚拟时间：

| 事件 | 关键字段 | 什么时候出现 |
| --- | --- | --- |
| `task_arrive` | `pid`, `task_class`, `arrival_ms` | 到达事件被派发 |
| `sched_switch` | `prev_pid`, `next_pid`, `reason` | 摘下另一个任务 |
| `sched_yield` | `pid`, `reason`(`quantum`/`preempt`), `tokens_this_quantum` | 量子用尽或被更高带抢占 |
| `sched_block` | `pid`, `chan`, `state`, `waiting_reason` | 进入阻塞态 |
| `sched_wakeup` | `pid`, `chan`, `from_state` | 事件唤醒阻塞任务 |
| `sched_idle` | `now_ms`, `jump_to_ms` | 无就绪任务，时钟跳到下一事件 |
| `priority_decay` / `priority_boost` | `old`, `new`, `cause` | 失败降权 / I/O 返回或老化抬升 |
| `context_restore` / `context_save` | `pid`, `snapshot_id`, `step_index` | 每次进入 / 离开 `step` |
| `syscall_enter` / `syscall_exit` | `name`, `error_class`, `next_state`, `tokens`, `cpu_ms` | 每次系统调用 |
| `perm_check` | `agent_id`, `tool`, `decision` | 每次查权限表 |
| `tool_done` | `pid`, `at_ms`, `ok`, `issued_step` | 工具完成（无论成败） |
| `task_terminal` | `pid`, `state`, `exit_reason` | 任务进入 `DONE` / `FAILED` |

错误分类（`ErrorClass`）：`none`、`llm_resource`、`llm_http`、`llm_parse`、`tool_fail`、`perm_deny`、`dep_fail`、`timeout`、`max_steps`、`goal_done`。

进程状态机：`READY ↔ RUNNING`，`RUNNING → BLOCKED_{TOOL,CONFIRM,RESOURCE,DONE,FAILED}`，`BLOCKED_TOOL → READY|FAILED`，`BLOCKED_CONFIRM → BLOCKED_TOOL|FAILED`，`BLOCKED_RESOURCE|BLOCKED_DEP → READY|FAILED`。非法迁移一律抛 `KernelError`。

---

## 8. CI 门禁（演示崩了先看这里）

`.github/workflows/ci.yml` 在每次 push / PR 上跑四道独立门禁 + 全量矩阵：

```bash
# A：进程表 / 虚拟时钟 / 主循环 / FCFS / RR + 演示 1、2 冒烟
python -m pytest -q tests/test_pcb_states.py tests/test_issue_clock.py tests/test_no_sleep.py \
  tests/test_fifo_convoy.py tests/test_tool_overlap.py tests/test_snapshot_owner.py tests/test_rr_quantum.py

# B：上下文 / 系统调用 / 权限 / 一步运行时
python -m pytest -q tests/test_context_switch.py tests/test_syscall_perm.py tests/test_runtime_step.py \
  tests/test_issue_clock.py tests/test_tool_overlap.py tests/test_snapshot_owner.py

# C：失败感知策略 / 消融 / 指标 / 混合负载 + 演示 3 冒烟
python -m pytest -q tests/test_fail_priority.py tests/test_ablation.py tests/test_metrics.py tests/test_mix_determinism.py

# D：实验驱动 / HTTP 桩 / 确认唤醒 / 文档
python -m pytest -q tests/test_run_sched.py tests/test_http_backend.py tests/test_demo_confirm.py tests/test_role_d_docs.py
```

门禁不只跑测试，还脚本化断言了三条演示的关键行（例如 `t=160 queue=[2, 1] yielded=[]`、`A=DONE B=DONE tool_done.ts_ms=540`、`decays=[(2, 1, 'tool_fail'), (1, 0, 'tool_fail')]`）。本地复现某条演示失败时，直接跑上面的门禁命令定位。

---

## 9. 故障排查

### 9.1 `PermissionError: [Errno 13]` / `var/` 写不进去

`var/` 是运行产物目录。若工作区被其他工具创建过 `var/` 并继承了奇怪的 ACL，删掉重跑即可：

```powershell
Remove-Item -Recurse -Force var
```

（本仓库 `.gitignore` 已忽略 `var/`，删除无副作用。）

### 9.2 中文输出乱码（Windows）

控制台用 UTF-8：

```powershell
chcp 65001
```

或者 `$env:PYTHONIOENCODING="utf-8"`。

### 9.3 反复演示后输出看起来没变

演示命令会**追加**到 `var/` 下同名目录，轨迹文件按 `run_id` 新建，所以旧文件仍在。答辩前清一次目录最稳：

```powershell
Remove-Item -Recurse -Force var
```

### 9.4 `python -m pytest` 报 `PermissionError` 指向系统临时目录

某些受限环境（沙箱 / 应用容器）不允许 pytest 在系统临时目录下建 `tmp_path`。给个显式基线目录即可：

```bash
python -m pytest -q --basetemp=var/pytest-tmp -p no:cacheprovider
```

### 9.5 HTTP 后端报缺少环境变量

HTTP 后端是**可选**的单任务适配器，四条演示与全部实验都不需要它。要用的话：

```python
import os
from agentos.llm.http import HttpBackend
from agentos.kernel.loop import Kernel

kernel = Kernel()          # 默认脚本后端
kernel.llm = HttpBackend() # 读取 AGENTOS_LLM_BASE_URL / AGENTOS_LLM_API_KEY / AGENTOS_LLM_MODEL
```

注意：**一次同步 HTTP 请求会占满协作式内核**，所以它只能用于单任务演示；多任务实验必须用脚本后端。

### 9.6 改了参数想复现原表

所有数字都由 `Config` 里的常量决定（`agentos/kernel/config.py`）：量子 256、五带 0..4、`A=B=C=1`、`K=3`、老化 500 ms、封顶 +2、llm 资源退避 200 ms、工具退避 400 ms。改任一项，第 6 节的表就不作数了——请重跑并更新。

---

## 10. 速查卡

```text
自检            python -m pytest -q                       → 91 passed
演示 1 抢占     python -m agentos.workloads.demo_preempt  → t=160 queue=[2, 1], L 走到第 5 步
演示 2 重叠     python -m agentos.workloads.demo_overlap  → tool_done.ts_ms=540
演示 3 失败     python -m agentos.workloads.demo_fail     → decays=[(2,1,'tool_fail'),(1,0,'tool_fail')]
演示 4 确认     python -m agentos.workloads.demo_confirm  → before/after confirmation 两行
演示 5 实验     python -m agentos.experiments.run_sched --seed 20261103 --policy fail
看轨迹          type var\demo_overlap\trace\<run_id>.jsonl
看结果          type var\results\20261103-fail.json
```

---

相关文档：[README](../README.md) · [内核设计](design/AgentOS-调度内核设计.md) · [CI/CD](ci.md) · [验收记录](reports/)
