---
name: gemini-swarm
description: 'Gemini-native parallel Cloud VM swarm orchestrator (Mandatory @lead + @worker-* + Wave-3 Dual Red-Team @tester & @reviewer; on-demand @planner) with live Overview Progress/BOARD.html sync, Owned-Files patch guard & anti-deadlock circuit breaker. Load for >15-file features, >=3-tier (Agent/BE/FE) stacks, or explicit multi-agent tasks (多代理/多智能体/并行开发/蜂群/红方测试). Skip for <=15-file single/dual-layer edits or read-only reviews.'
---
# gemini-swarm

Gemini-native parallel Cloud VM swarm orchestrator for `Gemini.app`'s dual-plane topology (zero-popup Mac `@lead` + isolated one-shot Cloud VM subagents).
- **Prerequisite**: Batch-expand `dev-turbo`/`dev_turbo` MCP tools (`dev_swarm_board`, `dev_plan_pack`, `dev_snapshot_pack`, `dev_apply_patch`, `dev_fast_verify`, `dev_ast_patch`) via `retriever:expand_tools` on Turn 1 / after compaction (see `gemini-workspace`).

## 1. Gemini-Native Roster ("3 Mandatory Core + 1 On-Demand")
| Role | Mode | Plane & Cap | Responsibility |
| :--- | :---: | :--- | :--- |
| **`@lead`** (Coordinator) | **Mandatory** | Mac Local (NEVER Cloud bash) | Freeze contracts, `AsUri` snapshot, `swarm-board` Watchdog/Overview sync (`task.md`+`BOARD.html`), `apply-patch --allowed-files`, wiring, gates |
| **`@worker-*`** | **Mandatory (Wave 1)** | Cloud VM (`<= 3`/wave, `<= 18` steps) | Disjoint `Owned Files`, `timeout 45` smoke tests + `_ast_probes.py`, `.patch`; emit `CONTRACT_GAP:` instead of cross-editing |
| **`@tester`** (Red-Team) | **Mandatory (Wave 3)** | Cloud VM (`<= 15` steps) | On **post-Wave-2 merged code** parallel with `@reviewer`: anti-tautological integration/403/boundary tests `.patch` |
| **`@reviewer`** (Cold-Start) | **Mandatory (Wave 3)** | Cloud VM (`<= 15` / Delta `<= 8` steps) | `Author != Reviewer`: 6 failure classes + cross-shard parity; **Delta Re-Verify** on `Hold` until `Ship` (`Must fix == 0`) |
| **`@planner`** | **On-Demand** | Cloud Read-Only (`<= 8` steps) | Only if `> 15` files lack a blueprint or workers emit `CONTRACT_GAP` needing DAG re-split |

> **Why No Standalone `@monitor` Subagent**: Isolated one-shot VMs cannot poll peers; stalls live in `@lead`+`swarm-board`, scope in `apply-patch --allowed-files`, parity in Wave-3 `@reviewer`.

## 2. Threshold, Zero-Copy Prefix, Overview Sync & Anti-Deadlock
- **Threshold & MCP**: Cloud Swarm ONLY for **`> 15` files**, **`>= 3` tiers (`Agent`/`BE`/`FE`)**, or explicit multi-agent/`多代理`/`蜂群`; keep `<= 15` files in `gemini-code` (or API `dev_swarm_dispatch`). Prefer `dev_swarm_board`, `dev_plan_pack`, `dev_snapshot_pack`, `dev_apply_patch`, `dev_fast_verify(include_seams=True)` (`DEVKIT` fallback in `gemini-workspace`).
- **Zero-Copy `[SHARED PREFIX]` (`<= 1.5 KB`)**: Bundle `_wave05_contracts.md` via `--extra-file` (`0` tokens); point prompts to `.snapshot_meta/_wave05_contracts.md`.
- **Overview Live Sync (Mandatory 2-Step — Disk Does NOT Refresh UI)**:
  1. Call `dev_swarm_board(..., workspace_dir="$GEMINI_WORKSPACE_DIR")` -> builds visual `BOARD.html` dashboard and returns `overview_steps` (4 flat lines with inline `@agent(state)`) + `sidebar_markdown`.
  2. **Immediately** sync BOTH at **all 5 transitions** (Wave 0.5 init, Wave 1 dispatch/done/stall, Wave 2 merge, Wave 3 Round 1/2 verdict, `close`): update Gemini.app's **native Overview -> Progress / Cloud sidebar checklist** using `overview_steps` verbatim (keep `@agent(state)` on every top-level line — never drop agent names), AND merge `sidebar_markdown` (`<!-- SWARM_PROGRESS_START -->...<!-- SWARM_PROGRESS_END -->`) into `artifacts/planner/task.md` (`IsArtifact: true`); link `[BOARD.html](file:///...)` (optional `google:show_file`).
- **Anti-Deadlock**: Max `<= 3` Cloud subagents/wave (`dev_swarm_dispatch` `per_worker_timeout_sec=150` if API key); 4 Anti-Hang rules (step cap, `timeout 45`, ban `client:*`/installs/daemons/nested subagents, `FAST_FAIL -> STATUS: BLOCKED` after 2 env errors); track `--conv-id --max-retries 1` + `conversations:read` + `check-stalls --stall-timeout 240`. On stall: mark `abandoned`, merge `N-1` patches (**Partial Quorum**), `<= 1` respawn, then `fallback_local_lead` -> `fallback_local`.

## 3. 4-Wave Pipeline (Wave-Gate + Mandatory Delta Re-Verify Loop)
1. **Wave 0.5 (`@lead` + on-demand `@planner`)**: `dev_swarm_board(action="init", goal=..., wave="Wave 0.5")` + Overview sync -> `dev_plan_pack(..., budget_kb=60, out_path="$GEMINI_WORKSPACE_DIR/_wave05_contracts.md")` -> `dev_snapshot_pack(out=".../swarm_snapshot.tar.gz", auto_3hop=True, cloud_testable=True, extra_files=[...])` -> `client:view_file(AsUri=true)`. Dispatch `@planner` (Template 1) only if `> 15` files lack a blueprint.
2. **Wave 1 (`@worker-1..3`, `<= 3`/wave + Wave-to-Wave Gate)**: Dispatch Template 2 with `<= 1.5 KB` `[SHARED PREFIX]`; register `dev_swarm_board(action="upsert", wave="Wave 1", conv_id=..., max_retries=1)`; enforce Partial Quorum + `CONTRACT_GAP`. Between `Wave 1a -> 1b`: merge `1a` and run local `dev_fast_verify(include_seams=True) + dev_audit_pack` (`< 3s`; optional `<= 8`-step Delta check if DB/auth contracts changed) before `1b`.
3. **Wave 2 (`@lead`, Local Mac)**: Pull `.patch` via `client:write_to_file(ContribUri=...)` -> `dev_apply_patch(patches=[...], allowed_files=[...])` -> finish `fallback_local` shards & root wiring -> pack fresh **post-Wave-2 snapshot** via `dev_snapshot_pack(..., cloud_testable=True, extra_files=[..., review_3hop.md])` -> `AsUri=true`.
4. **Wave 3 (Dual Red-Team & Delta Re-Verify Loop, Max 2 Rounds)**:
   - **Round 1**: Parallel `@tester` (Template 3, `<= 15` steps) + `@reviewer` (Template 4, `<= 15` steps) -> merge `@tester`'s `.patch` -> `dev_fast_verify(..., include_seams=True)` -> record `dev_swarm_board(action="upsert", wave="Wave 3", agent="@reviewer", role="reviewer", state="done", verify_round=1, verdict="ship"|"hold", must_fix_count=K)`.
   - **If `Hold` (`Must fix > 0` or `[BUG_FOUND]`)**: Rework (`<= 5` files locally via `dev_ast_patch`; `> 5` files re-dispatch owning worker), then **MUST run fresh cold-start Delta Re-Verify (`@reviewer`, Template 4B, `<= 8` steps)** on rework diff + prior `Must fix` list (**NEVER self-certify `Ship`**) and record `verify_round=2, verdict=...`.
   - **Ship Gate**: `dev_swarm_board(action="close")` blocks while `verdict == "hold"`. Close & sync Overview ONLY on `Ship`; if Round 2 stays `Hold` (`escalate_to_user`), pause and report blockers to the user.
