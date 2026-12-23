---
name: gemini-workflow
description: >-
  Antigravity-style executable workflow orchestrator (/gemini-workflow) for multi-volume (>=2 volumes / >15 files),
  auto-swarm escalation, reusable `.agent/workflows/*.md` + script storage, or --strict adversarial reviews.
  Do NOT load for standard single-volume feature planning or <=15-file implementation (use gemini-plan and/or gemini-dev-engine directly).
---
# gemini-workflow

Antigravity-style `run-workflow` orchestrator with reusable workflow/script storage (`.agent/workflows/<name>.md` + `.agent/workflows/scripts/`), quantitative `auto_swarm` escalation, and Author != Reviewer isolation. Follow `gemini-file-ops` for zero-popup offline execution.

## Modes, Storage & Executable Runner (`workflow_runner.py`)

- **Commands (`/gemini-workflow list | save <name> | plan <name> | run-stage <name> <N> | <preset> [flags] <task>`)**:
  - `python3 "$DEVKIT_SKILLS/gemini-workflow/scripts/workflow_runner.py" list --repo <repo>` — list saved `.agent/workflows/*.md` and reusable companion scripts.
  - `python3 "$DEVKIT_SKILLS/gemini-workflow/scripts/workflow_runner.py" save --repo <repo> --name <kebab> --description "..." [--auto-swarm] [--stage "Title|run_cmd|gate_cmd"] [--script-file <path>]` — persist reusable workflow definitions and companion scripts under `.agent/workflows/scripts/` for future design/dev sessions.
  - `python3 "$DEVKIT_SKILLS/gemini-workflow/scripts/workflow_runner.py" plan --repo <repo> --name <kebab> --files <targets...> [--volumes N] [--strict]` — parse stages and deterministically decide `invoke_swarm`.
  - `python3 "$DEVKIT_SKILLS/gemini-workflow/scripts/workflow_runner.py" run-stage --repo <repo> --name <kebab> --stage <N>` — execute stored stage `run:` scripts and `gate:` checks offline (`RequiresNetworkAccess: false`).
- **Flags & Presets**: `--lite` (`<= 8` files) · `--local-review` (`<= 15` files non-P0) · `--strict` (cold-start Cloud `gemini-ponytail-review` subagent) · Presets: `ponytail-swarm-loop`, `feature-e2e`, `audit-and-refactor` (schema in `references/workflow-file-schema.md`).

## Automatic `gemini-swarm` Escalation Rule (`auto_swarm`)

Automatically load and invoke `gemini-swarm` when **any** of these quantitative conditions holds (evaluated by `workflow_runner.py plan`):
1. Multi-volume suite (`>= 2` volumes `00..N`);
2. Single-volume change exceeds `15` source files OR fans out across `>= 3` disjoint top-level modules (`>= 6` files total);
3. `--strict` mode touching shared facades, DB migrations, or RBAC/security boundaries requiring Orchestrator vs cold-start Verifier isolation;
4. User prompt explicitly requests `多代理`/`多智能体`/`multi-agent`/`--swarm`, or the workflow frontmatter sets `auto_swarm: true`.
- **Anti-Bloat Floor**: For `<= 15` files in 1–2 tightly coupled modules, stay on `gemini-dev-engine` local batching (do NOT auto-invoke `gemini-swarm`).

## Mandatory Multi-Volume Stage Exit Gates

1. **Per-Volume Serial Loop & Anti-Compaction Handoff**: Execute **one volume at a time** (`00` foundation hits `Must fix == 0` before `01` starts); emit a `<= 5`-line handoff summary after closing each volume.
2. **Stage 1 & 1.5 (Preflight Blueprint + Local Spec Pack)**: Run `design_preflight.py --keywords ...` + `freeze_signatures.py`, draft blueprint (via `gemini-plan`), and verify `build_3hop_review_pack.py --spec <docs/design/...>` hits `Must fix == 0`.
3. **Stage 2 Exit (Combined Domain Regression + Full-Diff Seam Gate)**: Run domain tests, incremental `tsc`, and `verify_seams_and_gates.py --repo <repo_root>` in 1 combined offline command until exit `0`.
4. **Stage 3 Exit (Author != Reviewer Cloud Isolation under `--strict`)**:
   - Build `$GEMINI_WORKSPACE_DIR/review_3hop.md` via `build_3hop_review_pack.py` and pack 1 zero-popup plain-text snapshot (auto-including `AGENTS.md` + bounded 2-hop callee bodies):
     `python3 "$DEVKIT_SKILLS/gemini-workflow/scripts/pack_repo_snapshot.py" --repo <repo_root> --auto-3hop --extra-file "$GEMINI_WORKSPACE_DIR/review_3hop.md" --out "$GEMINI_WORKSPACE_DIR/review_pkg.md" --json`
   - Transfer once via `client:view_file(AsUri=true)` -> `materialize_contrib` to `/working_dir/<cid>/review_pkg.md` (zero Cloud VM `execute_bash`), then launch a cold-start `gemini-ponytail-review` subagent (`<= 15` steps; read back via `conversations:read(only_user_visible_turns=true)`).
5. **Stage 4 & 5 Exit (`implemented` Lock & Suite Closure)**: Flipping `docs/design/*.md` to `implemented` requires `gemini-ponytail-audit` confirming `Must fix == 0` (`Should fix == 0` under `--strict`), `verify_seams_and_gates.py --all-gates` clean, single Alembic head, and honest `Not checked` disclosure.
