from __future__ import annotations

from pathlib import Path


def test_readme_and_ci_document_role_d_gate_and_http_boundary() -> None:
    readme = Path("README.md").read_text(encoding="utf-8")
    ci_docs = Path("docs/ci.md").read_text(encoding="utf-8")

    assert "run_sched" in readme
    assert "role-d-acceptance.md" in readme
    assert "Role D acceptance gate" in ci_docs
    assert "AGENTOS_LLM_API_KEY" in ci_docs


def test_acceptance_report_names_all_three_role_d_artifacts() -> None:
    report = Path("docs/reports/role-d-acceptance.md").read_text(encoding="utf-8")
    for name in ("run_sched.py", "http.py", "demo_confirm.py"):
        assert name in report


def test_ci_has_offline_role_d_gate_and_package_dependency() -> None:
    workflow = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")

    assert "Role D acceptance gate" in workflow
    assert "tests/test_run_sched.py" in workflow
    assert "tests/test_http_backend.py" in workflow
    assert "tests/test_demo_confirm.py" in workflow
    assert "role-d-gate" in workflow
