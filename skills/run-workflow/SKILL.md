---
name: run-workflow
description: Run, list, create, and manage reusable multi-stage AI workflows (similar to Antigravity /run-workflow and .agent/workflows/*.md) that chain Gemini Desktop skills (deep-research, ponytail, design-fast, antigravity-swarm, plm-fast-file-ops, ponytail-review, ponytail-audit, ponytail-debt) with per-volume gating, tiered --lite / --local-review / --strict modes, local resident script execution, scoped Stage 3 snapshot sync, deterministic script exit-code checks, and live sidebar progress tracking.
---
# run-workflow

Orchestrate repeatable multi-stage pipelines by dynamically loading SSOT stage skills via `lookup_skills` and tracking live checkboxes in a single local `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`, piggybacked onto substantive tool turns—never in standalone tick-only turns). Follow `plm-fast-file-ops` for zero-popup execution.

## Script Resolution (Zero `get_skill_resources` Waste)

Prefer resident local scripts directly (zero Input/Output token waste; do NOT call `get_skill_resources` to read or re-write script bodies when present locally):
- `DEVKIT_SKILLS="/Users/wyh/Documents/AIIgnite/AIIgnitePLM/packages/gemini-desktop-devkit/skills"`
- `design_preflight.py` / `freeze_signatures.py`: `$DEVKIT_SKILLS/design-fast/scripts/`
- `verify_seams_and_gates.py`: `$DEVKIT_SKILLS/fast-file-ops/scripts/`
- `build_3hop_review_pack.py`: `$DEVKIT_SKILLS/ponytail-review/scripts/`
- `pack_repo_snapshot.py`: `$DEVKIT_SKILLS/run-workflow/scripts/`
Only fall back to `get_skill_resources` + `stage_for_device` / `client:write_to_file(ContribUri=...)` if a script is missing locally.

## Commands & Tiered Modes

- `/run-workflow list`: List `<repo>/.agent/workflows/*.md` + built-in presets below.
- `/run-workflow save <name>`: Read `$DEVKIT_SKILLS/run-workflow/references/workflow-file-schema.md` (or fall back to `get_skill_resources`) and save to `<repo>/.agent/workflows/<name>.md`.
- `/run-workflow <name> [--lite] [--local-review] [--strict] [--research] [--audit] [--auto] <task>`:
  - **`--lite` (default for `<= 8` touched files)**: Local `client:*` edits + local offline tests/gates + 1 local `ponytail-review` pass; skips Stage 1.5/Stage 3 cloud subagents and snapshot upload.
  - **`--local-review` (default for routine single-volume runs `<= 15` files without P0 security/auth/migration/cross-repo architecture changes)**: Runs full Stage 1 -> Stage 1.5 -> Stage 2 locally, then executes **1 local `ponytail-review` pass** via `build_3hop_review_pack.py` in the parent session instead of spawning Round-1 + Round-2 cloud subagents (saves ~50-60% quota per volume).
  - **`--strict` / Full Cloud Red-Team (`> 15` files, cross-repo architecture, or P0 security/auth/migration)**: Enables Stage 3 `--scope` snapshot + cold-start `ponytail-review` subagent (`<= 15` steps) + fresh Delta subagent (`<= 8` steps) when blocking items are fixed, and requires both `Must fix == 0` and `Should fix == 0`.

## Mandatory Stage Exit Gates (Machine-Verified)

1. **Per-Volume Serial Loop, Cache & Context Hygiene**:
   - On multi-volume suites (`00` foundation + `01..N` domain specs) or `> 20`-file cross-domain scopes, run **Stage 1 -> Stage 1.5 -> Stage 2 -> Stage 3 -> Stage 4 on ONE volume at a time** (`00` must reach `Must fix == 0` before `01` starts).
   - **Prefix-Cache & Context Hygiene**: Batch-load **only confirmed required** stage skills in Turn 1 (`lookup_skills`) without speculatively expanding unneeded deferred tools mid-run (preserving prompt prefix cache). Avoid running 2+ heavy coding/analysis chats concurrently in the same 5-hour rolling window, open a **fresh chat** immediately after flipping each volume to `implemented` or finishing heavy research/HTML-report turns before follow-up coding, and prefer `plm_turbo.py pack --slices` / `trace` over full-file reads of 20+ files.
2. **Stage 1 Exit (Preflight-Verified, Signature-Frozen Blueprint)**:
   - Load `design-fast` + `ponytail`; run local `design_preflight.py` AND `freeze_signatures.py` directly before writing the blueprint without dropping committed spec clauses.
3. **Stage 1.5 Exit (Local Deterministic Spec Review — BEFORE Coding)**:
   - Run local `build_3hop_review_pack.py --spec <docs/design/...>` to audit the blueprint against real on-disk function bodies, permission rules, session revocation, module boundaries, and DoD math (zero cloud subagent needed for Stage 1.5).
   - **Hard Gate**: Stage 2 coding CANNOT start until `Must fix == 0` and all false targets / missing `owned_files` / unreachable DoDs are revised in-place in `docs/design/*.md`.
4. **Stage 2 Exit (Local Deterministic `exit_code == 0` Gate)**:
   - Run all compiles, unit tests, and linters **locally** (`client:run_command` with `RequiresNetworkAccess: false`; **NEVER upload NuGet/.venv/node_modules caches to the Cloud VM**). Stage 2 CANNOT exit until BOTH repo verification/tests AND local `verify_seams_and_gates.py` return **`exit_code == 0`**.
   - Prefer single batch-patch scripts over tiny 1-2 file write turns, and run tests with concise output (`-q --tb=short`) while **always preserving full `passed/failed/skipped/warnings` counts and the complete first failure traceback**.
5. **Stage 3 Exit (Tiered `ponytail-review` Red-Team Gate)**:
   - Run local `build_3hop_review_pack.py` (attaching concise local test log results) to produce `$GEMINI_WORKSPACE_DIR/review_3hop.md`.
   - **Under `--lite` or `--local-review`**: Execute 1 thorough local `ponytail-review` pass directly against `review_3hop.md` and on-disk files (zero cloud subagent / snapshot upload).
   - **Under `--strict` / Full Cloud Red-Team**: Pack **only** touched modules and 1-hop shared contract dirs using `--scope` (target `<= 50` files / `<= 1.5 MB`):
     `python3 "$DEVKIT_SKILLS/run-workflow/scripts/pack_repo_snapshot.py" --repo <repo_root> --scope <touched_and_1hop_dirs...> --out "$GEMINI_WORKSPACE_DIR/repo_snapshot.tar.gz" --json`
     Transfer shard(s) + `review_3hop.md` via `client:view_file(AsUri=true)` -> `materialize_contrib`, extract into `/working_dir/<conv_id>/repo_snapshot/`, and dispatch a cold-start read-only `ponytail-review` subagent capped at **`<= 15` tool steps**.
   - **Ban `send_message` re-reviews** on long (`50+` step) subagent histories: after fixing blocking Round-1 findings locally, verify with a **fresh lightweight Delta subagent (`<= 8` steps)** reading only `delta.patch`, the Round-1 checklist, and local test logs.
6. **Stage 4 Exit (Honest `implemented` Flip)**:
   - Fix all blocking findings, re-verify `verify_seams_and_gates.py` == `0`, and flip the single volume's `docs/design/*.md` status to `implemented` (appending audit notes in-place) ONLY when ALL 3 hold:
     1. **Gate Threshold**: Routine runs (`--lite` / `--local-review` / default) reach **`Must fix == 0`** (logging any remaining `Should fix` items as tracked follow-up debt rather than forcing a Round-2 Delta loop); `--strict` / P0 security gates reach **`Must fix == 0` AND `Should fix == 0`** via cold-start independent audit;
     2. Any CI gate claimed in the spec is verified present under `.github/workflows/`;
     3. New schema flags/seeds (e.g., `is_default`, role matrices, permissions) are wired end-to-end in seed data and upstream callers, not merely migrated.

## Built-in Presets

- **`ponytail-swarm-loop`**: `[Stage 0: deep-research]` -> `Stage 1: design-fast + ponytail` -> `Stage 1.5: local build_3hop_review_pack.py --spec` -> `Stage 2: batch edits + local tests + verify_seams_and_gates.py` -> `Stage 3: --local-review (<=15 files) OR --strict --scope snapshot + <=15-step ponytail-review -> <=8-step Delta re-verify` -> `Stage 4: implemented flip + ponytail-debt`.
- **`plm-feature-e2e`**: `Stage 1: plm-domain-router + design-fast` -> `Stage 1.5: local spec pack` -> `Stage 2: local build/test/gates` -> `Stage 3: tiered review + ponytail-debt`.
- **`audit-and-refactor`**: `Stage 1: ponytail-audit + ponytail-debt` -> `Stage 1.5: design-fast appendix` -> `Stage 2: batch fix + local gates` -> `Stage 3: tiered Delta review`.
