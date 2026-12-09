from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from typing import Any

from .router import FreeLLMRouter


@dataclass
class WorkerTask:
    id: str
    prompt: str
    system_prompt: str | None = None
    provider: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None


@dataclass
class WorkerResult:
    id: str
    ok: bool
    content: str = ""
    provider: str | None = None
    model: str | None = None
    error: str | None = None
    elapsed_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def run_worker_task(
    router: FreeLLMRouter,
    task: WorkerTask,
    *,
    slot_offset: int = 0,
) -> WorkerResult:
    """Execute a single delegated worker task using the fallback router."""
    started = time.monotonic()
    messages: list[dict[str, str]] = []
    if task.system_prompt:
        messages.append({"role": "system", "content": task.system_prompt})
    messages.append({"role": "user", "content": task.prompt})

    kwargs: dict[str, Any] = {}
    if task.temperature is not None:
        kwargs["temperature"] = task.temperature
    if task.max_tokens is not None:
        kwargs["max_tokens"] = task.max_tokens

    try:
        res = router.chat(
            messages,
            provider_name=task.provider,
            slot_offset=slot_offset,
            **kwargs,
        )
        return WorkerResult(
            id=task.id,
            ok=True,
            content=res.content,
            provider=res.provider,
            model=res.model,
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )
    except Exception as exc:
        return WorkerResult(
            id=task.id,
            ok=False,
            error=f"{type(exc).__name__}: {exc}",
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )


def run_batch(
    router: FreeLLMRouter,
    tasks: list[WorkerTask],
    *,
    max_concurrency: int = 5,
    spread_slots: bool = True,
) -> list[WorkerResult]:
    """Fan out multiple worker tasks in parallel across available provider slots."""
    if not tasks:
        return []

    workers = max(1, min(max_concurrency, len(tasks)))
    results_by_index: dict[int, WorkerResult] = {}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {
            pool.submit(
                run_worker_task,
                router,
                task,
                slot_offset=idx if spread_slots else 0,
            ): idx
            for idx, task in enumerate(tasks)
        }
        for future in as_completed(future_map):
            idx = future_map[future]
            results_by_index[idx] = future.result()

    return [results_by_index[i] for i in range(len(tasks))]
