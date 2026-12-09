from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from .router import FreeLLMRouter
from .worker import WorkerTask, run_batch, run_worker_task

# MCP stdio servers must never write logs to stdout
logging.basicConfig(
    level=logging.WARNING,
    stream=sys.stderr,
    format="%(levelname)s %(name)s: %(message)s",
)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_CONFIG = _PROJECT_ROOT / "providers.yaml"
_DEFAULT_DOTENV = _PROJECT_ROOT / ".env"

mcp = MCPServer("free-llm-workers")

_router: FreeLLMRouter | None = None


def _get_router() -> FreeLLMRouter:
    global _router
    if _router is None:
        config_path = Path(os.getenv("PROVIDERS_CONFIG", str(_DEFAULT_CONFIG)))
        dotenv_path = Path(os.getenv("FREE_LLM_DOTENV", str(_DEFAULT_DOTENV)))
        _router = FreeLLMRouter.from_yaml(
            config_path=config_path,
            dotenv_path=dotenv_path if dotenv_path.exists() else None,
        )
    return _router


@mcp.tool()
def worker_status() -> dict[str, Any]:
    """Check which free LLM worker providers and API key slots are ready or in cooldown."""
    statuses = _get_router().status()
    ready_providers = [s for s in statuses if str(s["state"]).startswith("ready")]
    total_slots = sum(int(s.get("key_count", 0)) for s in statuses if s.get("configured"))
    return {
        "ready_providers": len(ready_providers),
        "total_key_slots": total_slots,
        "providers": statuses,
    }


@mcp.tool()
def delegate_task(
    prompt: str,
    system_prompt: str = "",
    provider: str = "auto",
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> dict[str, Any]:
    """Delegate a single subtask to a free LLM worker model with automatic rate-limit fallback.

    Args:
        prompt: The task instructions or content to process.
        system_prompt: Optional role/format instructions for the worker model.
        provider: 'auto' (default fallback) or a specific provider name (e.g. 'groq', 'gemini', 'openrouter').
        temperature: Optional sampling temperature.
        max_tokens: Optional max output tokens.
    """
    task = WorkerTask(
        id="single",
        prompt=prompt,
        system_prompt=system_prompt or None,
        provider=None if provider == "auto" else provider,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    return run_worker_task(_get_router(), task).to_dict()


@mcp.tool()
def delegate_batch(
    tasks: list[dict[str, Any]],
    system_prompt: str = "",
    max_concurrency: int = 5,
) -> dict[str, Any]:
    """Fan out multiple subtasks in parallel across your free LLM worker pool (Groq, Gemini, OpenRouter keys).

    Args:
        tasks: List of task objects, each with 'prompt' and optional 'id', 'system_prompt', 'provider', 'temperature', 'max_tokens'.
        system_prompt: Optional shared system prompt applied to tasks that don't specify one.
        max_concurrency: Maximum parallel worker requests (default 5, capped at 10).
    """
    worker_tasks: list[WorkerTask] = []
    for idx, item in enumerate(tasks, start=1):
        worker_tasks.append(
            WorkerTask(
                id=str(item.get("id", f"task-{idx}")),
                prompt=str(item["prompt"]),
                system_prompt=item.get("system_prompt") or system_prompt or None,
                provider=item.get("provider"),
                temperature=item.get("temperature"),
                max_tokens=item.get("max_tokens"),
            )
        )

    concurrency = max(1, min(int(max_concurrency), 10))
    results = run_batch(_get_router(), worker_tasks, max_concurrency=concurrency, spread_slots=True)
    ok_count = sum(1 for r in results if r.ok)
    return {
        "total": len(results),
        "succeeded": ok_count,
        "failed": len(results) - ok_count,
        "results": [r.to_dict() for r in results],
    }


@mcp.tool()
def delegate_file_tasks(
    file_paths: list[str],
    instruction: str,
    system_prompt: str = "You are a concise, accurate technical worker. Follow the instruction strictly.",
    max_concurrency: int = 5,
    max_chars_per_file: int = 24000,
) -> dict[str, Any]:
    """Read multiple local files and process each one in parallel using the free LLM worker pool.

    Great for bulk file summarization, bug scanning, docstring generation, or extracting structured info.

    Args:
        file_paths: Absolute paths to local files to process.
        instruction: What each worker should do with its file.
        system_prompt: Optional system prompt for the workers.
        max_concurrency: Maximum parallel workers (default 5, capped at 10).
        max_chars_per_file: Truncate very large files to this many characters (default 24000).
    """
    tasks: list[WorkerTask] = []
    missing: list[dict[str, Any]] = []

    for fp in file_paths:
        path = Path(fp)
        if not path.is_file():
            missing.append({"id": fp, "ok": False, "error": f"File not found: {fp}"})
            continue
        content = path.read_text(encoding="utf-8", errors="replace")
        truncated = len(content) > max_chars_per_file
        if truncated:
            content = content[:max_chars_per_file] + "\n... [truncated]"
        prompt = f"File: {path.name}\nInstruction: {instruction}\n\n```\n{content}\n```"
        tasks.append(WorkerTask(id=fp, prompt=prompt, system_prompt=system_prompt))

    concurrency = max(1, min(int(max_concurrency), 10))
    results = [r.to_dict() for r in run_batch(_get_router(), tasks, max_concurrency=concurrency, spread_slots=True)]
    all_results = results + missing
    ok_count = sum(1 for r in all_results if r["ok"])
    return {
        "total": len(all_results),
        "succeeded": ok_count,
        "failed": len(all_results) - ok_count,
        "results": all_results,
    }


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
