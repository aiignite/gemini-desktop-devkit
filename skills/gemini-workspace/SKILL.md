---
name: gemini-workspace
description: 'Core Mac-local vs Cloud-VM router, zero-popup MCP file/git ops, domain-pack, local skills, HTML preview & seam gates. On Turn 1 or after compaction, batch-expand dev-turbo/dev_turbo MCP (dev_*) via retriever:expand_tools before file/shell ops. Load alongside coding/plan/review or alone for quick file/git/HTML tasks (文件操作/代码检索/导出HTML/验证门禁). Skip for pure web/chat with no repo.'
---
# gemini-workspace

Core execution layer for Gemini Desktop Task Mode. Resolves the dual-plane boundary cleanly and maximizes Gemini's 1M+ context window and Prefix KV-Cache.

## 1. Turn-1 MCP Expansion, Devkit Root & Zero-Popup Dual-Plane Contract
- **Mandatory Turn-1 / Post-Compaction MCP Expansion (Prevent Fallback & Protect KV-Cache)**:
  - In `Gemini.app`, `dev-turbo` / `dev_turbo` MCP tools live in deferred tools (`custom_local_mcp__dev[-_]turbo*:dev_*`). On **Turn 1** or **immediately after context compaction**, batch-expand the needed exact tool names ONCE via `retriever:expand_tools` before running file/shell commands:
    - **Core 6-Pack** (code/refactor/debug): `dev_batch_search`, `dev_domain_pack`, `dev_pack_slices`, `dev_ast_patch`, `dev_run_checks`, `dev_fast_verify`
    - **Add-Ons** (include in the SAME Turn-1 call when needed): `dev_plan_pack` (`/plan`), `dev_audit_pack` / `dev_debt_scan` / `dev_inline_shards` (`review` diff/audit & Wave-1 `mode="worker"` micro-shards), `dev_swarm_board` / `dev_snapshot_pack` / `dev_apply_patch` / `dev_task_tick` (`swarm`).
  - NEVER trickle-expand tools mid-session (breaks Prefix KV-Cache), and NEVER bypass available `dev_*` MCP tools with raw `client:run_command` grep/patch/polling loops. If `dev-turbo`/`dev_turbo` is missing from deferred tools, alert the user once to verify/reconnect `dev-turbo` in Gemini.app MCP settings, then use batched single-command CLI fallbacks.
- **Devkit Root** (3-tier portable lookup, SSOT for paired repo skills): `DEVKIT="${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}"` (fallback `<repo_root>/packages/gemini-desktop-devkit`). Resident scripts: `$DEVKIT/skills/gemini-workspace/scripts/{verify_seams_and_gates.py,_ast_probes.py,_cache_store.py,md_to_canvas_html.py}` and `$DEVKIT/engine/dev_turbo.py`.
- **Mac-Connected Parent Plane (Persistent MCP First, CLI Fallback Only)**:
  - NEVER call Cloud VM `execute_bash` from a Mac-connected parent session (triggers confirmation popups).
  - Prefer expanded zero-popup `dev_*` MCP tools FIRST (0ms fork overhead, zero `Checking command status` polls); fall back to `client:run_command` (`RequiresNetworkAccess: false`, never `cd` outside repo) ONLY when MCP is unavailable or running custom build scripts.
  - Pass snapshots/artifacts to Cloud subagents ONLY via `client:view_file(AsUri=true)` -> `contrib://`; receive Cloud `.patch` files via `client:write_to_file(ContribUri=...)` then apply atomically via `dev_apply_patch` (fallback `dev_turbo.py apply-patch`).
  - **Mac-Local `task.md` Rule (Critical for Right-Side Overview)**: Gemini.app's right-side `Overview -> Progress` watches ONLY Mac-local `<abs_workspace_dir>/artifacts/planner/task.md`. Always update it via `dev_task_tick` MCP or **`client:write_to_file`** (NEVER unprefixed Cloud `write_to_file`, which writes into the isolated Linux VM and freezes the Overview UI!).
- **Pure-Cloud Subagent Plane (`invoke_subagent`)**:
  - Subagents have no Mac mount and MAY execute `execute_bash` freely inside their own Cloud Linux VM `/working_dir/` (unpack snapshots, run `git`, pure-Python/SQLite `pytest`, `_ast_probes.py`, export `.patch` via `stage_for_device`).

## 2. Gemini-Native Context, Turn-1 Skill Freeze & Batch Ops
1. **Turn-1 Skill Freeze (Protect Prefix KV-Cache)**:
   - Load all skills needed for the current task in **Turn 1** (e.g. `gemini-workspace` + `gemini-code` + `gemini-review`, or `gemini-plan` only for Phase 1). Avoid mid-session `lookup_skills` after context grows, which mutates the system prefix and invalidates Prefix KV-Cache.
2. **Anti-Compaction Context Intake & Fast Batch Search**:
   - Use `dev_batch_search` to pack multi-pattern `text`/`regex`/`glob`/`git` discovery into 1 call. If MCP is absent, use `git grep -n` (millisecond, auto-skips `__pycache__`/`node_modules`) or subdir-scoped search—NEVER run root-level `client:grep_search` over cache dirs.
   - Use `dev_pack_slices` (`<= 150`-line targeted slices) for bugfixes/refactors and `dev_domain_pack` for architecture intake—NEVER raw-read multiple full `> 400`-line files via `client:view_file` into the parent loop (triggers mid-session compaction).
3. **Local Skill Discovery (Built-In)**:
   - On domain-specific tasks, run `dev_turbo.py skills <keyword>` (or search `.claude/skills/`, `.cursor/skills/`, `.agents/skills/`) and read ONLY the 1–2 matched `SKILL.md` files—never dump full skill catalogs.
4. **1-Turn Batched Edit+Verify, Incremental `tsc` & Compact Checks**:
   - Combine edits into 1 `dev_ast_patch(edits=..., best_effort=True, run_verify=True, verify_pytest=..., verify_seams=True)` call so writes + syntax/ruff/pytest/seams finish in **1 LLM turn**; use `dev_run_checks` for compact parallel shell checks. When MCP is absent, chain checks into 1 command to avoid 10s background `command_status` polling loops.
   - **Frontend Incremental `tsc` (Default)**: Always run TypeScript checks via `dev_run_checks` using incremental build info (`npx tsc --noEmit --incremental --tsBuildInfoFile /tmp/devkit-tsc.tsbuildinfo`, ~3–8s vs 40+s full compile); clear `/tmp/devkit-tsc.tsbuildinfo` or pass `--force` only when `tsconfig.json` changes or cache drift is suspected.
   - Tick checklist via `dev_task_tick` MCP (or Mac-local `client:write_to_file` on `artifacts/planner/task.md` after every wave—NEVER unprefixed Cloud `write_to_file`).
   - Keep every modified file `<= 1,000` lines (or within repo baseline configured in `.gemini-devkit.json`). Never wrap local shell calls in `timeout`.
5. **Offline Static HTML Preview & Artifact Discipline (SSOT)**:
   - Convert Markdown reports/plans/boards offline in `< 0.5s` / `0` generation tokens via `python3 "$DEVKIT/skills/gemini-workspace/scripts/md_to_canvas_html.py" <file.md> --out "$GEMINI_WORKSPACE_DIR/<name>.html"`.
   - **Presentation Rule**: By default return a clickable local link `[<name>.html](file:///...)` (zero Cloud overhead). ONLY when the user explicitly asks for right-side Canvas display AND `google:show_file` exists in active tools, run `client:view_file(AsUri=true)` -> `materialize_contrib` -> `google:show_file`. NEVER call non-existent `render_artifact`.
   - Always run `git --no-pager -c core.quotepath=false diff --no-ext-diff` to bypass external diff drivers.
