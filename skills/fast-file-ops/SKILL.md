---
name: fast-file-ops
description: Progressive high-speed multi-file reading, indexing, AST search, and atomic batch editing for large codebases in Gemini Desktop Task mode. Minimizes cloud round-trips and approval popups by combining dev-turbo, agy-fast, ast-grep, and parallel client file tools.
---

# fast-file-ops

A zero-popup, round-trip-minimizing operating guide for searching, inspecting, and safely editing multiple files in large or complex repositories.

## When to Use

- Exploring unfamiliar directories or locating modules, symbols, and call chains
- Inspecting source files larger than 300 lines or avoiding multi-MB logs/JSON dumps
- Coordinating synchronized edits across backend, frontend, config, and test files

## Tool Selection Matrix

| Operation | First Choice (Fastest / Zero-Popup) | Fallback / Large-Scale | Anti-Pattern to Avoid |
| :--- | :--- | :--- | :--- |
| **First-turn module discovery** | `dev-turbo:dev_design_pack` | `docs/AI_MAP.md` or `agy-fast:batch_search` (`files_with_matches`) | Serial `list_dir` walks or cold-reading 50KB+ READMEs |
| **Multi-pattern text/regex search** | `agy-fast:batch_search` (pack 2–20 queries in 1 call) | Parallel `client:grep_search` scoped to target subtree | Unscoped repo-root searches hitting `node_modules` / logs |
| **Structural AST code search** | `ast-grep:find_code` / `find_code_by_rule` | `dev_turbo.py trace` | Fragile multi-line regexes for decorators/JSX/generics |
| **Reading large files (>300 lines)** | `dev-turbo:dev_pack_slices` or `agy-fast:quick_outline` -> exact line ranges | Parallel `client:view_file(StartLine, EndLine)` | Reading entire `>1000`-line files or multi-MB JSON/log files |
| **Editing 1–6 files** | `dev-turbo:dev_ast_patch` or single-turn parallel `client:replace_file_content` | `agy-fast:apply_edits` | Serial 1-file-per-turn edits |
| **Editing 7+ files** | `agy-fast:apply_edits` (`bestEffort: true`) or `antigravity-swarm` batch writer | `dev-turbo:dev_ast_patch` | Creating throwaway `patch_*.py` scripts in repo root |
| **Git diff & commit** | Built-in `git` MCP (`ServerName="git"`) or `dev-turbo:dev_git_safe_diff` | — | Running raw shell `git` commands |

## Core 4-Step Discipline

1. **Narrow Scope in Turn 1**: Always constrain searches to concrete directories (`src/`, `backend/`, `packages/`) and exclude build artifacts, lockfiles, and binary/MB-scale data dumps.
2. **Outline First, Slice Second**: Obtain class/function line bounds via `dev_design_pack` or `agy-fast:quick_outline`, then read only the required ranges in parallel. Never call `view_file` directly on multi-MB `.json` or `.log` files.
3. **Cross-Layer Contract Safety**: Before renaming any DTO field, API parameter, or exported symbol, trace all callers across every layer (`ast-grep` or `batch_search`) and update producer, consumer, and tests in the same edit wave.
4. **Atomic Patch + Fast Verify**: Prefer anchor-based hunks (`start_anchor`/`end_anchor`, `insert_after`) or AST symbol replacement (`dev_ast_patch`) so edits never drift on line numbers, then close with one `dev_fast_verify` call.
