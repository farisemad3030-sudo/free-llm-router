from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

import yaml
from dotenv import load_dotenv
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    OpenAI,
    RateLimitError,
)

logger = logging.getLogger(__name__)


class AllProvidersFailedError(RuntimeError):
    """Raised when every configured provider fails to serve a request."""

    def __init__(self, errors: list[tuple[str, str]]) -> None:
        self.errors = errors
        details = "; ".join(f"{name}: {err}" for name, err in errors)
        super().__init__(f"All free LLM providers failed: {details}")


@dataclass
class ProviderConfig:
    name: str
    base_url: str
    model: str
    api_key_env: str | None = None
    requires_key: bool = True
    enabled: bool = True
    cooldown_seconds: float = 60.0
    timeout_seconds: float = 45.0
    extra_headers: dict[str, str] = field(default_factory=dict)
    base_url_env_vars: dict[str, str] = field(default_factory=dict)

    def resolve_base_url(self) -> str | None:
        url = self.base_url
        for placeholder, env_var in self.base_url_env_vars.items():
            val = os.getenv(env_var, "").strip()
            if not val:
                return None
            url = url.replace(f"{{{placeholder}}}", val)
        return url

    def resolve_api_keys(self) -> list[str]:
        """Resolve one or more comma/newline-separated API keys from the environment."""
        if not self.requires_key:
            if self.api_key_env:
                raw = os.getenv(self.api_key_env, "").strip()
                keys = [k.strip() for k in raw.replace("\n", ",").split(",") if k.strip()]
                if keys:
                    return keys
            return ["no-key-required"]
        if not self.api_key_env:
            return []
        raw = os.getenv(self.api_key_env, "").strip()
        return [k.strip() for k in raw.replace("\n", ",").split(",") if k.strip()]

    def resolve_api_key(self) -> str | None:
        keys = self.resolve_api_keys()
        return keys[0] if keys else None


@dataclass
class _KeySlot:
    provider: ProviderConfig
    key_index: int
    total_keys: int
    base_url: str
    api_key: str

    @property
    def slot_id(self) -> str:
        if self.total_keys > 1:
            return f"{self.provider.name}#{self.key_index + 1}"
        return self.provider.name


@dataclass
class RouterResponse:
    content: str
    provider: str
    model: str
    raw_response: Any
    attempts: list[str]


class FreeLLMRouter:
    """Routes OpenAI-compatible chat requests across free LLM providers with per-key rotation and fallback."""

    def __init__(
        self,
        providers: list[ProviderConfig],
        client_factory: Any | None = None,
    ) -> None:
        self.providers = providers
        self._client_factory = client_factory or self._default_client_factory
        self._clients: dict[str, OpenAI] = {}
        self._cooldown_until: dict[str, float] = {}
        self._last_error: dict[str, str] = {}
        self._lock = threading.Lock()

    @classmethod
    def from_yaml(
        cls,
        config_path: str | Path = "providers.yaml",
        dotenv_path: str | Path | None = ".env",
        client_factory: Any | None = None,
    ) -> "FreeLLMRouter":
        if dotenv_path is not None:
            load_dotenv(dotenv_path=dotenv_path, override=False)

        path = Path(config_path)
        if not path.exists():
            raise FileNotFoundError(f"Provider config not found: {path}")

        with path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        providers: list[ProviderConfig] = []
        for item in data.get("providers", []):
            providers.append(
                ProviderConfig(
                    name=item["name"],
                    base_url=item["base_url"],
                    model=item["model"],
                    api_key_env=item.get("api_key_env"),
                    requires_key=bool(item.get("requires_key", True)),
                    enabled=bool(item.get("enabled", True)),
                    cooldown_seconds=float(item.get("cooldown_seconds", 60.0)),
                    timeout_seconds=float(item.get("timeout_seconds", 45.0)),
                    extra_headers=dict(item.get("extra_headers") or {}),
                    base_url_env_vars=dict(item.get("base_url_env_vars") or {}),
                )
            )
        return cls(providers=providers, client_factory=client_factory)

    @staticmethod
    def _default_client_factory(provider: ProviderConfig, base_url: str, api_key: str) -> OpenAI:
        return OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=provider.timeout_seconds,
            max_retries=0,  # Router handles fallback directly instead of stalling on retries
            default_headers=provider.extra_headers or None,
        )

    def _get_client(self, slot: _KeySlot) -> OpenAI:
        with self._lock:
            if slot.slot_id not in self._clients:
                self._clients[slot.slot_id] = self._client_factory(
                    slot.provider, slot.base_url, slot.api_key
                )
            return self._clients[slot.slot_id]

    def configured_providers(self) -> list[ProviderConfig]:
        """Return providers that are enabled and have at least one valid key + base URL."""
        ready: list[ProviderConfig] = []
        for p in self.providers:
            if p.enabled and p.resolve_base_url() and p.resolve_api_keys():
                ready.append(p)
        return ready

    def _expand_slots(self, providers: list[ProviderConfig]) -> list[_KeySlot]:
        slots: list[_KeySlot] = []
        for p in providers:
            base_url = p.resolve_base_url()
            keys = p.resolve_api_keys()
            if not p.enabled or not base_url or not keys:
                continue
            for idx, key in enumerate(keys):
                slots.append(
                    _KeySlot(
                        provider=p,
                        key_index=idx,
                        total_keys=len(keys),
                        base_url=base_url,
                        api_key=key,
                    )
                )
        return slots

    def _in_cooldown(self, slot_id: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        return self._cooldown_until.get(slot_id, 0.0) > now

    def _mark_cooldown(self, slot: _KeySlot, exc: Exception) -> None:
        cooldown = slot.provider.cooldown_seconds

        # Respect Retry-After header when provided on 429/503 responses
        if isinstance(exc, APIStatusError) and getattr(exc, "response", None) is not None:
            retry_after = exc.response.headers.get("retry-after")
            if retry_after:
                try:
                    cooldown = max(float(retry_after), 5.0)
                except ValueError:
                    pass

        # Auth/billing failures get a longer cooldown
        if isinstance(exc, AuthenticationError):
            cooldown = max(cooldown, 600.0)

        with self._lock:
            # Server-side 5xx outages affect the whole provider, not just one key
            is_server_outage = (
                isinstance(exc, APIStatusError)
                and getattr(exc, "status_code", 0) >= 500
            )
            if is_server_outage and slot.total_keys > 1:
                for idx in range(slot.total_keys):
                    sid = f"{slot.provider.name}#{idx + 1}"
                    self._cooldown_until[sid] = time.monotonic() + cooldown
                    self._last_error[sid] = f"{type(exc).__name__}: {exc}"
            else:
                self._cooldown_until[slot.slot_id] = time.monotonic() + cooldown
                self._last_error[slot.slot_id] = f"{type(exc).__name__}: {exc}"
        logger.warning(
            "Provider slot '%s' failed (%s). Cooling down for %.0fs.",
            slot.slot_id,
            type(exc).__name__,
            cooldown,
        )

    def _select_candidate_slots(
        self,
        provider_name: str | None = None,
        slot_offset: int = 0,
    ) -> list[_KeySlot]:
        ready = self.configured_providers()
        if not ready:
            raise AllProvidersFailedError(
                [("config", "No providers configured. Add at least one API key to .env (or enable a no-key provider in providers.yaml).")]
            )

        if provider_name and provider_name != "auto":
            matched = [p for p in ready if p.name == provider_name]
            if not matched:
                available = ", ".join(p.name for p in ready)
                raise ValueError(f"Provider '{provider_name}' is not configured. Available: {available}")
            slots = self._expand_slots(matched)
        else:
            slots = self._expand_slots(ready)

        now = time.monotonic()
        with self._lock:
            healthy = [s for s in slots if not self._in_cooldown(s.slot_id, now)]
            cooling = [s for s in slots if self._in_cooldown(s.slot_id, now)]
            cooling.sort(key=lambda s: self._cooldown_until.get(s.slot_id, 0.0))

        # Try healthy slots first; rotate starting index when spreading parallel tasks
        if healthy:
            if slot_offset and len(healthy) > 1:
                idx = slot_offset % len(healthy)
                return healthy[idx:] + healthy[:idx]
            return healthy
        return cooling

    def status(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        rows: list[dict[str, Any]] = []
        for p in self.providers:
            base_url = p.resolve_base_url()
            keys = p.resolve_api_keys()
            configured = bool(p.enabled and base_url and keys)

            if not p.enabled:
                state = "disabled"
                last_err = None
            elif not configured:
                state = "missing_key"
                last_err = None
            else:
                slots = self._expand_slots([p])
                ready_slots = [s for s in slots if not self._in_cooldown(s.slot_id, now)]
                last_err = next((self._last_error[s.slot_id] for s in slots if s.slot_id in self._last_error), None)
                if ready_slots:
                    state = f"ready ({len(ready_slots)}/{len(slots)} keys)" if len(slots) > 1 else "ready"
                else:
                    min_rem = min(max(0.0, self._cooldown_until.get(s.slot_id, 0.0) - now) for s in slots)
                    state = f"cooldown ({min_rem:.0f}s)"

            rows.append(
                {
                    "name": p.name,
                    "model": p.model,
                    "enabled": p.enabled,
                    "configured": configured,
                    "key_count": len(keys) if configured else 0,
                    "requires_key": p.requires_key,
                    "api_key_env": p.api_key_env,
                    "state": state,
                    "last_error": last_err,
                }
            )
        return rows

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        provider_name: str | None = None,
        model_override: str | None = None,
        slot_offset: int = 0,
        **kwargs: Any,
    ) -> RouterResponse:
        """Send a non-streaming chat completion request with automatic key rotation & provider fallback."""
        kwargs.pop("stream", None)
        candidates = self._select_candidate_slots(provider_name, slot_offset=slot_offset)
        errors: list[tuple[str, str]] = []
        attempts: list[str] = []
        outage_providers: set[str] = set()

        for slot in candidates:
            if slot.provider.name in outage_providers:
                continue
            client = self._get_client(slot)
            model = model_override or slot.provider.model
            attempts.append(slot.slot_id)
            try:
                response = client.chat.completions.create(
                    model=model,
                    messages=messages,
                    stream=False,
                    **kwargs,
                )
                content = response.choices[0].message.content or ""
                with self._lock:
                    self._cooldown_until.pop(slot.slot_id, None)
                    self._last_error.pop(slot.slot_id, None)
                return RouterResponse(
                    content=content,
                    provider=slot.slot_id,
                    model=model,
                    raw_response=response,
                    attempts=attempts,
                )
            except (
                RateLimitError,
                APITimeoutError,
                APIConnectionError,
                AuthenticationError,
                APIStatusError,
            ) as exc:
                self._mark_cooldown(slot, exc)
                if isinstance(exc, APIStatusError) and getattr(exc, "status_code", 0) >= 500:
                    outage_providers.add(slot.provider.name)
                errors.append((slot.slot_id, f"{type(exc).__name__}: {exc}"))
            except Exception as exc:
                self._mark_cooldown(slot, exc)
                if isinstance(exc, APIStatusError) and getattr(exc, "status_code", 0) >= 500:
                    outage_providers.add(slot.provider.name)
                errors.append((slot.slot_id, f"{type(exc).__name__}: {exc}"))

        raise AllProvidersFailedError(errors)

    def chat_stream(
        self,
        messages: list[dict[str, Any]],
        *,
        provider_name: str | None = None,
        model_override: str | None = None,
        **kwargs: Any,
    ) -> tuple[ProviderConfig, Iterator[Any]]:
        """Open a streaming chat completion with automatic key rotation & fallback before the first chunk."""
        kwargs.pop("stream", None)
        candidates = self._select_candidate_slots(provider_name)
        errors: list[tuple[str, str]] = []
        outage_providers: set[str] = set()

        for slot in candidates:
            if slot.provider.name in outage_providers:
                continue
            client = self._get_client(slot)
            model = model_override or slot.provider.model
            try:
                stream = client.chat.completions.create(
                    model=model,
                    messages=messages,
                    stream=True,
                    **kwargs,
                )
                iterator = iter(stream)
                first_chunk = next(iterator)
                self._cooldown_until.pop(slot.slot_id, None)
                self._last_error.pop(slot.slot_id, None)

                def _chained(first: Any = first_chunk, rest: Iterator[Any] = iterator) -> Iterator[Any]:
                    yield first
                    yield from rest

                return slot.provider, _chained()
            except StopIteration:
                return slot.provider, iter(())
            except (
                RateLimitError,
                APITimeoutError,
                APIConnectionError,
                AuthenticationError,
                APIStatusError,
            ) as exc:
                self._mark_cooldown(slot, exc)
                if isinstance(exc, APIStatusError) and getattr(exc, "status_code", 0) >= 500:
                    outage_providers.add(slot.provider.name)
                errors.append((slot.slot_id, f"{type(exc).__name__}: {exc}"))
            except Exception as exc:
                self._mark_cooldown(slot, exc)
                if isinstance(exc, APIStatusError) and getattr(exc, "status_code", 0) >= 500:
                    outage_providers.add(slot.provider.name)
                errors.append((slot.slot_id, f"{type(exc).__name__}: {exc}"))

        raise AllProvidersFailedError(errors)
