from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentos.experiments import run_sched
from agentos.experiments.run_sched import run_experiment


def test_run_experiment_writes_complete_json_result(tmp_path: Path) -> None:
    result = run_experiment(seed=7, n=4, policy="rr", output_root=tmp_path)

    assert result["seed"] == 7
    assert result["policy"] == "rr"
    assert result["metrics"]["clock"] == "virtual"
    assert "wasted_llm_tokens" in result["metrics"]
    assert "retry_llm_tokens" in result["metrics"]
    assert result["run_id"] == Path(result["trace_path"]).stem
    artifact = Path(result["result_path"])
    assert artifact.is_file()
    assert json.loads(artifact.read_text(encoding="utf-8")) == result


def test_same_seed_produces_same_metrics_and_trace_events(tmp_path: Path) -> None:
    first = run_experiment(seed=7, n=4, policy="rr", output_root=tmp_path / "one")
    second = run_experiment(seed=7, n=4, policy="rr", output_root=tmp_path / "two")

    assert first["metrics"] == second["metrics"]
    left = [json.loads(line) for line in Path(first["trace_path"]).read_text().splitlines()]
    right = [json.loads(line) for line in Path(second["trace_path"]).read_text().splitlines()]
    for rows in (left, right):
        for row in rows:
            row.pop("run_id", None)
    assert left == right


@pytest.mark.parametrize("context_mismatch,blocked", [(1, []), (0, [9])])
def test_invalid_run_invariants_raise_before_artifact_write(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    context_mismatch: int,
    blocked: list[int],
) -> None:
    stats = SimpleNamespace(context_mismatch=context_mismatch, blocked_dep_pids=blocked)
    monkeypatch.setattr(run_sched, "metrics_for_run", lambda *_: {"context_mismatch": context_mismatch})
    monkeypatch.setattr(run_sched, "_run_kernel", lambda **_: (object(), stats))

    with pytest.raises(RuntimeError):
        run_experiment(n=1, output_root=tmp_path)

    assert list(tmp_path.glob("*.json")) == []


def test_cli_prints_metrics_and_accepts_ablation(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_sched.main(
        [
            "--seed",
            "7",
            "--n",
            "4",
            "--policy",
            "fail",
            "--no-io-boost",
            "--output-root",
            str(tmp_path),
        ]
    ) == 0
    output = capsys.readouterr().out
    assert "task_class" in output and "p95_ms" in output
    assert "wasted_llm_tokens" in output and "retry_llm_tokens" in output


def test_cli_rejects_ablation_for_non_fail_policy(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        run_sched.main(["--policy", "fifo", "--no-fail-penalty", "--output-root", str(tmp_path)])


def test_overlap_demo_uses_existing_scenario(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_sched.main(["--demo", "overlap", "--output-root", str(tmp_path)]) == 0
    assert "A=DONE B=DONE tool_done.ts_ms=540" in capsys.readouterr().out
