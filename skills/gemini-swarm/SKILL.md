---
name: gemini-swarm
description: 'Gemini-native parallel Cloud VM swarm orchestrator (Mandatory @lead + @worker-* + Wave-3 Dual Red-Team @tester & @reviewer; on-demand @planner) with live right-side Overview Progress per-agent sync, Owned-Files patch guard & anti-deadlock circuit breaker. Load for >15-file features, >=3-tier (Agent/BE/FE) stacks, or explicit multi-agent tasks (多代理/多智能体/并行开发/蜂群/红方测试). Skip for <=15-file single/dual-layer edits or read-only reviews.'
---
# gemini-swarm

Gemini-native Cloud VM swarm orchestrator (`Gemini.app` dual-plane: zero-popup Mac `@lead` + isolated Cloud VM subagents).
- **Prerequisite**: Batch-expand `dev-turbo`/`dev_turbo` (`dev_swarm_board`, `dev_plan_pack`, `dev_snapshot_pack`, `dev_inline_shards`, `dev_apply_patch`, `dev_fast_verify`, `dev_ast_patch`) via `retriever:expand_tools` on Turn 1 / post-compaction (`gemini-workspace`).

## 1. Gemini-Native Roster ("3 Mandatory Core + 1 On-Demand")
| Role | Mode | Plane & Cap | Responsibility |
| :--- | :---: | :--- | :--- |
| **`@lead`** | **Mandatory** | Mac Local (NEVER Cloud bash) | Contracts, snapshot/shards, `swarm-board` Overview (`task.md`), `apply-patch --allowed-files` / `dev_ast_patch`, wiring, gates |
| **`@worker-*`** | **Mandatory (Wave 1)** | Cloud VM (`<= 3`/wave, `<= 18` steps) | Disjoint `Owned Files`, `timeout 45` tests / `_ast_probes.py`, `.patch` or JSON edits; emit `CONTRACT_GAP:` instead of cross-editing |
| **`@tester`** | **Mandatory (Wave 3)** | Cloud VM (`<= 15` steps) | On post-Wave-2 code parallel with `@reviewer`: anti-tautological integration/403/boundary tests `.patch` |
| **`@reviewer`** | **Mandatory (Wave 3)** | Cloud VM (`<= 15` / Delta `<= 8` steps) | `Author != Reviewer`: 6 failure classes + parity; **Delta Re-Verify** on `Hold` until `Ship` (`Must fix == 0`) |
| **`@planner`** | **On-Demand** | Cloud Read-Only (`<= 8` steps) | Only if `> 15` files lack a blueprint or workers emit `CONTRACT_GAP` needing DAG re-split |

> **Why No Standalone `@monitor` Subagent**: Isolated VMs cannot poll peers; stalls live in `@lead`+`swarm-board`, scope in `apply-patch`, parity in `@reviewer`.

## 2. Threshold, Dual-Mode Delivery, Overview Sync & Anti-Deadlock
- **Threshold & MCP**: Cloud Swarm ONLY for `> 15` files, `>= 3` tiers, or explicit multi-agent/`多代理`/`蜂群`; keep `<= 15` files in `gemini-code` (or API `dev_swarm_dispatch`). Prefer `dev_*` MCP (`DEVKIT` fallback: `gemini-workspace`).
- **Context Delivery (Mode B `<= 28 KB` Inline Fast-Path vs Mode A `contrib://`)**:
  - **Mode B (Default when `materialize_contrib` absent)**:
    - **Wave 1**: `dev_inline_shards(mode="worker", files=[...], contracts_file=..., max_kb=26, shards=3)` -> 1–3 disjoint `@worker-*` (`<= 10` steps, zero unpack/`stage_for_device`) returning JSON `dev_ast_patch` hunks; `@lead` applies in 1 `dev_ast_patch(best_effort=True, run_verify=True)` (`overflow_files` -> W1b; `oversized_files` -> `dev_pack_slices`).
    - **Wave 3**: `dev_inline_shards(mode="auto", max_kb=26)` (`--unified=3`, auto `HEAD~1..HEAD`, fail-closed `EMPTY_REVIEW_BUNDLE`, `< 25s`).
  - **Mode A (`contrib://`, when `materialize_contrib` confirmed)**: `--extra-file _wave05_contracts.md` (`[SHARED PREFIX]` `<= 1.5 KB`).
- **Overview Sync (Mandatory 2-Step — Mac `client:write_to_file` ONLY)**:
  1. `dev_swarm_board(..., workspace_dir="<abs_workspace_dir>")` (CLI `$DEVKIT/engine/dev_turbo.py swarm-board`, NEVER `swarm_board.py`/literal `$GEMINI_WORKSPACE_DIR`) -> `sidebar_markdown` + `overview_steps`.
  2. Merge `sidebar_markdown` (`<!-- SWARM_PROGRESS_START -->...<!-- SWARM_PROGRESS_END -->`) into Mac `artifacts/planner/task.md` via **`client:write_to_file`** (`IsArtifact: true`, NEVER Cloud `write_to_file`) at W0.5–W3 & `close`. Pass `render_html=True` only on request.
- **Anti-Deadlock**: `<= 3` subagents/wave (`per_worker_timeout_sec=150`); step cap, `timeout 45`, ban `client:*`/installs/daemons/nested subagents, `FAST_FAIL -> STATUS: BLOCKED` after 2 env errors; `--conv-id --max-retries 1` + `conversations:read` + `check-stalls --stall-timeout 240`. On stall: mark `abandoned`, merge `N-1` (**Partial Quorum**), `<= 1` respawn, then `fallback_local_lead` -> `fallback_local`.

## 3. 4-Wave Pipeline (Turn-1 Fan-Out + Overlapped Wave-3 Gate)
1. **Wave 0.5 (`@lead` + on-demand `@planner`)**: `dev_swarm_board(action="init", workspace_dir="<abs_workspace_dir>", goal=..., wave="Wave 0.5")` + `client:write_to_file` sync -> `dev_plan_pack(..., budget_kb=60, out_path="<abs_workspace_dir>/_wave05_contracts.md")` -> `dev_inline_shards(mode="worker", ...)` OR `dev_snapshot_pack(out="<abs_workspace_dir>/swarm_snapshot.tar.gz", auto_3hop=True, cloud_testable=True, extra_files=[...])` -> `AsUri=true`. Dispatch `@planner` (Template 1) only if `> 15` files lack a blueprint.
2. **Wave 1 (`@worker-1..3`, `<= 3`/wave + Wave-Gate)**: Dispatch Template 2 Mode B (inline micro-shards -> JSON edits) OR Mode A (`contrib://` -> `.patch`); `dev_swarm_board(action="upsert", wave="Wave 1", conv_id=..., max_retries=1)`; Partial Quorum + `CONTRACT_GAP`. Between `Wave 1a -> 1b`: apply `1a` + `dev_fast_verify(include_seams=True) + dev_audit_pack` (`< 3s`).
3. **Wave 2 (`@lead`, Mac)**: Apply Mode B JSON edits via `dev_ast_patch(best_effort=True)` (Owned Files enforced) OR pull Mode A `.patch` (`ContribUri`) -> `dev_apply_patch(patches=[...], allowed_files=[...])` -> finish `oversized_files`/`fallback_local` & wiring -> `dev_inline_shards(mode="auto", max_kb=26)`.
4. **Wave 3 (Overlapped Dual Red-Team & Delta Re-Verify, Max 2 Rounds)**:
   - **Round 1**: Dispatch `@tester` (T3) + `@reviewer` (T4 / `dev_inline_shards`) **FIRST**, overlap local `dev_fast_verify(include_seams=True)` during their ~20s window, merge `@tester` `.patch`, record `dev_swarm_board(action="upsert", wave="Wave 3", agent="@reviewer", role="reviewer", state="done", verify_round=1, verdict="ship"|"hold", must_fix_count=K)`.
   - **If `Hold` (`Must fix > 0` or `[BUG_FOUND]`)**: Rework (`<= 5` files `dev_ast_patch`; `> 5` worker), then **MUST run cold-start Delta Re-Verify (`@reviewer`, Template 4B, `<= 8` steps)** (NEVER self-certify `Ship`) and record `verify_round=2, verdict=...`.
   - **Ship Gate**: `dev_swarm_board(action="close")` blocks while `verdict != "ship"` or any agent is `queued`/`running`/`stalled`/`failed`. Close & sync Overview ONLY on `Ship`; if Round 2 stays `Hold` (`escalate_to_user`), report blockers.
