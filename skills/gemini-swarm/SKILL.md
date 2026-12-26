---
name: gemini-swarm
description: 'Gemini-native parallel Cloud VM swarm orchestrator (Mandatory @lead + @worker-* + Wave-3 Dual Red-Team @tester & @reviewer; on-demand @planner) with live Overview Progress/BOARD.html sync, Owned-Files patch guard & anti-deadlock circuit breaker. Load for >10-file features, multi-tier (Agent/BE/FE) stacks, or explicit multi-agent tasks (多代理/多智能体/并行开发/蜂群/红方测试). Skip for <=10-file single-layer edits or read-only reviews.'
---
# gemini-swarm

Gemini-native parallel Cloud VM swarm orchestrator for `Gemini.app`'s dual-plane topology (zero-popup Mac `@lead` + isolated one-shot Cloud VM subagents).

## 1. Gemini-Native Roster ("3 Mandatory Core + 1 On-Demand")
| Role | Mode | Plane & Cap | Responsibility |
| :--- | :---: | :--- | :--- |
| **`@lead`** (Coordinator + Watchdog) | **Mandatory** | Mac Local (NEVER Cloud bash) | Contract freeze, `--cloud-testable` snapshot upload (`AsUri=true`), `swarm-board` Watchdog + right-side Overview sync (`task.md` + `BOARD.html`), `apply-patch --allowed-files`, root wiring, final gates |
| **`@worker-*`** (Feature Workers) | **Mandatory (Wave 1)** | Cloud VM (`<= 3`/wave, `<= 18` steps) | Implements disjoint `Owned Files`, runs `timeout 45` smoke tests + `_ast_probes.py`, exports `.patch`; emits `CONTRACT_GAP:` instead of cross-editing |
| **`@tester`** (Red-Team Tester) | **Mandatory (Wave 3)** | Cloud VM (`<= 15` steps) | Runs on **post-Wave-2 merged codebase** in parallel with `@reviewer`; writes anti-tautological integration/403/boundary tests & exports test `.patch` |
| **`@reviewer`** (Cold-Start Reviewer) | **Mandatory (Wave 3)** | Cloud VM (`<= 15` steps, `Author != Reviewer`) | Hunts 6 failure classes **+ cross-shard API/DTO/enum contract parity** until `Must fix == 0` |
| **`@planner`** (Architect) | **On-Demand** | Cloud Read-Only (`<= 8` steps) | Only when `> 15` files lack an approved blueprint, or when workers emit `CONTRACT_GAP` needing DAG re-split |

> **Why No Standalone `@monitor` Subagent**: `Gemini.app` subagents are isolated one-shot VMs (cannot poll live peers). Stall detection lives in `@lead` + `swarm-board`, scope enforcement in `apply-patch --allowed-files`, and cross-shard parity in Wave-3 `@reviewer`.

## 2. Zero-Copy KV-Cache Prefix, Overview Sync & Anti-Deadlock Circuit Breaker
- **Devkit Root**: `DEVKIT="${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}"` (fallback `<repo>/packages/gemini-desktop-devkit`).
- **Zero-Copy `[SHARED PREFIX]` (`<= 1.5 KB`)**: NEVER paste 12 KB of `_wave05_contracts.md` into sibling prompts (wastes slow output tokens and risks 1-char KV-cache drift). Bundle `_wave05_contracts.md` into `swarm_snapshot.tar.gz` via `--extra-file` (`0` tokens) and keep every sibling prompt's `[SHARED PREFIX]` to `<= 1.5 KB` pointing to `.snapshot_meta/_wave05_contracts.md`.
- **Right-Side Overview Live Sync (Zero Popups)**: `dev_turbo.py swarm-board` (`dev_swarm_board` MCP) updates `BOARD.md`, `BOARD.html`, and the managed `<!-- SWARM_PROGRESS_START -->` block in `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (preserving existing top-level phases). After updates at Wave 0.5 / 1 / 2 / 3 (`close`), mirror `artifacts/planner/task.md` (`IsArtifact: true`, NEVER Cloud `execute_bash`) for **Overview -> Progress**, and push `BOARD.html` via `client:view_file(AsUri=true)` -> `render_artifact` at Wave 0.5 / stall alerts / Wave 3 for **Overview -> Generated**.
- **Anti-Deadlock Circuit Breaker**:
  - Cap concurrency at **`<= 3` Cloud subagents per micro-wave** (if a local LLM API key is set, prefer zero-subagent `dev_swarm_dispatch` MCP with `per_worker_timeout_sec=150`).
  - Enforce 4 Anti-Hang rules in every subagent prompt (step cap, `timeout 45` on bash probes/tests, ban `client:*`/package installs/daemons/nested subagents, `FAST_FAIL -> STATUS: BLOCKED` after 2 consecutive env errors).
  - Register with `--conv-id <id> --max-retries 1`; check `conversations:read(only_user_visible_turns=true)` + `swarm-board check-stalls --stall-timeout 240`. On stall/approval freeze: mark `abandoned` immediately, merge completed `N-1` patches first (**Partial Quorum**), allow `<= 1` slimmer respawn, and on `fallback_local_lead` mark `fallback_local` and finish locally via `gemini-code`.

## 3. 4-Wave Pipeline (Mandatory Wave-3 Dual Red-Team)
1. **Wave 0.5 (`@lead` + on-demand `@planner`)**: `swarm-board init --goal "<goal>" --wave "Wave 0.5"` + Overview sync -> freeze `_wave05_contracts.md` (`freeze_signatures.py` + `domain-pack --budget-kb 60`) -> pack `pack_repo_snapshot.py --repo . --auto-3hop --cloud-testable --extra-file "$GEMINI_WORKSPACE_DIR/_wave05_contracts.md" --out "$GEMINI_WORKSPACE_DIR/swarm_snapshot.tar.gz"` -> upload zero-token via `client:view_file(AsUri=true)`. Dispatch `@planner` (Template 1) only if `> 15` files lack a blueprint.
2. **Wave 1 (`@worker-1..3` only, `<= 3`/wave)**: Dispatch Template 2 workers with byte-identical `<= 1.5 KB` `[SHARED PREFIX]`; register in `swarm-board --wave "Wave 1" --conv-id <id> --max-retries 1`; enforce Partial Quorum + `CONTRACT_GAP` routing.
3. **Wave 2 (`@lead`, Local Mac)**: Pull `.patch` via `client:write_to_file(ContribUri=...)` -> `dev_turbo.py apply-patch <w.patch> --repo . --allowed-files <owned...>` -> finish any `fallback_local` shards & root wiring -> pack a fresh **post-Wave-2 merged snapshot** (`--auto-3hop --cloud-testable` + `review_3hop.md`) and upload once via `AsUri=true`.
4. **Wave 3 (Mandatory Dual Red-Team — `@tester` + `@reviewer`)**: Dispatch Template 3 (`@tester`, `<= 15` steps) + Template 4 (`@reviewer`, `<= 15` steps) in parallel sharing the byte-identical post-Wave-2 `[SHARED PREFIX]` -> merge `@tester`'s test `.patch` via `apply-patch --allowed-files` -> run 1 combined local verify (`pytest` + `tsc` + `vitest` + `verify_seams_and_gates.py --repo . --stable-output`) -> fix until `Must fix == 0` -> `swarm-board close` + final Overview sync.
