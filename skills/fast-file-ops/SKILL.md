---
name: fast-file-ops
description: Zero-popup local file/search routing, AST/anchor batch patching, and deterministic seam/security/delta-gate verification for polyglot repos. Single source of truth (SSOT) for confirmation-free tool routing and the bundled verify_seams_and_gates.py harness.
allowed-tools: client default_api
---
# fast-file-ops

Single source of truth (SSOT) for **zero-popup local tool routing** and **deterministic offline verification**. Other skills delegate here instead of repeating tool-routing or gate commands.

## When to Use

- Reading, searching, tracing callers, or batch-patching files inside Connected Folders without confirmation popups.
- Running pre-handoff or wave-exit verification across touched backend, agent, migration, and frontend files.

## Zero-Popup Routing Rules

- **No Unrequested External MCP Calls**: Never call `client:execute_mcp` (`agy-fast:*`, `ast-grep:*`, `dev-turbo:*`) unless explicitly `@mentioned` by the user.
- **Built-in & Offline First**: Use `client:grep_search`, scoped `client:find_by_name` (avoiding `node_modules` / `__pycache__`), `client:list_dir`, `client:view_file`, and `client:run_command` with **`RequiresNetworkAccess: false`** (`<= 4` concurrent `client:*` calls/turn).
- **Workspace Fence**: Touch only Connected Folder(s), `$GEMINI_WORKSPACE_DIR`, `$HOME`, and `/tmp`. Store scratch scripts and patch JSONs in `$GEMINI_WORKSPACE_DIR` (`IsArtifact: true`) so `rm` is never run inside the repo.

## Steps

1. **2-Round Read & Batch Patch (`RequiresNetworkAccess: false`)**:
   - Trace callers/outlines in Round 1 (`dev_turbo.py trace "<symbol>" --callers-only` or `ctx` / `pack --slices`), read exact slices in Round 2.
   - Apply `1-3` file edits via `client:replace_file_content` / `write_to_file`, or `4+` file edits via `swarm_ctl.py apply-batch` / `patch_engine.py`.

2. **Run Deterministic 2-Command Exit Gate (`RequiresNetworkAccess: false`)**:
   - **Command 1 (Syntax, Types, Lint, Line Caps & Tests)**:
     `python3 <devkit>/engine/dev_turbo.py verify --strict-lines <changed_files...> --pytest "<new_and_regression_suites>" --vitest "<fe_suites>"` (or repo-native test/lint command when `dev_turbo.py` is absent).
   - **Command 2 (Bundled Seam, Security, Route-Shadowing, ORM-Alembic, SSOT-Catalog & Delta Repo Gates)**:
     Load `scripts/verify_seams_and_gates.py` via `get_skill_resources`, stage it to `$GEMINI_WORKSPACE_DIR/verify_seams_and_gates.py`, and run:
     `python3 "$GEMINI_WORKSPACE_DIR/verify_seams_and_gates.py" --repo <repo_root>`
     Covers delta repo checks, AST security/ORM attribute (`current_user.<attr>`) checks, Alembic `down_revision` git-tracking checks, and workflow SSOT catalog cross-checks (roles, permissions, multi-template `is_default`).
   - Fix every reported violation until **both commands exit `0`**.

## Gotchas

- Never dismiss repo `check_*.py` failures as "historical noise" manually; `scripts/verify_seams_and_gates.py` already filters out untouched historical files and reports ONLY violations attributable to your touched files.
- Preserve binary files (`.png/.dll/.whl/.zip/.glb`) during packaging; normalize line endings on text extensions only.
