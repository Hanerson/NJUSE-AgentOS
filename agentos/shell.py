"""Interactive console for deterministic, isolated AgentOS workloads."""

from __future__ import annotations

import cmd
from pathlib import Path
from tempfile import mkdtemp

from agentos.kernel.config import Config
from agentos.kernel.loop import Kernel
from agentos.kernel.pcb import KernelError, PCB
from agentos.kernel.perm import DEFAULT_PERM
from agentos.kernel.types import TaskSpec
from agentos.workloads.demo_confirm import submit_confirm


class AgentShell(cmd.Cmd):
    prompt = "AgentOS> "

    def __init__(self, root: Path = Path("var/shell"), **kwargs):
        super().__init__(**kwargs)
        root.mkdir(parents=True, exist_ok=True)
        self.directory = Path(mkdtemp(dir=root, prefix="session-"))
        self.kernel = Kernel(Config(
            tool_root=self.directory / "tools",
            trace_dir=self.directory / "trace",
            persistent_path=self.directory / "completed.jsonl",
        ))
        (self.kernel.config.tool_root / "notes.txt").write_text("demo note", encoding="utf-8")
        (self.directory / "secret.txt").write_text("outside fixture", encoding="utf-8")
        self.intro = (
            f"AgentOS | scripted backend | trace: {self.kernel.trace.path}\n"
            "Try: run demo_escape, log 1, help"
        )

    def emptyline(self):
        # cmd.Cmd normally repeats the last command, including confirmations.
        pass

    def onecmd(self, line):
        try:
            return super().onecmd(line)
        except (ValueError, KernelError) as exc:
            self.stdout.write(f"Error: {exc}\n")

    def _task(self, arg: str) -> PCB:
        if not arg.isdecimal():
            raise ValueError("expected a numeric PID")
        task = self.kernel.table.procs.get(int(arg))
        if task is None:
            raise ValueError(f"unknown PID {arg}")
        return task

    def _status(self, task: PCB):
        self.stdout.write(
            f"pid={task.pid} state={task.state.value} exit={task.exit_reason or '-'} "
            f"goal={task.goal}\n"
        )

    def do_ps(self, arg):
        """ps: list all tasks in this session."""
        self.stdout.write(f"policy={self.kernel.policy} clock={self.kernel.clock.now_ms} VMS\n")
        for task in self.kernel.table.procs.values():
            self._status(task)

    def do_permissions(self, arg):
        """permissions: display the default tool policy."""
        for name, decision in DEFAULT_PERM.items():
            self.stdout.write(f"{name:<16} {decision.value}\n")
        self.stdout.write("unknown          deny\n")

    def do_sched(self, arg):
        """sched [fifo|rr|fail]: inspect or switch the idle scheduler."""
        if arg:
            self.kernel.set_policy(arg)
        self.stdout.write(f"policy={self.kernel.policy}\n")

    def do_run(self, arg):
        """run demo_read|demo_escape|demo_confirm: run a scripted workload."""
        if arg == "demo_confirm":
            tasks = submit_confirm(self.kernel)
        elif arg in ("demo_read", "demo_escape"):
            path = "notes.txt" if arg == "demo_read" else "../secret.txt"
            request = {"type": "tool", "name": "read_local", "args": {"path": path}}
            tasks = [self.kernel.submit(TaskSpec(
                agent_id="reader", task_class="short", goal=f"read_local {path}",
                max_steps=3, arrival_ms=self.kernel.clock.now_ms,
                plan=[
                    {"op": "llm", "tokens": 64, "cpu_ms": 50, "action": request},
                    {"op": "llm", "tokens": 64, "cpu_ms": 50,
                     "action": {"type": "finish", "summary": "read complete"}},
                ],
            ))]
        else:
            raise ValueError(self.do_run.__doc__)
        self.kernel.run()
        for task in tasks:
            self._status(task)

    def _decide(self, arg: str, allow: bool):
        task = self._task(arg)
        self.kernel.confirm(task.pid, allow)
        self.kernel.run()
        self._status(task)

    def do_confirm(self, arg):
        """confirm PID: approve a waiting request and resume scheduling."""
        self._decide(arg, True)

    def do_reject(self, arg):
        """reject PID: deny a waiting request and resume scheduling."""
        self._decide(arg, False)

    def do_context(self, arg):
        """context PID: inspect the latest saved context."""
        task = self._task(arg)
        snap = self.kernel.context.snaps[task.pid]
        self.stdout.write(
            f"pid={task.pid} snapshot={snap.snapshot_id} step={snap.step_index} "
            f"tokens={snap.context_tokens}\n"
        )
        for message in snap.messages:
            self.stdout.write(f"{message.role}: {message.content!r}\n")

    def do_log(self, arg):
        """log [PID] [audit]: show trace events, optionally limited to tool decisions."""
        parts = arg.split()
        audit = parts[-1:] == ["audit"]
        if audit:
            parts.pop()
        task = self._task(" ".join(parts)) if parts else None
        if task:
            self._status(task)
        for row in self.kernel.trace.events:
            if task and task.pid not in (row.get("pid"), row.get("next_pid"), row.get("prev_pid")):
                continue
            event = row["event"]
            if audit and (event not in {
                "syscall_enter", "perm_check", "syscall_exit", "sched_block",
                "tool_done", "task_terminal",
            } or row.get("name") == "llm_generate"):
                continue
            fields = " ".join(
                f"{key}={value}" for key, value in row.items()
                if key not in {"ts_ms", "event"} and (not audit or key in {
                    "pid", "name", "tool", "decision", "reason", "error_class",
                    "state", "next_state", "exit_reason", "ok", "agent_id",
                })
            )
            self.stdout.write(f"{row['ts_ms']:>5}  {event:<15} {fields}\n")

    def do_exit(self, arg):
        """exit: close the session and retain the JSONL trace."""
        return True

    do_EOF = do_exit
    do_quit = do_exit


def main():
    shell = AgentShell()
    try:
        shell.cmdloop()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
