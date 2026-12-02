# Role D Scheduler Experiments Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a reproducible CLI that runs the deterministic mixed workload and reports the existing scheduling metrics without changing kernel behavior.

**Architecture:** Keep orchestration in `agentos/experiments/run_sched.py`; build workloads with `build_mix`, run them through the existing `Kernel`, and serialize `metrics_for_run` output. Do not use the HTTP backend or add a hook to `Kernel.run()`.

**Tech Stack:** Python 3.11+, `argparse`, `json`, `pathlib`, pytest, existing AgentOS modules.

**Spec:** `docs/superpowers/specs/2026-12-02-role-d-design.md`

## Global Constraints

- Use `build_mix(seed, n)`, `Kernel(config, policy)`, and `metrics_for_run(kernel, stats)` as the existing boundaries.
- Seed both `build_mix` and `Config.EXPERIMENT_SEED` with the CLI seed.
- Keep all workloads on the scripted backend; submit every task before `Kernel.run()`.
- Never add RNG streams or change metric definitions; `wasted_llm_tokens` and `retry_llm_tokens` are never summed.
- Reject `context_mismatch != 0` and nonempty `blocked_dep_pids` before writing a valid result artifact.
- Do not add `time.sleep` to the kernel, scripted backend, or workloads.

---

### Task 1: Runner API and JSON Artifact

**Files:**
- Create: `agentos/experiments/run_sched.py`
- Create: `tests/test_run_sched.py`

**Interfaces:**
- Consumes: `build_mix(seed: int, n: int) -> list[TaskSpec]`, `Kernel(config: Config, policy: str)`, `metrics_for_run(kernel: Kernel, stats: RunStats) -> dict[str, Any]`.
- Produces: `run_experiment(seed: int = EXPERIMENT_SEED, n: int = EXPERIMENT_N, policy: str = "fifo", enable_fail_penalty: bool = True, enable_io_boost: bool = True, output_root: Path = Path("var/results")) -> dict[str, Any]`.

- [ ] **Step 1: Write focused failing tests**

```python
def test_run_experiment_writes_complete_json_result(tmp_path):
    result = run_experiment(seed=7, n=4, policy="rr", output_root=tmp_path)
    assert result["seed"] == 7
    assert result["policy"] == "rr"
    assert result["metrics"]["clock"] == "virtual"
    assert "wasted_llm_tokens" in result["metrics"]
    assert "retry_llm_tokens" in result["metrics"]
    assert Path(result["result_path"]).is_file()
    assert json.loads(Path(result["result_path"]).read_text(encoding="utf-8")) == result

def test_same_seed_produces_same_metrics_and_trace_events(tmp_path):
    first = run_experiment(seed=7, n=4, policy="rr", output_root=tmp_path / "one")
    second = run_experiment(seed=7, n=4, policy="rr", output_root=tmp_path / "two")
    assert first["metrics"] == second["metrics"]
    left = [json.loads(line) for line in Path(first["trace_path"]).read_text().splitlines()]
    right = [json.loads(line) for line in Path(second["trace_path"]).read_text().splitlines()]
    for rows in (left, right):
        for row in rows:
            row.pop("run_id", None)
    assert left == right

@pytest.mark.parametrize("metrics", [{"context_mismatch": 1}, {"context_mismatch": 0}])
def test_invalid_run_invariants_raise_before_artifact_write(monkeypatch, tmp_path, metrics):
    stats = SimpleNamespace(context_mismatch=metrics["context_mismatch"], blocked_dep_pids=[9] if not metrics["context_mismatch"] else [])
    monkeypatch.setattr(run_sched, "metrics_for_run", lambda *_: metrics)
    monkeypatch.setattr(run_sched, "_run_kernel", lambda *_: (object(), stats))
    with pytest.raises(RuntimeError):
        run_sched.run_experiment(n=1, output_root=tmp_path)
    assert list(tmp_path.glob("*.json")) == []
```

- [ ] **Step 2: Verify the tests fail because the runner module is missing**

Run: `python -m pytest -q tests/test_run_sched.py`

Expected: FAIL with `ModuleNotFoundError` for `agentos.experiments.run_sched`.

- [ ] **Step 3: Implement `run_experiment` and isolated runtime paths**

Create `output_root`, and create `Config` with `trace_dir=output_root / "trace" / run_id`, `tool_root=output_root / "tool_root" / run_id`, `persistent_path=output_root / "memory" / f"{run_id}.jsonl"`, the supplied `EXPERIMENT_SEED`, and both ablation flags. Use a deterministic `run_id` derived from seed/policy/ablations for artifact paths; do not add it to the RNG streams. Submit each `build_mix(seed, n)` spec before calling `kernel.run()`. Build metrics with `metrics_for_run`; raise before output when `metrics["context_mismatch"] != 0` or `stats.blocked_dep_pids` is nonempty. Write sorted, indented JSON containing `run_id`, `seed`, `n`, `policy`, `enable_fail_penalty`, `enable_io_boost`, `metrics`, `trace_path`, and `result_path` to `{seed}-{policy}[-no-fail-penalty][-no-io-boost].json`. Return that dict.

- [ ] **Step 4: Run the tests and inspect one artifact**

Run: `python -m pytest -q tests/test_run_sched.py`

Expected: PASS, including identical normalized trace rows for repeated seeded runs.

- [ ] **Step 5: Commit the tested runner API**

```bash
git add agentos/experiments/run_sched.py tests/test_run_sched.py
git commit -m "feat: add deterministic scheduler experiment runner"
```

### Task 2: CLI, Table, and Existing Overlap Demo

**Files:**
- Modify: `agentos/experiments/run_sched.py`
- Modify: `tests/test_run_sched.py`

**Interfaces:**
- Consumes: Task 1 `run_experiment(...)`.
- Produces: `main(argv: Sequence[str] | None = None) -> int`; CLI options `--seed`, `--n`, `--policy {fifo,rr,fail}`, `--no-fail-penalty`, `--no-io-boost`, `--output-root`, and `--demo overlap`.

- [ ] **Step 1: Add failing CLI tests**

```python
def test_cli_prints_metrics_and_accepts_ablation(tmp_path, capsys):
    assert main(["--seed", "7", "--n", "4", "--policy", "fail", "--no-io-boost", "--output-root", str(tmp_path)]) == 0
    output = capsys.readouterr().out
    assert "task_class" in output and "p95_ms" in output
    assert "wasted_llm_tokens" in output and "retry_llm_tokens" in output

def test_cli_rejects_ablation_for_non_fail_policy(tmp_path):
    with pytest.raises(SystemExit):
        main(["--policy", "fifo", "--no-fail-penalty", "--output-root", str(tmp_path)])

def test_overlap_demo_uses_existing_scenario(tmp_path, capsys):
    assert main(["--demo", "overlap", "--output-root", str(tmp_path)]) == 0
    assert "A=DONE B=DONE tool_done.ts_ms=540" in capsys.readouterr().out
```

- [ ] **Step 2: Run the focused tests and verify missing CLI behavior**

Run: `python -m pytest -q tests/test_run_sched.py`

Expected: new CLI tests fail because `main` and/or CLI options are not implemented.

- [ ] **Step 3: Implement argparse validation and output formatting**

Use `argparse` choices for policies and positive integer validation for `--n`. Reject either ablation flag unless policy is `fail`. If both ablation flags are false, leave both Config settings true. Format per-class columns `task_class`, `n`, `mean_response_ms`, `p95_ms`, `done_n`, `done_mean_ms`; print the separate wasted/retry counters, `short_held_selections`, and `context_mismatch`. Label p95 `nearest-rank p95`. For `--demo overlap`, call the existing `build_overlap` and `kernel.run()` using paths below output root, then print the acceptance line; do not call `run_experiment` or use HTTP.

- [ ] **Step 4: Run focused CLI and module smoke tests**

Run: `python -m pytest -q tests/test_run_sched.py`

Expected: PASS.

Run: `python -m agentos.experiments.run_sched --seed 7 --n 4 --policy fail --no-io-boost --output-root var/role-d-experiments`

Expected: exit 0, compact table, and JSON result with `context_mismatch: 0`.

- [ ] **Step 5: Commit the CLI**

```bash
git add agentos/experiments/run_sched.py tests/test_run_sched.py
git commit -m "feat: add scheduler experiment CLI"
```

