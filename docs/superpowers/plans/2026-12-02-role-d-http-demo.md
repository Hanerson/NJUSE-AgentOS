# Role D HTTP Backend and Confirmation Demo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a tested optional HTTP LLM adapter and a deterministic confirmation-wakeup demonstration.

**Architecture:** Implement the existing synchronous `LlmBackend` interface with `urllib.request` and the shared `parse_action` function. Keep HTTP tests local-only; keep the confirmation path in a separate scripted demo using two explicit `Kernel.run()` calls.

**Tech Stack:** Python 3.11+, `urllib.request`, `http.server`, pytest, existing AgentOS runtime.

**Spec:** `docs/superpowers/specs/2026-12-02-role-d-design.md`

## Global Constraints

- Use `AGENTOS_LLM_BASE_URL`, `AGENTOS_LLM_API_KEY`, and `AGENTOS_LLM_MODEL`; no vendor SDK.
- Send `model`, `messages`, and `max_tokens=512`; use a 30-second timeout.
- 408, 429, 5xx, and timeout map to `LLM_RESOURCE`; malformed 200 maps to `LLM_PARSE`; other non-200 maps to `LLM_HTTP`.
- Use response `usage.total_tokens`; fallback estimate is `len(text)//4`; transport/status errors report zero tokens.
- Never expose the API key or request headers in errors/logs/results; do not retry or stream.
- Automated network tests bind only to local `http.server`; no external network or credentials.
- Confirmation must happen between two `Kernel.run()` calls, without a loop callback or kernel hook.

---

### Task 1: HTTP Backend

**Files:**
- Create: `agentos/llm/http.py`
- Create: `tests/test_http_backend.py`

**Interfaces:**
- Consumes: `ContextSnapshot`, `LlmResult`, `ErrorClass`, `ActionParseError`, `parse_action`, `HTTP_TIMEOUT_S`, and `HTTP_MAX_TOKENS`.
- Produces: `HttpConfigurationError`, `HttpBackend(base_url: str | None = None, api_key: str | None = None, model: str | None = None, timeout_s: int = HTTP_TIMEOUT_S, max_tokens: int = HTTP_MAX_TOKENS)`, and `generate(snap: ContextSnapshot) -> LlmResult`.

- [ ] **Step 1: Write local-server tests before production code**

Create a fixture using `ThreadingHTTPServer` whose handler can be configured with status/body and records JSON body and authorization. Cover these behaviors:

```python
def test_success_posts_openai_shape_and_parses_action(server):
    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())
    assert result.error_class is ErrorClass.NONE
    assert result.action.type == "finish"
    assert server.request_json == {"model": "demo", "messages": EXPECTED_MESSAGES, "max_tokens": 512}
    assert server.authorization == "Bearer secret"

@pytest.mark.parametrize("status", [408, 429, 500, 503])
def test_resource_http_statuses_return_zero_token_results(server, status):
    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())
    assert result.error_class is ErrorClass.LLM_RESOURCE
    assert result.tokens == 0

def test_other_http_status_is_llm_http_without_response_or_key_leak(server):
    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())
    assert result.error_class is ErrorClass.LLM_HTTP
    assert "secret" not in result.text
    assert "secret" not in repr(result)

def test_bad_200_uses_usage_tokens_but_has_no_action(server):
    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())
    assert result.error_class is ErrorClass.LLM_PARSE
    assert result.tokens == 13
    assert result.action is None

def test_missing_usage_uses_quarter_text_length(server):
    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())
    assert result.tokens == 2  # content is exactly eight characters
```

Also test missing environment configuration, timeout mapping by making `urlopen` raise `TimeoutError`, a non-timeout `URLError` mapping to `LLM_HTTP`, and malformed outer response JSON mapping to `LLM_PARSE` with zero tokens.

- [ ] **Step 2: Verify the tests fail because the backend is missing**

Run: `python -m pytest -q tests/test_http_backend.py`

Expected: FAIL with `ModuleNotFoundError` for `agentos.llm.http`.

- [ ] **Step 3: Implement configuration, request, and error mapping**

Resolve unset constructor arguments from the named environment variables; raise `HttpConfigurationError` listing missing variable names without including any values. JSON-encode `{"model": model, "messages": [{"role": message.role, "content": message.content} for message in snap.messages], "max_tokens": max_tokens}` and POST to `base_url.rstrip("/") + "/chat/completions"` with `Authorization: Bearer <key>` and `Content-Type: application/json`. For `HTTPError`, map 408/429/500-599 to `LLM_RESOURCE`, other statuses to `LLM_HTTP`; never include its body or headers in `LlmResult.text`. Map `TimeoutError`, `socket.timeout`, and `URLError` whose reason is a timeout to `LLM_RESOURCE`; map other `URLError` to `LLM_HTTP`. For status 200, parse the outer JSON, first choice content and optional usage count. Set fallback tokens to `len(text)//4`. Then call `parse_action`; outer-body or action parse failures produce `LLM_PARSE` and `action=None`. Return the original completion text only for status 200.

- [ ] **Step 4: Run the backend tests**

Run: `python -m pytest -q tests/test_http_backend.py`

Expected: PASS without network access.

- [ ] **Step 5: Commit the backend**

```bash
git add agentos/llm/http.py tests/test_http_backend.py
git commit -m "feat: add optional OpenAI-compatible HTTP backend"
```

### Task 2: Confirmation Wakeup Demo

**Files:**
- Create: `agentos/workloads/demo_confirm.py`
- Create: `tests/test_demo_confirm.py`

**Interfaces:**
- Consumes: `Kernel.confirm`, `ProcState`, `TaskSpec`, and `Config`.
- Produces: `build_confirm(root: Path) -> tuple[Kernel, PCB, PCB]` and `run_confirmation(root: Path = Path("var/demo_confirm")) -> tuple[Kernel, PCB, PCB]`.

- [ ] **Step 1: Write failing behavior tests**

```python
def test_report_is_not_written_until_confirmation_between_runs(tmp_path):
    kernel, report, other = build_confirm(tmp_path)
    stats = kernel.run()
    target = tmp_path / "tool_root" / "reports" / f"{report.pid}.txt"
    assert report.state is ProcState.BLOCKED_CONFIRM
    assert other.state is ProcState.DONE
    assert not target.exists()
    assert stats.blocked_dep_pids == []

    kernel.confirm(report.pid, True)
    kernel.run()
    assert report.state is ProcState.DONE
    assert target.read_text(encoding="utf-8") == "approved report"
    assert f"confirm:{report.pid}" not in kernel.table.wait
```

- [ ] **Step 2: Verify the tests fail because the demo module is missing**

Run: `python -m pytest -q tests/test_demo_confirm.py`

Expected: FAIL with `ModuleNotFoundError` for `agentos.workloads.demo_confirm`.

- [ ] **Step 3: Implement the deterministic two-run scenario**

Construct a `Kernel` with tool, memory, and trace paths under `root`. Submit a report task first whose scripted plan requests `write_report` with content `approved report`, then finishes; submit a one-step independent finish task second. `run_confirmation(root)` calls `run()` once, captures/asserts `BLOCKED_CONFIRM` and the other task's terminal state, calls `confirm(report.pid, True)`, calls `run()` again, then prints both states and the report path. It returns `(kernel, report, other)` for test inspection. Do not invoke `confirm` during `run()`.

- [ ] **Step 4: Run tests and the demo command**

Run: `python -m pytest -q tests/test_demo_confirm.py`

Expected: PASS.

Run: `python -m agentos.workloads.demo_confirm`

Expected: exit 0; first printed state is `BLOCKED_CONFIRM`, post-confirm state is `DONE`, and report content is `approved report`.

- [ ] **Step 5: Commit the demo**

```bash
git add agentos/workloads/demo_confirm.py tests/test_demo_confirm.py
git commit -m "feat: add confirmation wakeup demonstration"
```

