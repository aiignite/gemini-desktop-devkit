---
name: gemini-swarm
description: 'Gemini-native parallel Cloud VM swarm orchestrator (Mandatory @lead + @worker-* + Wave-3 Dual Red-Team @tester & @reviewer; on-demand @planner) with live Overview Progress/BOARD.html sync, Owned-Files patch guard & anti-deadlock circuit breaker. Load for >10-file features, multi-tier (Agent/BE/FE) stacks, or explicit multi-agent tasks (多代理/多智能体/并行开发/蜂群/红方测试). Skip for <=10-file single-layer edits or read-only reviews.'
---
# gemini-swarm

Gemini-native parallel Cloud VM swarm orchestrator engineered for `Gemini.app`'s real dual-plane topology (zero-popup Mac `@lead` + isolated one-shot Cloud Linux VM subagents).

## 1. Gemini-Native Optimal Roster ("3 Mandatory Core + 1 On-Demand")
| Role | Mode | Plane & Cap | Responsibility & Exit Criterion |
| :--- | :---: | :--- | :--- |
| **`@lead`** (Coordinator + Built-in Watchdog) | **Mandatory** | Mac Local (NEVER Cloud bash) | Contract freeze, `--cloud-testable` snapshot upload (`AsUri=true`), `swarm-board` Watchdog + right-side Overview sync (`task.md` + `BOARD.html`), Owned-Files `apply-patch`, root wiring, final local gates |
| **`@worker-*`** (Feature Workers) | **Mandatory (Wave 1)** | Cloud VM (`<= 3`/wave, `<= 18` steps) | Implements disjoint `Owned Files`, runs bounded Cloud smoke tests (`timeout 45 pytest` + `_ast_probes.py`), exports `.patch` via `stage_for_device`; emits `CONTRACT_GAP:` instead of cross-editing |
| **`@tester`** (Red-Team Tester) | **Mandatory (Wave 3)** | Cloud VM (`<= 15` steps, parallel with `@reviewer`) | Runs on the **post-Wave-2 merged codebase** with zero author bias; writes real-router/DB/403-negative/boundary integration tests obeying all 4 Anti-Tautological Rules and exports test `.patch` |
| **`@reviewer`** (Cold-Start Red-Team Reviewer) | **Mandatory (Wave 3)** | Cloud VM (`<= 15` steps, `Author != Reviewer`) | Hunts all 6 adversarial failure classes **plus cross-shard API/DTO/enum contract parity** until `Must fix == 0` |
| **`@planner`** (Architect) | **On-Demand** | Cloud Read-Only (`<= 8` steps) | Dispatched ONLY when `> 15` files lack an approved `/plan` blueprint, or when any worker emits `CONTRACT_GAP` requiring DAG re-partitioning |

> **Why No Standalone `@monitor` Subagent**: `Gemini.app` subagents are isolated one-shot VMs that cannot run background polling loops against sibling workers. Runtime stall detection & circuit breaking belong to **`@lead` + `swarm-board`**, write-scope enforcement belongs to **`apply-patch --allowed-files`**, and cross-shard contract parity belongs to **Wave 3 `@reviewer`**—zero wasted concurrency slots.

## 2. Dynamic Sizing, Right-Side Overview Sync & `CONTRACT_GAP`
- Trigger when: `> 10` source files, `>= 2` weakly-coupled tiers (`Agent`/`Backend`/`Frontend`/`Tests`), or explicit `multi-agent` / `多代理` / `蜂群` / `红方测试` request.
- Resolve `DEVKIT="${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}"` (fallback `<repo>/packages/gemini-desktop-devkit`).
- Track swarm state via `dev_turbo.py swarm-board` (`dev_swarm_board` MCP) -> automatically updates `$GEMINI_WORKSPACE_DIR/artifacts/swarm/BOARD.md`, offline Canvas `BOARD.html`, AND the managed `<!-- SWARM_PROGRESS_START -->` checklist inside `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (preserving existing top-level phases).
- **Right-Side Overview Live Sync (Zero Popups)**: After `swarm-board` updates at Wave 0.5, Wave 1, Wave 2, and Wave 3 (`close`), mirror `artifacts/planner/task.md` via Gemini's built-in artifact write (`IsArtifact: true`, NEVER Cloud `execute_bash`) so `Gemini.app`'s right-side **Overview -> Progress** refreshes live; at Wave 0.5, stall alerts, and Wave 3, push `BOARD.html` via `client:view_file(AbsolutePath=<board_html>, AsUri=true)` -> `render_artifact` so the live Swarm dashboard appears under **Overview -> Files and folders -> Generated**.
- **Hard Boundary**: Workers NEVER edit files outside `Owned Files`; if a shared signature/file is missing, they emit `CONTRACT_GAP: <file:symbol> — <needed change>` and stop cleanly so `@planner` + `@lead` resolve it in Wave 2.

## 3. Anti-Deadlock & Zombie-Subagent Circuit Breaker (Mandatory)
- **Wave Concurrency Cap (`<= 3`)**: Dispatch at most **`3`** Cloud subagents concurrently per micro-wave (`Wave 1a`, `Wave 1b`). If a local LLM API key is configured, prefer zero-subagent `dev_swarm_dispatch` MCP (`per_worker_timeout_sec=150`) to eliminate Cloud UI hangs completely.
- **Four-Part Anti-Hang Contract**: Every Cloud subagent prompt MUST include (1) hard step cap (`@planner<=8`, `@worker<=18`, `@tester<=15`, `@reviewer<=15`), (2) `timeout 45` around every test/probe bash command, (3) strict ban on Mac `client:*` tools, `pip/npm/brew install`, outbound network, daemons, and nested subagents, and (4) `FAST_FAIL` (`<= 2` consecutive unpack/env errors -> return `STATUS: BLOCKED` immediately).
- **Partial Quorum & Single-Retry Fallback (`max_retries=1`)**: Register every subagent with `--conv-id <id> --max-retries 1` and monitor via `conversations:read(only_user_visible_turns=true)` + `swarm-board check-stalls --stall-timeout 240`. If any subagent stops advancing, hits an approval stall, or exceeds timeout: immediately mark it `abandoned` (cancel/stop if supported—NEVER wait indefinitely), **merge all completed `N-1` `.patch` files first (Partial Quorum)**, and allow at most `1` slimmer respawn; when `recommended_action == "fallback_local_lead"`, mark `fallback_local` and finish that shard locally on Mac via `gemini-code`.

## 4. 4-Wave Execution Pipeline (Mandatory Dual Red-Team Close)
1. **Wave 0.5 — Contract Freeze, Board Init & Testable Snapshot (`@lead` + on-demand `@planner`)**:
   - Init board & Overview sync: `python3 "$DEVKIT/engine/dev_turbo.py" swarm-board init --goal "<goal>" --wave "Wave 0.5"` (mirror `artifacts/planner/task.md` with `IsArtifact: true` and push `BOARD.html` via `render_artifact`).
   - Freeze contracts (`freeze_signatures.py` + `dev_turbo.py domain-pack <core> --budget-kb 60` -> `_wave05_contracts.md`) and pack Cloud-testable snapshot:
     `python3 "$DEVKIT/skills/gemini-workflow/scripts/pack_repo_snapshot.py" --repo . --auto-3hop --cloud-testable --extra-file "$GEMINI_WORKSPACE_DIR/_wave05_contracts.md" --out "$GEMINI_WORKSPACE_DIR/swarm_snapshot.tar.gz"`
   - Upload zero-token once via `client:view_file(AbsolutePath=..., AsUri=true)` -> `contrib://...`.
   - Dispatch `@planner` (Template 1 in `references/worker-prompt-template.md`, `<= 8` steps) ONLY if `> 15` files lack an approved blueprint or cross-tier DAG boundaries are ambiguous.
2. **Wave 1 — Bounded Parallel Feature Workers (`@worker-1..3` only, `<= 3`/wave)**:
   - Dispatch `<= 3` concurrent `@worker-*` subagents per micro-wave (Template 2, `<= 18` steps) with a **byte-identical `[SHARED PREFIX]`** for Prefix KV-Cache hits; register each via `swarm-board upsert --wave "Wave 1" --conv-id <id> --max-retries 1`.
   - `@lead` monitors via `conversations:read(only_user_visible_turns=true)` + `swarm-board check-stalls --stall-timeout 240`, enforcing Partial Quorum + `max_retries=1` -> `fallback_local_lead` and routing any `CONTRACT_GAP` to `@planner`.
3. **Wave 2 — Owned-Files Atomic Patch Merge, Root Wiring & Merged Snapshot (`@lead`, Local Mac)**:
   - Pull each completed worker's `contrib://` `.patch` via `client:write_to_file(ContribUri=...)` into `$GEMINI_WORKSPACE_DIR/patches/w<k>.patch`.
   - Apply each patch with machine-enforced Owned-Files scope guard & syntax rollback:
     `python3 "$DEVKIT/engine/dev_turbo.py" apply-patch "$GEMINI_WORKSPACE_DIR/patches/w<k>.patch" --repo . --allowed-files <worker_k_owned_files...>`
   - Complete any `fallback_local` shards via `gemini-code` plus shared root wiring (`main.py`, `routers/__init__.py`, `App.tsx`, migrations), then pack a **fresh post-Wave-2 merged snapshot** (`--auto-3hop --cloud-testable` + `review_3hop.md`) and upload once via `client:view_file(AsUri=true)` -> `contrib://...`.
4. **Wave 3 — Mandatory Red-Team Dual Gate (`@tester` + `@reviewer`, 2 Parallel Cloud Subagents)**:
   - Dispatch **`@tester`** (Template 3, `<= 15` steps) and **`@reviewer`** (Template 4, `<= 15` steps) in parallel sharing the **byte-identical post-Wave-2 `[SHARED PREFIX]`**; register both in `swarm-board --wave "Wave 3"`.
   - Pull & merge `@tester`'s test `.patch` via `apply-patch --allowed-files <test_files...>`, run 1 combined local Mac verification gate (`pytest` + `tsc` + `vitest` + `verify_seams_and_gates.py --repo . --stable-output`), remediate all `Must fix` findings until `Must fix == 0`, then run `swarm-board close` and sync final `artifacts/planner/task.md` (`IsArtifact: true`) + `BOARD.html` (`render_artifact`).
   - *Zero-Subagent Local API Mode (Fastest, Anti-Hang)*: Use `dev_swarm_dispatch` MCP (`per_worker_timeout_sec=150`) or `python3 "$DEVKIT/engine/swarm_ctl.py" dispatch --repo . --spec-json <workers.json>`.
