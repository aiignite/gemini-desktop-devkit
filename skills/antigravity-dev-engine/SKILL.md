---
name: antigravity-dev-engine
description: High-speed Antigravity-style software design and coding engine for Gemini Desktop Task mode across any codebase. Compresses multi-round serial exploration into a single <0.5s dev-turbo probe, enforces compact contract blueprints, clarifies bounded trade-offs via ask_question, and executes zero-popup parallel edits or multi-agent swarms with fast concurrent verification.
---

# antigravity-dev-engine

Replicate Google Antigravity IDE's `/plan -> /fast -> /swarm` velocity inside Gemini Desktop Task mode for **any repository** by collapsing cloud-to-local round-trips, eliminating approval popups, and routing dynamically to repository-local SSOT skills.

## When to Use

- Feature analysis, architecture evaluation, or drafting/updating design specs (`docs/`)
- Implementing new modules, APIs, data models, UI pages, or cross-stack refactors
- Debugging complex issues across multiple files or packages
- User requests `/plan`, `/fast`, `/swarm`, or faster engineering workflows

## Sidebar Task Checklist Discipline

Track every multi-step run in `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`):
1. **Turn 1 Complete Skeleton**: Write all top-level phases (`- [ ]`) immediately; mark only the active item `- [/]`.
2. **Dynamic Subtasks**: Before executing a complex phase, nest 2-space indented subtasks (`  - [ ]` / `  - [/]` / `  - [x]`).
3. **Real-Time Checkoffs**: Mark each subtask `[x]` immediately upon completion—never batch-check at the end. Mark a parent `[x]` only after all its subtasks are `[x]`.

## Core 4-Step Workflow

### 1. Turn-1 One-Shot Local Probe (<0.5s, Zero Popups)

Never spend 5–10 serial turns listing directories or reading giant root docs cold. In Turn 1, run ONE probe (prefer MCP `dev-turbo:dev_design_pack`, or offline `dev_turbo.py ctx`):

```text
dev-turbo:dev_design_pack(keywords=["<module_or_topic>"], target_files=["<known_paths>"])
```

- Read the repository's compact architecture map (`docs/AI_MAP.md` if present) or `AGENTS.md` / `CLAUDE.md` only as needed.
- If the probe reveals matching local SSOT skills (`.claude/skills/`, `.cursor/skills/`, `.agents/skills/`), load ONLY the matched `SKILL.md` via `repo-skill-router` before designing or coding.

### 2. `/plan` Gate — Compact Contract Blueprints & Bounded Clarification

1. Synthesize findings immediately from the Turn-1 probe.
2. When 2–4 bounded architectural trade-offs exist (e.g., modal vs. drawer, sync vs. async API, storage layout), call `ask_question` with recommended defaults before editing code.
3. Keep design specs compact (`<= 350` lines): focus on **decisions, data/API/type contract deltas, owned-file sharding, and verification criteria**—never paste hundreds of lines of full implementation code into Markdown.

### 3. Speed-Tiered Execution (`/fast` vs. `/swarm`)

- **Tier 1 — Direct Parallel `/fast` (`1–6` files, `< 800` lines)**:
  - Fetch exact target line ranges in a single batch via `dev-turbo:dev_pack_slices` or parallel `client:view_file(StartLine, EndLine)`.
  - Apply all edits atomically in one turn using `dev-turbo:dev_ast_patch` (anchor hunks or AST symbol ops), `agy-fast:apply_edits`, or parallel `client:replace_file_content`.
- **Tier 2 — Multi-Agent `/swarm` (`7+` files or `800+` new lines across disjoint modules)**:
  - Activate `antigravity-swarm`: lock contracts first, split strictly disjoint `owned_files`, dispatch concurrent codegen (`dev-turbo:dev_swarm_dispatch` or cloud `invoke_subagent` Mode A+), and apply atomically.

### 4. Synchronous Concurrent Verification Gate (<10s)

Run one unified verification call covering all modified files and targeted tests:

```text
dev-turbo:dev_fast_verify(files=["<changed_files...>"], pytest_args="tests/...", vitest_args="...")
```

- Inspect diffs safely via `dev-turbo:dev_git_safe_diff` or built-in `git` MCP (`ServerName="git"`). Never invoke raw shell `git` when the built-in `git` MCP is available.
- Enforce repository guardrails (syntax, undefined symbols, no `: any` / `as any` in TS, file size cap `<= 1000` lines, and project-specific rules from `.gemini-devkit.json`).
