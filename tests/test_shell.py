import json
from io import StringIO

from agentos.shell import AgentShell


def test_shell_audit_distinguishes_tool_permission_from_path_check(tmp_path):
    output = StringIO()
    shell = AgentShell(tmp_path, stdout=output)
    shell.use_rawinput = False
    shell.stdin = StringIO("run demo_escape\n\nrun demo_read\nlog 1 audit\nexit\n")
    shell.cmdloop()
    audit = output.getvalue().rsplit(shell.prompt, 2)[-2]
    assert "goal=read_local ../secret.txt" in audit
    assert "decision=allow" in audit
    assert "error_class=perm_deny reason=path_escape" in audit
    assert "exit_reason=PERM_DENY" in audit
    assert "tool_done" not in audit and "pid=2" not in audit
    rows = [json.loads(line) for line in shell.kernel.trace.path.read_text("utf-8").splitlines()]
    assert [r["pid"] for r in rows if r["event"] == "tool_done"] == [2]
    assert any(r.get("reason") == "path_escape" and r["pid"] == 1 for r in rows)
    shell.onecmd("context 2")
    assert "demo note" in output.getvalue()
    assert "outside fixture" not in output.getvalue()


def test_shell_confirmation_and_policy_changes(tmp_path):
    output = StringIO()
    shell = AgentShell(tmp_path, stdout=output)
    reports = shell.kernel.config.tool_root / "reports"
    shell.onecmd("sched rr")
    shell.onecmd("run demo_confirm")
    shell.onecmd("sched fail")
    assert shell.kernel.policy == "rr"
    assert not reports.exists()
    shell.onecmd("reject 1")
    assert not reports.exists()
    shell.onecmd("sched fail")
    assert shell.kernel.policy == "fail"
    shell.onecmd("run demo_confirm")
    shell.onecmd("confirm 3")
    assert (reports / "3.txt").read_text("utf-8") == "approved report"
    shell.onecmd("log 1")
    assert "exit_reason=PERM_DENY" in output.getvalue()
    shell.onecmd("confirm 3")
    shell.onecmd("context 999")
    shell.onecmd("log x")
    assert "non-waiting" in output.getvalue()
    assert "unknown PID" in output.getvalue()
    assert "numeric PID" in output.getvalue()
