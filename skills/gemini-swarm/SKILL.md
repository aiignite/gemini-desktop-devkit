---
name: gemini-swarm
description: Orchestrate Gemini App dual-plane multi-volume execution (5-20 files/volume): Wave 0.5 AST signature freeze, local batch writes, and parallel Cloud VM read-only audit/review subagents.
allowed-tools: client default_api conversations
---
# gemini-swarm

Orchestrate multi-layer feature implementation (`5-20` source files) in Gemini App Desktop without signature drift, IPC bottlenecks, or blind self-certification. Follow `gemini-file-ops` and `gemini-dev-engine`.

## Gemini App Dual-Plane Division (Critical)

Because `invoke_subagent` runs on the **Cloud VM** and cannot directly write to the user's local Connected Folder:
- **Local Mac (Parent Agent)**: Owns all production code writes (using single-turn batch patch scripts for `4+` files to beat the 4-call IPC cap), local `.venv` / `pytest` / `vitest` execution, and 8s `verify_seams_and_gates.py` runs.
- **Cloud VM (`invoke_subagent`)**: Owns **parallel read-only heavy analysis** on materialized `/working_dir/` snapshots—cross-domain research, `@redteam-tests` test-case design, multi-track `gemini-ponytail-audit`, and cold-start Author != Reviewer `gemini-ponytail-review`.

## Steps

1. **Single-Volume Scope Cap (`<= 20` Source Files)**:
   - Execute `00` shared foundation first (`Must fix == 0`), then one domain volume at a time. Split `> 12`-file volumes into Wave A (DB/SDK/Core) -> Wave B (Routes/Pages/Hooks).

2. **Wave 0.5 AST Signature Freeze & Disjoint Ownership**:
   - Assign 100% of touched files (including root routers, permission maps, parent pages, Alembic head) to disjoint ownership shards.
   - Write shared SDK/`ModuleAPI` stubs locally first, then run resident `freeze_signatures.py` to generate `$GEMINI_WORKSPACE_DIR/_wave05_signatures.md`.

3. **Local Batch Implementation + Independent Red-Team Verification**:
   - Apply production code edits locally in clean batches (zero mock generators in production code), then write full-`app.main:app` + real-DB + external-fixture tests and run existing domain regression suites locally.
   - When dispatching parallel Cloud read-only subagents (`invoke_subagent`), load `references/worker-prompt-template.md`, pass one shared `contrib://` URI (`AsUri=true` / `stage_for_device`) so each subagent materializes into its own `/working_dir/` at 0 Token, cap each reply at `<= 4 KB`, and read results with `conversations:read(only_user_visible_turns=true)`.

4. **Deterministic Seam Gate + Tiered Cloud Red-Team Audit**:
   - Run local tests AND `verify_seams_and_gates.py --repo <repo_root>` until both exit `0`.
   - For routine single-volume runs (`<= 15` files, non-P0): run 1 local `gemini-ponytail-review` pass via `build_3hop_review_pack.py`.
   - For `> 15` files, multi-volume, or P0 security/auth/migration: pack 1 closure archive with `pack_repo_snapshot.py --auto-3hop --extra-file "$GEMINI_WORKSPACE_DIR/review_3hop.md"`, upload once (`AsUri` -> `materialize_contrib`), and run a cold-start read-only Cloud `gemini-ponytail-review` subagent (`<= 15` steps; fresh `<= 8`-step Delta subagent after fixes).
