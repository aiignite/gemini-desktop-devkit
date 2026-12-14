---
name: run-workflow
description: Run, list, create, and manage reusable multi-stage AI workflows (similar to Antigravity /run-workflow and .agent/workflows/*.md) that chain Gemini Desktop skills (deep-research, ponytail, design-fast, antigravity-swarm, fast-file-ops, ponytail-review, ponytail-audit, ponytail-debt) with per-volume gating, deterministic script exit-code checks, and live sidebar progress tracking.
allowed-tools: client default_api conversations
---
# run-workflow

Orchestrate repeatable multi-stage pipelines by dynamically loading SSOT stage skills via `lookup_skills` and tracking live checkboxes in `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`). Follow `fast-file-ops` for zero-popup execution.

## Commands

- `/run-workflow list`: List `<repo>/.agent/workflows/*.md` + built-in presets below.
- `/run-workflow save <name>`: Load `references/workflow-file-schema.md` via `get_skill_resources` and save to `<repo>/.agent/workflows/<name>.md`.
- `/run-workflow <name> [--research] [--audit] [--auto] <task>`: Execute pipeline (`--research` adds Stage 0 `deep-research`; `--audit` uses `ponytail-audit` in Stage 3; `--auto` runs `ponytail full` unattended).

## Mandatory Stage Exit Gates (Machine-Verified)

1. **Per-Volume Serial Loop (Ban Multi-Spec Big-Bang)**:
   - On multi-volume suites (`00` foundation + `01..N` domain specs) or `> 20`-file cross-domain scopes, run **Stage 1 -> Stage 2 -> Stage 3 -> Stage 4 on ONE volume at a time** (`00` must reach `Must fix == 0` before `01` starts).
2. **Stage 1 Exit (Signature-Frozen Blueprint)**:
   - Load `design-fast` + `ponytail`; freeze existing callee/ORM/route signatures via `freeze_signatures.py` without dropping committed spec clauses.
3. **Stage 2 Exit (Deterministic `exit_code == 0` Gate)**:
   - Load `antigravity-swarm` (or `antigravity-dev-engine` for `<= 4` files) + `fast-file-ops`; Stage 2 CANNOT exit until BOTH `dev_turbo.py verify --strict-lines` (or repo-native test/lint) AND `verify_seams_and_gates.py` return **`exit_code == 0`**.
4. **Stage 3 Exit (Full-Visibility Adversarial Red-Team Gate)**:
   - Load `ponytail-review` (or `ponytail-audit`); generate the 3-hop host pack via `build_3hop_review_pack.py` so 100% of sibling routers and host callees are visible (locally or via `materialize_contrib` to a cold-start subagent).
5. **Stage 4 Exit (Honest `implemented` Flip)**:
   - Fix all `Must fix` and `Should fix` items, re-verify `verify_seams_and_gates.py` == `0`, and flip the single volume's `docs/design/*.md` status to `implemented` (appending audit notes in-place) ONLY when `Must fix == 0` and `Should fix == 0`.

## Built-in Presets

- **`ponytail-swarm-loop`**: `[Stage 0: deep-research]` -> `Stage 1: design-fast + ponytail` -> `Stage 2: antigravity-swarm + antigravity-dev-engine + fast-file-ops` -> `Stage 3: ponytail-review` -> `Stage 4: antigravity-dev-engine + fast-file-ops + ponytail-debt`.
- **`feature-e2e`**: `Stage 1: repo-skill-router + design-fast` -> `Stage 2: antigravity-swarm + fast-file-ops` -> `Stage 3: ponytail-review + ponytail-debt`.
- **`audit-and-refactor`**: `Stage 1: ponytail-audit + ponytail-debt` -> `Stage 2: design-fast (in-place appendix)` -> `Stage 3: antigravity-dev-engine + fast-file-ops`.
