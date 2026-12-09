---
name: local-skill-finder
description: >-
  Search and load specialized skills on demand from the user's local 3,412-skill catalog at
  ~/Desktop/agentic-awesome-skills/. Use whenever the user says "inspect skills", "use skills",
  "find a skill", or starts implementing a specialized project (web app, mobile app, PDF, security,
  DevOps, testing, etc.) where a domain skill from the catalog would improve quality.
---

# Local Skill Catalog Finder

The user maintains a local library of **3,412 skills** at:
- **Index:** `~/Desktop/agentic-awesome-skills/GUIDE.md` (668 KB — **NEVER read this entire file at once!**)
- **Skill folders:** `~/Desktop/agentic-awesome-skills/skills/<skill-id>/SKILL.md`

## Token-Safe Lookup Procedure

1. **Search the index with `grep` (bounded output):**
   Run a targeted search on `GUIDE.md` with 2–4 keywords for the user's goal, limiting output to 20–30 lines:
   ```bash
   grep -iE "keyword1|keyword2" ~/Desktop/agentic-awesome-skills/GUIDE.md | head -n 25
   ```
2. **Pick only the top 1–3 most relevant skill IDs.**
   Do not load 10 skills at once—keep context lean.
3. **Read only the chosen `SKILL.md` file(s):**
   Inspect `~/Desktop/agentic-awesome-skills/skills/<skill-id>/SKILL.md` (first check its size with `wc -l`, and skim for safety before running any shell commands it suggests).
4. **Apply the skill(s) to the task:**
   Briefly tell the user which skill(s) you loaded from the Desktop catalog and follow their workflow while keeping edits incremental, verified, and token-lean.
