---
name: gemini-workflow
description: >-
  Multi-volume (>=2 volumes / >15 files) or --strict adversarial cloud-review orchestrator (/gemini-workflow). Do NOT load for standard single-volume feature planning or <=15-file implementation (use gemini-design and/or gemini-dev-engine directly to avoid Turn-1 skill bloat).
---
# gemini-workflow

Orchestrate multi-volume suites (`>= 2` volumes), high-risk shared-facade/migration waves, or explicit `/gemini-workflow` commands with Author != Reviewer isolation. Follow `gemini-file-ops` for dual-plane batch I/O.

## Modes & Presets (`/gemini-workflow list | save <name> | <preset> [flags] <task>`)

- **Flags**: `--lite` (`<= 8` files, local gate + 1 local 3-hop pass) · `--local-review` (`<= 15` files non-P0, local `build_3hop_review_pack.py`) · `--strict` (`>= 2` volumes, `> 15` files, or migrations/RBAC/shared facades: mandatory cold-start Cloud `gemini-ponytail-review` subagent).
- **Presets**: `ponytail-swarm-loop` · `feature-e2e` · `audit-and-refactor` (schema in `references/workflow-file-schema.md`).

## Mandatory Multi-Volume Stage Exit Gates

1. **Per-Volume Serial Loop & Anti-Compaction Handoff**:
   - Execute **one volume at a time** (`00` foundation must hit `Must fix == 0` before `01` starts).
   - After closing a volume, emit a `<= 5`-line handoff summary and recommend a fresh chat before starting the next volume to prevent context compaction.
2. **Stage 1 & 1.5 (Preflight Blueprint + Local Spec Pack)**:
   - Run `design_preflight.py --keywords ...` + `freeze_signatures.py` in 1 command, draft blueprint, and verify local `build_3hop_review_pack.py --spec <docs/design/...>` hits `Must fix == 0` before Stage 2.
3. **Stage 2 Exit (Combined Domain Regression + Full-Diff Seam Gate)**:
   - Run current + all prior-volume domain tests, incremental `tsc`, and `verify_seams_and_gates.py --repo <repo_root>` in 1 combined offline command until `exit_code == 0`.
4. **Stage 3 Exit (Author != Reviewer Cloud Isolation under `--strict`)**:
   - Build `$GEMINI_WORKSPACE_DIR/review_3hop.md` via `build_3hop_review_pack.py` and pack 1 deterministic snapshot:
     `python3 "$DEVKIT_SKILLS/gemini-workflow/scripts/pack_repo_snapshot.py" --repo <repo_root> --auto-3hop --extra-file "$GEMINI_WORKSPACE_DIR/review_3hop.md" --out "$GEMINI_WORKSPACE_DIR/review_pkg.tar.gz" --json`
   - Transfer once via `client:view_file(AsUri=true)` -> `materialize_contrib` -> unpack to `/working_dir/<cid>/repo_snapshot/` (`chmod -R a+rX`), then launch a cold-start `gemini-ponytail-review` subagent (`<= 15` steps; read back via `conversations:read(only_user_visible_turns=true)`). Use a fresh `<= 8`-step Delta subagent for re-checks.
5. **Stage 4 & 5 Exit (`implemented` Lock & Suite Closure)**:
   - Flipping `docs/design/*.md` to `implemented` requires independent `gemini-ponytail-audit` confirming `Must fix == 0` (`Should fix == 0` under `--strict`), `verify_seams_and_gates.py --all-gates` clean, single Alembic head, and honest `Not checked` disclosure.
