from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import RateLimitError

from free_llm_router import AllProvidersFailedError, FreeLLMRouter, ProviderConfig, WorkerTask, run_batch
from free_llm_router.server import create_app


class FakeCompletion:
    def __init__(self, content: str, model: str) -> None:
        self._content = content
        self._model = model
        self.choices = [SimpleNamespace(message=SimpleNamespace(content=content))]

    def model_dump(self) -> dict[str, Any]:
        return {
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "model": self._model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": self._content},
                    "finish_reason": "stop",
                }
            ],
        }


class FakeChunk:
    def __init__(self, delta_text: str) -> None:
        self._delta_text = delta_text
        self.choices = [SimpleNamespace(delta=SimpleNamespace(content=delta_text))]

    def model_dump(self) -> dict[str, Any]:
        return {
            "id": "chatcmpl-stream",
            "object": "chat.completion.chunk",
            "choices": [{"index": 0, "delta": {"content": self._delta_text}, "finish_reason": None}],
        }


def _rate_limit_error(retry_after: str | None = None) -> RateLimitError:
    headers = {"retry-after": retry_after} if retry_after else {}
    request = httpx.Request("POST", "https://example.com/v1/chat/completions")
    response = httpx.Response(429, headers=headers, request=request)
    return RateLimitError("Rate limit exceeded", response=response, body=None)


def _make_fake_client(behavior: dict[str, Any]):
    def factory(provider: ProviderConfig, base_url: str, api_key: str):
        class FakeCompletions:
            def create(self, *, model: str, messages: list[dict[str, Any]], stream: bool = False, **kwargs: Any):
                action = behavior[provider.name]
                if callable(action):
                    return action(model=model, messages=messages, stream=stream)
                if isinstance(action, Exception):
                    raise action
                if stream:
                    return iter([FakeChunk(part) for part in action])
                return FakeCompletion(action, model)

        return SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))

    return factory


def test_skips_providers_without_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KEY_A", raising=False)
    monkeypatch.setenv("KEY_B", "secret-b")

    providers = [
        ProviderConfig(name="p1", base_url="https://p1/v1", model="m1", api_key_env="KEY_A"),
        ProviderConfig(name="p2", base_url="https://p2/v1", model="m2", api_key_env="KEY_B"),
    ]
    router = FreeLLMRouter(providers, client_factory=_make_fake_client({"p2": "hello from p2"}))

    assert [p.name for p in router.configured_providers()] == ["p2"]
    res = router.chat([{"role": "user", "content": "hi"}])
    assert res.provider == "p2"
    assert res.content == "hello from p2"


def test_fallback_on_rate_limit_and_respects_cooldown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEY_A", "secret-a")
    monkeypatch.setenv("KEY_B", "secret-b")

    calls: list[str] = []

    def p1_fail(**kwargs: Any):
        calls.append("p1")
        raise _rate_limit_error(retry_after="30")

    def p2_ok(model: str, **kwargs: Any):
        calls.append("p2")
        return FakeCompletion("ok from p2", model)

    providers = [
        ProviderConfig(name="p1", base_url="https://p1/v1", model="m1", api_key_env="KEY_A"),
        ProviderConfig(name="p2", base_url="https://p2/v1", model="m2", api_key_env="KEY_B"),
    ]
    router = FreeLLMRouter(providers, client_factory=_make_fake_client({"p1": p1_fail, "p2": p2_ok}))

    # First call tries p1 -> 429 -> falls back to p2
    res1 = router.chat([{"role": "user", "content": "hi"}])
    assert res1.provider == "p2"
    assert res1.attempts == ["p1", "p2"]

    # Second call skips p1 because it's in cooldown
    res2 = router.chat([{"role": "user", "content": "hi again"}])
    assert res2.provider == "p2"
    assert res2.attempts == ["p2"]
    assert calls == ["p1", "p2", "p2"]


def test_streaming_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEY_A", "secret-a")
    monkeypatch.setenv("KEY_B", "secret-b")

    providers = [
        ProviderConfig(name="p1", base_url="https://p1/v1", model="m1", api_key_env="KEY_A"),
        ProviderConfig(name="p2", base_url="https://p2/v1", model="m2", api_key_env="KEY_B"),
    ]
    router = FreeLLMRouter(
        providers,
        client_factory=_make_fake_client({"p1": _rate_limit_error(), "p2": ["Hello", " world!"]}),
    )

    chosen, chunks = router.chat_stream([{"role": "user", "content": "stream"}])
    assert chosen.name == "p2"
    text = "".join(c.choices[0].delta.content for c in chunks)
    assert text == "Hello world!"


def test_all_providers_failed_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEY_A", "secret-a")
    providers = [
        ProviderConfig(name="p1", base_url="https://p1/v1", model="m1", api_key_env="KEY_A"),
    ]
    router = FreeLLMRouter(providers, client_factory=_make_fake_client({"p1": _rate_limit_error()}))

    with pytest.raises(AllProvidersFailedError):
        router.chat([{"role": "user", "content": "hi"}])


def test_multi_key_rotation_within_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OR_KEYS", "key-one, key-two, key-three")

    used_keys: list[str] = []

    def factory(provider: ProviderConfig, base_url: str, api_key: str):
        class FakeCompletions:
            def create(self, *, model: str, messages: list[dict[str, Any]], stream: bool = False, **kwargs: Any):
                used_keys.append(api_key)
                if api_key == "key-one":
                    raise _rate_limit_error()
                return FakeCompletion(f"served by {api_key}", model)

        return SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))

    providers = [
        ProviderConfig(name="openrouter", base_url="https://or/v1", model="m-free", api_key_env="OR_KEYS"),
    ]
    router = FreeLLMRouter(providers, client_factory=factory)

    res1 = router.chat([{"role": "user", "content": "hi"}])
    assert res1.provider == "openrouter#2"
    assert res1.content == "served by key-two"
    assert res1.attempts == ["openrouter#1", "openrouter#2"]

    # Next call skips key-one (cooling down) and goes straight to key-two
    res2 = router.chat([{"role": "user", "content": "hi again"}])
    assert res2.provider == "openrouter#2"
    assert used_keys == ["key-one", "key-two", "key-two"]


def test_fastapi_proxy_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEY_A", "secret-a")
    monkeypatch.setenv("KEY_B", "secret-b")

    providers = [
        ProviderConfig(name="p1", base_url="https://p1/v1", model="m1", api_key_env="KEY_A"),
        ProviderConfig(name="p2", base_url="https://p2/v1", model="m2", api_key_env="KEY_B"),
    ]
    router = FreeLLMRouter(
        providers,
        client_factory=_make_fake_client({"p1": _rate_limit_error(), "p2": "proxy works"}),
    )
    client = TestClient(create_app(router))

    index = client.get("/")
    assert index.status_code == 200
    assert "Free LLM Fallback Router" in index.text

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["ready_providers"] == 2

    models = client.get("/v1/models")
    assert models.status_code == 200
    model_ids = [m["id"] for m in models.json()["data"]]
    assert "auto" in model_ids and "p1" in model_ids and "p2" in model_ids

    resp = client.post(
        "/v1/chat/completions",
        json={"model": "auto", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert resp.status_code == 200
    assert resp.headers["X-Router-Provider"] == "p2"
    assert resp.json()["choices"][0]["message"]["content"] == "proxy works"


def test_parallel_batch_spreads_across_slots(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEY_A", "secret-a")
    monkeypatch.setenv("KEY_B", "secret-b")

    providers = [
        ProviderConfig(name="p1", base_url="https://p1/v1", model="m1", api_key_env="KEY_A"),
        ProviderConfig(name="p2", base_url="https://p2/v1", model="m2", api_key_env="KEY_B"),
    ]
    router = FreeLLMRouter(
        providers,
        client_factory=_make_fake_client({"p1": "from p1", "p2": "from p2"}),
    )

    tasks = [
        WorkerTask(id="t1", prompt="first"),
        WorkerTask(id="t2", prompt="second"),
        WorkerTask(id="t3", prompt="third"),
        WorkerTask(id="t4", prompt="fourth"),
    ]
    results = run_batch(router, tasks, max_concurrency=4, spread_slots=True)
    assert [r.id for r in results] == ["t1", "t2", "t3", "t4"]
    assert all(r.ok for r in results)
    assert [r.provider for r in results] == ["p1", "p2", "p1", "p2"]
