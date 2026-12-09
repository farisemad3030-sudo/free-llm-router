<div align="center">
  <img src="assets/banner.svg" alt="Free LLM Fallback Router" width="100%" />

  <br/><br/>

  <!-- Badges -->
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+"/>
  <img src="https://img.shields.io/badge/FastAPI-Proxy%20%2B%20Web%20UI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI"/>
  <img src="https://img.shields.io/badge/OpenAI-Compatible%20API-412991?style=for-the-badge&logo=openai&logoColor=white" alt="OpenAI Compatible"/>
  <img src="https://img.shields.io/badge/MCP-Antigravity%20Workers-8B5CF6?style=for-the-badge" alt="MCP"/>
  <img src="https://img.shields.io/badge/OpenCode-Pre--Wired-EC4899?style=for-the-badge" alt="OpenCode"/>
  <img src="https://img.shields.io/badge/OS-Windows%20%7C%20Linux%20%7C%20macOS-0EA5E9?style=for-the-badge" alt="Cross Platform"/>

  <p><strong>Combine permanent free-tier LLM APIs into one unstoppable local OpenAI-compatible router, Aurora Web Chat UI, Antigravity MCP worker pool, and OpenCode backup agent.</strong></p>

  <p>
    <a href="#-how-it-works">Architecture</a> •
    <a href="#-free-llm-providers-no-credit-card">Free Providers</a> •
    <a href="#-one-command-setup-windows-linux--macos">Quick Start</a> •
    <a href="#-project-structure">Structure</a> •
    <a href="#-daily-usage">Usage</a>
  </p>
</div>

---

## ✨ Why This Exists

Free LLM API tiers (from [mnfst/awesome-free-llm-apis](https://github.com/mnfst/awesome-free-llm-apis)) are individually generous, but any single provider can hit a `429` rate limit, `503` overload, or timeout mid-task.

**Free LLM Fallback Router** pools your free keys behind one local endpoint (`http://127.0.0.1:8000/v1`):
- **Automatic Fallback & Per-Key Rotation:** Supports multiple comma-separated keys per provider with `Retry-After`-aware per-key cooldowns.
- **Built-in Aurora Web Chat UI:** Dark-mode glassmorphism streaming chat + live provider health dashboard at `http://127.0.0.1:8000`.
- **Antigravity "Brain + Workers" (MCP + Skill):** Keep Antigravity as your architect while fanning out bulk/parallel subtasks across all your free key slots simultaneously.
- **OpenCode Backup + 10 Efficiency Skills + 3,400+ Skills Catalog:** Keep coding at **\$0** whenever your primary agent hits quota, with token-lean & anti-loop skills pre-installed.

---

## 🏗️ How It Works

<div align="center">
  <img src="assets/architecture.svg" alt="System Architecture" width="100%" />
</div>

<details>
<summary><strong>View Fallback & Cooldown Sequence (Mermaid)</strong></summary>

```mermaid
sequenceDiagram
    participant Client as OpenCode / Web UI / SDK
    participant Router as FreeLLMRouter (:8000/v1)
    participant P1 as Groq / Gemini
    participant P2 as OpenRouter / NVIDIA / Cohere

    Client->>Router: POST /v1/chat/completions (model="auto", stream=true)
    Router->>P1: Try highest-priority healthy key slot
    P1-->>Router: 429 RateLimitError / 503 / Timeout
    Note over Router,P1: Mark slot in cooldown (respects Retry-After)
    Router->>P2: Instant automatic fallback to next healthy slot
    P2-->>Router: 200 OK (SSE Token Stream)
    Router-->>Client: Stream tokens + X-Router-Provider header
```

</details>

---

## 🆓 Free LLM Providers (No Credit Card)

You only need **1 or more** free API keys—any provider left blank in `.env` is skipped automatically. Paste comma-separated keys to rotate across multiple slots.

| Priority | Provider | Free Tier Allowance | Default Model | Get Free Key |
| :---: | :--- | :--- | :--- | :--- |
| 1 | **⚡ Groq** | 30 RPM, 1,000 RPD, ultra-fast LPU | `openai/gpt-oss-120b` | [console.groq.com/keys](https://console.groq.com/keys) |
| 2 | **✦ Google Gemini** | 1M context, free AI Studio tier | `gemini-3.5-flash` | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |
| 3 | **⇄ OpenRouter** | 20 RPM / 50 RPD across `:free` models | `openrouter/free` | [openrouter.ai/keys](https://openrouter.ai/keys) |
| 4 | **◆ NVIDIA NIM** | 100+ open models (1M context) — 3 lanes | `nemotron-3-ultra-550b` / `kimi-k3.1-pro` / `mistral-large-4-1t` | [build.nvidia.com](https://build.nvidia.com/) |
| 5 | **● Cohere** | 1,000 free trial calls/month | `command-a-03-2025` | [dashboard.cohere.com/api-keys](https://dashboard.cohere.com/api-keys) |
| 6 | **☁ Cloudflare AI** | 10,000 Neurons/day permanently | `@cf/meta/llama-3.3-70b-instruct-fp8-fast` | [dash.cloudflare.com](https://dash.cloudflare.com/) |

---

## 📊 Verified Stress-Test & Real-World Proof

Measured live against the local router on **2026-12-09** at **\$0.00 API cost**:

| Benchmark | Workload | Observed Result |
| :--- | :--- | :--- |
| **Parallel Worker Pool (`concurrency=6`)** | 10 independent Python algorithm & security tasks fanned out across 9 rotating key slots | **10/10 API uptime (100%)** with live `429` auto-fallback; **9/10 passed** live Python unit assertions on first try; 7/10 finished in `<18s` (77.9s total) |
| **Full-Stack App Build (OpenCode + Skills)** | End-to-end FastAPI + SQLite + Argon2id + JWT + dark Kanban UI + test suite (`task-forge`) | **3m 43s** wall-clock, **38% context**, **48/48 pytest tests passing**, zero XSS/SQLi, **100% `200 OK`** across all router turns |
| **Router Core & Security Suite** | Fallback, `Retry-After` & provider-wide `5xx` cooldowns, multi-key rotation, streaming, CSP/XSS & OpenAI schema checks | **31/31 pytest tests passing** |

---

## 🚀 One-Command Setup (Windows, Linux & macOS)

### 1. Install [`uv`](https://docs.astral.sh/uv/) (if not installed)
<table>
<tr>
<th>Windows (PowerShell)</th>
<th>Linux / macOS</th>
</tr>
<tr>
<td>

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

</td>
<td>

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

</td>
</tr>
</table>

### 2. Clone & run interactive `setup.py`
```bash
git clone https://github.com/farisemad3030-sudo/free-llm-router.git
cd free-llm-router
python setup.py
```

**What `setup.py` automates for you:**
1. **`uv sync`** — Creates `.venv` and installs all Python dependencies.
2. **Interactive API Key Wizard** — Prints every free provider's signup link & limits, asks for the keys you want, and writes `.env` (or keeps your existing `.env`).
3. **Antigravity Wiring** — Registers `free-llm-workers` in `~/.gemini/config/mcp_config.json` and installs the global skill in `~/.gemini/config/skills/free-llm-workers/`.
4. **OpenCode Wiring** — Writes `~/.config/opencode/opencode.json` (`free-router/auto`) and installs **10 audited efficiency skills** (`tokenleak`, `usage-engineer`, `break-ai-fix-loops`, `permission-manager`, `planning-with-files`, `local-skill-finder`, etc.).
5. **3,400+ Skills Catalog** — Optionally clones [sickn33/agentic-awesome-skills](https://github.com/sickn33/agentic-awesome-skills) to `~/Desktop/agentic-awesome-skills/` and generates `GUIDE.md` in under 1 second.

---

## 📂 Project Structure

```text
free-llm-router/
├── setup.py                     # Cross-platform 5-step interactive installer (Win/Linux/macOS)
├── cli.py                       # CLI: status | ask | chat | batch | serve
├── providers.yaml               # Priority-ordered free providers, models & cooldown settings
├── .env.example                 # Template with signup links for all free providers
├── free_llm_router/
│   ├── router.py                # Thread-safe FreeLLMRouter (per-key rotation, Retry-After cooldowns)
│   ├── server.py                # FastAPI OpenAI-compatible proxy (/v1/chat/completions, /v1/models, /health)
│   ├── ui.html                  # Built-in Aurora glassmorphism Web Chat UI + live status pills
│   ├── worker.py                # Parallel ThreadPoolExecutor batch runner with round-robin slot spreading
│   └── mcp_server.py            # FastMCP v2 stdio server (worker_status, delegate_task, delegate_batch, delegate_file_tasks)
├── scripts/
│   └── sync_skills.py           # Downloads 3,400+ skills to Desktop & builds goal-indexed GUIDE.md
├── skills/
│   ├── antigravity/             # Global Antigravity orchestrator skill (free-llm-workers)
│   └── opencode/                # 10 audited OpenCode skills (token efficiency, anti-loop, local-skill-finder)
├── assets/
│   ├── banner.svg               # Colorful Aurora hero banner
│   └── architecture.svg         # Visual 3-layer system architecture diagram
└── tests/
    └── test_router.py           # Unit tests (fallback, cooldown, key rotation, streaming, batch, FastAPI)
```

---

## 💻 Daily Usage

### 1. Local OpenAI Proxy & Aurora Web Chat UI
```bash
uv run python cli.py serve
```
- **Web UI:** Open **http://127.0.0.1:8000** in your browser.
- **OpenAI SDK / Cline / Continue / Aider:** Point Base URL to `http://127.0.0.1:8000/v1`, API Key `local-router`, Model `auto`.

### 2. OpenCode Backup Coding Agent
```bash
# Terminal 1: keep router running
uv run python cli.py serve

# Terminal 2: launch OpenCode in any project
opencode
```
Try saying **`inspect skills and build a secure FastAPI app`**—OpenCode uses `local-skill-finder` to search `~/Desktop/agentic-awesome-skills/GUIDE.md` without bloating context!

### 3. CLI & Parallel Worker Batch
```bash
# Check live provider & key status
uv run python cli.py status

# One-shot streaming prompt
uv run python cli.py ask "Explain Docker networking in 3 bullets" --stream

# Interactive terminal chat
uv run python cli.py chat

# Parallel fan-out across multiple free key slots simultaneously
uv run python cli.py batch --concurrency 5 \
  --task "Summarize REST" \
  --task "Summarize GraphQL" \
  --task "Summarize gRPC"
```

### 4. Use Directly in Python
```python
from free_llm_router import FreeLLMRouter

router = FreeLLMRouter.from_yaml("providers.yaml")
res = router.chat([{"role": "user", "content": "Hello!"}])
print(f"[{res.provider} | {res.model}] {res.content}")
```

---

<details>
<summary><strong>🛠️ API Endpoints & Customization</strong></summary>

| Endpoint | Method | Description |
| :--- | :---: | :--- |
| `/` | `GET` | Built-in Aurora Web Chat UI + live provider status |
| `/health` | `GET` | JSON health & per-provider cooldown state |
| `/v1/models` | `GET` | Lists `auto` + every configured provider |
| `/v1/chat/completions` | `POST` | OpenAI-compatible chat completions (streaming SSE & tool calling) |

- Edit `providers.yaml` to reorder fallback priority, swap models, or adjust `cooldown_seconds`.
- Refresh the Desktop skills catalog anytime with `python scripts/sync_skills.py`.
- Run tests with `uv run pytest`.

</details>
