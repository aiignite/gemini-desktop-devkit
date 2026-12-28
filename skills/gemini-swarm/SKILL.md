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
| **`@lead`** (Coordinator + Watchdog) | **Mandatory** | Mac Local (NEVER Cloud bash) | Contract freeze, `--cloud-testable` snapshot upload (`AsUri=true`), `swarm-board` Watchdog + right-side Overview sync (`task.md` + `BOARD.html`), `apply-patch --allowed-files`, root wiring, final gates |
| **`@worker-*`** (Feature Workers) | **Mandatory (Wave 1)** | Cloud VM (`<= 3`/wave, `<= 18` steps) | Implements disjoint `Owned Files`, runs `timeout 45` smoke tests + `_ast_probes.py`, exports `.patch`; emits `CONTRACT_GAP:` instead of cross-editing |
| **`@tester`** (Red-Team Tester) | **Mandatory (Wave 3)** | Cloud VM (`<= 15` steps) | Runs on **post-Wave-2 merged codebase** in parallel with `@reviewer`; writes anti-tautological integration/403/boundary tests & exports test `.patch` |
| **`@reviewer`** (Cold-Start Reviewer) | **Mandatory (Wave 3)** | Cloud VM (`<= 15` steps, `Author != Reviewer`) | Hunts 6 failure classes **+ cross-shard API/DTO/enum contract parity** until `Must fix == 0` |
| **`@planner`** (Architect) | **On-Demand** | Cloud Read-Only (`<= 8` steps) | Only when `> 15` files lack an approved blueprint, or when workers emit `CONTRACT_GAP` needing DAG re-split |

> **Why No Standalone `@monitor` Subagent**: `Gemini.app` subagents are isolated one-shot VMs (cannot poll live peers). Stall detection lives in `@lead` + `swarm-board`, scope enforcement in `apply-patch --allowed-files`, and cross-shard parity in Wave-3 `@reviewer`.

## 2. Sizing Threshold, Zero-Copy KV-Cache Prefix, Overview Sync & Circuit Breaker
- **Gemini-Native Escalation Threshold**: Use Cloud Swarm for **`> 15` files**, **`>= 3` tiers (`Agent`/`BE`/`FE`)**, or explicit `multi-agent` / `多代理` / `蜂群` requests. Keep `<= 15` single/dual-layer files in local `gemini-code` (avoids the 10-step Cloud bridge tax; with an API key, `dev_swarm_dispatch` covers 10–15 files with zero bridge tax).
- **Persistent MCP First**: Prefer expanded `dev_swarm_board`, `dev_plan_pack`, `dev_snapshot_pack`, `dev_apply_patch`, and `dev_fast_verify(include_seams=True)` over CLI (see `gemini-workspace` for `DEVKIT` fallback).
- **Zero-Copy `[SHARED PREFIX]` (`<= 1.5 KB`)**: Never paste 12 KB contracts into sibling prompts—bundle `_wave05_contracts.md` via `--extra-file` (`0` tokens) and point prompts to `.snapshot_meta/_wave05_contracts.md`.
- **Right-Side Overview Live Sync (Zero Popups)**: `dev_swarm_board` updates `BOARD.md`, `BOARD.html`, and the `<!-- SWARM_PROGRESS_START -->` block in `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (preserving top-level phases). At Wave 0.5/1/2/3 (`close`), mirror `artifacts/planner/task.md` (`IsArtifact: true`, NEVER Cloud bash) and share `[BOARD.html](file:///...)` per `gemini-workspace` (optional `google:show_file` only if present).
- **Anti-Deadlock Circuit Breaker**:
  - Cap concurrency at **`<= 3` Cloud subagents per micro-wave** (if a local LLM API key is set, prefer zero-subagent `dev_swarm_dispatch` MCP with `per_worker_timeout_sec=150`).
  - Enforce 4 Anti-Hang rules in every subagent prompt (step cap, `timeout 45` on bash probes/tests, ban `client:*`/package installs/daemons/nested subagents, `FAST_FAIL -> STATUS: BLOCKED` after 2 consecutive env errors).
  - Register with `--conv-id <id> --max-retries 1`; check `conversations:read(only_user_visible_turns=true)` + `swarm-board check-stalls --stall-timeout 240`. On stall/approval freeze: mark `abandoned` immediately, merge completed `N-1` patches first (**Partial Quorum**), allow `<= 1` slimmer respawn, and on `fallback_local_lead` mark `fallback_local` and finish locally via `gemini-code`.

## 3. 4-Wave Pipeline (Mandatory Wave-3 Dual Red-Team)
1. **Wave 0.5 (`@lead` + on-demand `@planner`)**: Call `dev_swarm_board(action="init", goal=..., wave="Wave 0.5")` + Overview sync -> freeze `_wave05_contracts.md` via `dev_plan_pack(..., budget_kb=60, out_path="$GEMINI_WORKSPACE_DIR/_wave05_contracts.md")` -> pack via `dev_snapshot_pack(out="$GEMINI_WORKSPACE_DIR/swarm_snapshot.tar.gz", auto_3hop=True, cloud_testable=True, extra_files=["$GEMINI_WORKSPACE_DIR/_wave05_contracts.md"])` -> upload zero-token via `client:view_file(AsUri=true)`. Dispatch `@planner` (Template 1) only if `> 15` files lack a blueprint.
2. **Wave 1 (`@worker-1..3` only, `<= 3`/wave)**: Dispatch Template 2 workers with byte-identical `<= 1.5 KB` `[SHARED PREFIX]`; register via `dev_swarm_board(action="upsert", wave="Wave 1", conv_id=..., max_retries=1)`; enforce Partial Quorum + `CONTRACT_GAP` routing.
3. **Wave 2 (`@lead`, Local Mac)**: Pull `.patch` via `client:write_to_file(ContribUri=...)` -> `dev_apply_patch(patches=[...], allowed_files=[...])` -> finish any `fallback_local` shards & root wiring -> pack fresh **post-Wave-2 merged snapshot** via `dev_snapshot_pack(..., cloud_testable=True, extra_files=[..., review_3hop.md])` and upload once via `AsUri=true`.
4. **Wave 3 (Mandatory Dual Red-Team — `@tester` + `@reviewer`)**: Dispatch Template 3 (`@tester`, `<= 15` steps) + Template 4 (`@reviewer`, `<= 15` steps) in parallel sharing the byte-identical post-Wave-2 `[SHARED PREFIX]` -> merge `@tester`'s test `.patch` via `dev_apply_patch(allowed_files=...)` -> run `dev_fast_verify(..., include_seams=True)` -> fix until `Must fix == 0` -> `dev_swarm_board(action="close")` + final Overview sync.
