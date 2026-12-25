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
| **`@monitor`** (Watchdog) | Cloud Read-Only / Local CLI | Zero code writes | Polls `conversations:read`, runs `swarm-board check-stalls`, audits `.patch` scope & cross-shard parity, breaks stalled/looping workers (`respawn_slimmer` / `escalate_to_planner`) |
| **`@tester` & `@reviewer`** | Cloud VM (`Author != Reviewer`) | Tests `.patch` / Read-only | `@redteam-tests` writes real-app/DB integration tests; cold-start `@reviewer` (`gemini-review`) hunts 6 failure classes until `Must fix == 0` |

## 2. Dynamic Sizing, `CONTRACT_GAP` & Overview Pane (`BOARD.md`)
- Trigger when: `> 10` source files, `>= 2` weakly-coupled tiers (`Agent`/`Backend`/`Frontend`/`Tests`), or explicit `multi-agent` / `多代理` / `蜂群` request.
- Resolve `DEVKIT="${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}"` (fallback `<repo>/packages/gemini-desktop-devkit`).
- Track swarm state via `dev_turbo.py swarm-board` (`dev_swarm_board` MCP) -> `$GEMINI_WORKSPACE_DIR/artifacts/swarm/BOARD.md` (renderable to Canvas HTML via `md_to_canvas_html.py`).
- **Hard Boundary**: Workers NEVER edit files outside `Owned Files`; if a shared signature/file is missing, they emit `CONTRACT_GAP: <file:symbol> — <needed change>` and continue/stop cleanly so `@planner` + `@lead` resolve it in Wave 2.

## 3. 4-Wave Multi-Role Pipeline
1. **Wave 0.5 — Contract Freeze, Board Init & Testable Snapshot (`@lead` + optional `@planner`)**:
   - Init overview pane: `python3 "$DEVKIT/engine/dev_turbo.py" swarm-board init --goal "<goal>" --wave "Wave 0.5"`.
   - Freeze contracts (`freeze_signatures.py` + `dev_turbo.py domain-pack <core> --budget-kb 60` -> `_wave05_contracts.md`) and pack Cloud-testable snapshot:
     `python3 "$DEVKIT/skills/gemini-workflow/scripts/pack_repo_snapshot.py" --repo . --auto-3hop --cloud-testable --extra-file "$GEMINI_WORKSPACE_DIR/_wave05_contracts.md" --out "$GEMINI_WORKSPACE_DIR/swarm_snapshot.tar.gz"`
   - Upload zero-token once via `client:view_file(AbsolutePath=..., AsUri=true)` -> `contrib://...`.
   - For `> 15` files or complex cross-tier dependencies, dispatch `@planner` (Template 1 in `references/worker-prompt-template.md`) first to lock the DAG & disjoint `Owned Files`.
2. **Wave 1 — Parallel Cloud Workers + Watchdog Monitoring (`@worker-*`, `@tester`, `@monitor`)**:
   - Dispatch `N >= 2` workers (Template 2) + optional `@redteam-tests` (Template 4) with a **byte-identical `[SHARED PREFIX]`** at the top of every prompt for Prefix KV-Cache hits; register each via `swarm-board upsert`.
   - Monitor progress via `conversations:read(only_user_visible_turns=true)` and `dev_turbo.py swarm-board check-stalls --stall-timeout 300` (for `N >= 4` multi-wave swarms, optionally spawn a dedicated read-only `@monitor` using Template 3). Re-dispatch stalled workers with slimmer scope; route any `CONTRACT_GAP` to `@planner`.
3. **Wave 2 — Owned-Files Atomic Patch Merge & Root Wiring (`@lead`, Local Mac)**:
   - Pull each worker's `contrib://` `.patch` via `client:write_to_file(ContribUri=...)` into `$GEMINI_WORKSPACE_DIR/patches/w<k>.patch`.
   - Apply each worker patch with strict machine-enforced Owned-Files guard & syntax rollback:
     `python3 "$DEVKIT/engine/dev_turbo.py" apply-patch "$GEMINI_WORKSPACE_DIR/patches/w<k>.patch" --repo . --allowed-files <worker_k_owned_files...>`
   - Complete shared root wiring (`main.py`, `routers/__init__.py`, `App.tsx`, migrations) locally.
4. **Wave 3 — Local Full Gates & Cold-Start Review (`@lead` + `@reviewer`)**:
   - Run 1 combined local verify command (`pytest` + `tsc` + `vitest` + `verify_seams_and_gates.py --repo . --stable-output`).
   - Dispatch cold-start `@reviewer` (Template 5, `Author != Reviewer`) until `Must fix == 0`, then close board via `swarm-board close`.
   - *Local API Fallback (No Cloud VM)*: Use `dev_swarm_dispatch` MCP or `python3 "$DEVKIT/engine/swarm_ctl.py" dispatch --repo . --spec-json <workers.json>`.
