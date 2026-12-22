---
name: gemini-file-ops
description: Base dual-plane local/cloud file routing, file-type-aware batch I/O (bypassing 4-call IPC cap), 1-command verification (verify_seams_and_gates.py + _ast_probes.py), and 0-token md_to_canvas_html.py Canvas preview.
allowed-tools: client default_api
---
# gemini-file-ops

Single source of truth (SSOT) for **Gemini App dual-plane tool routing**, **file-type-aware batch I/O**, and **single-command offline verification**.

## Dual-Plane Physics & Resident Scripts (`DEVKIT_SKILLS="<repo_root>/packages/gemini-desktop-devkit/skills"`)

- **Local Mac (`client:*`)**: `<= 4` concurrent `client:*` calls/turn, `RequiresNetworkAccess: false` (zero popups), **10s sync timeout** (commands `> 10s` background and cost an extra `command_status` turn). Never invoke unrequested external MCP tools.
- **Cloud VM (`execute_bash`, `invoke_subagent`)**: Transfer binary/HTML files zero-token via `client:view_file(AsUri=true)` -> `materialize_contrib` (local->cloud) or `stage_for_device` -> `client:write_to_file(ContribUri=...)` (cloud->local).
- **Resident Scripts**: `$DEVKIT_SKILLS/gemini-file-ops/scripts/{verify_seams_and_gates.py,_ast_probes.py,md_to_canvas_html.py}`.

## High-Throughput Execution Rules

1. **Aggregated Slice Reads & File-Type-Aware Batch Writes (`RequiresNetworkAccess: false`)**:
   - **Ban Large `client:view_file`**: Never call `client:view_file` without narrow line bounds on files `> 300L` (especially `docs/spec-design-index.md` or large ORM/facade files). Combine multi-file searches and line-numbered slices (`rg -n`, `nl -ba <file> | sed -n 'a,bp'`) into **1** fast `< 5s` `client:run_command`.
   - **File-Type-Aware Batch Write**: Lock exact line numbers via `grep -n` before `replace_file_content`. When creating or patching `>= 4` files, route by file type:
     - **`.py` / configs / tests / small scripts (`.json`, `.yaml`, `.md`)**: execute **1** local offline Python batch script (or `dev_turbo.py patch`) instead of splitting across 3–5 LLM turns.
     - **Complex `.tsx` / `.jsx` / nested HTML templates**: prefer clean `client:write_to_file` or `client:replace_file_content` to avoid multi-layer quote-escaping bugs and broken JSX indentation.
   - **Milestone-Only `task.md`**: Update `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`) only at major phase transitions (`2–4` times total), piggybacked onto substantive turns—never burn 25% of `client:*` slots per micro-step.
2. **Single Combined Verification Command**:
   - Merge backend `pytest -q --tb=short`, incremental frontend `./node_modules/.bin/tsc --noEmit --incremental --tsBuildInfoFile /tmp/plm-tsc.tsbuildinfo`, `vitest run`, and `python3 "$DEVKIT_SKILLS/gemini-file-ops/scripts/verify_seams_and_gates.py" --repo <repo_root>` into **1** combined offline `client:run_command` (poll once with `WaitDurationSeconds: 45` if backgrounded) until exit `0`. Always run `verify_seams_and_gates.py` against the full touched diff (append `--all-gates` before commit/audit).
3. **0-Token Canvas Preview (`md_to_canvas_html.py`)**:
   - For design blueprints (`docs/design/*.md`) and feature implementations, convert `.md` locally in `< 0.5s` and `0` generation tokens via `python3 "$DEVKIT_SKILLS/gemini-file-ops/scripts/md_to_canvas_html.py" <file.md> --out "$GEMINI_WORKSPACE_DIR/preview.html"`, transfer zero-token to Cloud VM `artifacts/file_generation/ttl=63d/output/`, and call `google:show_file`. Reserve hand-crafted editorial `html-report` strictly for standalone non-coding analysis/research reports.
