---
name: gemini-workspace
description: Core Mac-local vs Cloud-VM router, zero-popup MCP ops, 1-turn symbol slicing, domain-pack, HTML preview & seam gates. On Turn 1/post-compaction, expand dev-turbo/dev_turbo Core 6 via retriever:expand_tools; if unmounted, switch immediately to 1-command local CLI batch slicing & parallel edits. Add ops-bridge ONLY for DB/HTTP/Docker/SSH/script tasks (文件操作/代码检索/切片补丁/接口探测/导出HTML/验证门禁). Skip for pure web/chat with no repo.
---
# gemini-workspace

Core dual-plane execution layer for Gemini Desktop Task Mode (1M+ context & Prefix KV-Cache).

## 1. Turn-1 MCP Expansion, Missing-Connector Fast Fallback & Dual-Plane Contract
- **Turn-1 / Post-Compaction Two-Tier MCP Expansion**: Tools are deferred (`custom_local_mcp__dev[-_]turbo*:dev_*`, `custom_local_mcp__ops[-_]bridge*:ops_*`). Check `<available_deferred_tools>` ONCE on Turn 1 and expand ONLY what the task needs:
  - **Tier 1 — Core 6 (Default code/refactor/debug)**: `dev_batch_search`, `dev_domain_pack`, `dev_pack_slices` (`outline_only=True` or **1-turn symbol slices** `'path/file.py:SymbolName'`), `dev_ast_patch`, `dev_run_checks`, `dev_fast_verify`
  - **Tier 2 — Task Add-Ons (Same Turn-1 call if listed & needed)**: `dev_plan_pack` (`/plan`), `dev_audit_pack`, `dev_debt_scan`, `dev_inline_shards` (`review` & Wave-1 `mode="worker"`/`focus_symbols`; if absent from cached schema, run `$DEVKIT/engine/dev_turbo.py inline-shards` via `dev_run_checks`), `dev_swarm_board`, `dev_snapshot_pack`, `dev_apply_patch`, `dev_task_tick`.
  - **Ops-Bridge (`ops_*`, ONLY when DB/HTTP/Docker/SSH/script is needed)**: batch-expand `ops_policy_status`, `ops_db_query`/`ops_http_request` (`save_to` -> `AsUri`), `ops_db_schema`, `ops_http_download`, `ops_service_probe`, `ops_docker_inspect`, `ops_net_exec`, `ops_python_run` (+ `ops_db_write_local`/`ops_ssh_readonly`). Use `ops_python_run` instead of Cloud `execute_bash` or `client:run_command(RequiresNetworkAccess=True)`.
  - **Missing `@dev-turbo` Fast Fallback (CRITICAL)**: If `dev_*` is absent from `<available_deferred_tools>`, **NEVER degrade into serial `client:view_file` pagination**. Switch on Turn 1 to the **Single-Command Batch CLI Fast Path** (§2.2 & §2.4) and add a 1-line `@dev-turbo` reminder in your final reply.
- **Devkit Root**: `DEVKIT="${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}"` (fallback `<repo_root>/packages/gemini-desktop-devkit`). Resident scripts: `$DEVKIT/skills/gemini-workspace/scripts/{verify_seams_and_gates.py,_ast_probes.py,_cache_store.py,md_to_canvas_html.py}` and `$DEVKIT/engine/dev_turbo.py`.
- **Mac Parent vs Cloud Subagent Plane**: Parent NEVER calls Cloud `execute_bash` (popups) or Cloud `write_to_file` (freezes Overview UI); prefer `dev_*` MCP, fallback to `client:run_command` (`RequiresNetworkAccess: false`), and update Mac `artifacts/planner/task.md` via `dev_task_tick` or `client:write_to_file(..., IsArtifact=true, Overwrite=true)`. Cloud subagents (`invoke_subagent`) run `execute_bash` freely inside `/working_dir/`.

## 2. Turn-1 Skill Freeze, 1-Turn Symbol Slicing & Anti-Pagination Batch Ops
1. **Turn-1 Skill Freeze (Protect Prefix KV-Cache)**: Load all skills needed for the task in **Turn 1**; avoid mid-session `lookup_skills` after context grows.
2. **Hard Read Budget (`<= 2` Read Turns) & 1-Turn Symbol Slicing**:
   - **NEVER** paginate through `> 250`-line files via repeated `client:view_file` across 5+ turns (max 2 `view_file` calls per file). Keep each MCP call `< 10s`.
   - **With `dev-turbo`**: Use `dev_batch_search` (1 call multi-query), `dev_pack_slices(slices=["path/file.py:func_or_method", "path/file.ts:10-90"])` (**1-turn AST/brace symbol slicing** without prior outline turns or mid-function cutoffs), and `dev_domain_pack`.
   - **Without `dev-turbo`**: Run **1** offline `client:run_command` (`git grep -n` + inline `python3` printing matched lines, symbol outlines, and `<= 120L` slices across all candidate files in one shot). Never run root-level `client:grep_search`.
3. **Local Skill Discovery**: Run `dev_turbo.py skills <keyword>` and read ONLY 1–2 matched repo `SKILL.md` files.
4. **1-Turn Batched Edit+Verify & Incremental `tsc`**:
   - **With `dev-turbo`**: Combine edits into 1 `dev_ast_patch(edits=..., best_effort=True, run_verify=True, verify_pytest=..., verify_seams=True)` (runs `pytest` + `seams` concurrently in 1 turn; skip redundant `dev_fast_verify` when `verify.ok == True`).
   - **Without `dev-turbo`**: Emit parallel `client:multi_replace_file_content` / `client:replace_file_content` in **1 turn** (`<= 3` files) or 1 Python batch patcher (`>= 4` files), followed by **1** chained `client:run_command` for syntax + tests + seams.
   - **Incremental `tsc`**: Run `npx tsc --noEmit --incremental --tsBuildInfoFile /tmp/devkit-tsc.tsbuildinfo` (~3–8s vs 40+s) via `dev_run_checks`. Keep modified files `<= 1,000` lines; never wrap local shell calls in `timeout`.
5. **Offline Static HTML Preview**: Convert via `python3 "$DEVKIT/skills/gemini-workspace/scripts/md_to_canvas_html.py" <file.md> --out "$GEMINI_WORKSPACE_DIR/<name>.html"`. Return `[<name>.html](file:///...)` by default; bridge via `AsUri=true` -> `materialize_contrib` -> `google:show_file` ONLY when right-side Canvas is explicitly requested. NEVER call non-existent `render_artifact`. Use `git --no-pager -c core.quotepath=false diff --no-ext-diff`.
6. **GeminiShell Progress Board Contract (Wave-Boundary Co-Emission)**:
   - Sync `<repo>/.agent/swarm/board.json` + Mac `artifacts/planner/task.md` **in parallel** with substantive calls at Wave boundaries & Subagent dispatch/completion via `dev_task_tick` / `dev_swarm_board` or Mac `client:write_to_file(..., IsArtifact=true, Overwrite=true)`: heading `## Wave X — ...` / `## Phase X — ...`; schema `{"wave": "...", "checklist": [{"state": "todo|doing|done", "text": "..."}], "agents": [{"role": "@lead|...", "status": "running|done|blocked|queued", "detail": "..."}]}` (explicitly naming Subagents like `Delta Code Reviewer` in `detail` and keeping `已完成`/`done`/`通过` on completed `task.md` lines).
