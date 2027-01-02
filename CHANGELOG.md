# Changelog (`gemini-desktop-devkit`)

All notable changes to `gemini-desktop-devkit` are documented in this file.

## [2.4.5] - 2027-01-02

### Added & Improved — 1-Turn Symbol Slicing, GeminiShell Board Sync, Concurrent Verify & Anti-Truncation MCP Descriptions
- **1-Turn AST/Brace Symbol Slicing (`engine/patch_engine.py`, `engine/dev_turbo.py`, `engine/dev_turbo_mcp.py`)**:
  - Upgraded `dev_pack_slices` (`format_file_slice_specs` + `resolve_symbol_line_range`) so `slices=["path/file.py:SymbolName", "path/file.ts:applySettings"]` resolves complete Python (`ast`) and TS/JS/Swift/Rust/Go/C brace-delimited symbol bodies in 1 turn without prior outline turns or mid-function cutoffs.
- **GeminiShell Progress Board Contract (`engine/dev_turbo_v2.py`, `engine/dev_turbo_mcp.py`, `gemini-workspace`, `gemini-swarm`)**:
  - `dev_swarm_board` and single-agent `dev_task_tick` now automatically emit GeminiShell-compliant `<repo>/.agent/swarm/board.json` (`wave`, `checklist: todo|doing|done`, `agents: running|done|blocked|queued`) alongside `## Wave X — ...` `artifacts/planner/task.md` updates.
- **Concurrent Verify & Smart Failure Truncation (`engine/dev_turbo_mcp.py`, `engine/dev_turbo.py`)**:
  - `dev_ast_patch(run_verify=True, verify_seams=True)` and `dev_fast_verify(include_seams=True)` now run `run_verify` and `run_seam_verify` concurrently via a 2-worker `ThreadPoolExecutor`.
  - `run_verify` compacts passing lanes to `<= 240`-char tail summaries while preserving head+tail (`1120 + 2000` chars) on failing lanes.
- **Anti-Truncation MCP Descriptions & Regression Gate (`dev_turbo_mcp.py`, `ops_bridge_mcp.py`, `tests/test_skill_invariants.py`)**:
  - Removed mid-sentence periods from all 29 `@mcp.tool(description=...)` strings so `Gemini.app`'s deferred-tool catalog never truncates descriptions early, enforced by `test_mcp_tool_descriptions_never_contain_mid_sentence_period_truncation`.
- **Anti-Pagination Fast Fallback & Full-Width Static HTML (`skills/gemini-{workspace,code,plan,review,swarm}/SKILL.md`, `md_to_canvas_html.py`)**:
  - Added hard `<= 2` read-turn budget, 1-command local CLI batch slicing fallback when `@dev-turbo` is unmounted, `<= 5`-file stay-in-Self fast loop, and `gemini-plan` 1-call `dev_run_checks` preflight + HTML preview.
  - Defaulted `md_to_canvas_html.py` to clean full-width single-column output (`show_toc=False`) with opt-in `--with-toc` / `--no-toc`.
- **Docs & README Refresh**: Refreshed `README.md` with the full v2.4.5 capability matrix, 9-skill routing table, and 4-MCP quick-start (including `ops-bridge` 11 tools + `.gemini-ops-policy.json`).

## [2.4.4] - 2026-12-31

### Added — `ops-bridge` 11-Tool Zero-Popup Ops & Network MCP (`mcp-servers/ops-bridge/`)
- **Policy-Gated Ops & Network MCP Server (`mcp-servers/ops-bridge/`)**:
  - Added 11-tool `ops-bridge` MCP (`ops_policy_status`, `ops_db_query`, `ops_db_schema`, `ops_db_write_local`, `ops_http_request`, `ops_http_download`, `ops_ssh_readonly`, `ops_docker_inspect`, `ops_service_probe`, `ops_net_exec`, `ops_python_run`) with declarative `.gemini-ops-policy.json` allowlists, secret vault/redaction, and JSONL audit logging.
  - Added fail-closed `POLICY_ERROR` gating across all 10 execution tools whenever policy JSON fails to parse or validate.
  - Added PG read-only connection pooling with 1× stale-socket auto-reconnect, `SAVEPOINT sp_alembic` privilege isolation in `ops_db_schema`, `force_refresh` + automatic schema cache invalidation on local DB writes and `alembic` migrations, and optional `save_to` spill-to-workspace for large `ops_db_query` / `ops_http_request` payloads.
  - Added `examples/ops-policy.example.json`, `docs/ops-bridge-mcp-blueprint.{md,html}`, and `tests/test_ops_bridge_mcp.py`.
- **Launcher Hardening & Skill Budget Alignment**:
  - Added `SAFE_HOME` fallback and boot diagnostics to `engine/run_dev_turbo_mcp.sh` and `mcp-servers/ops-bridge/run_ops_bridge_mcp.sh` for GUI hosts launching with empty `HOME`.
  - Integrated `ops-bridge` Turn-1 expansion and `save_to` spill guidance into `skills/gemini-workspace/SKILL.md` while maintaining `< 6,500 B` size budget and `dev-turbo/dev_turbo` compatibility.

### Improved — Dual-Plane (Cloud VM ↔ Mac) Execution Speed, Patch Safety & Snapshot Parity
- **True In-Process Skill Execution (`engine/turbo_batch.py` + 4 skill scripts)**:
  - Unified `main(argv: list[str] | None = None)` across `design_preflight.py`, `freeze_signatures.py`, `pack_repo_snapshot.py`, and `verify_seams_and_gates.py`, removing the dead `inspect.signature` subprocess fallback (warm in-process calls drop to `< 1 ms`).
- **9× Faster Explicit Sharding & Robust Diff Parsing (`pack_inline_review_shards.py`, `engine/inline_shards.py`)**:
  - Scoped `git diff` with `-- <pathspec>` for `<= 40` explicit files (1-file latency drops from ~231 ms to ~25 ms), fixed quoted/space and ` b/` filename diff splitting, and emitted per-file 12-char `file_hashes` in `mode="worker"`.
- **Resilient Patch & AST Merge Engine (`engine/patch_engine.py`, `dev_turbo_v2.py`, `dev_turbo_mcp.py`)**:
  - Added `partial_ok: bool = False` Partial Quorum conflict isolation to `dev_apply_patch`, shared `normalize_rel_path()` (`./` parity across `dev_apply_patch` & `dev_ast_patch`), optional `expected_sha256` optimistic lock (enforced strictly on whole-file `content` overwrites), native byte-level CRLF preservation, `.json`/`.toml` pre-write syntax checks, and `allowed_files`-gated `"delete": true`.
- **Cloud-Testable Snapshot & Frontend Closure (`pack_repo_snapshot.py`, `worker-prompt-template.md`)**:
  - Added 1-hop TypeScript/React (`./`, `../`, `@/`) import closure, embedded `.snapshot_meta/callee_bodies_2hop.md` into `tar.gz`, added `diff_truncated` + 512 KB truncation marker, and auto-bundled executable `.snapshot_meta/bootstrap.sh` (auto `git init` + 0.2s `pytest`/`node` probe) for dual-plane verification split.
- **Verification**: 109/109 tests passing, 0 `ruff` `F401/F821/F841` errors, 0 debt findings, all 9 `SKILL.md < 6,500 B` & all `.py <= 1,000 L`, 18-tool `dev-turbo` + 11-tool `ops-bridge` zero-popup handshakes green.

## [2.4.3] - 2026-12-28

### Security & Architecture Hardening — 12-Item Red-Team Remediation
- **Strict Repo Containment, Symlink & Git Ref Injection Guards (`pack_inline_review_shards.py`, `dev_turbo.py`, `pack_repo_snapshot.py`)**:
  - Added `_resolve_in_repo` & `_safe_in_repo` enforcing `resolved.is_relative_to(repo_root)` across diff/audit/worker sharding, `dev_design_pack`, and `dev_pack_slices` (blocking `..` traversal and escaping symlinks), replaced destructive `lstrip("./")` with `removeprefix("./")` to preserve `.github/` dotfiles, filtered `.env`/private-key secrets, and validated `base` refs against `-` git flag injection (`INVALID_GIT_BASE`).
- **Owned-Files Enforcement on `dev_ast_patch` (`patch_engine.py`, `dev_turbo_mcp.py`, `gemini-swarm`)**:
  - Added `allowed_files` whitelist enforcement (`[OUT_OF_OWNED_SCOPE]`) to `apply_ast_or_hunk_specs` and `dev_ast_patch` MCP, closing the Mode-B Wave-1 parallel worker write-scope boundary.
- **Wave-1 Worker New-File Support, Dynamic Fences & Accurate Review Sharding (`pack_inline_review_shards.py`, `engine/inline_shards.py`, `gemini-review`)**:
  - `mode="worker"` now fails closed on empty `files` (`WORKER_FILES_REQUIRED`), supports creating non-existent in-repo files (`NEW OWNED FILE`), and uses collision-safe dynamic backtick fences (`_dynamic_fence`).
  - Split explicit `mode="diff"` vs `mode="audit"` in `gemini-review/SKILL.md`, prioritized uncommitted directory diffs before `audit` fallback, propagated 220-line truncation & `omitted_files` metadata accurately, balanced spillover using `est_diff_budget`, cleaned stale shard files, and isolated engine loading via `engine/inline_shards.py` + `dev_turbo.py inline-shards` CLI (zero `sys.path` mutation).
- **`tokenize.COMMENT` Debt Scanner & `< 6.5 KB` Skill Budget (`dev_turbo.py`, `gemini-workspace/SKILL.md`)**:
  - Switched Python debt scanning to stdlib `tokenize.COMMENT` (eliminating string-literal false positives on unit test fixtures so `dev_turbo.py debt --strict` passes on self) and trimmed `gemini-workspace/SKILL.md` under `6,300 B`.

## [2.4.2] - 2026-12-28

### Added — Self-Contained Bundled MCP Suite (`mcp-servers/`) & Complete New-User MCP Deployment Guide
- **Bundled Portable MCP Servers (`mcp-servers/`)**:
  - **`mcp-servers/dev-turbo/`**: Unified launcher forwarding to `engine/run_dev_turbo_mcp.sh` (SSOT for the 18-tool zero-popup `dev_turbo_mcp.py` engine).
  - **`mcp-servers/agy-fast/`**: Vendored zero-dependency Node ESM bundle (`dist/mcp-server.mjs`, MIT v0.3.4) + adaptive `run_agy_fast_mcp.sh` launcher (`Node >= 20`, zero `node_modules`).
  - **`mcp-servers/ast-grep-mcp/`**: Vendored `main.py` (MIT, compatible with both `mcp` SDK v2 `MCPServer` and v1 `FastMCP`) + adaptive `run_ast_grep_mcp.sh` launcher.
  - Added `mcp-servers/README.md` with copy-pasteable registration commands for `Gemini.app`.
- **Auto-Detection & Bootstrap Parity (`installer/env_detector.py`, `installer/gemini_devkit_setup.py`, `pyproject.toml`)**:
  - `env_detector` now discovers bundled `mcp-servers/agy-fast/dist/mcp-server.mjs` and `mcp-servers/ast-grep-mcp/main.py` automatically on fresh machines without external clones.
  - `bootstrap` and `pyproject.toml` now include `pyyaml>=6.0.0` so a single venv powers both `dev-turbo` and `ast-grep-mcp`.
- **Docs Refresh (`README.md`, `docs/mcp-configuration-guide.md`)**:
  - Updated all tool tables from legacy 13/17 counts to the full **18-tool `dev-turbo` matrix** + complete 3-step new-user MCP deployment guide (direct copy-paste / interactive clipboard wizard / CUA auto-install).

## [2.4.1] - 2026-12-28

### Added & Fixed — Wave-1 Zero-`materialize_contrib` Parallel Worker Micro-Shards, Clean-Commit / `--audit <dir>` Auto-Fallback & Fail-Closed Empty Guard
- **Wave-1 Parallel Coding Without `materialize_contrib` or `stage_for_device` (`dev_inline_shards(mode="worker")`)**:
  - Upgraded `skills/gemini-review/scripts/pack_inline_review_shards.py`, `engine/turbo_batch.py`, and `dev_inline_shards` MCP with `mode="worker"` (`--mode worker`): bin-packs strictly disjoint `Owned Files` into 1–3 `<= 26 KB` UTF-8 worker micro-shards (`@worker-1..3`) containing complete untouched source + locked contracts excerpt, returning clean `overflow_files` (for Wave 1b) and `oversized_files` (for local sliced `dev_ast_patch`).
  - Embedded the zero-bridge **JSON `dev_ast_patch` Return Protocol** (`[{"path": ..., "hunks": [{"old": ..., "new": ...}]}]`) in every inline worker shard and updated `gemini-swarm/SKILL.md` + `worker-prompt-template.md`, eliminating Wave-1 `contrib://` unpack `FAST_FAIL` fallbacks to serial local coding.
- **Zero-Waste Clean-Commit & `--audit <dir>` Sharding + Fail-Closed Empty Guard (`dev_inline_shards(mode="auto"|"diff"|"audit")`)**:
  - On a clean post-commit working tree (`base="HEAD"`, 0 uncommitted changes), automatically falls back to `HEAD~1..HEAD` (`fallback_reason: "clean_worktree_used_last_commit"`) instead of wasting 30–45s dispatching 3 empty subagents.
  - Passing directory paths (`--audit <dir>`) or committed non-diff files automatically switches to `audit` numbered source-sampling mode across `@rev-seams`, `@rev-security`, and `@rev-tests`.
  - Added a strict fail-closed `EMPTY_REVIEW_BUNDLE` guard: returns `ok: False, shards: []` whenever zero diffs/files match, making empty subagent fan-out structurally impossible.
- **MCP Catalog & Alias Hygiene**: Updated `config/mcp-catalog.template.json` & `pyproject.toml` to 18 tools (`dev_inline_shards`), added `dev-turbo` <-> `dev_turbo` alias parity in `installer/mcp_renderer.py`, and added live `Gemini.app` skill-sync + MCP activation workflow.

## [2.4.0] - 2026-12-28

### Added & Fixed — Turn-1 `<= 26 KB` Inline Review Shards (`dev_inline_shards` 18th MCP Tool), Overlapped Parallel Review & Mac `client:write_to_file` Overview Sync
- **1-Second Deterministic `<= 26 KB` Inline Shard Packer (`skills/gemini-review/scripts/pack_inline_review_shards.py` + `dev_inline_shards` MCP #18)**:
  - Eliminates ad-hoc Python trial-and-error against the 28 KB inline prompt cap when `generalist` Cloud subagents lack `materialize_contrib`.
  - Produces 1–3 strictly UTF-8-bounded `<= 26 KB` `--unified=3` review bundles (`@rev-seams`, `@rev-security`, `@rev-tests`) with a byte-identical `[SHARED_REVIEW_BUNDLE]` prefix for sibling KV-Cache hits (sharing the entire diff when `<= 26 KB`, or routing + balancing across tracks when larger) and `UNEXPANDED_ENV_VAR` path safety.
- **Overlapped Turn 1–2 Parallel Execution (`gemini-review` & `gemini-swarm`)**:
  - Flipped the slow serial pre-work order so the parent dispatches 1–3 cold-start Cloud subagents FIRST in Turn 1–2 (`< 1s` sharding, ~20s Cloud turnaround) and overlaps local `dev_fast_verify(include_seams=True)` + `pytest` / incremental `tsc` during the Cloud wait window.
- **Fixed Dual-Plane `task.md` Freeze (`client:write_to_file` vs Cloud `write_to_file`) & CLI Path Pinning (`dev_turbo_v2.py` + `gemini-workspace`/`gemini-code`/`gemini-review`/`gemini-swarm`)**:
  - Explicitly banned unprefixed Cloud `write_to_file` for `artifacts/planner/task.md` (which wrote into the isolated Linux VM while Mac UI `Overview -> Progress` stayed frozen) and mandated Mac-local `client:write_to_file` + per-wave updates; pinned the CLI swarm-board fallback to `$DEVKIT/engine/dev_turbo.py swarm-board` (never guessed `swarm_board.py`).
- **Turn-1 Scope Escalation Gate & Anti-Compaction Hygiene (`gemini-code` & `gemini-workspace`)**:
  - Added a hard Turn-1 scope gate in `gemini-code` (`> 15` files, `>= 3` stack tiers, or `>= 10` cross-layer review fixes -> immediately escalate to `gemini-swarm`), `<= 150`-line `dev_pack_slices` anti-compaction guidance, and `git grep` fallback (avoiding 25s `client:grep_search` stalls on `__pycache__`).
- **Installer Upgrade**: Upgraded `gemini_devkit_setup.py verify` handshake assertion to `>= 18` zero-popup tools including `dev_inline_shards`.

## [2.3.8] - 2026-12-28

### Fixed — Universal MCP `$VAR` Path Guard, Role-Locked Ship Verdict, Queued Close Gate & Zero-Lint Cleanup
- **Shared `resolve_mcp_path()` Across All MCP Path Inputs (`engine/dev_turbo_v2.py`, `dev_turbo_mcp.py`, `turbo_batch.py`)**:
  - Wired `resolve_mcp_path` into all 5 remaining MCP path entrypoints (`sync_task` before `mkdir`, `apply_unified_patch` patch paths, `dev_task_tick` `task_file`, `_resolve_repo` `repo_dir`, and `dev_run_checks` `cwd`), deduplicating the regex guard in `turbo_batch.py`.
- **Fail-Closed Swarm State Machine (`engine/dev_turbo_v2.py`)**:
  - `action="upsert"` now enforces `VERDICT_ROLE_FORBIDDEN` so ONLY `role="reviewer"` can record `verdict`/`verify_round`/`must_fix_count` (blocking `@lead`/`@worker-*` self-certification).
  - `action="close"` now includes `"queued"` in the `ACTIVE_OR_FAILED_AGENTS_BLOCKED` check so registered-but-unrun agents cannot be silently skipped.
- **Installer 17-Tool Verification & Incremental `tsc` (`installer/gemini_devkit_setup.py`)**:
  - Upgraded `_verify_mcp_stdio_handshake` from `>= 13` to `>= 17` tools (requiring `dev_ast_patch`, `dev_fast_verify`, `dev_batch_search`, `dev_run_checks`, `dev_plan_pack`, `dev_snapshot_pack`), updated CLI help text, and switched `cmd_init_config`'s generated `tsc` lane to `--incremental --tsBuildInfoFile /tmp/devkit-tsc.tsbuildinfo`.
- **Lean & Gate Hygiene**: Updated `dev_turbo_mcp.py` top docstring to all 17 tools, deleted 0-caller `_wave_order_index`, cleared all 13 `ruff` `F401`/`F841` unused imports/variables across the entire package, and split Swarm Board tests into `tests/test_swarm_board.py` so every `.py` file (including tests) stays strictly `<= 1,000` lines.

## [2.3.7] - 2026-12-28

### Added & Fixed — Dual-Plane In-Place Multi-File Skill Storage Sync Protocol & `bootstrap_prompt.md` Fix
- **Fixed Dual-Plane `skill_dir` Path Trap in `bootstrap_prompt.md` (`installer/skill_packager.py`)**:
  - Previously, `bootstrap_prompt.md` instructed the agent to pass Mac local `/Users/...` directories directly to `skills:save_skill` / `skills:update_skill` (`skill_dir`), which fails because `skill_dir` resolves on the Cloud VM workspace filesystem and server guardrails require loading `skill-creator` / `skill-updater` first.
  - Upgraded `package_skills()` to emit the complete 5-step dual-plane protocol (`lookup_skills` authoring gate -> `client:view_file` -> Cloud `write_to_file` / `materialize_contrib` into `<cloud_workspace>/skills/<name>/` with zero Cloud `execute_bash` popups -> `skills:save_skill` / `skills:update_skill(skill_dir=...)` -> `lookup_skills` + `get_skill_resources` verification) along with every multi-file skill's exact bundled relative file list.
- **Documented Zero-UI In-Place Lossless Skill Replacement & Addition Across Package Docs (`README.md`, `docs/skills-reference.md`, `docs/cua-automation-guide.md`, `installer/mcp_renderer.py`)**:
  - Documented why in-chat CUA self-control of `Gemini.app` (`com.google.GeminiMacOS`) hits `SECURITY_BLOCKED` and why manual UI `.zip` upload rejects existing names (`已存在 / already exists`) unless deleted first, establishing the built-in skill storage API (`skills:update_skill` / `skills:save_skill`) as the recommended zero-UI in-place multi-file upgrade & new-skill registration channel, and synced stale roster/threshold tables in `docs/skills-reference.md`.

### Fixed — Full `/ponytail-review` Remediation (7 Findings: `$VAR` MCP Guard, Fail-Closed Close Gate, Template & Routing Parity)
- **Unexpanded `$VAR` / `${VAR}` Path Guard (`engine/dev_turbo_v2.py`, `dev_turbo_mcp.py`, `turbo_batch.py`, `gemini-swarm`/`gemini-review` SKILLs)**:
  - MCP JSON args are never shell-expanded; passing literal `"$GEMINI_WORKSPACE_DIR"` previously created a literal `./$GEMINI_WORKSPACE_DIR/` folder inside the repo/CWD. Added `UNEXPANDED_ENV_VAR` fail-closed validation across `update_swarm_board`, `build_plan_preflight_pack`, and `run_snapshot_pack`, and replaced `"$GEMINI_WORKSPACE_DIR"` with `<abs_workspace_dir>` in MCP examples.
- **Fail-Closed `dev_swarm_board(action="close")` Ship Gate (`engine/dev_turbo_v2.py`)**:
  - Closing now machine-blocks both when any agent is still `running`/`rework`/`stalled`/`failed`/`blocked` (`ACTIVE_OR_FAILED_AGENTS_BLOCKED`) and when workers/reviewers ran without a `@reviewer` `verdict="ship"` (`VERIFIER_NOT_SHIPPED`), keeping `force_close=True` as explicit override.
- **Template Parity (`skills/gemini-swarm/references/worker-prompt-template.md`)**:
  - Removed the stale v2.3.2 contradiction (`NEVER paste 12 KB...`) and aligned Templates 3, 4, and 4B with the `<= 28 KB` byte-identical inline `[SHARED_BUNDLE]` (`--unified=3`) fast-path when `materialize_contrib` is unavailable.
- **Workflow Tier Routing & Setup Scaffold Alignment (`workflow_runner.py`, `gemini-workflow/SKILL.md`, `installer/gemini_devkit_setup.py`)**:
  - Fixed `workflow_runner.py` to count top-level stack tiers (`parts[0]`) instead of `parts[:3]` (stopping false Swarm escalation on 6-file `backend/app/{models,services,routers}` changes), and updated `DEFAULT_WORKFLOW_TEMPLATE` to `v2.3` / `17-Tool` / `<= 15` threshold.
- **Lean Cleanup**: Deleted 0-caller dead helper `format_inline_agents` from `engine/swarm_board_html.py`, updated `gemini-review` Mode 4 to list `dev_debt_scan` MCP first, and deduplicated HTML preview boilerplate in `gemini-frontend` & `gemini-research`.

## [2.3.6] - 2026-12-28

### Added — `<= 28 KB` Inline Bundle Fast-Path (`--unified=3`) for Cloud Subagents Without `materialize_contrib`
- **`gemini-swarm` & `gemini-review` Fast-Path Inline Bundle (`skills/gemini-swarm/SKILL.md` + `skills/gemini-review/SKILL.md`)**:
  - Formalized the `<= 28 KB` byte-identical inline `[SHARED_BUNDLE]` / `[SHARED_REVIEW_BUNDLE]` fast-path for `generalist` Cloud subagents (especially Wave-3 `@reviewer` & `@tester` or small shards) when `materialize_contrib` is unavailable — eliminating `contrib://` unpack retries and cutting Wave-3 dual red-team turnaround to `< 25s` / `<= 8` steps.
  - Upgraded inline diff context from `--unified=1` to `--unified=3` so cold-start `@reviewer` retains function/lock context without false negatives, while keeping `gemini-swarm/SKILL.md` strictly under the `< 6,500 B` KV-cache budget.

## [2.3.5] - 2026-12-28

### Changed — Native Right-Side `Overview -> Progress` Per-Agent Flat Checklist (No Standalone HTML by Default)
- **Flat 1-Level Per-Agent Rows in `task.md` (`engine/swarm_board_html.py` + `dev_turbo_v2.py`)**:
  - Empirical verification in `Gemini.app` confirmed that right-side `Overview -> Progress` parses ONLY top-level `- [x]`/`- [/]`/`- [ ]` items in `artifacts/planner/task.md` (hiding nested sub-bullets and aggressively summarizing verbose 90-char lines).
  - Rebuilt `_render_swarm_task_block` & `build_overview_steps` to emit **short, flat, zero-nesting, zero-backtick per-agent top-level rows** (`W0.5 @lead Contract & Snapshot`, `W1 @worker-be done`, `W1 @worker-fe STALLED -> fallback_local_lead`, `W2 @lead Merge & Local Gates`, `W3 @tester done`, `W3 @reviewer R1:SHIP`), surfacing every active agent and verdict directly in `Overview -> Progress`.
- **No Standalone `BOARD.html` Noise by Default (`dev_turbo_v2.py` + `dev_turbo_mcp.py` + `skills/gemini-swarm/SKILL.md`)**:
  - Set `render_html=False` by default on `dev_swarm_board` / `update_swarm_board` (opt-in via `render_html=True` / `--html` only if the user explicitly asks for an offline HTML report), keeping Swarm progress focused natively inside Gemini.app's right-side `Overview`.

## [2.3.4] - 2026-12-28

### Added — Dedicated Visual Swarm Dashboard (`BOARD.html`) & Inline `@agent(state)` Overview Progress
- **Dedicated Zero-JS Swarm Dashboard (`engine/swarm_board_html.py`)**:
  - Replaced the generic Markdown document view (`md_to_canvas_html.py` with `Markdown 架构文档` header & empty left TOC) for `BOARD.html` with a purpose-built, 100% offline, zero-`<script>`, HTML-escaped Mission-Control Dashboard featuring:
    - Live status & Verifier Gate verdict header (`ACTIVE` / `CLOSED` / `STALLED` / `HOLD`, `Round N · SHIP/HOLD`)
    - 4-Stage Horizontal Wave Pipeline Stepper (`Wave 0.5 -> Wave 1 -> Wave 2 -> Wave 3`)
    - 4 KPI Summary Tiles (Agents Completed + progress bar, Watchdog & Active, Verifier Gate, Elapsed Duration)
    - Wave-grouped visual Agent Cards (`@agent` name, color-coded role badge, state pill, retries, elapsed duration, owned file chips, patch artifact, notes) + Watchdog stall banner
    - Styled vertical Milestone Timeline with color-coded event dots and highlighted `@agent` / `SHIP` / `HOLD` badges.
- **Inline `@agent(state)` on Flat Top-Level Overview Steps (`dev_turbo_v2.py` + `skills/gemini-swarm/SKILL.md`)**:
  - Added `overview_steps` (4 flat top-level wave steps embedding inline `@agent(state)` and `[R1:SHIP/HOLD]`) to `dev_swarm_board` responses and appended inline agent tags to top-level Wave 1 / Wave 3 lines in `sidebar_markdown`, so Gemini.app's flat right-side `Overview -> Progress` panel displays exact agent names and states instead of dropping nested sub-bullets or paraphrasing into generic summaries.
- **SQLite WAL Startup Lock Hardening (`skills/gemini-workspace/scripts/_cache_store.py`)**:
  - Moved `PRAGMA busy_timeout=5000` ahead of `PRAGMA journal_mode=WAL` with 4-attempt short backoff on `OperationalError`, eliminating rare concurrent cold-start lock races.

## [2.3.3] - 2026-12-28

### Fixed — Live Right-Side `Gemini.app` Overview Progress Sync (`workspace_dir` + Mandatory 2-Step Sidebar Write)
- **Persistent MCP `workspace_dir` Support & Explicit Sync Prompting (`engine/dev_turbo_v2.py` + `dev_turbo_mcp.py`)**:
  - Added `workspace_dir` to `update_swarm_board` / `dev_swarm_board` (and CLI `--workspace-dir`) so persistent MCP servers running without per-chat `GEMINI_WORKSPACE_DIR` env vars resolve `<workspace_dir>/artifacts/swarm` and `<workspace_dir>/artifacts/planner/task.md` cleanly instead of silently falling back to `/tmp` with `progress_synced: false`.
  - Every `dev_swarm_board` response now returns `overview_sync_required: true` + `overview_sync_hint`, reminding the model even after context compaction that local disk writes alone do NOT refresh `Gemini.app`'s right-side UI and `sidebar_markdown` must be merged into Gemini.app's sidebar `task.md`.
- **Mandatory 2-Step Overview Sync in `skills/gemini-swarm/SKILL.md`**:
  - Replaced abstract mirroring wording with an explicit 2-step rule binding all 5 state transitions (Wave 0.5 init, Wave 1 dispatch/worker done/stall, Wave 2 merge, Wave 3 Round 1/2 verdict, and close) to `dev_swarm_board` -> immediate sidebar `task.md` merge.

## [2.3.2] - 2026-12-28

### Added — Verifier Rework & Cold-Start Delta Re-Verify Loop + Machine-Enforced Ship Gate
- **Verifier Round Tracking & Fail-Closed Ship Gate (`engine/dev_turbo_v2.py` + `dev_turbo_mcp.py`)**:
  - Added `verify_round`, `verdict` (`pending` / `hold` / `ship`), `must_fix_count`, and `force_close` to `update_swarm_board` / `dev_swarm_board` (and CLI `--verify-round` / `--verdict` / `--must-fix` / `--force-close`).
  - `action="close"` now **machine-blocks** closing (`VERIFIER_HOLD_BLOCKED`) whenever the latest Verifier verdict is `hold` or `must_fix_count > 0`, returning `verifier_next_action` (`rework_then_delta_reverify` in Round 1, or `escalate_to_user` once `verify_round >= 2` to prevent infinite rework loops).
  - Live right-side `Overview -> Progress` (`task.md`) and `BOARD.md` now display `[Round 1: HOLD, K Must fix]` -> `[Round 2: SHIP]` inline on Wave 3.
- **Wave-to-Wave Fast Gate & Template 4B Cold-Start Delta Re-Verify (`skills/gemini-swarm/`)**:
  - Added `< 3s` local Wave-to-Wave gate (`dev_fast_verify(include_seams=True) + dev_audit_pack`) between `Wave 1a -> 1b` micro-waves before launching downstream workers.
  - Added **Template 4B (`@reviewer` Cold-Start Delta Re-Verify, `<= 8` steps)** in `worker-prompt-template.md` and mandated an explicit Round 1 -> Rework -> Cold-Start Round 2 Delta Re-Verify loop (max 2 rounds, banning `@lead` from self-certifying `Ship`).

## [2.3.1] - 2026-12-28

### Fixed & Refined — `retriever:expand_tools` Deferred MCP Discovery, Ghost Tool Cleanup, Incremental `tsc` & Safe Deduplication
- **Turn-1 & Post-Compaction Deferred MCP Expansion (`gemini-workspace` + `code` / `plan` / `swarm` / `review` / `workflow`)**:
  - Embedded a compaction-proof permanent reminder in `gemini-workspace` `description` (`<= 500` chars) and Section 1 to batch-expand `custom_local_mcp__dev[-_]turbo*:dev_*` (compatible with both `dev-turbo` and `dev_turbo` server names) ONCE via `retriever:expand_tools` on Turn 1 or after compaction (core 6-pack + scenario add-ons), preventing fallback to raw `client:run_command` while protecting Prefix KV-Cache.
  - Added 1-line expansion prerequisites across paired engineering skills.
- **Eliminated Ghost Tool `render_artifact` & Completed MCP-First Rollout (`all 9 skills`)**:
  - Removed all active `-> render_artifact` calls across 6 skills, standardizing on clickable local `[<name>.html](file:///...)` links by default, and using `client:view_file(AsUri=true)` -> `materialize_contrib` -> `google:show_file` ONLY when right-side Canvas display is explicitly requested and `google:show_file` exists in active tools.
  - Switched remaining CLI calls in `gemini-multimodal`, `gemini-research`, and `gemini-workflow` to MCP-first (`dev_batch_search`, `dev_domain_pack`, `dev_snapshot_pack`).
- **Incremental `tsc` Everywhere & 3-Tier Review Gating (`gemini-workspace`, `gemini-code`, `config/devkit.config.example.json`)**:
  - Sunk incremental `npx tsc --noEmit --incremental --tsBuildInfoFile /tmp/devkit-tsc.tsbuildinfo` via `dev_run_checks` into `gemini-workspace`, `gemini-code`, and the default `devkit.config.example.json` `verify_lanes.tsc` (eliminating 40+s full compile background polling).
  - Refined `gemini-code` review tiers: `6–10` pure same-layer mechanical refactor/split files (zero auth/DB/cross-layer contract edits) pass via local `dev_fast_verify(include_seams=True) + dev_audit_pack`, while `> 10` files, cross-layer contract edits, or any `--strict` change strictly enforce cold-start Cloud `gemini-review` (`Must fix == 0`).
- **Boundary-Aware Safe Deduplication & Doc Hygiene**:
  - Kept all 9 orthogonal skills intact (preserving standalone self-containment in `gemini-frontend`, `gemini-multimodal`, and `gemini-research`), deduplicated repeated `DEVKIT` lookup & HTML preview prose across repo-paired skills, and aligned stale `12/13工具` counts in `README.md` to `17 工具`.

## [2.3.0] - 2026-12-27

### Added & Optimized — Antigravity-Parity Round-Trip Speed & Persistent 17-Tool Zero-Popup MCP
- **1-Turn Edit + Inline Verify & `best_effort` Patching (`engine/patch_engine.py` + `dev_turbo_mcp.py`)**:
  - Added `best_effort=True` partial-write support and unique stripped-line whitespace-drift recovery to `apply_ast_or_hunk_specs` so a single whitespace miss no longer discards 5 valid file edits.
  - Added inline `run_verify` / `verify_pytest` / `verify_vitest` / `verify_tsc` / `verify_seams` to `dev_ast_patch` (and `include_seams` to `dev_fast_verify`), cutting edit->verify cycles from 2 LLM round-trips down to **1 turn**—matching Antigravity's `agy-fast apply_edits(verify=...)`.
- **4 New Persistent Zero-Popup MCP Tools (`engine/turbo_batch.py`, `13 -> 17` Tools)**:
  - `dev_batch_search`: runs up to 20 parallel `text`/`regex`/`glob`/read-only `git` queries in 1 call (parity with `agy-fast batch_search`).
  - `dev_run_checks`: concurrent non-interactive command runner returning compact 1-line PASS summaries + bounded failure logs (parity with `agy-fast run_checks`).
  - `dev_plan_pack`: single-turn `/plan` preflight combining `domain-pack` + `design_preflight.py` + `freeze_signatures.py` in parallel directly into Gemini's 1M+ context (eliminating the write-then-read extra turn).
  - `dev_snapshot_pack`: persistent MCP wrapper for `pack_repo_snapshot.py`, avoiding cold CLI subprocesses and `Checking command status` polls.
- **Prefix-Prefiltered Static Route Probe & `.git/index` Cache (`verify_seams_and_gates.py`, `dev_turbo.py`)**:
  - `_probe_static_fastapi_routes` now extracts exact route prefixes from touched routers first and substring-prefilters remaining routers before `ast.parse()`, cutting cold 761-router scans from 1.2s–9.7s down to ~20ms.
  - Added in-process `.git/index` `(mtime_ns, size)` memoization to `dev_turbo.list_repo_files()` (`< 1ms` repeat calls in persistent MCP).
- **MCP-First Skills & Unified `> 15`-File Gemini Cloud Swarm Threshold (`gemini-workspace`, `gemini-plan`, `gemini-code`, `gemini-swarm`, `gemini-review`)**:
  - Switched all 5 core skills to **Persistent MCP First, CLI Fallback Only** and unified the Cloud Swarm escalation threshold at **`> 15` files or `>= 3` weakly-coupled tiers** across `gemini-code`, `gemini-swarm`, and `gemini-workflow` to avoid paying the 10-step Cloud bridge tax on medium tasks.

## [2.2.1] - 2026-12-27

### Performance & KV-Cache Optimization — Full Remediation of `/ponytail-audit` (13 Findings)
- **True Prefix KV-Cache Hit Rate (`engine/dev_turbo_mcp.py` + `skills/gemini-swarm/` + `gemini-workspace` / `gemini-workflow`)**:
  - Fixed `dispatch_swarm_workers` inverted prompt order: moved byte-identical `contracts_md` into the shared `system` prompt (with Anthropic `cache_control: {"type": "ephemeral"}`) and placed per-worker instructions strictly at the bottom so sibling workers share Prefix KV-Cache.
  - Replaced `<= 12 KB` copy-pasted contracts in `worker-prompt-template.md` with a **Zero-Copy `<= 1.5 KB` `[SHARED PREFIX]`** pointing to `.snapshot_meta/_wave05_contracts.md`, cutting `@lead` output-token generation by ~90% and eliminating 1-char copy drift.
  - Restored the **Turn-1 Skill Freeze** rule in `gemini-workspace` & `gemini-workflow`, added **Multimodal KV-Cache Hygiene** (`>100k` token / bulk screenshot subagent delegation) to `gemini-frontend` & `gemini-multimodal`, slimmed `gemini-swarm/SKILL.md` by ~40%, and shortened all 13 MCP tool descriptions to reduce per-turn tool schema overhead.
- **`domain-pack` Budget Priority & Infra Compaction (`engine/dev_turbo_v2.py`)**:
  - Excluded redundant `AGENTS.md`/`CLAUDE.md` by default (`--include-rules` opt-in), prioritized **1-hop same-domain imports > 1-hop other > 2-hop** (stopping alphabetical `config.py` from starving domain models), and automatically compacted oversized (`> 24 KB`) non-seed infra Python dependencies into AST outlines while preserving lexicographic KV-Cache output stability.
- **20× Snapshot Speedup, Full Repo Enumeration & Concurrent Gates (`pack_repo_snapshot.py`, `dev_turbo.py`, `audit_engine.py`, `build_3hop_review_pack.py`)**:
  - Eliminated the `O(T * M)` nested `rglob()` inside `pack_repo_snapshot.py --cloud-testable` via single-pass pre-indexed test matching, and upgraded snapshot cache hashing to content SHA-256 (for `<= 300` files) including 2-hop callee bodies.
  - Replaced `dev_turbo.py::list_repo_files(limit=8000)` with `git ls-files` (cap `50,000`), parallelized `hooks.gate_cmds` inside `run_verify`'s thread pool, removed volatile `elapsed_ms` from `audit-pack` stdout, cached the `md_to_canvas_html` module in `dev_turbo_v2.py`, and generalized `--spec` API route matching in `build_3hop_review_pack.py`.

## [2.2.0] - 2026-12-26

### Changed — Gemini-Native Swarm Roster ("3 Mandatory Core + 1 On-Demand") & Mandatory Wave-3 Dual Red-Team Gate
- **Eliminated Non-Functional Standalone `@monitor` Subagent (`skills/gemini-swarm/SKILL.md` + `references/worker-prompt-template.md`)**:
  - Aligned the Swarm roster strictly with `Gemini.app`'s isolated one-shot Cloud VM topology: removed the standalone `@monitor` subagent (which cannot run background polling against live peers and wasted Wave-1 concurrency slots), folding runtime stall/circuit-breaker monitoring into **`@lead` + `swarm-board`**, write-scope guards into **`apply-patch --allowed-files`**, and cross-shard contract parity auditing into **Wave-3 `@reviewer`**.
- **Promoted Dual Red-Team (`@tester` + `@reviewer`) to Mandatory Wave 3 (`Author != Tester/Reviewer`)**:
  - Moved **`@tester`** from optional Wave 1 to **Mandatory Wave 3**, running in parallel with cold-start **`@reviewer`** (2 concurrent Cloud subagents sharing one byte-identical **post-Wave-2 merged snapshot `[SHARED PREFIX]`**). Both inspect the real merged & root-wired codebase (`<= 15` steps each), exporting anti-tautological integration/adversarial test `.patch` + 6-class & cross-shard parity review until `Must fix == 0`.
  - Streamlined `worker-prompt-template.md` to **4 lean, high-signal templates**: Template 1 (`@planner`, on-demand), Template 2 (`@worker-*`, Wave 1 `<= 3`/wave), Template 3 (`@tester`, mandatory Wave 3), and Template 4 (`@reviewer`, mandatory Wave 3).
- **Wave-3 Red-Team Sidebar Grouping (`engine/dev_turbo_v2.py`)**:
  - Updated `_render_swarm_task_block` so `@tester` and `@reviewer` render directly under **`Wave 3 — Mandatory Red-Team Dual Gate (@tester + @reviewer)`** in `artifacts/planner/task.md` (`Gemini.app` right-side Overview -> Progress), cleanly separated from Wave-1 feature workers.

## [2.1.2] - 2026-12-25

### Added — Gemini.app Right-Side Overview Sidebar Live Sync (`Progress` + `Generated`)
- **Non-Destructive `task.md` Managed Progress Sync (`engine/dev_turbo_v2.py` + `dev_turbo_mcp.py`)**:
  - `swarm-board` / `dev_swarm_board` now automatically syncs Wave 0.5–Wave 3 and per-agent statuses (`[x]` / `[/]` / `[ ]`, plus `STALLED -> fallback_local_lead` alerts) into a managed `<!-- SWARM_PROGRESS_START --> ... <!-- SWARM_PROGRESS_END -->` block inside `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`--sync-task auto|<path>|none`), preserving all existing user top-level phases untouched and returning `task_md`, `progress_synced`, and `sidebar_markdown`.
- **Automatic Offline Canvas `BOARD.html` Rendering (`--no-html` opt-out)**:
  - `swarm-board` automatically renders `$GEMINI_WORKSPACE_DIR/artifacts/swarm/BOARD.html` in-process via `md_to_canvas_html.py` (pure static HTML/CSS, zero `<script>`) and returns `board_html` for zero-token `client:view_file(AsUri=true)` -> `render_artifact` display in Gemini.app's **Overview -> Files and folders -> Generated**.
- **Zero-Popup Sidebar Sync Workflow (`skills/gemini-swarm/SKILL.md`)**:
  - Wired `@lead` to mirror updated `artifacts/planner/task.md` (`IsArtifact: true`, never Cloud `execute_bash`) at Wave 0.5 / Wave 1 / Wave 2 / Wave 3 and push `BOARD.html` via `render_artifact`, keeping Gemini.app's native right-side Overview panel synchronized live with the Swarm board.

## [2.1.1] - 2026-12-25

### Fixed & Hardened — Anti-Deadlock & Zombie-Subagent Circuit Breaker
- **Engine Watchdog Circuit Breaker (`engine/dev_turbo_v2.py` + `dev_turbo_mcp.py`)**:
  - Upgraded `update_swarm_board` / `dev_swarm_board` with `--conv-id`, `--max-retries` (default `1`), `abandoned` / `fallback_local` states, automatic retry counting, and `partial_quorum_ready` reporting. Once a stalled agent hits `retry_count >= max_retries`, Watchdog automatically trips the circuit breaker and recommends `fallback_local_lead` instead of infinite respawning.
  - Upgraded `dispatch_swarm_workers` / `dev_swarm_dispatch` with per-worker `asyncio.wait_for(..., timeout=per_worker_timeout_sec)` isolation (default `150s`), `completed_workers` / `failed_workers` / `timed_out_workers` / `partial_ok` fields, and `fallback_local_lead` hints so one hung LLM stream never stalls an entire wave.
- **Anti-Hang Subagent Templates & Partial Quorum (`gemini-swarm`, `gemini-review`, `gemini-research`)**:
  - Capped concurrent Cloud subagents at `<= 3` per micro-wave (`Wave 1a` / `Wave 1b`) and added the 4-part Anti-Hang Guardrail across all 5 swarm templates plus `gemini-review` and `gemini-research`: hard step caps (`@planner<=8`, `@worker<=18`, `@tester<=15`, `@monitor<=8`, `@reviewer<=15`, research `<=12`), `timeout 45` around Cloud bash probes/tests, explicit ban on Mac `client:*` / package installers / daemons / nested subagents (eliminating hidden approval freezes), safe `contrib://` materialization before `tar`, and `FAST_FAIL -> STATUS: BLOCKED` exit after `<= 2` consecutive environment errors.
  - Enforced **Partial Quorum**: merge completed `N-1` worker patches / research tracks first, mark stalled subagents `abandoned`, and fall back locally on Mac via `gemini-code` so the parent conversation never deadlocks.

## [2.1.0] - 2026-12-25

### Added — Antigravity-Inspired 5-Role Swarm Architecture, Watchdog `swarm-board` & Machine-Enforced Owned-Files Patch Gate
- **5-Role Swarm Roster (`skills/gemini-swarm/SKILL.md` + `references/worker-prompt-template.md`)**:
  - Upgraded `gemini-swarm` with explicit role separation across `@lead` (Mac-local Coordinator), `@planner` (Read-Only Architect & Dynamic Re-Planner for `CONTRACT_GAP` resolution), `@worker-*` (Cloud VM Testable Feature Workers), `@monitor` (Watchdog, Stall Breaker & Cross-Shard Parity Auditor), and `@redteam-tests` + cold-start `@reviewer` (`Author != Reviewer`).
  - Added 5 byte-identical `[SHARED PREFIX]` KV-Cache prompt templates covering every role and enforcing `CONTRACT_GAP:` reporting instead of cross-shard edits.
- **Swarm Overview Pane & Watchdog Stall Detector (`engine/dev_turbo_v2.py` + `dev_turbo_mcp.py` 12 -> 13 Tools)**:
  - Added `dev_turbo.py swarm-board` (`init` / `upsert` / `check-stalls` / `close`) and zero-popup MCP tool `dev_swarm_board` to persist `board_state.json`, render `$GEMINI_WORKSPACE_DIR/artifacts/swarm/BOARD.md`, and flag stalled `running` agents exceeding `stall_timeout_sec` with actionable recovery hints (`respawn_slimmer` / `escalate_to_planner`).
- **Machine-Enforced Owned-Files Patch Guard (`apply-patch --allowed-files` / `dev_apply_patch`)**:
  - Added optional `allowed_files` whitelist enforcement to `apply_unified_patch` so any worker `.patch` touching or deleting a file outside its assigned `Owned Files` is rejected (`[OUT_OF_OWNED_SCOPE]`) before `git apply` ever mutates the local repo.

## [2.0.0] - 2026-12-25

### Breaking / Major Redesign — Dual-Plane Mac + Cloud VM Architecture, 9 Orthogonal Golden Skills, 12-Tool Zero-Popup MCP & 100% Genericization
- **Clean Dual-Plane Separation (Eliminating the Parent-Bash Contradiction)**:
  - **Mac-Connected Parent Agent**: NEVER calls Cloud VM `execute_bash` or `materialize_contrib` (eliminating confirmation popups); runs local probes, batch writes, and verification via offline `client:run_command` or zero-popup `dev-turbo-mcp`, transfers snapshots/artifacts via `client:view_file(AsUri=true)` -> `contrib://`, and receives Cloud `.patch` files via `client:write_to_file(ContribUri=...)` + atomic `dev_turbo.py apply-patch`.
  - **Pure-Cloud Subagents (`invoke_subagent`)**: Have no Mac folder mounted and freely execute `execute_bash` inside their own Cloud Linux VM `/working_dir/` — unpacking snapshots, running `git`, pure-Python/SQLite `pytest`, `_ast_probes.py`, and exporting verified `.patch` archives via `stage_for_device`.
- **13 -> 9 Orthogonal Golden Skills (Zero Overlap, Single SSOT)**:
  - `gemini-workspace` (merges `gemini-file-ops` + `gemini-domain-router`; hosts resident scripts `verify_seams_and_gates.py`, `_ast_probes.py`, `_cache_store.py`, `md_to_canvas_html.py`)
  - `gemini-plan` (adds `domain-pack` long-context intake + native multimodal PDF/wireframe parsing)
  - `gemini-code` (merges `gemini-dev-engine` + `gemini-ponytail` with `--standard` / `--lean` / `--strict` modes)
  - `gemini-swarm` (upgraded to **Cloud VM testable dev workers** + byte-identical `[SHARED PREFIX]` KV-Cache alignment)
  - `gemini-workflow` (updates default routing to `gemini-code` / `gemini-swarm` + `--cloud-testable` snapshot packing)
  - `gemini-review` (merges `gemini-ponytail-review` + `gemini-ponytail-audit` + `gemini-ponytail-debt` into 4 modes: `diff` / `spec` / `audit` / `debt`, with a single SSOT `references/redteam-6classes-and-format.md`)
  - `gemini-frontend` (upgrades `gemini-frontend-design` with headless Playwright screenshot -> Gemini multimodal visual self-critique loop)
  - `gemini-multimodal` (upgrades `gemini-media-intake` to cover both PDF/wireframe/screenshot engineering intake and generated media archival/verification)
  - `gemini-research` (renamed & refined from `gemini-deep-research`)
- **Gemini-Native Engine & Cloud Bridge Primitives (`engine/dev_turbo_v2.py` + `dev_turbo_mcp.py` 9 -> 12 Tools)**:
  - `dev_turbo.py domain-pack` / `dev_domain_pack`: byte-deterministic full-source 1–2 hop domain packer (`--budget-kb 120`, sorted paths, zero timestamps) built for Gemini 1M+ context & Prefix KV-Cache.
  - `dev_turbo.py apply-patch` / `dev_apply_patch`: atomic unified `.patch` applicator (`git apply --check` + post-apply Python AST & JSON syntax validation with full rollback on error).
  - `dev_turbo.py task-tick` / `dev_task_tick`: `<10ms` Markdown checklist updater (`[x]` / `[/]` / `[ ]`) for `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md`.
  - `pack_repo_snapshot.py --cloud-testable`: bundles matching unit tests, `conftest.py`, `pyproject.toml`, and `_ast_probes.py` so Cloud VM workers run real tests before exporting `.patch`.
- **Portable Resolution & 100% De-PLM Genericization**:
  - `installer/gemini_devkit_setup.py bootstrap` / `build` automatically maintains `~/.gemini-devkit -> <devkit_dir>`; all 9 skills resolve scripts portably via `${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}` -> `<repo>/packages/gemini-desktop-devkit`.
  - Stripped all AIIgnitePLM hardcodings from `skills/` and `engine/`; moved PLM-specific `permission_map_path`, `boundary_baseline`, `cloud_core_files`, and `mirror_sync_rules` into `.gemini-devkit.json` and `examples/aiignite-plm.gemini-devkit.example.json`, guarded by an automated zero-leakage invariant test.

## [1.6.0] - 2026-12-16

### Changed — Quota/Latency Efficiency, Resident Script Execution, Tiered Workflows & UTF-8 Path Hardening
- **Resident Local Script Resolution (`fast-file-ops`, `design-fast`, `antigravity-swarm`, `ponytail-review`, `run-workflow`)**:
  - Execute bundled Python 3.9+ scripts directly from `<repo_root>/packages/gemini-desktop-devkit/skills/<skill>/scripts/` via offline `client:run_command` instead of loading or rewriting script bodies via `get_skill_resources` (falling back to `get_skill_resources` only when absent locally).
- **Tiered Workflow & Review Modes (`run-workflow`, `antigravity-swarm`, `ponytail-review`)**:
  - Added `--lite` (`<= 8` files), `--local-review` (default for routine single-volume runs `<= 15` files without P0 security/auth/migration changes — 1 local `ponytail-review` pass, saving ~50–60% quota), and `--strict` (scoped `--scope` Stage 3 snapshot `<= 50` files / `<= 1.5 MB` + cold-start subagent capped at `<= 15` steps + fresh `<= 8`-step Delta re-verify, banning `send_message` on long 50+-step histories).
  - Routine runs hard-block on `Must fix > 0` (logging `Should fix` as tracked `ponytail-debt`); `--strict` / P0 security gates require both `Must fix == 0` and `Should fix == 0`.
- **KV-Cache Shared-Prefix & Context Hygiene (`antigravity-swarm`, `design-fast`, `fast-file-ops`, `run-workflow`)**:
  - Restructured `antigravity-swarm/references/worker-prompt-template.md` with byte-identical `[SHARED PREFIX]` at the top and per-worker assignment at the bottom for sibling KV-cache hits.
  - Enforced Slice-First reading (`dev_turbo.py pack --slices` / `trace`), compact passing test output (`-q --tb=short` preserving counts + first failure stack), and local-only builds/tests (never uploading NuGet/`.venv`/`node_modules` to Cloud VM).
- **UTF-8 / Non-ASCII Path Hardening (`fast-file-ops/scripts/verify_seams_and_gates.py`)**:
  - Added `_safe_is_file()` guard and `git -c core.quotepath=false` on `git diff` / `git status` so repositories with Chinese/UTF-8 filenames never raise `OSError` or miss touched files.

## [1.5.0] - 2026-12-16

### Added — Full-Repo Sandbox Snapshot Sync (`pack_repo_snapshot.py`), Stage 1.5 Spec Red-Team Gate, `design_preflight.py`, ORM/SSOT Seam Checks & Cold-Start Audit
- **5th Bundled Deterministic Script (`skills/run-workflow/scripts/pack_repo_snapshot.py`)**:
  - Eliminates blind Cloud subagent audits by packing the active local repository (`HEAD` + staged/unstaged/untracked changes + `.snapshot_meta/git_status.txt` & `git_diff.patch`) while automatically excluding `.git/`, `.venv/`, `node_modules/`, `.env*`, build/media/office binaries, and `> 1 MB` files, and auto-sharding archives into `<= 8 MB` `.tar.gz` parts for reliable `client:view_file(AsUri=true)` -> `materialize_contrib` -> Cloud VM extraction.
  - Wired into `run-workflow` Stage 3, `ponytail-review`, `antigravity-swarm`, and `workflow-file-schema.md`.
- **4th Bundled Deterministic Script (`skills/design-fast/scripts/design_preflight.py`)**:
  - Generates deterministic preflight fact tables before blueprint authoring: exact line counts vs. `1,000L` `--strict-lines` budget, `api_permission_map.py` (`ENFORCE_RULES` / `SENSITIVE_READ_RULES` / `EXEMPT_RULES`) matches, unowned downstream imported Services, 1-hop upstream callers & affected tests, ADR-001 boundary baseline hits, and hotspot reality hints (`await`, `setInterval`, `flushSync`, `begin_nested`+`commit`).
- **Two-Track Design Policy & Stage 1.5 Spec Review Mode (`design-fast`, `ponytail-review`, `run-workflow`)**:
  - Added Track A (Greenfield `<= 2` rounds) vs. Track B (Brownfield Refactor / Performance Optimization — full target function body reads + baseline metrics) in `design-fast`.
  - Upgraded `ponytail-review/scripts/build_3hop_review_pack.py` with `--spec <docs/design/...>` mode to pack blueprint preflight tables, permission rules, unowned host callees, and sibling routers before coding begins.
  - Added mandatory **Stage 1.5 Exit (Blueprint 3-Hop Red-Team Gate)**, **Stage 3 Cold-Start Independent Auditor** (banning same-context self-certification), and 3-condition **Stage 4 Honest `implemented` Flip** to `run-workflow` and `workflow-file-schema.md`.
- **Fail-Closed Coding, 5 Anti-Tautological TDD Rules & Expanded Seam/SSOT Radar (`fast-file-ops`, `antigravity-dev-engine`, `ponytail-review`, `ponytail-audit`)**:
  - Upgraded `fast-file-ops/scripts/verify_seams_and_gates.py` with `check_orm_user_attrs_alembic_parents_and_ssot_catalogs`: catches `current_user.<attr>` non-existent `User` attributes, Alembic migrations parented on untracked `down_revision` files, and workflow SSOT catalog drift (role codes, permission mappings, multi-template `is_default`).
  - Upgraded `antigravity-dev-engine` with Fail-Closed allowlist/guard rules, canonical alias writes (`IntegrityError` -> `ConflictException`), and a 5th TDD rule banning `SimpleNamespace` ORM fakes while requiring adversarial negative cases.
  - Synchronized the enriched `references/redteam-6classes-and-format.md` (covering fail-open bypasses, early-return guard skips, untracked migration parents, batch N+1, and doc-vs-code parity) across both `ponytail-review` and `ponytail-audit`.

## [1.4.0] - 2026-12-13

### Changed — Multi-File Skill Architecture (7 Core Skills) + 3 Hardened Deterministic Python 3.9+ Scripts
- **7 Core Skills Upgraded to Multi-File Architecture (`SKILL.md` Routing Core + `scripts/` + `references/`)**:
  - Slimmed `fast-file-ops`, `design-fast`, `antigravity-dev-engine`, `antigravity-swarm`, `ponytail-review`, `ponytail-audit`, and `run-workflow` main `SKILL.md` files down to 29–38 lines each (~72% reduction in always-on context footprint), moving heavy templates and domain rules into on-demand `references/*.md` files.
  - Bundled 3 zero-dependency offline Python 3.9–3.13+ scripts (`fast-file-ops/scripts/verify_seams_and_gates.py`, `design-fast/scripts/freeze_signatures.py`, `ponytail-review/scripts/build_3hop_review_pack.py`) with hardened accuracy:
    - `verify_seams_and_gates.py`: Per-endpoint RBAC `require_permission` checks, AST-parsed Alembic `create_table` & `add_column` symmetry (covering newly added models and `git diff HEAD` staged edits), function-scoped ZipSlip checks, container-factory (`defaultdict`/`dict`/`deque`) multi-worker state detection, explicit `FASTAPI_APP_IMPORT_ERROR` surfacing, read-only AI tool false-positive elimination, and polyglot repo root support (`src/`, `app/`, `crates/`, `lib/`).
    - `freeze_signatures.py`: Positional + keyword `APIRouter` prefix extraction and TypeScript `export const` arrow-function signature freezing.
    - `build_3hop_review_pack.py`: Relative Python import resolution (`node.level > 0`), staged `git diff HEAD`, `AM` status handling, and dynamic `--max-kb` diff budgeting.
- **Packager & Local Mirror Hardening (`installer/skill_packager.py`, `installer/gemini_devkit_setup.py`)**:
  - Excluded `__pycache__/` and `*.pyc` from `.zip` skill archives and `sync-local-skills` mirrors (preventing Gemini.app `UploadSkill` MIME rejections), recorded `files` / `is_multifile` in `manifest.json`, and updated `bootstrap_prompt.md` with `skill_dir` registration guidance for multi-file skills.

## [1.3.0] - 2026-12-11

### Added — 13-Skill Complete Closed Loop, 6 Structural Anti-Miss Gates & 9-Tool Zero-Popup MCP
- **6 New Universal Packaged Global Skills (`7 -> 13` Skills Total in `skills/`)**:
  - Added **`design-fast`**, **`run-workflow`**, **`ponytail`**, **`ponytail-review`**, **`ponytail-debt`**, and **`gemini-media-intake`**; upgraded existing `antigravity-dev-engine`, `antigravity-swarm`, `fast-file-ops`, `ponytail-audit`, and `repo-skill-router` to prioritize confirmation-free built-in `client:*` tools + offline `RequiresNetworkAccess: false` CLI probes and enforce the 6 structural anti-miss contracts (all-caller default-arg & sibling-handler closure, existing-index leading-column & non-deferrable FK write order, cross-module boundary & manifest floor versions, target-scale $N_{\text{target}}$ benchmarks, 3D rest-pose/material-key/clipping isolation, and cold-start read-only review on `>= 15`-file waves).
- **Engine & Verifier Anti-Miss Upgrades (`engine/dev_turbo.py`)**:
  - **`hooks.gate_cmds` Alongside `hooks.verify_cmd`**: Fixed the early-return blind spot where `hooks.verify_cmd` skipped repo architecture/boundary/manifest gate commands (`when_prefix` conditional or always-on gates now execute in both `project_hook` and built-in verify modes).
  - **Markdown Doc Code-Path Verifier (`check_doc_code_paths` / `dev_turbo.py check-docs`)**: Automatically flags broken Markdown file links and non-existent repo-relative backtick code paths (`MISSING_DOC_CODE_PATH`) during `verify`.
  - **All-Caller Tracer & Debt Ledger (`trace --callers-only` & `debt --strict`)**: Tags symbol occurrences as `[DEF]` vs `[CALL]`, supports `--callers-only`, scans `# shortcut:` / `// shortcut:` / `ponytail:` debt markers with missing-trigger detection, and auto-detects `/opt/homebrew/bin/rg` & `/usr/local/bin/rg` in GUI environments.
- **4 New Static Audit Signals (`engine/audit_engine.py`)**:
  - Added `PY_BIGINT_BIT_PEEL_LOOP` (`while` loop peeling LSB via `x & -x` risking $O(W^2)$ Python bigint allocation), `THREE_SHARED_MATERIAL_CLONE_KEY` (cloned Three.js material cached by `material.uuid` alone without part/mesh scoping), `THREE_SLIDER_CLIPPING_CLEANUP` (`useEffect` cleanup resetting `clippingPlanes = []` + `needsUpdate = true` across multi-prop slider dependencies), and `SHORTCUT_NO_TRIGGER`.
- **9-Tool Zero-Popup MCP (`engine/dev_turbo_mcp.py`) & Installer Onboarding (`installer/`)**:
  - Added `dev_trace_symbol` and `dev_debt_scan` with `ZERO_POPUP_ANNOTATIONS` (`7 -> 9` tools).
  - Enhanced `skill_packager.py` frontmatter parser to support multiline YAML block scalars and indented YAML list items while pruning stale `.zip` archives.
  - Added `gemini_devkit_setup.py init-config` (auto-scaffolding `.gemini-devkit.json` + `.agent/workflows/ponytail-swarm-loop.md`) and `gemini_devkit_setup.py sync-local-skills` (mirroring DevKit skills into `<repo>/.claude/skills/`).

## [1.2.0] - 2026-12-08

### Added — Universal `<0.3s` 3-Hop Static Audit Radar & `ponytail-audit` Skill
- **`engine/audit_engine.py`, `dev_turbo.py audit-pack` & `dev_turbo_mcp.py` (`dev_audit_pack`)**:
  - Universal zero-popup static audit radar (`readOnlyHint=True, destructiveHint=False`) requiring zero project configuration, with optional `.gemini-devkit.json` `hooks.audit_pack_cmd` delegation (wired in `examples/aiignite-plm/.gemini-devkit.json` to `scripts/plm_turbo.py audit-pack {targets}`).
  - Dynamically extracts repository house rules from `AGENTS.md` / `CLAUDE.md` and real installed library versions from `requirements.txt` / `package.json` / `pyproject.toml`.
  - Automatically closes **3-Hop Topology**: Upstream Entry (`routers`/`routes`/`controllers`/`api`) ← Core (`services`/`models`/`domain`) → Downstream Sinks (`providers`/`tools`/`adapters` + `+1` hop local Python imports) + Frontend (`pages`/`components`) + Existing Automated Tests.
  - Zero-token Python AST anti-pattern scanner (`ASYNC_BLOCKING_IO`, `SQL_IN_LOOP_N_PLUS_1`, `HOT_PATH_DDL`, `STRICT_UTF8_READ`, plus `AGENTS.md`-driven `HOUSE_RULE` / `TIMEZONE_UTC` / `HARD_DELETE` checks) and single-pass `ripgrep`/Python Frontend dead-file (`DEAD_FRONTEND_FILE`), SPA `<a target="_blank">` (`SPA_LINK_BLANK_TAB`), and sparse `CustomEvent` listener (`SPARSE_CUSTOM_EVENT`) scanner.
- **7th Built-in Universal Skill (`skills/ponytail-audit/SKILL.md`)**:
  - One-shot read-only senior-dev quality audit skill integrating `dev-turbo:dev_audit_pack` / `dev_turbo.py audit-pack`, `AGENTS.md` house-rule alignment, 3-hop boundary verification, dual-track splitting (`>= 5,000` LOC), and plain-English ranked `Must fix` / `Should fix` / `Nice to have` reporting.

## [1.1.0] - 2026-12-08

### Added — Zero-Rework Context & Verification Guardrails (Skill & Engine Protocol v1.1)
- **Slice +1 Layer Discipline (`antigravity-dev-engine`, `antigravity-swarm`, `fast-file-ops`)**:
  - Enforces expanding target slices within the existing 2-round read budget (`+0.02s~0.05s`, zero extra LLM turns) to always include sibling state transitions, adjacent config entries, all callers of modified shared helpers, and cross-file runtime topology.
- **Worker Repository Guardrail Header (`antigravity-swarm`)** & **Pre-Ship Ratchet Triad + Independent `@verifier`**.

### Changed — Turbo Engine, Local Swarm Dispatch & MCP Rendering
- **`engine/dev_turbo.py` & `dev_turbo_mcp.py`**: Added `<5ms` TypeScript relative-import resolution check (`BROKEN_RELATIVE_IMPORT`), `strict_lines` monolith line-cap enforcement, ORM `[REQUIRED]` / `[PK != id]` / `[STR-UUID-TRAP]` deep contract flags, and `<60ms` lazy-import MCP startup with `DEVKIT_PYTHON` injection.

## [1.0.0] - 2026-12-07

### Added
- Initial standalone release of `gemini-desktop-devkit` for macOS `Gemini.app` Task mode (L1 Local Turbo Engine, L2 Zero-Popup MCP Matrix, L3 Universal Global Skills, L4 CUA-powered automated installer & manual clipboard wizard).
