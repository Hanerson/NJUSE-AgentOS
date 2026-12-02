# Role D Documentation and CI Integration Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Integrate the completed Role D experiment and HTTP/demo deliverables into the project docs and CI acceptance gates.

**Architecture:** Keep product behavior in the runner, HTTP adapter, and workload demo. This plan only documents those stable interfaces and adds an offline CI gate that depends on their tests and one bounded scripted-run smoke check.

**Tech Stack:** Markdown, GitHub Actions YAML, pytest, existing Python module entry points.

**Spec:** `docs/superpowers/specs/2026-12-02-role-d-design.md`

**Prerequisites:** Complete `2026-12-02-role-d-experiments.md` and `2026-12-02-role-d-http-demo.md` first.

## Global Constraints

- Keep A/B/C tests and gate behavior unchanged.
- CI must not use live API credentials or access external model endpoints.
- Mixed experiments use the scripted backend; HTTP remains an optional single-task demo.
- The Role D gate runs runner, HTTP, confirmation, and documentation tests plus a bounded CLI smoke run.

---

### Task 1: Acceptance Report and User Documentation

**Files:**
- Create: `docs/reports/role-d-acceptance.md`
- Modify: `README.md`
- Modify: `docs/ci.md`
- Test: `tests/test_role_d_docs.py`

**Interfaces:**
- Consumes: `python -m agentos.experiments.run_sched`, `python -m agentos.workloads.demo_confirm`, and `HttpBackend` configuration/status contract.
- Produces: documented Role D acceptance commands, result JSON fields, status mapping, confirmation workflow, README status/links, and local CI-equivalent command.

- [ ] **Step 1: Add focused assertions for missing Role D docs**

```python
def test_readme_and_ci_document_role_d_gate_and_http_boundary():
    readme = Path("README.md").read_text(encoding="utf-8")
    ci_docs = Path("docs/ci.md").read_text(encoding="utf-8")
    assert "run_sched" in readme
    assert "role-d-acceptance.md" in readme
    assert "Role D acceptance gate" in ci_docs
    assert "AGENTOS_LLM_API_KEY" in ci_docs

def test_acceptance_report_names_all_three_role_d_artifacts():
    report = Path("docs/reports/role-d-acceptance.md").read_text(encoding="utf-8")
    for name in ("run_sched.py", "http.py", "demo_confirm.py"):
        assert name in report
```

- [ ] **Step 2: Verify documentation tests fail**

Run: `python -m pytest -q tests/test_role_d_docs.py`

Expected: FAIL because the acceptance report and D-specific README/CI sections are missing.

- [ ] **Step 3: Write the acceptance report and update README/CI instructions**

The acceptance report records actual commands and verified outcomes, gives the stable JSON top-level fields and all metric keys, lists the HTTP mappings 408/429/5xx/timeout to `LLM_RESOURCE`, malformed 200 to `LLM_PARSE`, and other non-200 to `LLM_HTTP`, documents the two-run confirmation boundary, and states that three core scheduler acceptances use scripted backends. README adds runner and confirmation commands, backend environment variable names without values, a link to the report, and marks Role D completed. `docs/ci.md` lists the exact local pytest/CLI commands and confirms no live credentials are needed.

- [ ] **Step 4: Run documentation tests**

Run: `python -m pytest -q tests/test_role_d_docs.py`

Expected: PASS.

- [ ] **Step 5: Commit documentation**

```bash
git add docs/reports/role-d-acceptance.md README.md docs/ci.md tests/test_role_d_docs.py
git commit -m "docs: document Role D acceptance"
```

### Task 2: Offline Role D CI Gate

**Files:**
- Modify: `.github/workflows/ci.yml`
- Modify: `tests/test_role_d_docs.py`

**Interfaces:**
- Consumes: four Role D test modules and the scripted experiment runner CLI.
- Produces: CI job `Role D acceptance gate`; package job depends on this gate.

- [ ] **Step 1: Write a failing assertion that the CI gate is absent**

```python
def test_ci_has_offline_role_d_gate_and_package_dependency():
    workflow = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "Role D acceptance gate" in workflow
    assert "tests/test_run_sched.py" in workflow
    assert "tests/test_http_backend.py" in workflow
    assert "tests/test_demo_confirm.py" in workflow
    assert "role-d-gate" in workflow
```

- [ ] **Step 2: Run the assertion and verify it fails**

Run: `python -m pytest -q tests/test_role_d_docs.py::test_ci_has_offline_role_d_gate_and_package_dependency`

Expected: FAIL because the CI workflow currently has only A/B/C acceptance jobs.

- [ ] **Step 3: Add the Role D workflow job**

Add a `role-d-gate` job on `ubuntu-latest`, Python 3.12, with the same package install as A/B/C. Run `tests/test_run_sched.py`, `tests/test_http_backend.py`, `tests/test_demo_confirm.py`, and `tests/test_role_d_docs.py`. Then run `python -m agentos.experiments.run_sched --seed 20261103 --n 4 --policy fail --output-root var/role-d-results` with a 10-second subprocess timeout and assert exit code 0 and `context_mismatch == 0` in the emitted artifact. Do not configure HTTP environment variables. Add `role-d-gate` to the `package` job's `needs` list; leave all existing gate steps unchanged.

- [ ] **Step 4: Run the focused documentation/CI test**

Run: `python -m pytest -q tests/test_role_d_docs.py`

Expected: PASS.

- [ ] **Step 5: Commit CI integration**

```bash
git add .github/workflows/ci.yml tests/test_role_d_docs.py
git commit -m "ci: add offline Role D acceptance gate"
```

### Task 3: Final Verification

**Files:**
- Modify: only Role D files if a regression test identifies a defect

- [ ] **Step 1: Run all tests**

Run: `python -m pytest -q`

Expected: PASS.

- [ ] **Step 2: Run all acceptance entry points**

Run: `python -m agentos.workloads.demo_preempt`, `python -m agentos.workloads.demo_overlap`, `python -m agentos.workloads.demo_fail`, `python -m agentos.workloads.demo_confirm`, and `python -m agentos.experiments.run_sched --seed 20261103 --n 4 --policy fail --output-root var/role-d-results`.

Expected: all exit 0; existing output contracts remain unchanged; confirmation proves no report write before approval; runner artifact has `context_mismatch == 0`.

- [ ] **Step 3: Check final diff and whitespace**

Run: `git diff --check` and `git status --short`.

Expected: no whitespace errors; only intended Role D source/tests/docs/CI changes, with no generated `var/` artifacts staged and no credentials present.

