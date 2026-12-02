# Role D 验收记录

Role D covers the JSONL-backed experiment entry point, an optional HTTP model adapter, and defense demonstrations. The scheduling kernel and the three core acceptance scenarios continue to use `ScriptedBackend`; HTTP is deliberately limited to a single-task demonstration because a synchronous request occupies the cooperative kernel.

## Deliverables

- `agentos/experiments/run_sched.py`: fixed-seed mixed workload runner, CLI table, JSON result artifact, ablation flags, and existing overlap smoke entry point.
- `agentos/llm/http.py`: standard-library OpenAI-compatible `HttpBackend` implementing `generate(ContextSnapshot) -> LlmResult`.
- `agentos/workloads/demo_confirm.py`: two explicit `Kernel.run()` calls separated by `Kernel.confirm(pid, True)`.
- `agentos/kernel/trace.py`: existing JSONL trace contract reused by the runner; no new scheduler hook was introduced.

## Experiment Runner

Run a scripted experiment without API credentials:

```text
python -m agentos.experiments.run_sched \
  --seed 20261103 --n 4 --policy fail \
  --output-root var/role-d-results
```

The result JSON contains `run_id`, `seed`, `n`, `policy`, `enable_fail_penalty`, `enable_io_boost`, `metrics`, `trace_path`, and `result_path`. `metrics` contains `clock`, `by_class` (`n`, `mean_response_ms`, nearest-rank `p95_ms`, `done_n`, `done_mean_ms`), `wasted_llm_tokens`, `retry_llm_tokens`, `retry_llm_ms`, `short_held_selections`, and `context_mismatch`. Wasted and retry tokens remain separate and are never added together.

The run is rejected as invalid before writing a result when `context_mismatch` is nonzero or `blocked_dep_pids` is nonempty. The same seed/policy/ablation settings produce the same metrics and normalized trace events; the trace filename itself remains unique.

The existing overlap scenario is also available through the CLI:

```text
python -m agentos.experiments.run_sched --demo overlap --output-root var/role-d-results
```

Its acceptance line remains `A=DONE B=DONE tool_done.ts_ms=540`.

## HTTP Mapping

The backend reads `AGENTOS_LLM_BASE_URL`, `AGENTOS_LLM_API_KEY`, and `AGENTOS_LLM_MODEL`, then posts to `{base}/chat/completions` with `model`, the snapshot messages, `max_tokens=512`, and a 30-second socket timeout. It uses no SDK, retry loop, streaming, or external dependency.

| Condition | Result |
| --- | --- |
| HTTP 200 and valid JSON action | `ErrorClass.NONE`, parsed action, `usage.total_tokens` |
| HTTP 200 with malformed response/action | `ErrorClass.LLM_PARSE`, no action; usage count or `len(text)//4` fallback |
| HTTP 408, 429, 5xx, socket timeout, timeout `URLError` | `ErrorClass.LLM_RESOURCE`, zero tokens |
| Other non-200 or non-timeout transport error | `ErrorClass.LLM_HTTP`, zero tokens |

Status/transport failures do not copy response bodies into results. Completion text is sanitized if it echoes the bearer credential, and the credential is never logged. Tests use a local `ThreadingHTTPServer`; no live API key or external network is required.

## Confirmation Demonstration

```text
python -m agentos.workloads.demo_confirm
```

The first `run()` leaves the report task in `BLOCKED_CONFIRM`, leaves the report file absent, and lets an independent task reach `DONE`. The caller then invokes `confirm(report_pid, True)` between runs. The second `run()` performs `write_report`, reaches `DONE`, and detaches the old confirmation channel. The observed output is:

```text
before confirmation: BLOCKED_CONFIRM; other task: DONE
after confirmation: DONE; report=approved report
```

## Tests and CI

The offline Role D gate runs:

```text
python -m pytest -q \
  tests/test_run_sched.py \
  tests/test_http_backend.py \
  tests/test_demo_confirm.py \
  tests/test_role_d_docs.py
```

It then runs the bounded four-task scripted experiment and checks `metrics.context_mismatch == 0`. The package build waits for this gate as well as the existing A/B/C gates. The full suite includes the original A/B/C tests and does not require HTTP credentials.

Local verification on the `role-d` branch:

```text
uv run pytest -q tests/test_run_sched.py tests/test_http_backend.py tests/test_demo_confirm.py tests/test_role_d_docs.py
24 passed

uv run pytest -q
91 passed
```

The five fixed-seed 40-task comparison artifacts (`fifo`, `rr`, `fail`, `fail --no-fail-penalty`, and `fail --no-io-boost`) were generated under `var/role-d-full/`; each reports `context_mismatch: 0`, and each result `run_id` matches its JSONL trace filename.

Trace checks also confirmed the original acceptance contracts: preemption resumes L at step 4 and both tasks finish; overlap records `tool_done.ts_ms=540`; fail emits `(2,1)` and `(1,0)` tool-failure decays before `FAILED`; confirmation leaves the report blocked until the second run and then reaches `DONE`.

## Defense Notes

1. Show `demo_preempt` for token-quantum context restoration.
2. Show `demo_overlap` for explicit tool blocking and virtual-time overlap.
3. Show `demo_fail` for failure-aware decay and K=3 termination.
4. Show `run_sched` for fixed-seed metrics and the JSON artifact.
5. Treat HTTP as an optional one-task adapter demo; the core scheduling claims do not depend on a live model service.
