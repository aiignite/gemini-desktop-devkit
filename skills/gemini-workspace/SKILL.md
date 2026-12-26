---
name: gemini-workspace
description: 'Core Mac-local vs Cloud-VM execution router, zero-popup batched file/git ops, domain-pack loader, local skill discovery, HTML preview & seam checks. Load alongside coding/planning/review on a connected repo, or alone for quick file/git/script/HTML tasks (文件操作/代码检索/导出HTML/验证门禁). Skip for pure web/general chat with no repo.'
---
# gemini-workspace

Core execution layer for Gemini Desktop Task Mode. Resolves the dual-plane boundary cleanly and maximizes Gemini's 1M+ context window and Prefix KV-Cache.

## 1. Portable Devkit Resolution & Zero-Popup Dual-Plane Contract
- **Devkit Root** (3-tier portable lookup): `DEVKIT="${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}"`; fallback to `<repo_root>/packages/gemini-desktop-devkit` if present.
- **Resident Scripts**: `$DEVKIT/skills/gemini-workspace/scripts/{verify_seams_and_gates.py,_ast_probes.py,_cache_store.py,md_to_canvas_html.py}` and `$DEVKIT/engine/dev_turbo.py`.
- **Mac-Connected Parent Plane (Persistent MCP First, CLI Fallback Only)**:
  - NEVER call Cloud VM `execute_bash` from a Mac-connected parent session (triggers confirmation popups).
  - **Prefer persistent zero-popup `dev-turbo` MCP tools FIRST** (0ms fork overhead, zero `Checking command status` polls): `dev_batch_search` (<=20 parallel text/regex/glob/git queries), `dev_domain_pack` (primary full-source loader), `dev_pack_slices` (exact targeted slices), `dev_ast_patch(best_effort=True, run_verify=True)` (1-turn edit + verify), `dev_run_checks` (compact concurrent checks), `dev_fast_verify(include_seams=True)`, `dev_apply_patch`, `dev_task_tick`, `dev_swarm_board`, `dev_plan_pack`, `dev_snapshot_pack`.
  - Fall back to `client:run_command` (`RequiresNetworkAccess: false`, never `cd` outside the connected repo) ONLY when MCP is unavailable or running custom build scripts.
  - Pass files/artifacts to Cloud subagents or Canvas ONLY via `client:view_file(AsUri=true)` -> `contrib://`; receive Cloud `.patch` files via `client:write_to_file(ContribUri=...)` then apply atomically with `dev_apply_patch` (fallback `dev_turbo.py apply-patch`).
- **Pure-Cloud Subagent Plane (`invoke_subagent`)**:
  - Subagents have no Mac mount and MAY execute `execute_bash` freely inside their own Cloud Linux VM `/working_dir/` (unpack snapshots, run `git`, pure-Python/SQLite `pytest`, `_ast_probes.py`, export `.patch` via `stage_for_device`).

## 2. Gemini-Native Context, Turn-1 Skill Freeze & Batch Ops
1. **Turn-1 Skill Freeze (Protect Prefix KV-Cache)**:
   - Load all skills needed for the current task in **Turn 1** (e.g. `gemini-workspace` + `gemini-code` + `gemini-review`, or `gemini-plan` only for Phase 1). Avoid mid-session `lookup_skills` after context grows, which mutates the system prefix and invalidates Prefix KV-Cache.
2. **Full-Domain Long-Context Intake & Parallel Batch Search**:
   - Use `dev_batch_search` to pack all multi-pattern `text`/`regex`/`glob`/`git` discovery into 1 call.
   - Use `dev_domain_pack` (primary) to pack full readable source of target modules + prioritized 1–2 hop imports + tests into one byte-deterministic bundle (omits redundant `AGENTS.md` by default and compacts `>24KB` infra deps to AST outlines); reserve `dev_pack_slices` for narrow line ranges.
3. **Local Skill Discovery (Built-In)**:
   - On domain-specific tasks, run `dev_turbo.py skills <keyword>` (or search `.claude/skills/`, `.cursor/skills/`, `.agents/skills/`) and read ONLY the 1–2 matched `SKILL.md` files—never dump full skill catalogs.
4. **1-Turn Batched Edit+Verify & Compact Checks**:
   - Combine edits into 1 `dev_ast_patch(edits=..., best_effort=True, run_verify=True, verify_pytest=..., verify_seams=True)` call so writes + syntax/ruff/pytest/seams finish in **1 LLM turn**; use `dev_run_checks` for compact parallel shell checks.
   - Tick checklist via `dev_task_tick` MCP (or piggyback `&& python3 "$DEVKIT/engine/dev_turbo.py" task-tick ...`).
   - Keep every modified file `<= 1,000` lines (or within repo baseline configured in `.gemini-devkit.json`). Never wrap local shell calls in `timeout`.
5. **Offline Static HTML Preview & Artifact Discipline**:
   - Convert Markdown reports/plans offline in `< 0.5s` / `0` generation tokens via `python3 "$DEVKIT/skills/gemini-workspace/scripts/md_to_canvas_html.py" <file.md> --out "$GEMINI_WORKSPACE_DIR/<name>.html"`, then render via `client:view_file(AsUri=true)` -> `render_artifact`.
   - Always run `git --no-pager -c core.quotepath=false diff --no-ext-diff` to bypass external diff drivers.
