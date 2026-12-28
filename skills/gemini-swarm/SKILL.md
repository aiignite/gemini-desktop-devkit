---
name: gemini-swarm
description: 'Gemini-native parallel Cloud VM swarm orchestrator (Mandatory @lead + @worker-* + Wave-3 Dual Red-Team @tester & @reviewer; on-demand @planner) with live right-side Overview Progress per-agent sync, Owned-Files patch guard & anti-deadlock circuit breaker. Load for >15-file features, >=3-tier (Agent/BE/FE) stacks, or explicit multi-agent tasks (多代理/多智能体/并行开发/蜂群/红方测试). Skip for <=15-file single/dual-layer edits or read-only reviews.'
---
# gemini-swarm

Gemini-native Cloud VM swarm orchestrator (`Gemini.app` dual-plane: zero-popup Mac `@lead` + isolated Cloud VM subagents).
- **Prerequisite**: Batch-expand `dev-turbo`/`dev_turbo` (`dev_swarm_board`, `dev_plan_pack`, `dev_snapshot_pack`, `dev_apply_patch`, `dev_fast_verify`, `dev_ast_patch`) via `retriever:expand_tools` on Turn 1 / post-compaction (see `gemini-workspace`).

## 1. Gemini-Native Roster ("3 Mandatory Core + 1 On-Demand")
| Role | Mode | Plane & Cap | Responsibility |
| :--- | :---: | :--- | :--- |
| **`@lead`** | **Mandatory** | Mac Local (NEVER Cloud bash) | Freeze contracts, `AsUri` snapshot, `swarm-board` Watchdog/Overview (`task.md`), `apply-patch --allowed-files`, wiring, gates |
| **`@worker-*`** | **Mandatory (Wave 1)** | Cloud VM (`<= 3`/wave, `<= 18` steps) | Disjoint `Owned Files`, `timeout 45` smoke tests + `_ast_probes.py`, `.patch`; emit `CONTRACT_GAP:` instead of cross-editing |
| **`@tester`** | **Mandatory (Wave 3)** | Cloud VM (`<= 15` steps) | On **post-Wave-2 code** parallel with `@reviewer`: anti-tautological integration/403/boundary tests `.patch` |
| **`@reviewer`** | **Mandatory (Wave 3)** | Cloud VM (`<= 15` / Delta `<= 8` steps) | `Author != Reviewer`: 6 failure classes + cross-shard parity; **Delta Re-Verify** on `Hold` until `Ship` (`Must fix == 0`) |
| **`@planner`** | **On-Demand** | Cloud Read-Only (`<= 8` steps) | Only if `> 15` files lack a blueprint or workers emit `CONTRACT_GAP` needing DAG re-split |

> **Why No Standalone `@monitor` Subagent**: Isolated VMs cannot poll peers; stalls live in `@lead`+`swarm-board`, scope in `apply-patch`, parity in `@reviewer`.

## 2. Threshold, Context Fast-Path, Overview Sync & Anti-Deadlock
- **Threshold & MCP**: Cloud Swarm ONLY for `> 15` files, `>= 3` tiers (`Agent`/`BE`/`FE`), or explicit multi-agent/`多代理`/`蜂群`; keep `<= 15` files in `gemini-code` (or API `dev_swarm_dispatch`). Prefer `dev_swarm_board`, `dev_plan_pack`, `dev_snapshot_pack`, `dev_apply_patch`, `dev_fast_verify(include_seams=True)` (`DEVKIT` fallback: `gemini-workspace`).
- **Context Delivery (`<= 28 KB` Inline Fast-Path vs `contrib://`)**: Bundle `_wave05_contracts.md` via `--extra-file` (`[SHARED PREFIX]` `<= 1.5 KB` -> `.snapshot_meta/_wave05_contracts.md`). **Fast-Path**: when `generalist` Cloud subagents lack `materialize_contrib` (Wave-3 `@reviewer`/`@tester` or `<= 28 KB` shards), inline byte-identical `[SHARED_BUNDLE]` (contracts + `git diff --unified=3`, `<= 28 KB`) in `invoke_subagent` (`<= 8` steps, `< 25s`, zero unpack retries).
- **Overview Live Sync (Mandatory 2-Step — Flat Per-Agent Rows)**:
  1. Call `dev_swarm_board(..., workspace_dir="$GEMINI_WORKSPACE_DIR")` -> updates `BOARD.md` and returns `sidebar_markdown` + `overview_steps` (flat per-agent top-level rows: `W1 @worker-be done`, `W3 @reviewer R1:SHIP`).
  2. **Immediately** merge `sidebar_markdown` verbatim (`<!-- SWARM_PROGRESS_START -->...<!-- SWARM_PROGRESS_END -->`, keep every `@agent` flat at top level — never nest/drop names) into `artifacts/planner/task.md` (`IsArtifact: true`) at all 5 transitions (W0.5 init, W1 dispatch/done/stall, W2 merge, W3 verdict, `close`). Pass `render_html=True` only on explicit HTML request.
- **Anti-Deadlock**: Max `<= 3` Cloud subagents/wave (`dev_swarm_dispatch` `per_worker_timeout_sec=150` if API key); 4 Anti-Hang rules (step cap, `timeout 45`, ban `client:*`/installs/daemons/nested subagents, `FAST_FAIL -> STATUS: BLOCKED` after 2 env errors); track `--conv-id --max-retries 1` + `conversations:read` + `check-stalls --stall-timeout 240`. On stall: mark `abandoned`, merge `N-1` (**Partial Quorum**), `<= 1` respawn, then `fallback_local_lead` -> `fallback_local`.

## 3. 4-Wave Pipeline (Wave-Gate + Delta Re-Verify Loop)
1. **Wave 0.5 (`@lead` + on-demand `@planner`)**: `dev_swarm_board(action="init", goal=..., wave="Wave 0.5")` + Overview sync -> `dev_plan_pack(..., budget_kb=60, out_path="$GEMINI_WORKSPACE_DIR/_wave05_contracts.md")` -> `dev_snapshot_pack(out=".../swarm_snapshot.tar.gz", auto_3hop=True, cloud_testable=True, extra_files=[...])` -> `client:view_file(AsUri=true)`. Dispatch `@planner` (Template 1) only if `> 15` files lack a blueprint.
2. **Wave 1 (`@worker-1..3`, `<= 3`/wave + Wave-Gate)**: Dispatch Template 2 (`<= 1.5 KB` `[SHARED PREFIX]`); register `dev_swarm_board(action="upsert", wave="Wave 1", conv_id=..., max_retries=1)`; enforce Partial Quorum + `CONTRACT_GAP`. Between `Wave 1a -> 1b`: merge `1a` + local `dev_fast_verify(include_seams=True) + dev_audit_pack` (`< 3s`; optional `<= 8`-step Delta check on DB/auth contract changes) before `1b`.
3. **Wave 2 (`@lead`, Local Mac)**: Pull `.patch` (`client:write_to_file(ContribUri=...)`) -> `dev_apply_patch(patches=[...], allowed_files=[...])` -> finish `fallback_local` shards & wiring -> pack fresh **post-Wave-2 snapshot** (`dev_snapshot_pack(..., cloud_testable=True, extra_files=[..., review_3hop.md])` -> `AsUri=true`, or inline `<= 28 KB` `[SHARED_BUNDLE]`).
4. **Wave 3 (Dual Red-Team & Delta Re-Verify Loop, Max 2 Rounds)**:
   - **Round 1**: Parallel `@tester` (Template 3, `<= 15` steps) + `@reviewer` (Template 4, `<= 15` steps) -> merge `@tester`'s `.patch` -> `dev_fast_verify(..., include_seams=True)` -> record `dev_swarm_board(action="upsert", wave="Wave 3", agent="@reviewer", role="reviewer", state="done", verify_round=1, verdict="ship"|"hold", must_fix_count=K)`.
   - **If `Hold` (`Must fix > 0` or `[BUG_FOUND]`)**: Rework (`<= 5` files locally via `dev_ast_patch`; `> 5` files re-dispatch worker), then **MUST run cold-start Delta Re-Verify (`@reviewer`, Template 4B, `<= 8` steps)** on rework diff + prior `Must fix` (**NEVER self-certify `Ship`**) and record `verify_round=2, verdict=...`.
   - **Ship Gate**: `dev_swarm_board(action="close")` blocks while `verdict == "hold"`. Close & sync Overview ONLY on `Ship`; if Round 2 stays `Hold` (`escalate_to_user`), report blockers to user.
