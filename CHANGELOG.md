# 更新日志

本项目的所有重要变更都记录在此文件。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循[语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-12-03

首个正式发布版本。内核、系统调用层、失败感知策略、轨迹与实验驱动全部落地，四条 CI 门禁与 tag 发布流水线就绪。

### 新增

- **内核**：进程表与合法状态迁移（`READY` / `RUNNING` / `BLOCKED_TOOL` / `BLOCKED_CONFIRM` / `BLOCKED_RESOURCE` / `BLOCKED_DEP` / `DONE` / `FAILED`）、虚拟时钟、最小堆事件队列、协作式主循环（dispatch → flush → pick → apply）。
- **一步运行时**：一次 `Kernel.step` 只推进一个 LLM 生成或一个挂起的系统调用；工具发出的那一步 `cpu_ms` 为 0，时钟不前进。
- **上下文**：按 pid 隔离的快照 `save` / `restore`，含 `snapshot_id` 与 `context_mismatch` 校验；软上限 4096 token。
- **系统调用与权限**：`llm_generate`、`read_local`、`search`、`recall`、`write_report`；静态 allow / confirm / deny 表，未知工具一律 deny；`read_local` 拒绝逃出工具根目录的路径。
- **工具与唤醒**：显式等待通道（`tool:<pid>:<step>`、`confirm:<pid>`、`resource:<pid>`）；工具失败进入 400 ms 退避后重试。
- **确认唤醒**：`BLOCKED_CONFIRM` + 外部显式 `Kernel.confirm(pid, allow)`，可在两次 `run()` 之间解除。
- **调度策略**：FCFS、Round-Robin（量子 256 token）、失败感知优先级带（5 带、带内 RR、老化、I/O 加分、失败惩罚）。
- **失败感知**：`llm_parse` / `tool_fail` 分别计数并降档；连续 3 次同类失败由内核截断，三种策略一致执行；`llm_resource` 与 `perm_deny` 不计惩罚。
- **轨迹**：一行一事件的 JSONL（`task_arrive`、`sched_*`、`priority_*`、`context_*`、`syscall_*`、`perm_check`、`tool_done`、`task_terminal`）。
- **实验**：固定种子混合负载（16 short / 12 long / 8 io / 4 flaky）、`run_sched` CLI、最近秩 p95 与 `wasted_llm_tokens` / `retry_llm_tokens` / `short_held_selections` 指标口径、JSON 结果产物。
- **消融开关**：`--no-fail-penalty`、`--no-io-boost`。
- **模型后端**：脚本后端（确定性）与可选 OpenAI 兼容 HTTP 后端（读取 `AGENTOS_LLM_BASE_URL` / `AGENTOS_LLM_API_KEY` / `AGENTOS_LLM_MODEL`，30 s 超时，无 SDK 依赖）。
- **持久记忆**：`completed.jsonl` 追加写，`recall` 返回最近 20 条匹配记录。
- **文档**：内核设计文档、[演示手册](docs/demo-guide.md)、CI/CD 说明、Role A/B/C/D 验收记录。
- **演示**：`demo_preempt`、`demo_overlap`、`demo_fail`、`demo_confirm` 四条可执行演示，输出被 CI 脚本化断言。
- **许可**：[MIT License](LICENSE)，包元数据同步声明 `license = MIT` 并带上 OSI 分类器。

### 质量保证

- 测试：**91 passed**，覆盖状态机、时钟、无 `time.sleep` 的 AST 扫描、上下文切换、系统调用与权限、策略与消融、指标口径、HTTP 本地桩、确认唤醒。
- CI：四道独立验收门禁 + 全量矩阵（Ubuntu 3.11/3.12/3.13、Windows 3.12）+ sdist/wheel 构建。
- 发布：推 `v*` tag 自动重跑测试、构建产物并创建 GitHub Release。

### 已知边界

- 不做步内抢占；不实现依赖 join（`deps` 非空会拒绝提交）；不实现向量库；HTTP 后端仅用于单任务演示。

[1.0.0]: https://github.com/Hanerson/NJUSE-AgentOS/releases/tag/v1.0.0
