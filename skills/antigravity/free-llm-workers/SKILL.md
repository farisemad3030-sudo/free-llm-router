---
name: free-llm-workers
description: >-
  Orchestrate the user's local free LLM worker pool (Groq, Google Gemini, and 9 rotating OpenRouter keys)
  as parallel worker models ("servants") while the primary agent remains the architect/brain.
  Use when delegating bulk summarization, parallel file analysis, drafting boilerplate/docs/tests,
  data extraction, classification, translation, or brainstorming across multiple subtasks.
---

# Free LLM Worker Pool Orchestration

You are the **Brain (Orchestrator)**; the local `free-llm-workers` pool (Groq + Gemini + 9 OpenRouter keys = 11 concurrent slots with automatic rate-limit fallback) is your **Workforce**.

## Role Split

- **You (Brain) own**: planning, breaking down work into crisp independent subtasks, reviewing/verifying worker outputs, making final architectural decisions, and applying all file edits.
- **Workers own**: parallelizable, self-contained text/code tasks—summarizing files, scanning for patterns, drafting boilerplate/docstrings/unit tests, translating, classifying, or generating multiple alternatives.
- **Never** blindly trust worker output for critical logic or destructive commands; inspect and integrate it yourself.

## How to Delegate

### Option A: Native MCP Tools (Preferred when `free-llm-workers` MCP is loaded)
1. `worker_status()` — Check ready providers and available key slots.
2. `delegate_task(prompt, system_prompt, provider="auto")` — Send one focused subtask.
3. `delegate_batch(tasks=[{"id": "...", "prompt": "..."}], system_prompt="...", max_concurrency=5)` — Fan out independent subtasks in parallel across all provider/key slots.
4. `delegate_file_tasks(file_paths=[...], instruction="...", max_concurrency=5)` — Process multiple local files in parallel.

### Option B: CLI Fallback (Works even before reloading MCP)
```bash
"/home/faris/Documents/free llm/.venv/bin/python" "/home/faris/Documents/free llm/cli.py" \
  --config "/home/faris/Documents/free llm/providers.yaml" \
  batch --concurrency 5 --json \
  --task "Subtask 1 prompt" \
  --task "Subtask 2 prompt"
```
Or pipe a JSON list of `[{"id": "t1", "prompt": "..."}]` via `--file -`.

## Best Practices
- Give each worker a **strict output format** (e.g., JSON, bullet points, or code-only) so results are easy to aggregate.
- Keep `max_concurrency` between `3` and `6` to balance speed with free-tier RPM limits.
- If a task fails on all providers, check `worker_status()` or handle that piece yourself.
