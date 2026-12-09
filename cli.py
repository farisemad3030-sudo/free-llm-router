from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import uvicorn

from free_llm_router import AllProvidersFailedError, FreeLLMRouter, WorkerTask, run_batch
from free_llm_router.server import create_app


def cmd_status(router: FreeLLMRouter) -> int:
    rows = router.status()
    print(f"{'PROVIDER':<14} {'STATE':<18} {'MODEL':<42} {'ENV VAR'}")
    print("-" * 96)
    for row in rows:
        env_var = row["api_key_env"] or "(none required)"
        print(f"{row['name']:<14} {row['state']:<18} {row['model']:<42} {env_var}")
    return 0


def cmd_ask(router: FreeLLMRouter, prompt: str, provider: str | None, stream: bool) -> int:
    messages = [{"role": "user", "content": prompt}]
    try:
        if stream:
            chosen, chunks = router.chat_stream(messages, provider_name=provider)
            print(f"[{chosen.name} | {chosen.model}] ", end="", flush=True)
            for chunk in chunks:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    print(delta, end="", flush=True)
            print()
            return 0

        res = router.chat(messages, provider_name=provider)
        print(f"[{res.provider} | {res.model}]\n")
        print(res.content)
        return 0
    except (AllProvidersFailedError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def cmd_chat(router: FreeLLMRouter, provider: str | None) -> int:
    print("Free LLM Router interactive chat (type 'exit' or Ctrl+C to quit)\n")
    history: list[dict[str, str]] = []
    while True:
        try:
            user_input = input("You> ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nBye!")
            return 0

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            print("Bye!")
            return 0

        history.append({"role": "user", "content": user_input})
        try:
            chosen, chunks = router.chat_stream(history, provider_name=provider)
            print(f"\n[{chosen.name}] ", end="", flush=True)
            reply_parts: list[str] = []
            for chunk in chunks:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    print(delta, end="", flush=True)
                    reply_parts.append(delta)
            print("\n")
            history.append({"role": "assistant", "content": "".join(reply_parts)})
        except (AllProvidersFailedError, ValueError) as exc:
            print(f"\nError: {exc}\n", file=sys.stderr)
            history.pop()


def cmd_batch(
    router: FreeLLMRouter,
    tasks_file: str | None,
    inline_tasks: list[str] | None,
    system_prompt: str | None,
    provider: str | None,
    concurrency: int,
    as_json: bool,
) -> int:
    tasks: list[WorkerTask] = []

    if tasks_file:
        raw_text = sys.stdin.read() if tasks_file == "-" else Path(tasks_file).read_text(encoding="utf-8")
        items = json.loads(raw_text)
        for idx, item in enumerate(items, start=1):
            if isinstance(item, str):
                tasks.append(WorkerTask(id=f"task-{idx}", prompt=item, system_prompt=system_prompt, provider=provider))
            else:
                tasks.append(
                    WorkerTask(
                        id=str(item.get("id", f"task-{idx}")),
                        prompt=item["prompt"],
                        system_prompt=item.get("system_prompt", system_prompt),
                        provider=item.get("provider", provider),
                        temperature=item.get("temperature"),
                        max_tokens=item.get("max_tokens"),
                    )
                )

    for idx, prompt in enumerate(inline_tasks or [], start=len(tasks) + 1):
        tasks.append(WorkerTask(id=f"task-{idx}", prompt=prompt, system_prompt=system_prompt, provider=provider))

    if not tasks:
        print("Error: provide --file <tasks.json> or one or more --task '<prompt>' flags.", file=sys.stderr)
        return 1

    results = run_batch(router, tasks, max_concurrency=concurrency, spread_slots=True)
    if as_json:
        print(json.dumps([r.to_dict() for r in results], indent=2))
    else:
        for r in results:
            header = f"=== {r.id} [{r.provider or 'failed'} | {r.elapsed_ms}ms] ==="
            print(header)
            print(r.content if r.ok else f"ERROR: {r.error}")
            print()

    return 0 if all(r.ok for r in results) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Free LLM Multi-Provider Fallback Router")
    parser.add_argument("--config", default="providers.yaml", help="Path to providers.yaml")
    parser.add_argument("--verbose", action="store_true", help="Show fallback debug logs")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Show configured providers and cooldown status")

    ask_p = sub.add_parser("ask", help="Send a one-shot prompt through the fallback router")
    ask_p.add_argument("prompt", help="Prompt text")
    ask_p.add_argument("--provider", default=None, help="Pin a specific provider (default: auto)")
    ask_p.add_argument("--stream", action="store_true", help="Stream tokens as they arrive")

    chat_p = sub.add_parser("chat", help="Start an interactive terminal chat")
    chat_p.add_argument("--provider", default=None, help="Pin a specific provider (default: auto)")

    serve_p = sub.add_parser("serve", help="Run the local OpenAI-compatible HTTP proxy")
    serve_p.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    serve_p.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")

    batch_p = sub.add_parser("batch", help="Run multiple prompts in parallel across free LLM workers")
    batch_p.add_argument("--file", dest="tasks_file", default=None, help="JSON file of tasks (or '-' for stdin)")
    batch_p.add_argument("--task", dest="inline_tasks", action="append", help="Inline prompt (repeatable)")
    batch_p.add_argument("--system", dest="system_prompt", default=None, help="Shared system prompt")
    batch_p.add_argument("--provider", default=None, help="Pin provider (default: auto spread)")
    batch_p.add_argument("--concurrency", type=int, default=5, help="Max parallel workers (default: 5)")
    batch_p.add_argument("--json", dest="as_json", action="store_true", help="Output JSON")

    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    router = FreeLLMRouter.from_yaml(config_path=args.config)

    if args.command == "status":
        return cmd_status(router)
    if args.command == "ask":
        return cmd_ask(router, args.prompt, args.provider, args.stream)
    if args.command == "chat":
        return cmd_chat(router, args.provider)
    if args.command == "serve":
        app = create_app(router)
        uvicorn.run(app, host=args.host, port=args.port)
        return 0
    if args.command == "batch":
        return cmd_batch(
            router,
            args.tasks_file,
            args.inline_tasks,
            args.system_prompt,
            args.provider,
            args.concurrency,
            args.as_json,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
