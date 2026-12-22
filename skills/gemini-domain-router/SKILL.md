---
name: gemini-domain-router
description: >-
  Fallback discovery router for unfamiliar repos when NOT running gemini-design. Do NOT co-load alongside gemini-design (design_preflight.py --keywords already auto-discovers repo-local .claude/.cursor/.agents skills and spec-design-index slices in 15ms).
---
# gemini-domain-router

Lightweight fallback bridge to a repository's local conventions (`AGENTS.md`, `CLAUDE.md`, `.gemini-devkit.json`, `.claude/skills/`) when exploring an unfamiliar repo outside `gemini-design`.

## Selective Discovery Steps

1. **One-Command Offline Probe (`RequiresNetworkAccess: false`)**:
   - Run `python3 <devkit>/engine/dev_turbo.py skills <keyword>` (or `rg -l "<keyword>" .claude/skills .cursor/skills .agents/skills`) plus check `.gemini-devkit.json` and root `AGENTS.md`.
2. **Zero-Bloat Selective Read**:
   - Read **only** the 1–2 matched `SKILL.md` files relevant to the active task; never preload unrelated domain manuals or full 800L+ doc indexes into context.
3. **SSOT Precedence**:
   - Repo-local `SKILL.md`, `AGENTS.md`, and `.gemini-devkit.json` `hooks.gate_cmds` override generic defaults. Use `gemini_devkit_setup.py sync-local-skills --repo <repo>` when mirroring DevKit skills locally.
