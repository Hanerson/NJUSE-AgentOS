from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.error import URLError

import pytest

from agentos.kernel.context import ContextSnapshot, Message
from agentos.kernel.types import ErrorClass
from agentos.llm.http import HttpBackend, HttpConfigurationError


class _Server(ThreadingHTTPServer):
    status = 200
    response_body = b"{}"
    request_json: dict[str, Any] | None = None
    authorization: str | None = None


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length)
        self.server.request_json = json.loads(raw_body)  # type: ignore[attr-defined]
        self.server.authorization = self.headers.get("Authorization")  # type: ignore[attr-defined]
        body = self.server.response_body  # type: ignore[attr-defined]
        self.send_response(self.server.status)  # type: ignore[attr-defined]
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format: str, *_args: object) -> None:
        return


@pytest.fixture
def server():
    http_server = _Server(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=http_server.serve_forever, daemon=True)
    thread.start()
    try:
        http_server.url = f"http://127.0.0.1:{http_server.server_port}/v1"  # type: ignore[attr-defined]

        def respond(status: int, body: bytes) -> None:
            http_server.status = status
            http_server.response_body = body
            http_server.request_json = None
            http_server.authorization = None

        http_server.respond = respond  # type: ignore[attr-defined]
        http_server.respond_json = lambda body: respond(200, json.dumps(body).encode())  # type: ignore[attr-defined]
        http_server.respond_json(
            {
                "choices": [{"message": {"content": '{"type":"finish","summary":"done"}'}}],
                "usage": {"total_tokens": 17},
            }
        )
        yield http_server
    finally:
        http_server.shutdown()
        http_server.server_close()
        thread.join(timeout=2)


def snapshot() -> ContextSnapshot:
    return ContextSnapshot(
        snapshot_id=3,
        pid=9,
        step_index=2,
        messages=[Message("system", "JSON only", 0, 0), Message("user", "finish", 1, 0)],
    )


def test_success_posts_openai_shape_and_parses_action(server: _Server) -> None:
    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())  # type: ignore[attr-defined]

    assert result.error_class is ErrorClass.NONE
    assert result.action is not None and result.action.type == "finish"
    assert server.request_json == {
        "model": "demo",
        "messages": [{"role": "system", "content": "JSON only"}, {"role": "user", "content": "finish"}],
        "max_tokens": 512,
    }
    assert server.authorization == "Bearer secret"
    assert result.tokens == 17


@pytest.mark.parametrize("status", [408, 429, 500, 503])
def test_resource_http_statuses_return_zero_token_results(server: _Server, status: int) -> None:
    server.respond(status, b"secret response must not be copied")  # type: ignore[attr-defined]
    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())  # type: ignore[attr-defined]

    assert result.error_class is ErrorClass.LLM_RESOURCE
    assert result.tokens == 0
    assert "secret" not in result.text


def test_other_http_status_is_llm_http_without_response_or_key_leak(server: _Server) -> None:
    server.respond(401, b"secret response must not be copied")  # type: ignore[attr-defined]
    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())  # type: ignore[attr-defined]

    assert result.error_class is ErrorClass.LLM_HTTP
    assert "secret" not in result.text
    assert "secret" not in repr(result)


def test_successful_completion_redacts_echoed_api_key(server: _Server) -> None:
    server.respond_json(  # type: ignore[attr-defined]
        {
            "choices": [{"message": {"content": '{"type":"finish","summary":"secret"}'}}],
            "usage": {"total_tokens": 13},
        }
    )
    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())  # type: ignore[attr-defined]

    assert result.action is not None and result.action.summary == "[REDACTED]"
    assert "secret" not in result.text
    assert "secret" not in repr(result)


def test_bad_200_uses_usage_tokens_but_has_no_action(server: _Server) -> None:
    server.respond_json(  # type: ignore[attr-defined]
        {"choices": [{"message": {"content": "not-json"}}], "usage": {"total_tokens": 13}}
    )
    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())  # type: ignore[attr-defined]

    assert result.error_class is ErrorClass.LLM_PARSE
    assert result.tokens == 13
    assert result.action is None


def test_missing_usage_uses_quarter_text_length(server: _Server) -> None:
    server.respond_json({"choices": [{"message": {"content": "12345678"}}]})  # type: ignore[attr-defined]

    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())  # type: ignore[attr-defined]

    assert result.error_class is ErrorClass.LLM_PARSE
    assert result.tokens == 2


def test_malformed_outer_json_is_parse_failure(server: _Server) -> None:
    server.respond(200, b"not json")  # type: ignore[attr-defined]
    result = HttpBackend(server.url, "secret", "demo").generate(snapshot())  # type: ignore[attr-defined]

    assert result.error_class is ErrorClass.LLM_PARSE
    assert result.tokens == 0


def test_missing_environment_configuration_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AGENTOS_LLM_BASE_URL", "AGENTOS_LLM_API_KEY", "AGENTOS_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(HttpConfigurationError, match="AGENTOS_LLM_BASE_URL") as exc_info:
        HttpBackend()

    assert "AGENTOS_LLM_API_KEY" in str(exc_info.value)
    assert "AGENTOS_LLM_MODEL" in str(exc_info.value)


def test_timeout_is_resource_failure_and_non_timeout_url_error_is_http(monkeypatch: pytest.MonkeyPatch) -> None:
    import agentos.llm.http as http_module

    monkeypatch.setattr(http_module.urllib.request, "urlopen", lambda *_args, **_kwargs: (_ for _ in ()).throw(socket.timeout()))
    timeout_result = HttpBackend("http://localhost", "secret", "demo").generate(snapshot())
    assert timeout_result.error_class is ErrorClass.LLM_RESOURCE
    assert timeout_result.tokens == 0

    monkeypatch.setattr(http_module.urllib.request, "urlopen", lambda *_args, **_kwargs: (_ for _ in ()).throw(URLError("offline")))
    url_result = HttpBackend("http://localhost", "secret", "demo").generate(snapshot())
    assert url_result.error_class is ErrorClass.LLM_HTTP
    assert "secret" not in url_result.text
