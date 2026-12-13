"""Demonstrate a report syscall sleeping until explicitly confirmed."""

from __future__ import annotations

from pathlib import Path

from agentos.kernel.config import Config
from agentos.kernel.loop import Kernel
from agentos.kernel.pcb import PCB, ProcState
from agentos.kernel.types import TaskSpec


def build_confirm(root: Path) -> tuple[Kernel, PCB, PCB]:
    root = Path(root)
    kernel = Kernel(
        config=Config(
            tool_root=root / "tool_root",
            persistent_path=root / "memory" / "completed.jsonl",
            trace_dir=root / "trace",
        ),
        policy="fifo",
    )
    return kernel, *submit_confirm(kernel)


def submit_confirm(kernel: Kernel) -> tuple[PCB, PCB]:
    report = kernel.submit(
        TaskSpec(
            arrival_ms=kernel.clock.now_ms,
            agent_id="reporter",
            task_class="short",
            goal="write the report after approval",
            max_steps=4,
            plan=[
                {
                    "op": "llm",
                    "tokens": 64,
                    "cpu_ms": 50,
                    "action": {
                        "type": "tool",
                        "name": "write_report",
                        "args": {"content": "approved report"},
                    },
                },
                {
                    "op": "llm",
                    "tokens": 64,
                    "cpu_ms": 50,
                    "action": {"type": "finish", "summary": "report complete"},
                },
            ],
        )
    )
    other = kernel.submit(
        TaskSpec(
            arrival_ms=kernel.clock.now_ms,
            agent_id="independent",
            task_class="short",
            goal="finish independently",
            max_steps=2,
            plan=[
                {
                    "op": "llm",
                    "tokens": 64,
                    "cpu_ms": 50,
                    "action": {"type": "finish", "summary": "independent task complete"},
                }
            ],
        )
    )
    return report, other


def run_confirmation(root: Path = Path("var/demo_confirm")) -> tuple[Kernel, PCB, PCB]:
    kernel, report, other = build_confirm(root)
    kernel.run()
    if report.state is not ProcState.BLOCKED_CONFIRM or other.state is not ProcState.DONE:
        raise RuntimeError("confirmation demo did not reach its expected first-run state")
    report_path = Path(root) / "tool_root" / "reports" / f"{report.pid}.txt"
    if report_path.exists():
        raise RuntimeError("report was written before confirmation")
    print(f"before confirmation: {report.state.value}; other task: {other.state.value}")

    kernel.confirm(report.pid, True)
    kernel.run()
    if report.state is not ProcState.DONE or not report_path.is_file():
        raise RuntimeError("confirmation demo did not complete the report")
    print(f"after confirmation: {report.state.value}; report={report_path.read_text(encoding='utf-8')}")
    return kernel, report, other


def main() -> None:
    run_confirmation()


if __name__ == "__main__":
    main()
