---
name: run-workflow
description: Run, list, create, and manage reusable multi-stage AI workflows (.agent/workflows/*.md and built-in presets) that chain Gemini Desktop skills (deep-research, design-fast, ponytail, antigravity-swarm, ponytail-review, ponytail-audit, ponytail-debt) with zero-popup tool routing, target-scale real-entrypoint gates, cold-start review, and live sidebar progress tracking.
---

# run-workflow

Orchestrate reusable, multi-stage engineering workflows in Gemini Desktop by chaining skills and stage verification gates with **100% zero-popup execution**, approved-spec anti-drop guarantees, target-scale & `hooks.gate_cmds` verification, cold-start independent review on large waves, and live `artifacts/planner/task.md` progress tracking.

## When to Use

- User invokes `/run-workflow <name> [--research] [--audit] [--auto] [task]` or asks to execute a workflow
- User asks to list workflows (`/run-workflow list` / "列出工作流") or save a reusable pipeline (`/run-workflow save <name>`)
- User describes an end-to-end multi-stage loop (`design -> swarm -> review/audit -> fix -> debt`)

## Mandatory Zero-Popup Execution Rules

1. **Built-In Tools & Offline CLI Only**: Never call external MCP tools via `client:execute_mcp` unless explicitly `@mentioned` by the user. Use confirmation-free `client:grep_search`, `client:list_dir`, `client:view_file`, `client:write_to_file`, `client:replace_file_content`, and offline `client:run_command` (`RequiresNetworkAccess: false`).
2. **Workspace Scratch Isolation**: Write temporary scripts/notes only inside `$GEMINI_WORKSPACE_DIR` (`IsArtifact: true`), never inside the repo root where cleanup triggers popups.
3. **Subagent Popup Guard**: Explicitly instruct every `invoke_subagent` worker not to call `client:execute_mcp` or `RequiresNetworkAccess: true`.

## Workflow Lookup & Commands

1. **Two-Tier Lookup**: Check `<repo>/.agent/workflows/<name>.md` first (scaffolded via `gemini_devkit_setup.py init-config`), falling back to Built-in Presets below.
2. **Stage Guardrails**:
   - **Approved Spec Precedence Over `ponytail`**: Never silently drop or stub committed `docs/design/` clauses under YAGNI/`ponytail`; record genuine environment ceilings with `# shortcut: <limit>, <upgrade trigger>`.
   - **All-Caller Default-Arg & Sibling-Handler Closure**: Trace `dev_turbo.py trace <sym> --callers-only` and sibling handlers (`single` + `multi`, `pointerup` vs `pointermove`) before editing.
   - **Wave A + Wave B Split (`> 25` Files)**: Split large Stage 2 builds into Wave 2A (migrations/indexes, module API boundaries, FK-safe core) and Wave 2B (UI, sibling handlers, 3D/Canvas & shortcuts).
   - **Stage 2 Exit Gate**:
     1) 1:1 automated tests hitting **real production entrypoints** (no helper-only or unconstrained mock substitutes) + **$N_{\text{target}}$** scale benchmarks;
     2) `dev_turbo.py verify <changed_files...>` (runs syntax, line caps, zero `any`, `check_doc_code_paths`, `hooks.verify_cmd`, **and** all `hooks.gate_cmds`) + manifest floor-version check.
   - **Stage 3 Cold-Start Review (`>= 15` Touched Files)**: Spawn a cold-start read-only `ponytail-review` / `ponytail-audit` subagent (`invoke_subagent`) instead of self-certifying in the author context.
   - **Honest Spec Status**: Flip `docs/design/*.md` status to `implemented` only when `Must fix == 0`, `dev_turbo.py check-docs` passes, and all DoD + `gate_cmds` pass.

## Built-in Presets

- **`ponytail-swarm-loop`**: `[optional Stage 0: deep-research]` -> `Stage 1: design-fast + ponytail` -> `Stage 2: antigravity-swarm + fast-file-ops + dev_turbo.py verify` -> `Stage 3: cold-start ponytail-review / ponytail-audit` -> `Stage 4: swarm fix + ponytail-debt (dev_turbo.py debt --strict)`.
- **`feature-e2e`**: `Stage 1: repo-skill-router + design-fast` -> `Stage 2: antigravity-swarm + dev_turbo.py verify` -> `Stage 3: ponytail-review + ponytail-debt`.
- **`audit-and-refactor`**: `Stage 1: ponytail-audit + ponytail-debt` -> `Stage 2: in-place docs/design/ appendix (design-fast + ponytail ultra)` -> `Stage 3: antigravity-swarm + target-scale verify`.
