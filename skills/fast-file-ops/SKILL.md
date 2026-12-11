---
name: fast-file-ops
description: Zero-popup, progressive multi-file reading, caller-only symbol tracing, AST/anchor atomic batch patching, and concurrent gate verification for large codebases in Gemini Desktop Task mode. Prioritizes confirmation-free built-in client tools and offline RequiresNetworkAccess=false dev_turbo.py scripts over popup-triggering external MCP calls.
---

# fast-file-ops

A zero-popup, round-trip-minimizing operating guide for searching, slicing, tracing callers, and safely editing multiple files in large repositories.

## Zero-Popup Tool Priority Matrix

| Operation | Primary Choice (100% Zero-Popup) | Optional Zero-Popup `dev-turbo` MCP | Anti-Pattern to Avoid |
| :--- | :--- | :--- | :--- |
| **Turn-1 module & contract probe** | Offline `dev_turbo.py ctx <keywords...>` (`RequiresNetworkAccess: false`) | `dev_design_pack` | Serial `list_dir` walks or cold-reading 50KB+ docs |
| **3-hop static quality & 3D/AST audit** | Offline `dev_turbo.py audit-pack <targets...>` | `dev_audit_pack` | Auditing core services without upstream routes & downstream sinks |
| **All-caller & sibling-handler trace** | `client:grep_search` (scoped) or `dev_turbo.py trace <sym> --callers-only` | `dev_trace_symbol(callers_only=True)` | Unscoped repo-root `find_by_name` or popup-triggering `agy-fast:batch_search` |
| **Reading large files (>300 lines)** | `client:view_file(StartLine, EndLine)` or `dev_turbo.py pack --slices` | `dev_pack_slices` | Reading entire `>1000`-line monoliths or multi-MB logs |
| **Atomic multi-file edits (1–6 files)** | `client:replace_file_content` / `multi_replace_file_content` or offline `swarm_ctl.py apply-batch` | `dev_ast_patch` | Creating throwaway `patch_*.py` scripts in repo root |
| **Shortcut debt & doc-path hygiene** | Offline `dev_turbo.py debt --strict` & `dev_turbo.py check-docs <docs...>` | `dev_debt_scan` | Leaving triggerless `shortcut:` notes or broken paths in `docs/design/` |
| **Concurrent verify + repo `gate_cmds`** | Offline `dev_turbo.py verify <files...> --pytest ... --vitest ...` | `dev_fast_verify` | Skipping cross-module boundary or manifest floor checks when `verify_cmd` is set |

## Core 4-Step Discipline

1. **2-Round Read Budget + Slice +1 Layer**:
   - Run 1 `dev_turbo.py ctx` probe first, then 1 targeted slice read (`view_file(StartLine, EndLine)` or `dev_turbo.py pack --slices`) expanded to cover all sibling state transitions (`start/pause/resume/stop`), sibling UI handlers (`single` vs `multi`, `pointermove` vs `pointerup`), and every caller's default arguments.
2. **Connected-Folder & Stream-Safety Guardrails**:
   - Always pass `RequiresNetworkAccess: false` on local `client:run_command` probes, tests, and verifiers.
   - Never run `client:find_by_name` on repository root or huge `tests/` trees; scope searches to specific subdirectories or use `client:grep_search` / `dev_turbo.py trace`.
   - Write scratch artifacts exclusively to `$GEMINI_WORKSPACE_DIR` (`IsArtifact: true`).
3. **Cross-Layer Contract & Line-Cap Safety**:
   - Trace all callers before altering function defaults, DTO fields, ORM primary keys (`[PK!=id]`), or exported TypeScript interfaces; keep all new and non-exempt files `<= 1000` lines and zero `: any`.
4. **Unified Verify + Gate Ratchets**:
   - Finish every edit wave with `dev_turbo.py verify <changed_files...>`, confirming syntax, relative TS imports, Markdown doc file paths (`MISSING_DOC_CODE_PATH`), and all `.gemini-devkit.json` `hooks.gate_cmds` pass in one pass.
