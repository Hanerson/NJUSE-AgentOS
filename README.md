# AgentOS

**以系统调用为粒度、带失败感知的 Agent 调度内核。**

单线程协作式调度器：一次 `Kernel.step` 只推进**一个** LLM 生成或**一个**挂起的系统调用；工具等待由显式事件完成；时间全部记在虚拟时钟上，从不真实 `sleep`。

[![CI](https://github.com/Hanerson/NJUSE-AgentOS/actions/workflows/ci.yml/badge.svg)](https://github.com/Hanerson/NJUSE-AgentOS/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Hanerson/NJUSE-AgentOS?color=blue)](https://github.com/Hanerson/NJUSE-AgentOS/releases)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-91%20passed-brightgreen)](https://github.com/Hanerson/NJUSE-AgentOS/actions/workflows/ci.yml)

---

## 这是什么

多个 Agent 共用模型时，"谁先跑、跑多久、失败了怎么办"通常散落在应用代码里。AgentOS 把这件事收敛进内核，并借用操作系统里久经验证的几个概念：

| OS 概念 | 本项目的对应物 |
| --- | --- |
| 进程 / PCB | 一个 Agent 任务，含状态、优先级、失败计数、快照 id |
| 系统调用 | 一次 `llm_generate`、`read_local`、`search`、`recall`、`write_report` |
| 时钟中断 / 时间片 | **没有**。量子在步边界记账，不打断正在执行的生成 |
| 阻塞 / 唤醒 | `BLOCKED_TOOL`、`BLOCKED_CONFIRM`、`BLOCKED_RESOURCE` + 显式事件 |
| 陷入内核 / 恢复 | 上下文快照 `save` / `restore`，按 pid 隔离 |
| 调度策略 | FCFS、Round-Robin、失败感知优先级带 |
| 内核日志 | 一行一事件的 JSONL 轨迹 |

关键取舍是**不抢占**：一次 `llm.generate` 无论消耗 50 ms 虚拟时间还是一次真实 HTTP 请求，都在 `step` 内部同步跑完；返回之后才推进时钟、才结算、才可能让出。因此调度粒度天然是系统调用，而不是指令或毫秒。

## 亮点

- **虚拟时钟 + 事件驱动** —— 500 ms 的工具服务不产生任何墙钟等待；整条演示的墙钟只剩解释器启动，测试对完整场景断言 `< 1 s`。
- **失败感知** —— 解析失败与工具失败分别计数，触发优先级降档；连续 3 次同类失败由内核截断，不依赖模型"自觉"。
- **上下文隔离** —— 每 pid 一份快照，恢复时校验 pid；实验跑完强制断言 `context_mismatch == 0`。
- **可复现实验** —— 固定种子负载（16 short / 12 long / 8 io / 4 flaky）、最近秩 p95、JSON 结果 + JSONL 轨迹，同参同果。
- **零运行时依赖** —— 只用 Python 标准库；模型后端可插拔（脚本后端 / OpenAI 兼容 HTTP）。
- **四道 CI 门禁** —— 内核、系统调用、策略、轨迹各自独立守门，演示输出的关键行被脚本化断言。

## 快速开始

需要 Python 3.11+。

```bash
git clone https://github.com/Hanerson/NJUSE-AgentOS.git
cd NJUSE-AgentOS
pip install -e ".[dev]"

python -m pytest -q        # 91 passed
```

不安装也能直接跑演示（源码在 `agentos/`，以当前目录为根）：

```bash
# 1. RR 量子抢占后上下文恢复
python -m agentos.workloads.demo_preempt
#   L state=DONE step=5 exit=GOAL_DONE
#   t=160 queue=[2, 1] yielded=[]

# 2. 工具阻塞期间的模型重叠（FCFS）
python -m agentos.workloads.demo_overlap
#   A=DONE B=DONE tool_done.ts_ms=540

# 3. 失败感知降权与 K=3 终止
python -m agentos.workloads.demo_fail
#   fifo: flaky state=FAILED exit=TOOL_FAIL decays=[]
#   fail: flaky state=FAILED exit=TOOL_FAIL decays=[(2, 1, 'tool_fail'), (1, 0, 'tool_fail')]

# 4. 危险系统调用的确认唤醒
python -m agentos.workloads.demo_confirm
#   before confirmation: BLOCKED_CONFIRM; other task: DONE
#   after confirmation: DONE; report=approved report

# 5. 固定种子调度实验
python -m agentos.experiments.run_sched --seed 20261103 --policy fail
```

运行时数据写入 `var/`（已被 `.gitignore` 忽略，随时可删）。

> 完整讲解、预期输出的逐字解释、追问应答和一页速查卡见 **[演示手册](docs/demo-guide.md)**。

## 交互式 Shell

在项目根目录运行 `python -m agentos`。安装项目后也可以运行 `agentos`。
Shell 使用脚本模型和真实的内核事件循环，每次启动在 `var/shell/` 下创建独立会话。
启动提示显示本次 JSONL 日志路径。退出后保留文件，新会话的 PID 从 1 开始。

在同一个新会话依次执行以下命令：

```text
AgentOS> permissions
AgentOS> run demo_escape
AgentOS> log 1 audit
AgentOS> run demo_read
AgentOS> log 2 audit
AgentOS> run demo_confirm
AgentOS> ps
AgentOS> context 3
AgentOS> reject 3
AgentOS> log 3 audit
```

- `demo_escape` 请求读取工具根目录外的模拟文件 `../secret.txt`。
  `perm_check` 的 `decision=allow` 只表示工具名通过权限检查。
  `syscall_exit` 的 `reason=path_escape` 与 `task_terminal` 的
  `exit_reason=PERM_DENY` 表示内核拒绝本次读取。该任务没有 `tool_done` 事件。
- `demo_read` 读取工具根目录内的 `notes.txt`，可用 `context 2` 查看返回的示例内容。
- `demo_confirm` 同时提交报告写入和独立任务。将 `reject 3` 换成 `confirm 3`
  即可批准写入。实际 PID 以 `ps` 为准。
- `log` 查看会话轨迹，`log PID` 查看单任务轨迹，追加 `audit` 仅显示工具与审批相关事件。
  `sched fifo`、`sched rr`、`sched fail` 在任务全部结束后切换策略。
  `help` 查看命令，`exit` 退出。Shell 只运行预设场景，不执行宿主机命令。

## 三种调度策略

| 策略 | 选择规则 | 抢占 | 适用 |
| --- | --- | --- | --- |
| `fifo` | 单队列，先到先服务 | 否 | 基线；能暴露队头阻塞 |
| `rr` | 单队列，量子 256 token，用尽后让出 | 否（步边界让出） | 响应时间优先 |
| `fail` | 5 个优先级带 0..4，带内 RR；`base - A·llm_fail - B·tool_fail + C·io_boost + aging`，夹在 0..4 | 高带出现时在步边界抢占 | 混合负载；让短任务与失败任务各得其所 |

优先级公式参数（`agentos/kernel/config.py`）：`A=B=C=1`、`K=3`、老化每 500 ms +1 封顶 +2、量子 256 token。关掉惩罚或 I/O 加分（`--no-fail-penalty` / `--no-io-boost`）后仍然是带调度 + 老化，**不等于** RR。

固定种子 40 任务、虚拟毫秒的一次对比运行：

| 配置 | short 均值 | long 均值 | io 均值 | flaky 均值 | `short_held_selections` |
| --- | ---: | ---: | ---: | ---: | ---: |
| `fifo` | 11370.0 | 8937.5 | 19880.0 | 19735.0 | 135 |
| `rr` | 3315.0 | 18380.8 | 17175.0 | 14605.0 | 36 |
| `fail` | 5279.4 | 18114.2 | 12795.0 | 17492.5 | 50 |
| `fail --no-fail-penalty` | 5339.4 | 18600.8 | 13350.0 | 12382.5 | 52 |
| `fail --no-io-boost` | 5229.4 | 18074.2 | 13725.0 | 17545.0 | 49 |

全部配置 `context_mismatch=0`。指标定义与解读见[演示手册 · 第 6 节](docs/demo-guide.md#6-演示五固定种子实验与指标)。

## 项目结构

```text
NJUSE-AgentOS/
├── agentos/
│   ├── kernel/                 # 内核
│   │   ├── pcb.py              # PCB、ProcState、合法状态迁移
│   │   ├── clock.py            # 虚拟时钟
│   │   ├── events.py           # 事件最小堆
│   │   ├── loop.py             # 主循环：dispatch / flush / pick / apply
│   │   ├── runtime.py          # 一步运行时（一次只推进一个系统调用）
│   │   ├── context.py          # 上下文快照 save/restore
│   │   ├── syscall.py          # 系统调用校验、权限、发起
│   │   ├── perm.py             # allow / confirm / deny 静态表
│   │   ├── tool.py             # 工具根目录解析
│   │   ├── trace.py            # JSONL 轨迹
│   │   ├── config.py           # 冻结常数
│   │   └── sched/              # fifo / rr / fail_priority
│   ├── llm/                    # 脚本后端 + 可选 OpenAI 兼容 HTTP 后端
│   ├── memory/                 # 持久完成记录，供 recall 读取
│   ├── experiments/            # 实验驱动与指标口径
│   └── workloads/              # 演示负载与确定性 mix.py
├── tests/                      # pytest（91 项）
├── docs/                       # 设计文档、演示手册、验收记录
├── .github/workflows/          # CI 门禁与 tag 触发的发布
├── pyproject.toml
└── README.md
```

## 文档

| 文档 | 内容 |
| --- | --- |
| [演示手册](docs/demo-guide.md) | 5 条演示的命令、实测输出、观察点、讲解词、故障排查 |
| [内核设计文档](docs/design/AgentOS-调度内核设计.md) | 机制对照、进程模型、主循环、失效分类、拒绝的方案 |
| [CI/CD 说明](docs/ci.md) | 四道门禁、矩阵构建、tag 发布流程 |
| [验收记录 A](docs/reports/role-a-acceptance.md) / [B](docs/reports/role-b-acceptance.md) / [C](docs/reports/role-c-acceptance.md) / [D](docs/reports/role-d-acceptance.md) | 各模块的验收证据与命令 |
| [更新日志](CHANGELOG.md) | 版本变更记录 |

## 测试与 CI

`python -m pytest -q` → **91 passed**（Python 3.12，约 12 s）。

`.github/workflows/ci.yml` 在 push / PR 上运行四道独立门禁 + 全量矩阵（Ubuntu 3.11/3.12/3.13、Windows 3.12），并构建 sdist/wheel：

| 门禁 | 守什么 |
| --- | --- |
| Role A | 进程表状态机、虚拟时钟、无 `time.sleep`、FCFS、RR + 演示 1/2 输出断言 |
| Role B | 上下文切换、系统调用、权限、确认、工具事件、一步运行时 |
| Role C | 失败感知策略、消融、指标口径、混合负载确定性 + 演示 3 输出断言 |
| Role D | 实验驱动、HTTP 本地桩、确认唤醒、文档一致性（不访问真实模型） |

## 版本与发布

当前版本 **v1.0.0**。语义化版本，变更见 [CHANGELOG](CHANGELOG.md)。

推 `v*` tag 会触发 `.github/workflows/release.yml`：重跑全量测试 → 构建 sdist/wheel → 用构建产物创建 GitHub Release。

```bash
git tag -a v1.0.0 -m "AgentOS v1.0.0"
git push origin v1.0.0
```

## 边界（明确的非目标）

- **不做步内抢占**：不会为了"更像 OS"在 HTTP 客户端里加看门狗线程去取消请求。
- **不做依赖 join**：`BLOCKED_DEP` 状态与迁移在状态机里，但核心路径没有生产者；`deps` 非空会直接拒绝提交。
- **不做向量库**：持久记忆是追加写的 `completed.jsonl`，`recall` 只读最近 20 条。
- **不做多租户安全**：权限表是静态的 allow / confirm / deny，演示"审批该建模成事件"，不是完整策略引擎。
- **HTTP 后端不参与多任务实验**：一次同步请求会占满协作式内核，它只用于单任务适配演示。

## 背景

本项目源于南京大学软件工程（NJUSE）操作系统课程期末大作业，后整理为可独立安装、可发布、可复现实验的小项目。设计与实现遵循课程给定的内核契约；仓库保留原始验收记录以便追溯。

## 许可

本项目以 [MIT 许可证](LICENSE) 发布，Copyright (c) 2026 Hanerson。
