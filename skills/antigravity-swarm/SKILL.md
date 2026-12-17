---
name: antigravity-swarm
description: Orchestrate autonomous, zero-popup parallel multi-worker swarms (5-20 files per volume) with Single-Volume Scope Caps, Wave 0.5 AST Signature Freezing, Author-vs-Tester Separation, local resident script execution, and tiered ponytail-review Red-Team Audits.
allowed-tools: client default_api conversations
---
# antigravity-swarm

Orchestrate parallel multi-worker implementation (`5-20` source files) without signature drift or blind self-certification. Follow `plm-fast-file-ops` for zero-popup execution and `antigravity-dev-engine` for coding & TDD rules.

## Script Resolution (Zero `get_skill_resources` Waste)

Prefer resident local scripts directly via `client:run_command` (`RequiresNetworkAccess: false`) instead of loading or rewriting script bodies via `get_skill_resources`:
- `DEVKIT_SKILLS="/Users/wyh/Documents/AIIgnite/AIIgnitePLM/packages/gemini-desktop-devkit/skills"`
- `freeze_signatures.py`: `$DEVKIT_SKILLS/design-fast/scripts/freeze_signatures.py`
- `verify_seams_and_gates.py`: `$DEVKIT_SKILLS/fast-file-ops/scripts/verify_seams_and_gates.py`
- `build_3hop_review_pack.py`: `$DEVKIT_SKILLS/ponytail-review/scripts/build_3hop_review_pack.py`
- `pack_repo_snapshot.py`: `$DEVKIT_SKILLS/run-workflow/scripts/pack_repo_snapshot.py`

## When to Use

- Executing an approved `docs/design/` blueprint or multi-layer feature touching `5-20` files across `2+` shards.

## Steps

1. **Enforce Single-Volume Scope Cap (`<= 20` Source Files)**:
   - Never run a cross-volume big-bang swarm. For multi-volume suites (`00` shared foundation + `01..N` domain modules), complete and verify **`00` first (`Must fix == 0`)**, then execute **one domain volume per swarm**. Split any `> 12`-file volume into Wave A (DB/SDK/Core) -> Wave B (Routes/Pages/Hooks).

2. **Wave 0.5 Deterministic AST Signature Freeze & Disjoint Ownership**:
   - Assign 100% of touched files—including root wiring files (`routers/__init__.py`, shared-prefix routers, `ai_tools/__init__.py`, permission maps, master compliance policies, parent `frontend/src/pages/*.tsx`, Alembic head)—to **exactly one** worker shard.
   - Write shared SDK/`ModuleAPI` stub files to disk first, then run local `python3 "$DEVKIT_SKILLS/design-fast/scripts/freeze_signatures.py"` on all existing callees, ORM tables, and shared-prefix routers to generate `$GEMINI_WORKSPACE_DIR/_wave05_signatures.md`.

3. **Dispatch Feature Workers Separately from `@redteam-tests`**:
   - When using `invoke_subagent`, read `$DEVKIT_SKILLS/antigravity-swarm/references/worker-prompt-template.md` (or fall back to `get_skill_resources`) and inject `_wave05_signatures.md` verbatim (`<= 10 KB` output cap, zero `client:execute_mcp`).
   - Feature workers write ONLY production code (zero mock generators); `@redteam-tests` independently writes full-`app.main:app` + real-DB + external-fixture tests and runs existing domain regression suites.

4. **Deterministic Seam Gate + Tiered `ponytail-review` Red-Team Audit**:
   - Run `plm_turbo.py verify --strict-lines` (or repo-native test/lint) AND local `python3 "$DEVKIT_SKILLS/fast-file-ops/scripts/verify_seams_and_gates.py" --repo <repo_root>` until both exit `0`.
   - Build `$GEMINI_WORKSPACE_DIR/review_3hop.md` locally via `python3 "$DEVKIT_SKILLS/ponytail-review/scripts/build_3hop_review_pack.py"`.
   - **Tiered Review Dispatch**:
     - **Routine Single-Volume (`<= 15` touched files, non-P0 security/auth/migration)**: Run **1 local `ponytail-review` pass** via `client:*` with no cloud snapshot upload.
     - **High-Risk / Large Volume (`> 15` files, cross-repo architecture, or P0 security/auth/migration)**: Pack **only** touched modules + 1-hop contract dirs via `pack_repo_snapshot.py --scope <dirs...>` (target `<= 50` files / `<= 1.5 MB`, never full-repo snapshot), materialize & unpack into `/working_dir/<conv_id>/repo_snapshot/`, and dispatch a cold-start read-only `ponytail-review` subagent capped at **`<= 15` tool steps**.
   - **Gate Threshold & Fresh Delta Re-Verify**:
     - For routine runs, hard-block only on **`Must fix > 0`** and log `Should fix` items as tracked follow-up debt (require `Should fix == 0` only under `--strict` or P0 security/architecture gates).
     - After fixing blocking items locally, verify with a **fresh lightweight Delta subagent (`<= 8` steps)** reading only `delta.patch`, the Round-1 checklist, and concise local test logs (never `send_message` onto a long review subagent history).

## Gotchas

- Never use positive-checklist `@blueprint-auditor` tables; adversarial `ponytail-review` is mandatory.
