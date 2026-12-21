---
name: gemini-file-ops
description: Zero-popup Gemini App local/cloud file routing, batch patching, and 8-second deterministic seam/AST/security verification (`verify_seams_and_gates.py` + `_ast_probes.py`).
allowed-tools: client default_api
---
# gemini-file-ops

Single source of truth (SSOT) for **Gemini App dual-plane tool routing** and **deterministic offline verification**.

## Gemini App Dual-Plane Physics (Local Mac vs. Cloud VM)

- **Local Mac (`client:*`, Connected Folders)**: Holds real repo, Git, and `.venv`. Hard constraints: `<= 4` concurrent `client:*` calls/turn, `RequiresNetworkAccess: false` for zero popups, and a **10s sync timeout** (keep routine commands **`< 8s`** to avoid extra LLM polling turns). Never invoke unrequested external MCP tools.
- **Cloud VM (`execute_bash`, `invoke_subagent`)**: Isolated Linux container with no 4-concurrency cap and full HTML/PDF/Python analysis stack. Use zero-token transfer (`client:view_file(AsUri=true)` -> `materialize_contrib` for local->cloud; `stage_for_device` -> `client:write_to_file(ContribUri=...)` for cloud->local).
- **Resident Local Scripts (Zero `get_skill_resources` Waste)**:
  - `DEVKIT_SKILLS="<repo_root>/packages/gemini-desktop-devkit/skills"`
  - `verify_seams_and_gates.py` (domain-routed fast gate) & `_ast_probes.py` (pure-stdlib, runnable both locally and on Cloud VM snapshots): `$DEVKIT_SKILLS/gemini-file-ops/scripts/`

## Steps

1. **Slice-First Read, Fast Search & Batch Patch (`RequiresNetworkAccess: false`)**:
   - **No Full-File Reads `> 400L`**: Never call `client:view_file` without line bounds on local files `> 400` lines; use `nl -ba <file> | sed -n 'a,bp'` via `client:run_command` (prints exact line numbers while cutting ~85% tokens). For `10+` files, use `python3 engine/dev_turbo.py pack --slices` or `trace "<symbol>"`.
   - **Anchor Before Edit**: Before calling `client:replace_file_content` on large files, run `grep -n` to lock exact start/end line numbers and avoid blind line-range retries.
   - **Fast Cross-Module Search**: Restrict `client:grep_search` to single files or small subfolders; for cross-module search, use `rg -n` (or `grep -rn --exclude-dir=.venv --exclude-dir=node_modules --exclude-dir=__pycache__`) via `client:run_command` to avoid 25s timeouts.
   - Apply `1-3` edits via `client:replace_file_content` / `write_to_file`; apply `4+` edits via a single local batch script (`dev_turbo.py patch` or Python) to bypass the 4-call IPC ceiling. Store scratch files in `$GEMINI_WORKSPACE_DIR` (`IsArtifact: true`).

2. **Two-Tier Deterministic Exit Gate (`RequiresNetworkAccess: false`)**:
   - **Command 1 (Tests, Incremental Typecheck & Line Caps)**: Run repo-native tests (`pytest -q --tb=short` / `dev_turbo.py verify --strict-lines`), preserving full `passed/failed/skipped` counts and the first failure traceback. For frontend TypeScript checks, use `./node_modules/.bin/tsc --noEmit --incremental --tsBuildInfoFile /tmp/plm-tsc.tsbuildinfo` (repeat runs `< 2s`).
   - **Command 2 (Seam, AST & Delta Repo Gates)**:
     - **Iteration / Stage 2 (Default Fast Mode, target `1-6s` sync)**:
       `python3 "$DEVKIT_SKILLS/gemini-file-ops/scripts/verify_seams_and_gates.py" --repo <repo_root>`
       Uses directory-routed `scripts/check_*.py` (per-script timeout `8s` default, configurable via `--gate-timeout`), AST static route-shadowing (upgrading to real `app.main` import when `main.py`/`modules/` change or `--real-app-probe`), diff-scoped `MISSING_REQUIRE_PERMISSION`, pure-stdlib `_ast_probes.py`, and out-of-repo SQLite WAL cache (`_cache_store.py`; pass `--no-cache` or `DEVKIT_DISABLE_CACHE=1` to bypass) with `[P0-BLOCKER]` findings sorted first.
     - **Pre-Commit / Full Audit (`--all-gates`)**: Append `--all-gates` to run the full-repo `scripts/check_*.py` radar.
   - Fix every reported violation until both commands exit `0`. Flip `task.md` checkboxes via targeted `replace_file_content` (not full-file overwrites) to preserve Prompt KV-Cache efficiency.
