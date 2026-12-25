---
name: gemini-swarm
description: 'Multi-role parallel Cloud VM swarm orchestrator (Lead, Planner, Workers, Monitor/Watchdog, Red-Team Tester & Cold-Start Reviewer) with BOARD.md overview pane, shared KV-Cache prefix, Owned-Files patch enforcement & atomic Mac merge. Load for >10-file features, multi-tier (Agent/BE/FE) stacks, or explicit multi-agent tasks (多代理/多智能体/并行开发/蜂群/多角色协作). Skip for <=10-file single-layer edits or read-only reviews.'
---
# gemini-swarm

Multi-role Cloud VM swarm orchestrator inspired by Antigravity Swarm and engineered for Gemini Desktop's dual-plane topology (zero-popup Mac Lead + parallel testable Cloud Linux VM subagents).

## 1. Five-Role Swarm Roster & Dual-Plane Boundaries
| Role | Plane | Authority | Responsibility & Exit Criterion |
| :--- | :--- | :--- | :--- |
| **`@lead`** (Coordinator) | Mac Local (NEVER Cloud bash) | Local repo write | Contract freeze, `--cloud-testable` snapshot upload (`AsUri=true`), `BOARD.md` pane, Owned-Files `apply-patch`, root wiring, final gates |
| **`@planner`** (Architect) | Cloud Read-Only | Zero code writes | Wave 0.5 dependency DAG & disjoint `Owned Files`; on-demand dynamic re-planning when any worker emits `CONTRACT_GAP` |
| **`@worker-*`** (`N >= 2`) | Cloud VM Sandbox | Disjoint `Owned Files` `.patch` | Implements assigned shard, runs Cloud `pytest` + `_ast_probes.py`, exports `.patch` via `stage_for_device`; emits `CONTRACT_GAP:` instead of cross-editing |
| **`@monitor`** (Watchdog) | Cloud Read-Only / Local CLI | Zero code writes | Polls `conversations:read`, runs `swarm-board check-stalls`, audits `.patch` scope & cross-shard parity, breaks stalled/looping workers (`respawn_slimmer` / `escalate_to_planner` / `fallback_local_lead`) |
| **`@tester` & `@reviewer`** | Cloud VM (`Author != Reviewer`) | Tests `.patch` / Read-only | `@redteam-tests` writes real-app/DB integration tests; cold-start `@reviewer` (`gemini-review`) hunts 6 failure classes until `Must fix == 0` |

## 2. Dynamic Sizing, `CONTRACT_GAP` & Overview Pane (`BOARD.md`)
- Trigger when: `> 10` source files, `>= 2` weakly-coupled tiers (`Agent`/`Backend`/`Frontend`/`Tests`), or explicit `multi-agent` / `多代理` / `蜂群` request.
- Resolve `DEVKIT="${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}"` (fallback `<repo>/packages/gemini-desktop-devkit`).
- Track swarm state via `dev_turbo.py swarm-board` (`dev_swarm_board` MCP) -> automatically updates `$GEMINI_WORKSPACE_DIR/artifacts/swarm/BOARD.md`, offline Canvas `BOARD.html`, AND the managed `<!-- SWARM_PROGRESS_START -->` checklist inside `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (preserving existing top-level phases).
- **Right-Side Overview Live Sync (Zero Popups)**: After `swarm-board` updates at Wave 0.5, Wave 1 (dispatch / stall alert), Wave 2, and Wave 3 (`close`), mirror `artifacts/planner/task.md` via Gemini's built-in artifact write (`IsArtifact: true`, NEVER Cloud `execute_bash`) so Gemini.app's right-side **Overview -> Progress** refreshes live; at Wave 0.5, stall alerts, and Wave 3, push `BOARD.html` via `client:view_file(AbsolutePath=<board_html>, AsUri=true)` -> `render_artifact` so the live Swarm dashboard appears under **Overview -> Files and folders -> Generated**.
- **Hard Boundary**: Workers NEVER edit files outside `Owned Files`; if a shared signature/file is missing, they emit `CONTRACT_GAP: <file:symbol> — <needed change>` and continue/stop cleanly so `@planner` + `@lead` resolve it in Wave 2.

## 3. Anti-Deadlock & Zombie-Subagent Circuit Breaker (Mandatory)
Prevent disconnected or approval-stalled subagents from spinning forever and blocking the conversation:
- **Wave Concurrency Cap (`<= 3`)**: Dispatch at most **`3`** Cloud subagents concurrently per micro-wave (`Wave 1a`, `Wave 1b`). If a local LLM API key is configured, prefer zero-subagent `dev_swarm_dispatch` MCP (`per_worker_timeout_sec=150`) to avoid Cloud UI hangs completely.
- **Four-Part Anti-Hang Contract**: Every Cloud subagent prompt MUST include (1) hard step cap (`@planner<=8`, `@worker<=18`, `@tester<=15`, `@monitor<=8`, `@reviewer<=15`), (2) `timeout 45` around every test/probe bash command, (3) strict ban on Mac `client:*` tools, `pip/npm/brew install`, outbound network, daemons, and nested subagents, and (4) `FAST_FAIL` (`<= 2` consecutive unpack/env errors -> return `STATUS: BLOCKED` immediately).
- **Partial Quorum & Single-Retry Fallback (`max_retries=1`)**: Register every subagent with `--conv-id <id> --max-retries 1` and monitor via `conversations:read(only_user_visible_turns=true)` + `swarm-board check-stalls --stall-timeout 240`. If any subagent stops emitting turns, blocks on approval, or exceeds timeout: immediately mark it `abandoned` (cancel/stop it if supported—NEVER wait indefinitely), **merge all completed `N-1` `.patch` files first (Partial Quorum)**, and allow at most `1` slimmer respawn; when `recommended_action == "fallback_local_lead"`, mark `fallback_local` and finish that shard locally on Mac via `gemini-code`.

## 4. 4-Wave Multi-Role Pipeline
1. **Wave 0.5 — Contract Freeze, Board Init & Testable Snapshot (`@lead` + optional `@planner`)**:
   - Init overview pane & right-side sidebar sync: `python3 "$DEVKIT/engine/dev_turbo.py" swarm-board init --goal "<goal>" --wave "Wave 0.5"` (mirror updated `artifacts/planner/task.md` with `IsArtifact: true` and push `BOARD.html` via `client:view_file(AsUri=true)` -> `render_artifact`).
   - Freeze contracts (`freeze_signatures.py` + `dev_turbo.py domain-pack <core> --budget-kb 60` -> `_wave05_contracts.md`) and pack Cloud-testable snapshot:
     `python3 "$DEVKIT/skills/gemini-workflow/scripts/pack_repo_snapshot.py" --repo . --auto-3hop --cloud-testable --extra-file "$GEMINI_WORKSPACE_DIR/_wave05_contracts.md" --out "$GEMINI_WORKSPACE_DIR/swarm_snapshot.tar.gz"`
   - Upload zero-token once via `client:view_file(AbsolutePath=..., AsUri=true)` -> `contrib://...`.
   - For `> 15` files or complex cross-tier dependencies, dispatch `@planner` (Template 1 in `references/worker-prompt-template.md`) first to lock the DAG & disjoint `Owned Files`.
2. **Wave 1 — Bounded Parallel Cloud Workers + Active Watchdog (`@worker-*`, `@tester`, `@monitor`)**:
   - Dispatch `<= 3` concurrent workers per micro-wave (Template 2) + optional `@redteam-tests` (Template 4) with a **byte-identical `[SHARED PREFIX]`** at the top of every prompt for Prefix KV-Cache hits; register each via `swarm-board upsert --conv-id <id> --max-retries 1`.
   - Monitor progress via `conversations:read(only_user_visible_turns=true)` and `dev_turbo.py swarm-board check-stalls --stall-timeout 240` (for `N >= 4` multi-wave swarms, optionally spawn a dedicated read-only `@monitor` using Template 3). Never wait endlessly on a stalled subagent—enforce Partial Quorum + `max_retries=1` -> `fallback_local_lead`; route any `CONTRACT_GAP` to `@planner`.
3. **Wave 2 — Owned-Files Atomic Patch Merge & Root Wiring (`@lead`, Local Mac)**:
   - Pull each completed worker's `contrib://` `.patch` via `client:write_to_file(ContribUri=...)` into `$GEMINI_WORKSPACE_DIR/patches/w<k>.patch`.
   - Apply each worker patch with strict machine-enforced Owned-Files guard & syntax rollback:
     `python3 "$DEVKIT/engine/dev_turbo.py" apply-patch "$GEMINI_WORKSPACE_DIR/patches/w<k>.patch" --repo . --allowed-files <worker_k_owned_files...>`
   - Complete any `fallback_local` shards via `gemini-code` plus shared root wiring (`main.py`, `routers/__init__.py`, `App.tsx`, migrations) locally.
4. **Wave 3 — Local Full Gates & Cold-Start Review (`@lead` + `@reviewer`)**:
   - Run 1 combined local verify command (`pytest` + `tsc` + `vitest` + `verify_seams_and_gates.py --repo . --stable-output`).
   - Dispatch cold-start `@reviewer` (Template 5, `Author != Reviewer`, `<= 15` steps) until `Must fix == 0`, then close board via `swarm-board close` and sync final `artifacts/planner/task.md` (`IsArtifact: true`) + `BOARD.html` (`render_artifact`) to Gemini.app's Overview sidebar.
   - *Zero-Subagent Local API Mode (Fastest, Anti-Hang)*: Use `dev_swarm_dispatch` MCP (`per_worker_timeout_sec=150`) or `python3 "$DEVKIT/engine/swarm_ctl.py" dispatch --repo . --spec-json <workers.json>`.
