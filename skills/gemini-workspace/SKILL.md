---
name: gemini-workspace
description: 'Core Mac-local vs Cloud-VM execution router, zero-popup batched file/git ops, domain-pack loader, local skill discovery, HTML preview & seam checks. Load alongside coding/planning/review on a connected repo, or alone for quick file/git/script/HTML tasks (文件操作/代码检索/导出HTML/验证门禁). Skip for pure web/general chat with no repo.'
---
# gemini-workspace

Core execution layer for Gemini Desktop Task Mode. Resolves the dual-plane boundary cleanly and maximizes Gemini's 1M+ context window and Prefix KV-Cache.

## 1. Portable Devkit Resolution & Zero-Popup Dual-Plane Contract
- **Devkit Root** (3-tier portable lookup): `DEVKIT="${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}"`; fallback to `<repo_root>/packages/gemini-desktop-devkit` if present.
- **Resident Scripts**: `$DEVKIT/skills/gemini-workspace/scripts/{verify_seams_and_gates.py,_ast_probes.py,_cache_store.py,md_to_canvas_html.py}` and `$DEVKIT/engine/dev_turbo.py`.
- **Mac-Connected Parent Plane (Local I/O Only)**:
  - NEVER call Cloud VM `execute_bash` from a Mac-connected parent session (triggers confirmation popups).
  - Run all local probes, batch writes, git commands, and verification via `client:run_command` (`RequiresNetworkAccess: false`, never `cd` outside the connected repo) or zero-popup `dev-turbo-mcp` tools (`dev_domain_pack`, `dev_ast_patch`, `dev_apply_patch`, `dev_fast_verify`, `dev_task_tick`).
  - Pass files/artifacts to Cloud subagents or Canvas ONLY via `client:view_file(AsUri=true)` -> `contrib://`; receive Cloud `.patch` files via `client:write_to_file(ContribUri=...)` then apply atomically with `dev_turbo.py apply-patch`.
- **Pure-Cloud Subagent Plane (`invoke_subagent`)**:
  - Subagents have no Mac mount and MAY execute `execute_bash` freely inside their own Cloud Linux VM `/working_dir/` (unpack snapshots, run `git`, pure-Python/SQLite `pytest`, `_ast_probes.py`, export `.patch` via `stage_for_device`).

## 2. Gemini-Native Context, Turn-1 Skill Freeze & Batch Ops
1. **Turn-1 Skill Freeze (Protect Prefix KV-Cache)**:
   - Load all skills needed for the current task in **Turn 1** (e.g. `gemini-workspace` + `gemini-code` + `gemini-review`, or `gemini-plan` only for Phase 1). Avoid mid-session `lookup_skills` after context grows, which mutates the system prefix and invalidates Prefix KV-Cache.
2. **Full-Domain Long-Context Intake (Prefer over Tiny Slices)**:
   - Pack full readable source of target modules + prioritized 1–2 hop imports + tests into one byte-deterministic bundle (`dev_turbo.py domain-pack <targets> --budget-kb 120` or `dev_domain_pack`; omits redundant `AGENTS.md` by default and compacts `>24KB` infra deps to AST outlines). Keep output sorted and timestamp-free to maximize Prefix KV-Cache hits.
3. **Local Skill Discovery (Built-In)**:
   - On domain-specific tasks, run `dev_turbo.py skills <keyword>` (or search `.claude/skills/`, `.cursor/skills/`, `.agents/skills/`) and read ONLY the 1–2 matched `SKILL.md` files—never dump full skill catalogs.
4. **Batched Writes, Task Ticks & 1-Command Verification**:
   - Combine `>= 3` file writes/patches into 1 atomic `dev_ast_patch` or local Python batch script.
   - Piggyback checklist updates via `&& python3 "$DEVKIT/engine/dev_turbo.py" task-tick --file "$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md" --done "<step>" --active "<next>"`.
   - Run 1 combined local verify command (backend `pytest -q --tb=short` + incremental `tsc --noEmit --incremental --tsBuildInfoFile /tmp/devkit-tsc.tsbuildinfo` + `vitest run` + `verify_seams_and_gates.py --repo . --stable-output`). Never wrap local shell calls in `timeout`.
   - Keep every modified file `<= 1,000` lines (or within repo baseline configured in `.gemini-devkit.json`).
5. **Offline Static HTML Preview & Artifact Discipline**:
   - Convert Markdown reports/plans offline in `< 0.5s` / `0` generation tokens via `python3 "$DEVKIT/skills/gemini-workspace/scripts/md_to_canvas_html.py" <file.md> --out "$GEMINI_WORKSPACE_DIR/<name>.html"`, then render via `client:view_file(AsUri=true)` -> `render_artifact`.
   - Always run `git --no-pager -c core.quotepath=false diff --no-ext-diff` to bypass external diff drivers.
