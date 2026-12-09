# Free LLM Fallback Router (Antigravity + OpenCode + Web UI)

A cross-platform (**Windows, Linux, macOS**) Python router, local OpenAI-compatible proxy, web chat UI, parallel worker pool, and Antigravity MCP server built around permanent free-tier LLM APIs from [mnfst/awesome-free-llm-apis](https://github.com/mnfst/awesome-free-llm-apis).

When one provider hits its rate limit (`429`), times out, or errors out, the router cools down that specific key slot and automatically falls back to your next key or provider.

---

## Features

- **Multi-Provider Fallback & Per-Key Rotation:** Supports multiple comma-separated API keys per provider with automatic cooldowns (`Retry-After` aware).
- **Local OpenAI-Compatible Proxy + Built-In Web Chat UI:** Runs at `http://127.0.0.1:8000` (`POST /v1/chat/completions`, `GET /v1/models`, `GET /health`, and a dark-mode browser UI at `/`).
- **Antigravity Orchestrator + Worker Pool (MCP + Skill):** Lets Antigravity act as the "brain" while fanning out bulk/parallel subtasks across your free LLM slots via `free-llm-workers` MCP (`delegate_task`, `delegate_batch`, `delegate_file_tasks`).
- **OpenCode Backup Setup + 10 Efficiency Skills:** Auto-configures [OpenCode](https://opencode.ai) to use `http://127.0.0.1:8000/v1` (`free-router/auto`) whenever your primary agent hits its quota, bundled with 10 audited token-saving & reliability skills.

---

## Permanent Free-Tier LLM Providers (No Credit Card Required)

You only need **1 or more** of these free API keys (providers left blank are skipped automatically):

| Provider | Free Tier | Default Model | Get Free API Key |
| :--- | :--- | :--- | :--- |
| **Groq** | 30 RPM, 1,000 RPD, ultra-fast | `openai/gpt-oss-120b` | [console.groq.com/keys](https://console.groq.com/keys) |
| **Google Gemini** | 1M context, generous free tier | `gemini-3.5-flash` | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |
| **OpenRouter** | 20 RPM / 50 RPD across `:free` models | `openrouter/free` | [openrouter.ai/keys](https://openrouter.ai/keys) |
| **NVIDIA NIM** | 100+ open models (1M context) | `nvidia/nemotron-3-ultra-550b-a55b` | [build.nvidia.com](https://build.nvidia.com/) |
| **Cohere** | 1,000 trial calls/month | `command-a-03-2025` | [dashboard.cohere.com/api-keys](https://dashboard.cohere.com/api-keys) |
| **Cloudflare Workers AI** | 10,000 Neurons/day permanently | `@cf/meta/llama-3.3-70b-instruct-fp8-fast` | [dash.cloudflare.com](https://dash.cloudflare.com/) |

---

## One-Command Setup (Windows, Linux & macOS)

### 1. Install `uv` (if not already installed)
- **Windows (PowerShell):**
  ```powershell
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```
- **Linux / macOS:**
  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

### 2. Clone & run interactive setup
```bash
git clone https://github.com/farisemad3030-sudo/free-llm-router.git
cd free-llm-router
python setup.py
```
`setup.py` will automatically:
1. Install dependencies via `uv sync`.
2. Show every free provider's signup link and ask you to paste whichever API keys you want into `.env` (or keep an existing `.env`).
3. Register the `free-llm-workers` MCP server & skill in **Antigravity** (`~/.gemini/config/`).
4. Configure **OpenCode** (`~/.config/opencode/opencode.json`) and install all 10 efficiency skills.
5. Optionally download the **3,400+ skills catalog** ([sickn33/agentic-awesome-skills](https://github.com/sickn33/agentic-awesome-skills)) to `~/Desktop/agentic-awesome-skills/` and generate `GUIDE.md` (with goal-based lookup, categories, and risk counts) so OpenCode's `local-skill-finder` works out of the box. You can also run `python scripts/sync_skills.py` anytime to refresh it.

---

## Daily Usage

### Start the Local Router & Web Chat UI
```bash
uv run python cli.py serve
```
- Open **http://127.0.0.1:8000** for the built-in streaming chat UI + live provider status dashboard.
- Point any OpenAI-compatible app (OpenCode, Cline, Continue, Aider) at `http://127.0.0.1:8000/v1` with `model="auto"`.

### CLI Commands
```bash
# Check configured providers and key counts
uv run python cli.py status

# One-shot prompt (auto-fallback)
uv run python cli.py ask "Explain DNS in two sentences" --stream

# Interactive terminal chat
uv run python cli.py chat

# Parallel batch fan-out across all free key slots
uv run python cli.py batch --concurrency 5 \
  --task "Summarize REST" \
  --task "Summarize GraphQL" \
  --task "Summarize gRPC"
```

### Use with OpenCode (Backup Coding Agent)
1. Install OpenCode: https://opencode.ai
2. Keep `uv run python cli.py serve` running in one terminal.
3. Run `opencode` in any project folder—it defaults to `free-router/auto`.

---

## Running Tests
```bash
uv run pytest
```
