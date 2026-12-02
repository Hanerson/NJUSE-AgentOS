# Role D: Experiments, HTTP Backend, and Defense Demo

## Status

Approved design direction; awaiting specification review before implementation.

## Goal

Complete Role D by making the existing deterministic scheduler experiments runnable and reportable, adding an optional OpenAI-compatible HTTP backend and a confirmation-wakeup demonstration, and documenting and gating those deliverables without changing the kernel's scheduling contract.

## Scope

In scope:

- `agentos/experiments/run_sched.py`: command-line experiment runner using `build_mix`, `Kernel`, and `metrics_for_run`.
- `agentos/llm/http.py`: standard-library HTTP implementation of `LlmBackend`, configured by `AGENTOS_LLM_BASE_URL`, `AGENTOS_LLM_API_KEY`, and `AGENTOS_LLM_MODEL`.
- `agentos/workloads/demo_confirm.py`: a deterministic two-run confirmation and wakeup demonstration.
- Focused tests for runner output/reproducibility and HTTP status, timeout, parsing, usage-token, and credential-redaction behavior; confirmation workflow tests.
- Role D acceptance notes and updates to README/CI documentation and gates.

The existing JSONL trace implementation in `agentos/kernel/trace.py`, workload generator, metrics, and the `demo_overlap`/`demo_preempt`/`demo_fail` demonstrations are inputs to this work and are reused. Any trace changes must be limited to a concrete missing field required by the design contract and covered by a regression test.

Out of scope:

- Using the live HTTP backend in the 40-task mixed scheduling experiment.
- Changing the kernel's event model, scheduling policy, metric definitions, or random-number stream contract.
- External network access in automated tests, a vendor SDK, automatic retries, streaming, request cancellation, and adding API keys to logs or checked-in files.
- The optional dependency-join PR and claims about which scheduling strategy wins.

## Architecture

The experiment runner remains outside the kernel. It parses CLI options, builds the deterministic scripted workload, constructs `Config` and `Kernel`, submits the workload before calling `run()`, computes metrics from the trace and queue log, verifies experiment invariants, then writes a human-readable table and one JSON artifact. It does not add hooks to the closed `Kernel.run()` loop.

The HTTP backend implements the existing synchronous `LlmBackend.generate(ContextSnapshot) -> LlmResult` protocol. It posts OpenAI-compatible chat messages to `{base_url}/chat/completions` using `urllib.request`, the configured model, `max_tokens=512`, and a 30-second timeout. It delegates action validation to `parse_action`. HTTP use is limited to a single-task demonstration because one blocking request occupies the cooperative kernel.

The confirmation demonstration runs the kernel once until a `write_report` syscall is blocked for confirmation and a separate scripted process is terminal. The caller then invokes `confirm(pid, True)` between runs and calls `run()` again. It must not inject a callback into `run()` or allow the report write before approval.

## Experiment Runner Contract

- Defaults: seed `20261103`, N `40`, policy `fifo`, results under `var/results/`.
- Policies: `fifo`, `rr`, and `fail`.
- Ablations: `--no-fail-penalty` and `--no-io-boost`; the flags map directly to `Config.enable_fail_penalty` and `Config.enable_io_boost` and only affect the fail policy's configured experiment.
- `--demo overlap` invokes the existing scripted overlap scenario rather than the mixed workload.
- Seed is passed to both `build_mix(seed=...)` and `Config(EXPERIMENT_SEED=...)`.
- All mixed-workload tasks are submitted before `Kernel.run()`; no real sleeping is introduced.
- JSON contains `run_id`, seed, policy, ablation settings, and the complete metrics result. The result retains the exact `metrics_for_run` fields, including `clock`, per-class `n`, mean, p95, DONE count/mean, `wasted_llm_tokens`, `retry_llm_tokens`, `retry_llm_ms`, `short_held_selections`, and `context_mismatch`.
- `wasted_llm_tokens` and `retry_llm_tokens` are separate metrics and are never summed.
- A nonzero `context_mismatch` or nonempty `blocked_dep_pids` fails the run and is not presented as a valid comparison.
- The JSONL trace filename may contain `run_id`; for equal seed/policy/configuration, all other trace content is identical. Output paths remain deterministic for seed, policy, and ablations as documented in the kernel design.
- Table values are derived only from the metrics object. Small per-class p95 samples (16/12/8/4) are labeled as nearest-rank p95 and are not described as stable tail estimates.

## HTTP Backend Contract

Configuration is read from the three `AGENTOS_LLM_*` environment variables. Missing required values produce a clear configuration error before sending a request. The API key is sent as a bearer token and must not appear in exceptions, logs, or returned text.

Request body fields are `model`, `messages`, and `max_tokens=512`. The request timeout is 30 seconds. The response uses the first choice's message content and `usage.total_tokens`; if usage is absent, the token estimate is `len(text) // 4`.

| Response or transport condition | Result |
| --- | --- |
| HTTP 200 with a valid action | `ErrorClass.NONE`, parsed `Action`, response token count |
| HTTP 200 with invalid JSON or invalid action shape | `ErrorClass.LLM_PARSE`, no action, response token count |
| HTTP 408, 429, 5xx, or socket timeout | `ErrorClass.LLM_RESOURCE`, no action, zero tokens |
| Other non-200 response | `ErrorClass.LLM_HTTP`, no action, zero tokens |

The backend is synchronous and does not retry. It exposes the same failure classes consumed by `Runtime`; it does not mutate scheduler state.

## Confirmation Demo Contract

- Use a temporary or explicitly rooted tool directory so the demonstration has no dependency on user files.
- First `run()` returns with the report task in `BLOCKED_CONFIRM`; the second scripted task is terminal.
- The report target does not exist before confirmation.
- `confirm(report_pid, True)` is called between `run()` calls; the next run performs the write and reaches a terminal state.
- The old confirmation wait channel is detached and cannot wake the task a second time.
- Tests use deterministic scripted plans and assert the trace/state/file effects, not implementation-only call counts.

## Error Handling and Security

- HTTP protocol errors are converted to the documented `ErrorClass`; malformed successful responses are parse failures, while non-retryable HTTP statuses remain `LLM_HTTP`.
- Error reporting may include status and a sanitized short response detail, but must redact the bearer credential and avoid dumping request headers.
- The runner rejects invalid policy/argument combinations through argparse and does not silently fall back to another policy.
- Automated HTTP tests bind a local `http.server` fixture and never require credentials or internet access.
- No `time.sleep` is added to `agentos/kernel/`, `agentos/llm/scripted.py`, or `agentos/workloads/`.

## Documentation and Acceptance

- Add a Role D acceptance report with the tested commands, output artifact schema, HTTP mapping table, and confirmation demo result.
- Update README package layout, usage examples, Role D status, and report links.
- Add a dedicated Role D CI gate for runner, HTTP, and confirmation tests plus a bounded smoke invocation of the scripted runner; keep the existing A/B/C gates unchanged.
- Update `docs/ci.md` with the gate's scope and local commands. CI uses no live API credentials or network service.
- The defense script should explain that the three core scheduling acceptances use the scripted backend; HTTP is an optional one-task demonstration.

## Verification

1. Write and run focused failing tests before implementing each new behavior.
2. Verify deterministic workload/runner behavior by running the same seed twice and comparing normalized JSONL events and metrics while excluding only run identifiers/paths.
3. Exercise HTTP success, malformed 200, 408, 429, representative 5xx, non-retryable status, timeout, token fallback, and secret redaction against a local server.
4. Exercise the confirmation demo and prove no write occurs before confirmation and exactly the confirmed run wakes and completes it.
5. Run all tests, all three existing demos, the new confirmation demo, the scripted experiment CLI, and the Role D CI gate.

## Design Basis

This specification follows `docs/design/AgentOS-调度内核设计.md`, especially the metric definitions, event contract, PR8, PR9, and the rule that HTTP is not used in multi-task experiments. It intentionally preserves the existing A/B/C acceptance contracts.
