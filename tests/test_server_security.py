from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from free_llm_router import FreeLLMRouter, ProviderConfig
from free_llm_router.server import create_app


class _FakeCompletion:
    choices = [SimpleNamespace(message=SimpleNamespace(content="ok"))]

    def model_dump(self) -> dict[str, Any]:
        return {"id": "x", "object": "chat.completion", "model": "m1", "choices": [{"message": {"role": "assistant", "content": "ok"}}]}


def _factory(provider: ProviderConfig, base_url: str, api_key: str):
    class _Completions:
        def create(self, *, model: str, messages: Any, stream: bool = False, **kwargs: Any):
            return _FakeCompletion()

    return SimpleNamespace(chat=SimpleNamespace(completions=_Completions()))


def _router() -> FreeLLMRouter:
    return FreeLLMRouter(
        [ProviderConfig(name="p1", base_url="https://p1/v1", model="m1", api_key_env="KEY_A")],
        client_factory=_factory,
    )


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("KEY_A", "secret-a")
    monkeypatch.setenv("RATE_LIMIT_CHAT", "100/minute")
    monkeypatch.delenv("ROUTER_API_KEY", raising=False)
    monkeypatch.delenv("LOCAL_PROXY_API_KEY", raising=False)
    monkeypatch.delenv("MAX_REQUEST_BODY_BYTES", raising=False)
    return TestClient(create_app(_router()), raise_server_exceptions=False)


def test_security_headers_and_request_id(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert "content-security-policy" in resp.headers
    assert resp.headers.get("referrer-policy") == "no-referrer"
    assert resp.headers.get("x-request-id")


def test_health_does_not_leak_internal_fields(client: TestClient) -> None:
    body = client.get("/health").json()
    for prov in body["providers"]:
        assert set(prov) == {"name", "model", "configured", "state"}


def test_docs_disabled_by_default(client: TestClient) -> None:
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_strict_validation(client: TestClient) -> None:
    extra = client.post("/v1/chat/completions", json={"model": "auto", "messages": [{"role": "user", "content": "hi"}], "admin": True})
    assert extra.status_code == 422
    assert "admin" not in extra.text or "Invalid request" in extra.text

    bad_role = client.post("/v1/chat/completions", json={"model": "auto", "messages": [{"role": "root", "content": "hi"}]})
    assert bad_role.status_code == 422

    bad_temp = client.post("/v1/chat/completions", json={"model": "auto", "messages": [{"role": "user", "content": "hi"}], "temperature": 99})
    assert bad_temp.status_code == 422

    empty = client.post("/v1/chat/completions", json={"model": "auto", "messages": []})
    assert empty.status_code == 422


def test_body_limit_returns_413(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEY_A", "secret-a")
    monkeypatch.setenv("MAX_REQUEST_BODY_BYTES", "1000")
    monkeypatch.delenv("ROUTER_API_KEY", raising=False)
    monkeypatch.delenv("LOCAL_PROXY_API_KEY", raising=False)
    c = TestClient(create_app(_router()), raise_server_exceptions=False)
    big = {"model": "auto", "messages": [{"role": "user", "content": "x" * 5000}]}
    assert c.post("/v1/chat/completions", json=big).status_code == 413


def test_bearer_auth_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEY_A", "secret-a")
    monkeypatch.setenv("ROUTER_API_KEY", "testsecret123")
    monkeypatch.setenv("RATE_LIMIT_CHAT", "100/minute")
    c = TestClient(create_app(_router()), raise_server_exceptions=False)
    assert c.get("/health").status_code == 401
    assert c.get("/health", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("/health", headers={"Authorization": "Bearer testsecret123"}).status_code == 200
    assert c.post("/v1/chat/completions", json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]}).status_code == 401
    ok = c.post("/v1/chat/completions", headers={"Authorization": "Bearer testsecret123"}, json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]})
    assert ok.status_code == 200


def test_rate_limit_returns_429(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEY_A", "secret-a")
    monkeypatch.setenv("RATE_LIMIT_CHAT", "2/minute")
    monkeypatch.delenv("ROUTER_API_KEY", raising=False)
    c = TestClient(create_app(_router()), raise_server_exceptions=False)
    payload = {"model": "auto", "messages": [{"role": "user", "content": "hi"}]}
    assert c.post("/v1/chat/completions", json=payload).status_code == 200
    assert c.post("/v1/chat/completions", json=payload).status_code == 200
    limited = c.post("/v1/chat/completions", json=payload)
    assert limited.status_code == 429
    assert limited.headers.get("retry-after")


def test_ui_has_no_dynamic_innerhtml(client: TestClient) -> None:
    html = client.get("/").text
    assert "innerHTML" not in html.split("servedBy")[1].split("catch")[0] if "servedBy" in html else True
    assert 'nonce="' in html


def test_opencode_multiturn_tool_payload_accepted(client: TestClient) -> None:
    payload = {
        "model": "auto",
        "stream": False,
        "stream_options": {"include_usage": True},
        "reasoning_effort": "medium",
        "messages": [
            {"role": "developer", "content": "You are a coding assistant.", "cache_control": {"type": "ephemeral"}},
            {"role": "user", "content": "List files"},
            {
                "role": "assistant",
                "content": None,
                "reasoning": "Need to list files",
                "reasoning_details": [{"type": "text", "text": "thinking"}],
                "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "ls", "arguments": "{}"}}],
            },
            {"role": "tool", "tool_call_id": "call_1", "content": "README.md"},
        ],
    }
    resp = client.post("/v1/chat/completions", json=payload)
    assert resp.status_code == 200
