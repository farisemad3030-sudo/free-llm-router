from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
ENV_PATH = PROJECT_ROOT / ".env"
PROVIDERS_YAML = PROJECT_ROOT / "providers.yaml"

FREE_PROVIDERS = [
    {
        "env": "GROQ_API_KEY",
        "name": "Groq",
        "model": "openai/gpt-oss-120b",
        "free_tier": "30 RPM, 1,000 RPD, ultra-fast LPU, no credit card",
        "url": "https://console.groq.com/keys",
        "multi": True,
    },
    {
        "env": "GEMINI_API_KEY",
        "name": "Google Gemini (AI Studio)",
        "model": "gemini-3.5-flash",
        "free_tier": "1M context, free tier, no credit card",
        "url": "https://aistudio.google.com/apikey",
        "multi": True,
    },
    {
        "env": "OPENROUTER_API_KEY",
        "name": "OpenRouter",
        "model": "openrouter/free",
        "free_tier": "20 RPM / 50 RPD per account across :free models",
        "url": "https://openrouter.ai/keys",
        "multi": True,
    },
    {
        "env": "NVIDIA_API_KEY",
        "name": "NVIDIA NIM",
        "model": "nvidia/nemotron-3-ultra-550b-a55b",
        "free_tier": "100+ open models (1M context), free NVIDIA Developer account",
        "url": "https://build.nvidia.com/",
        "multi": True,
    },
    {
        "env": "COHERE_API_KEY",
        "name": "Cohere",
        "model": "command-a-03-2025",
        "free_tier": "1,000 free trial calls/month, no credit card",
        "url": "https://dashboard.cohere.com/api-keys",
        "multi": True,
    },
    {
        "env": "CLOUDFLARE_ACCOUNT_ID",
        "name": "Cloudflare Workers AI (Account ID)",
        "model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        "free_tier": "10,000 Neurons/day free permanently, no credit card",
        "url": "https://dash.cloudflare.com/",
        "multi": False,
    },
    {
        "env": "CLOUDFLARE_API_TOKEN",
        "name": "Cloudflare Workers AI (API Token)",
        "model": "(paired with Account ID above)",
        "free_tier": "Create a Workers AI token in Cloudflare dashboard",
        "url": "https://dash.cloudflare.com/profile/api-tokens",
        "multi": False,
    },
]


def venv_python() -> Path:
    if platform.system() == "Windows":
        return PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
    return PROJECT_ROOT / ".venv" / "bin" / "python"


def run_uv_sync() -> None:
    print("\n[1/5] Installing Python dependencies with uv...")
    if shutil.which("uv") is None:
        print("  ! 'uv' is not installed yet.")
        if platform.system() == "Windows":
            print('  Install uv in PowerShell:  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"')
        else:
            print("  Install uv:  curl -LsSf https://astral.sh/uv/install.sh | sh")
        print("  Then re-run: uv run python setup.py")
        sys.exit(1)

    subprocess.run(["uv", "sync"], cwd=PROJECT_ROOT, check=True)
    print(f"  OK: Virtualenv ready at {venv_python()}")


def configure_env() -> None:
    print("\n[2/5] Configuring Free LLM API Keys (.env)...")

    if ENV_PATH.exists():
        ans = input("  .env already exists. Keep existing keys? [Y/n]: ").strip().lower()
        if ans in ("", "y", "yes"):
            print("  OK: Keeping existing .env")
            return

    print("\n  Permanent Free-Tier LLM Providers (from awesome-free-llm-apis):")
    print("  Tip: Press Enter to skip any provider. You can paste multiple comma-separated keys for rotation.\n")

    lines = ["# Local API keys (gitignored). Comma-separated values rotate automatically.\n"]
    added = 0

    for item in FREE_PROVIDERS:
        print(f"  -> {item['name']} ({item['model']})")
        print(f"     Free tier: {item['free_tier']}")
        print(f"     Get key:   {item['url']}")
        val = input(f"     Paste {item['env']} (or Enter to skip): ").strip()
        if val:
            added += 1
        lines.append(f"{item['env']}={val}\n")
        print()

    ENV_PATH.write_text("".join(lines), encoding="utf-8")
    print(f"  OK: Saved .env ({added} key entries configured). You can edit .env anytime later.")


def configure_antigravity() -> None:
    print("\n[3/5] Wiring Antigravity MCP Server + Global Skill...")
    gemini_cfg = Path.home() / ".gemini" / "config"
    gemini_cfg.mkdir(parents=True, exist_ok=True)

    # 1. Merge free-llm-workers into ~/.gemini/config/mcp_config.json
    mcp_path = gemini_cfg / "mcp_config.json"
    data: dict = {}
    if mcp_path.exists():
        raw = mcp_path.read_text(encoding="utf-8").strip()
        if raw:
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                backup = mcp_path.with_suffix(".json.bak")
                shutil.copy2(mcp_path, backup)
                print(f"  ! Existing mcp_config.json was invalid JSON; backed up to {backup}")
                data = {}

    servers = data.setdefault("mcpServers", {})
    servers["free-llm-workers"] = {
        "command": str(venv_python()),
        "args": ["-m", "free_llm_router.mcp_server"],
    }
    mcp_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"  OK: Registered 'free-llm-workers' MCP in {mcp_path}")

    # 2. Install free-llm-workers skill into ~/.gemini/config/skills/
    src_skill = PROJECT_ROOT / "skills" / "antigravity" / "free-llm-workers"
    dst_skill = gemini_cfg / "skills" / "free-llm-workers"
    if src_skill.exists():
        dst_skill.parent.mkdir(parents=True, exist_ok=True)
        if dst_skill.exists():
            shutil.rmtree(dst_skill)
        shutil.copytree(src_skill, dst_skill)

        # Update CLI fallback path inside SKILL.md to match this OS/location
        skill_md = dst_skill / "SKILL.md"
        if skill_md.exists():
            text = skill_md.read_text(encoding="utf-8")
            text = text.replace("/home/faris/Documents/free llm/.venv/bin/python", str(venv_python()))
            text = text.replace("/home/faris/Documents/free llm/cli.py", str(PROJECT_ROOT / "cli.py"))
            text = text.replace("/home/faris/Documents/free llm/providers.yaml", str(PROVIDERS_YAML))
            skill_md.write_text(text, encoding="utf-8")

        print(f"  OK: Installed Antigravity skill at {dst_skill}")


def configure_opencode() -> None:
    print("\n[4/5] Wiring OpenCode config + 10 efficiency skills...")
    opencode_dir = Path.home() / ".config" / "opencode"
    opencode_dir.mkdir(parents=True, exist_ok=True)

    # 1. Write ~/.config/opencode/opencode.json
    oc_cfg_path = opencode_dir / "opencode.json"
    oc_config = {
        "$schema": "https://opencode.ai/config.json",
        "model": "free-router/auto",
        "provider": {
            "free-router": {
                "npm": "@ai-sdk/openai-compatible",
                "name": "Free LLM Fallback Router (Local)",
                "options": {
                    "baseURL": "http://127.0.0.1:8000/v1",
                    "apiKey": "local-router",
                },
                "models": {
                    "auto": {
                        "name": "Auto Fallback (Kimi -> Mistral 1T -> Nemotron 550B -> Gemini -> Groq -> OpenRouter)",
                        "limit": {"context": 131072, "output": 32768},
                    },
                    "nvidia-kimi": {
                        "name": "NVIDIA NIM — Kimi K3.1 Pro (Top Coding)",
                        "limit": {"context": 256000, "output": 65536},
                    },
                    "nvidia-mistral": {
                        "name": "NVIDIA NIM — Mistral Large 4 (1T MoE)",
                        "limit": {"context": 256000, "output": 65536},
                    },
                    "groq": {
                        "name": "Groq (openai/gpt-oss-120b)",
                        "limit": {"context": 131072, "output": 65536},
                    },
                    "gemini": {
                        "name": "Google Gemini (gemini-3.5-flash)",
                        "limit": {"context": 1000000, "output": 65536},
                    },
                    "openrouter": {
                        "name": "OpenRouter (openrouter/free)",
                        "limit": {"context": 131072, "output": 32768},
                    },
                    "nvidia": {
                        "name": "NVIDIA NIM (nemotron-3-ultra-550b)",
                        "limit": {"context": 1000000, "output": 65536},
                    },
                    "cohere": {
                        "name": "Cohere (command-a-03-2025)",
                        "limit": {"context": 256000, "output": 8192},
                    },
                    "cloudflare": {
                        "name": "Cloudflare Workers AI (llama-3.3-70b)",
                        "limit": {"context": 24000, "output": 8192},
                    },
                },
            }
        },
    }
    oc_cfg_path.write_text(json.dumps(oc_config, indent=2) + "\n", encoding="utf-8")
    print(f"  OK: Wrote OpenCode config at {oc_cfg_path}")

    # 2. Copy all OpenCode skills
    src_skills = PROJECT_ROOT / "skills" / "opencode"
    dst_skills = opencode_dir / "skills"
    if src_skills.exists():
        dst_skills.mkdir(parents=True, exist_ok=True)
        count = 0
        for skill_dir in sorted(src_skills.iterdir()):
            if not skill_dir.is_dir():
                continue
            target = dst_skills / skill_dir.name
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(skill_dir, target)
            count += 1
        print(f"  OK: Installed {count} OpenCode skills into {dst_skills}")


def configure_skills_catalog() -> None:
    print("\n[5/5] Agentic Awesome Skills Catalog (3,400+ skills -> Desktop/agentic-awesome-skills)...")
    target = Path.home() / "Desktop" / "agentic-awesome-skills"
    if (target / "GUIDE.md").exists() and (target / "skills").exists():
        ans = input(f"  Catalog already exists at {target}. Re-download & rebuild GUIDE.md? [y/N]: ").strip().lower()
        if ans not in ("y", "yes"):
            print("  OK: Keeping existing Desktop skills catalog")
            return
    else:
        ans = input("  Download 3,400+ skills from sickn33/agentic-awesome-skills to Desktop & build GUIDE.md? [Y/n]: ").strip().lower()
        if ans not in ("", "y", "yes"):
            print("  Skipped. You can run this anytime later with: python scripts/sync_skills.py")
            return

    subprocess.run([str(venv_python()), str(PROJECT_ROOT / "scripts" / "sync_skills.py")], cwd=PROJECT_ROOT, check=True)


def show_status() -> None:
    print("\n--- Provider Status ---")
    py = venv_python()
    if py.exists():
        subprocess.run([str(py), str(PROJECT_ROOT / "cli.py"), "status"], cwd=PROJECT_ROOT)


def main() -> None:
    if "--sync-skills" in sys.argv:
        subprocess.run([str(venv_python()), str(PROJECT_ROOT / "scripts" / "sync_skills.py")], cwd=PROJECT_ROOT, check=True)
        return

    print("============================================================")
    print("  Free LLM Fallback Router — Cross-Platform Setup")
    print(f"  OS: {platform.system()} | Folder: {PROJECT_ROOT}")
    print("============================================================")

    run_uv_sync()
    configure_env()
    configure_antigravity()
    configure_opencode()
    configure_skills_catalog()
    show_status()

    print("\n============================================================")
    print("  Setup complete! Next steps:")
    print("  1. Start local router + Web UI:  uv run python cli.py serve")
    print("     Open http://127.0.0.1:8000 in your browser")
    print("  2. Terminal chat:                uv run python cli.py chat")
    print("  3. OpenCode (backup agent):      opencode")
    print("  4. Antigravity:                  Restart/reload MCP to use 'free-llm-workers'")
    print("============================================================")


if __name__ == "__main__":
    main()
