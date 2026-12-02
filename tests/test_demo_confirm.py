from __future__ import annotations

from pathlib import Path

import pytest

from agentos.kernel.pcb import ProcState
from agentos.workloads.demo_confirm import build_confirm, run_confirmation


def test_report_waits_for_confirmation_and_is_written_on_second_run(tmp_path: Path) -> None:
    kernel, report, other = build_confirm(tmp_path)

    first_stats = kernel.run()
    target = tmp_path / "tool_root" / "reports" / f"{report.pid}.txt"
    assert report.state is ProcState.BLOCKED_CONFIRM
    assert other.state is ProcState.DONE
    assert not target.exists()
    assert first_stats.blocked_dep_pids == []
    assert f"confirm:{report.pid}" in kernel.table.wait

    kernel.confirm(report.pid, True)
    kernel.run()

    assert report.state is ProcState.DONE
    assert target.read_text(encoding="utf-8") == "approved report"
    assert f"confirm:{report.pid}" not in kernel.table.wait


def test_run_confirmation_prints_the_two_state_transitions(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, report, other = run_confirmation(tmp_path)
    output = capsys.readouterr().out

    assert report.state is ProcState.DONE
    assert other.state is ProcState.DONE
    assert "before confirmation: BLOCKED_CONFIRM" in output
    assert "after confirmation: DONE" in output
    assert "approved report" in output
