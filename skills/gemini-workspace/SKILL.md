---
name: gemini-workspace
description: 'Core Mac-local vs Cloud-VM router, zero-popup MCP ops, domain-pack, local skills, HTML preview & seam gates. On Turn 1/post-compaction, expand dev-turbo/dev_turbo Core 6 via retriever:expand_tools; add ops-bridge ONLY for DB/HTTP/Docker/SSH/script tasks (文件操作/代码检索/数据库查询/接口探测/脚本执行/导出HTML/验证门禁). Skip for pure web/chat with no repo.'
---
# gemini-workspace

Core dual-plane execution layer for Gemini Desktop Task Mode (1M+ context & Prefix KV-Cache).

## 1. Turn-1 MCP Expansion, Devkit Root & Dual-Plane Contract
- **Turn-1 / Post-Compaction Two-Tier MCP Expansion**: Tools are deferred (`custom_local_mcp__dev[-_]turbo*:dev_*`, `custom_local_mcp__ops[-_]bridge*:ops_*`). Expand ONLY what the task needs ONCE on Turn 1 (never bloat KV-Cache with unused schemas):
  - **Tier 1 — Core 6 (Default code/refactor/debug)**: `dev_batch_search`, `dev_domain_pack`, `dev_pack_slices` (`outline_only=True` replaces `quick_outline`), `dev_ast_patch`, `dev_run_checks`, `dev_fast_verify`
  - **Tier 2 — Task Add-Ons (Same Turn-1 call only if needed)**: `dev_plan_pack` (`/plan`), `dev_audit_pack`, `dev_debt_scan`, `dev_inline_shards` (`review` & Wave-1 `mode="worker"`/`focus_symbols`), `dev_swarm_board`, `dev_snapshot_pack`, `dev_apply_patch`, `dev_task_tick` (`swarm`).
  - **Ops-Bridge (`ops_*`, ONLY when DB/HTTP/Docker/SSH/script is needed)**: batch-expand `ops_policy_status`, `ops_db_query`/`ops_http_request` (pass `save_to` to spill large payloads to workspace -> `AsUri` for Cloud subagents), `ops_db_schema`, `ops_http_download`, `ops_service_probe`, `ops_docker_inspect`, `ops_net_exec`, `ops_python_run` (+ `ops_db_write_local`/`ops_ssh_readonly`). Use `ops_python_run` instead of Cloud `execute_bash` or `client:run_command(RequiresNetworkAccess=True)`.
  - Never trickle-expand mid-session or bypass expanded `dev_*`/`ops_*` with raw shell loops. If missing, alert once to reconnect and use batched CLI fallbacks.
- **Devkit Root** (3-tier portable lookup, SSOT for paired repo skills): `DEVKIT="${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}"` (fallback `<repo_root>/packages/gemini-desktop-devkit`). Resident scripts: `$DEVKIT/skills/gemini-workspace/scripts/{verify_seams_and_gates.py,_ast_probes.py,_cache_store.py,md_to_canvas_html.py}` and `$DEVKIT/engine/dev_turbo.py`.
- **Mac Parent Plane**: NEVER call Cloud `execute_bash` (popups). Prefer `dev_*` MCP first; fallback to `client:run_command` (`RequiresNetworkAccess: false`, stay in repo). Send snapshots via `client:view_file(AsUri=true)` -> `contrib://`; pull `.patch` via `client:write_to_file(ContribUri=...)` -> `dev_apply_patch`. Update Mac `<abs_workspace_dir>/artifacts/planner/task.md` via `dev_task_tick` or **`client:write_to_file`** (NEVER Cloud `write_to_file`, freezes Overview UI).
- **Cloud Subagent Plane (`invoke_subagent`)**: May run `execute_bash` freely inside its Linux VM `/working_dir/` (unpack, `git`, `pytest`, `_ast_probes.py`, `stage_for_device`).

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
