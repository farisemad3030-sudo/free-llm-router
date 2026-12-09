from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

REPO_URL = "https://github.com/sickn33/agentic-awesome-skills.git"
DEFAULT_TARGET = Path.home() / "Desktop" / "agentic-awesome-skills"

GOALS: list[tuple[str, list[str], list[str]]] = [
    ("Create / edit a PDF or office document", ["document-processing", "presentation-processing", "spreadsheet-processing", "document-verification", "office-productivity"], ["pdf", "docx", "pptx", "xlsx", "slide", "spreadsheet", "latex", "ocr", "document"]),
    ("Build a web app (frontend / full-stack)", ["frontend", "web-development", "front-end", "fullstack", "backend", "development"], ["react", "next", "vue", "svelte", "angular", "fastapi", "django", "web", "ui", "tailwind", "html"]),
    ("Build a mobile app", ["mobile", "app-builder"], ["android", "ios", "swift", "flutter", "expo", "react native", "mobile", "kotlin"]),
    ("Secure an app / security hardening", ["security"], ["security", "audit", "owasp", "auth", "pentest", "vulnerability", "hardening", "xss", "sqli", "secret"]),
    ("Design UI / UX / branding", ["design", "design-it", "frontend"], ["ui", "ux", "design", "brand", "figma", "accessibility", "wcag", "typography", "animation"]),
    ("APIs / integrations / auth", ["backend", "api-integration"], ["api", "rest", "graphql", "oauth", "jwt", "webhook", "openapi", "stripe", "auth"]),
    ("AI / ML / agents / MCP / RAG", ["ai-ml", "ai-agents", "agent-orchestration", "mcp", "data-ai"], ["agent", "llm", "mcp", "rag", "prompt", "embedding", "vector", "subagent"]),
    ("Data / analytics / databases", ["data", "database", "data-science", "databases"], ["sql", "postgres", "sqlite", "duckdb", "parquet", "analytics", "pipeline", "etl", "database"]),
    ("Testing / QA / automation", ["testing", "test-automation"], ["test", "pytest", "jest", "vitest", "playwright", "cypress", "e2e", "qa", "tdd"]),
    ("DevOps / cloud / deployment", ["devops", "cloud"], ["docker", "kubernetes", "k8s", "terraform", "aws", "azure", "gcp", "ci/cd", "deploy", "nginx"]),
    ("Marketing / SEO / content / growth", ["marketing", "seo", "content"], ["seo", "marketing", "copywriting", "landing", "newsletter", "social", "growth"]),
    ("Video / audio / image / media", ["media", "graphics-processing"], ["video", "audio", "image", "ffmpeg", "remotion", "voice", "ocr", "media"]),
    ("Product / project management", ["product", "planning", "project-management"], ["plan", "prd", "roadmap", "issue", "sprint", "blueprint", "project"]),
    ("Game development", ["game-development"], ["game", "unity", "godot", "bevy", "three.js", "shader", "2d", "3d"]),
    ("Science / research / education", ["research", "science", "education"], ["research", "paper", "arxiv", "citation", "science", "learn", "tutorial"]),
]


def parse_frontmatter(skill_md: Path) -> dict[str, str]:
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    meta: dict[str, str] = {}
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].splitlines():
                m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line.strip())
                if m:
                    k, v = m.group(1).lower(), m.group(2).strip().strip('"').strip("'")
                    meta[k] = v
    return meta


def download_skills(target_dir: Path) -> Path:
    skills_dst = target_dir / "skills"
    target_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_repo = Path(tmp) / "repo"
        print(f"  Cloning {REPO_URL} (shallow)...")
        subprocess.run(
            ["git", "clone", "--depth", "1", REPO_URL, str(tmp_repo)],
            check=True,
        )

        # Find all SKILL.md files anywhere in the cloned repo and copy their parent folders into skills/<id>/
        skills_dst.mkdir(parents=True, exist_ok=True)
        copied = 0
        for skill_md in sorted(tmp_repo.rglob("SKILL.md")):
            src_folder = skill_md.parent
            if src_folder == tmp_repo:
                continue
            dest = skills_dst / src_folder.name
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(src_folder, dest)
            copied += 1

        print(f"  OK: Copied {copied} skills into {skills_dst}")
    return skills_dst


def generate_guide(target_dir: Path) -> Path:
    skills_dir = target_dir / "skills"
    if not skills_dir.exists():
        raise FileNotFoundError(f"Skills directory not found: {skills_dir}")

    records: list[dict[str, str]] = []
    for d in sorted(skills_dir.iterdir()):
        if not d.is_dir():
            continue
        sm = d / "SKILL.md"
        if not sm.exists():
            continue
        meta = parse_frontmatter(sm)
        records.append(
            {
                "id": d.name,
                "name": meta.get("name") or d.name,
                "description": (meta.get("description") or "").replace("\n", " ").strip(),
                "category": (meta.get("category") or "uncategorized").strip().lower(),
                "risk": (meta.get("risk") or "unknown").strip().lower(),
            }
        )

    by_cat: dict[str, list[dict[str, str]]] = defaultdict(list)
    risk_counts: Counter[str] = Counter()
    for r in records:
        by_cat[r["category"]].append(r)
        risk_counts[r["risk"]] += 1

    sorted_cats = sorted(by_cat.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    risk_summary = ", ".join(f"{k}={v}" for k, v in risk_counts.most_common())

    lines: list[str] = [
        "# Agentic Awesome Skills — Complete Analysis Guide\n\n",
        f"**Total skills:** {len(records)}  \n",
        f"**Categories:** {len(by_cat)}  \n",
        f"**Source:** https://github.com/sickn33/agentic-awesome-skills  \n",
        f"**Risk overview:** {risk_summary}\n\n",
        "This folder contains every skill from the repository (`skills/<skill-id>/SKILL.md`).\n",
        "Use **Quick Lookup by Goal** to pick skills for a task, or grep this file to find skills fast without loading all 3,000+ into context.\n\n",
        "## Quick Lookup by Goal\n\n",
    ]

    for goal_title, pref_cats, keywords in GOALS:
        scored: list[tuple[int, dict[str, str]]] = []
        pref_set = set(pref_cats)
        for r in records:
            score = 1000 if r["category"] in pref_set else 0
            sid = r["id"].lower()
            sname = r["name"].lower()
            sdesc = r["description"].lower()
            for kw in keywords:
                if kw in sid:
                    score += 100
                if kw in sname:
                    score += 10
                if kw in sdesc:
                    score += 1
            if score > 0:
                scored.append((score, r))
        scored.sort(key=lambda x: (-x[0], x[1]["id"]))
        top = scored[:20]

        lines.append(f"### {goal_title}\n\n")
        lines.append("| Skill | Category | Risk | What it does |\n")
        lines.append("| --- | --- | --- | --- |\n")
        for _, r in top:
            desc = r["description"][:140] + ("..." if len(r["description"]) > 140 else "")
            desc = desc.replace("|", "\\|")
            lines.append(f"| `{r['id']}` | `{r['category']}` | `{r['risk']}` | {desc} |\n")
        lines.append("\n")

    lines.append("## Category Summary\n\n")
    lines.append("| # | Category | Skills |\n| ---: | --- | ---: |\n")
    for idx, (cat, items) in enumerate(sorted_cats, start=1):
        lines.append(f"| {idx} | `{cat}` | {len(items)} |\n")
    lines.append("\n## Category Breakdown (Full Listing)\n\n")

    for cat, items in sorted_cats:
        lines.append(f"### `{cat}` — {len(items)} skills\n\n")
        for r in sorted(items, key=lambda x: x["id"]):
            desc = r["description"][:200] + ("..." if len(r["description"]) > 200 else "")
            lines.append(f"- **`{r['id']}`** (`{r['risk']}`) — {desc}\n")
        lines.append("\n")

    guide_path = target_dir / "GUIDE.md"
    guide_path.write_text("".join(lines), encoding="utf-8")
    print(f"  OK: Generated {guide_path} ({len(records)} skills, {len(by_cat)} categories)")
    return guide_path


def sync_skills(target_dir: Path = DEFAULT_TARGET, guide_only: bool = False) -> Path:
    if not guide_only:
        download_skills(target_dir)
    return generate_guide(target_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download sickn33/agentic-awesome-skills to Desktop and generate GUIDE.md")
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET, help="Destination folder (default: ~/Desktop/agentic-awesome-skills)")
    parser.add_argument("--guide-only", action="store_true", help="Regenerate GUIDE.md from already-downloaded skills without re-cloning")
    args = parser.parse_args()
    sync_skills(target_dir=args.target, guide_only=args.guide_only)


if __name__ == "__main__":
    main()
