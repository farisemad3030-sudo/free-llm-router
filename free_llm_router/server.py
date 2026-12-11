from __future__ import annotations

import json
import logging
import os
import re
import secrets
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from functools import partial
from pathlib import Path
from typing import Any, Literal

import anyio
from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException

from .router import AllProvidersFailedError, FreeLLMRouter

logger = logging.getLogger(__name__)
_UI_HTML_PATH = Path(__file__).parent / "ui.html"

_BEARER_RE = re.compile(r"^Bearer ([A-Za-z0-9._\-~+/=]{1,2048})$", re.IGNORECASE)
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._\-]{8,128}$")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _get_client_ip(request: Request) -> str:
    trusted = _env_int("TRUSTED_PROXY_COUNT", 0)
    if trusted > 0:
        forwarded = request.headers.get_list("x-forwarded-for")
        chain: list[str] = []
        for value in forwarded:
            chain.extend(part.strip() for part in value.split(",") if part.strip())
        if chain:
            index = max(0, len(chain) - trusted)
            return chain[index]
    return get_remote_address(request)


def _resolve_auth_token() -> str | None:
    for name in ("ROUTER_API_KEY", "LOCAL_PROXY_API_KEY"):
        value = os.getenv(name, "").strip()
        if value:
            return value
    return None


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    role: Literal["system", "developer", "user", "assistant", "tool", "function"]
    content: str | list[Any] | None = Field(default=None)
    name: str | None = Field(default=None, max_length=256)
    tool_calls: list[dict[str, Any]] | None = Field(default=None, max_length=128)
    tool_call_id: str | None = Field(default=None, max_length=256)
    function_call: dict[str, Any] | None = None

    @field_validator("content", mode="after")
    @classmethod
    def _check_content(cls, value: Any) -> Any:
        if value is None:
            return value
        if isinstance(value, str):
            if len(value) > 500_000:
                raise ValueError("content exceeds limit")
            return value
        if isinstance(value, list):
            if len(value) > 64:
                raise ValueError("content parts exceed limit")
            for part in value:
                if not isinstance(part, dict):
                    raise ValueError("content parts must be objects")
                encoded = json.dumps(part, separators=(",", ":"), ensure_ascii=False)
                if len(encoded) > 100_000:
                    raise ValueError("content part too large")
            return value
        raise ValueError("content must be a string, list of parts, or null")


class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(default="auto", min_length=1, max_length=256)
    messages: list[ChatMessage] = Field(..., min_length=1, max_length=512)
    stream: bool = False
    stream_options: dict[str, Any] | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, ge=0, le=1)
    max_tokens: int | None = Field(default=None, ge=1, le=200_000)
    max_completion_tokens: int | None = Field(default=None, ge=1, le=200_000)
    stop: str | list[str] | None = Field(default=None, max_length=16_384)
    presence_penalty: float | None = Field(default=None, ge=-2, le=2)
    frequency_penalty: float | None = Field(default=None, ge=-2, le=2)
    response_format: dict[str, Any] | None = Field(default=None, max_length=16)
    tools: list[dict[str, Any]] | None = Field(default=None, max_length=128)
    tool_choice: str | dict[str, Any] | None = None
    parallel_tool_calls: bool | None = None
    reasoning_effort: str | None = Field(default=None, max_length=32)
    seed: int | None = None
    user: str | None = Field(default=None, max_length=256)
    n: int | None = Field(default=None, ge=1, le=8)
    logprobs: bool | None = None
    top_logprobs: int | None = Field(default=None, ge=0, le=20)
    metadata: dict[str, Any] | None = None
    store: bool | None = None
    service_tier: str | None = Field(default=None, max_length=64)
    include_reasoning: bool | None = None
    reasoning: dict[str, Any] | str | None = None
    thinking: dict[str, Any] | None = None
    prompt_cache_key: str | None = Field(default=None, max_length=256)
    modalities: list[str] | None = None
    prediction: dict[str, Any] | None = None
    web_search_options: dict[str, Any] | None = None
    logit_bias: dict[str, float] | None = None
    audio: dict[str, Any] | None = None
    functions: list[dict[str, Any]] | None = None
    function_call: str | dict[str, Any] | None = None
    top_k: int | None = None
    min_p: float | None = None
    repetition_penalty: float | None = None

    @field_validator("stop", mode="before")
    @classmethod
    def _check_stop(cls, value: Any) -> Any:
        if isinstance(value, list) and len(value) > 16:
            raise ValueError("stop exceeds limit")
        return value

    @field_serializer("response_format", "tools", "tool_choice", when_used="json")
    def _serialize_json_fields(self, value: Any) -> Any:
        return value

    def provider_kwargs(self) -> dict[str, Any]:
        return self.model_dump(
            exclude_none=True,
            exclude={
                "model",
                "messages",
                "stream",
                "stream_options",
                "metadata",
                "store",
                "service_tier",
                "include_reasoning",
                "reasoning",
                "thinking",
                "prompt_cache_key",
                "modalities",
                "prediction",
                "web_search_options",
                "logit_bias",
                "audio",
                "top_k",
                "min_p",
                "repetition_penalty",
            },
        )

    def upstream_messages(self) -> list[dict[str, Any]]:
        return [m.model_dump(exclude_none=True) for m in self.messages]


class _BodyLimitMiddleware:
    def __init__(self, app: Callable[..., Awaitable[Any]], *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: MutableMapping[str, Any], receive: Callable[..., Awaitable[Any]], send: Callable[..., Awaitable[Any]]) -> None:
        if scope.get("type") != "http" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return
        body = b""
        while True:
            message = await receive()
            if message.get("type") == "http.disconnect":
                return
            if message.get("type") == "http.request":
                chunk = message.get("body", b"")
                body += chunk
                if len(body) > self.max_bytes:
                    response = JSONResponse({"detail": "Request body too large."}, status_code=413)
                    await response(scope, receive, send)
                    return
                if not message.get("more_body"):
                    break
        sent = False
        async def replay() -> Any:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()
        await self.app(scope, replay, send)




class _SecurityMiddleware:
    def __init__(self, app: Callable[..., Awaitable[Any]]) -> None:
        self.app = app

    async def __call__(self, scope: MutableMapping[str, Any], receive: Callable[..., Awaitable[Any]], send: Callable[..., Awaitable[Any]]) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(raw=list(scope.get("headers", [])))
        request_id = headers.get("x-request-id", "")
        if not _REQUEST_ID_RE.fullmatch(request_id):
            request_id = uuid.uuid4().hex
        scope["state"] = {**scope.get("state", {}), "request_id": request_id}
        scope.setdefault("extensions", {})["request_id"] = request_id
        csp_nonce = secrets.token_urlsafe(16)
        scope["state"]["csp_nonce"] = csp_nonce

        async def send_wrapper(message: Any) -> None:
            if message.get("type") == "http.response.start":
                raw_headers = list(message.get("headers", []))
                def _set(name: str, value: str) -> None:
                    lowered = name.lower().encode("latin-1")
                    kept = [(k, v) for k, v in raw_headers if k.lower() != lowered]
                    kept.append((lowered, value.encode("latin-1")))
                    raw_headers[:] = kept
                _set("x-request-id", request_id)
                _set("x-content-type-options", "nosniff")
                _set("referrer-policy", "no-referrer")
                _set("content-security-policy", (
                    f"default-src 'self'; script-src 'self' 'nonce-{csp_nonce}'; "
                    "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
                    "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
                ))
                _set("permissions-policy", "camera=(), microphone=(), geolocation=()")
                message["headers"] = raw_headers
            await send(message)
        await self.app(scope, receive, send_wrapper)


def create_app(router: FreeLLMRouter | None = None) -> FastAPI:
    auth_token = _resolve_auth_token()
    auth_required = auth_token is not None
    body_limit = _env_int("MAX_REQUEST_BODY_BYTES", 1_048_576)
    docs_enabled = _env_bool("ENABLE_DOCS", False)
    cors_origins = [o.strip() for o in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if o.strip()]
    rate_chat = os.getenv("RATE_LIMIT_CHAT", "30/minute")
    limiter = Limiter(key_func=_get_client_ip)

    app = FastAPI(
        title="Free LLM Fallback Router",
        description="Local OpenAI-compatible proxy that auto-switches across free LLM APIs.",
        version="0.1.0",
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    if router is None:
        config_path = os.getenv("PROVIDERS_CONFIG", "providers.yaml")
        router = FreeLLMRouter.from_yaml(config_path=config_path)
    app.state.router = router
    app.state.limiter = limiter
    app.state.auth_required = auth_required

    def verify_bearer(request: Request) -> str | None:
        header = request.headers.get("authorization", "")
        if len(header) > 4096:
            return None
        match = _BEARER_RE.match(header.strip())
        if not match:
            return None
        return match.group(1)

    def require_auth(request: Request) -> None:
        if not auth_required:
            return
        token = verify_bearer(request)
        if token is None or auth_token is None or not secrets.compare_digest(token, auth_token):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized", headers={"WWW-Authenticate": "Bearer"})

    def get_authenticated() -> Callable[..., Awaitable[None]]:
        async def dep(request: Request) -> None:
            require_auth(request)
        return dep

    app.add_middleware(_SecurityMiddleware)
    app.add_middleware(_BodyLimitMiddleware, max_bytes=body_limit)

    if cors_origins:
        from fastapi.middleware.cors import CORSMiddleware
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["Authorization", "Content-Type"],
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err.get("loc", ()))
            errors.append({"field": loc, "message": "Invalid value"})
        logger.warning("validation_error fields=%s", [e["field"] for e in errors])
        return JSONResponse(status_code=422, content={"detail": "Invalid request parameters.", "errors": errors})

    @app.exception_handler(RateLimitExceeded)
    async def _rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": "Too many requests. Please retry later."},
            headers={"Retry-After": "60"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(status_code=exc.status_code, content={"detail": detail}, headers=getattr(exc, "headers", None))

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        html = _UI_HTML_PATH.read_text(encoding="utf-8")
        nonce = request.scope.get("state", {}).get("csp_nonce", "")
        html = html.replace("__CSP_NONCE__", nonce)
        return HTMLResponse(html)

    @app.get("/favicon.ico")
    def favicon() -> Response:
        return Response(status_code=204)

    @app.get("/health")
    def health(request: Request) -> dict[str, Any]:
        require_auth(request)
        statuses = app.state.router.status()
        ready_count = sum(1 for s in statuses if str(s["state"]).startswith("ready"))
        providers = [{"name": s["name"], "model": s["model"], "configured": s["configured"], "state": s["state"]} for s in statuses]
        return {"status": "ok" if ready_count > 0 else "degraded", "ready_providers": ready_count, "providers": providers}

    @app.get("/v1/models", dependencies=[Depends(get_authenticated())])
    def list_models() -> dict[str, Any]:
        now = int(time.time())
        models = [{"id": "auto", "object": "model", "created": now, "owned_by": "free-llm-router"}]
        for p in app.state.router.configured_providers():
            models.append({"id": p.name, "object": "model", "created": now, "owned_by": p.name})
        return {"object": "list", "data": models}

    @app.post("/v1/chat/completions", dependencies=[Depends(get_authenticated())])
    @limiter.limit(rate_chat)
    async def chat_completions(request: Request, payload: ChatCompletionRequest) -> Any:
        content_type = request.headers.get("content-type", "")
        if "application/json" not in content_type.lower():
            raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Content-Type must be application/json.")
        configured_names = {p.name for p in app.state.router.configured_providers()}
        provider_name = payload.model if payload.model in configured_names else None
        kwargs = payload.provider_kwargs()
        messages = payload.upstream_messages()

        if payload.stream:
            try:
                provider, chunk_iter = await anyio.to_thread.run_sync(
                    partial(app.state.router.chat_stream, messages=messages, provider_name=provider_name, **kwargs)
                )
            except AllProvidersFailedError:
                logger.warning("all_providers_failed", extra={"event": "all_providers_failed"})
                raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="All providers are currently unavailable.") from None
            except ValueError:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid chat request.") from None

            def event_stream() -> AsyncIterator[str]:
                for chunk in chunk_iter:
                    data = chunk.model_dump() if hasattr(chunk, "model_dump") else chunk
                    yield f"data: {json.dumps(data)}\n\n"
                yield "data: [DONE]\n\n"

            return StreamingResponse(event_stream(), media_type="text/event-stream", headers={"X-Router-Provider": provider.name, "Cache-Control": "no-store"})

        try:
            result = await anyio.to_thread.run_sync(partial(app.state.router.chat, messages=messages, provider_name=provider_name, **kwargs))
        except AllProvidersFailedError:
            logger.warning("all_providers_failed", extra={"event": "all_providers_failed"})
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="All providers are currently unavailable.") from None
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid chat request.") from None

        payload_out = result.raw_response.model_dump() if hasattr(result.raw_response, "model_dump") else result.raw_response
        return JSONResponse(content=payload_out, headers={"X-Router-Provider": result.provider, "X-Router-Model": result.model})

    return app

