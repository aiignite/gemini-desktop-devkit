---
name: antigravity-dev-engine
description: Zero-popup, high-speed Antigravity-style software design and coding engine for Gemini Desktop Task mode across any codebase. Prioritizes confirmation-free built-in tools and offline dev_turbo.py probes, enforces all-caller/sibling tracing, existing-index & FK write-order safety, target-scale benchmarks, 3D/60fps & manifest floor-version hygiene, and runs concurrent gate_cmds verification.
---

# antigravity-dev-engine

Replicate Google Antigravity IDE's `/plan -> /fast -> /swarm` velocity inside Gemini Desktop Task mode for **any repository** by collapsing exploration into `<0.5s` local probes, prioritizing zero-popup built-in tools + offline `RequiresNetworkAccess: false` scripts, and enforcing all 6 structural anti-miss contracts.

## Zero-Popup Tool Routing (Mandatory)

1. **Confirmation-Free Built-In Tools & Offline CLI First**:
   - Prefer `client:grep_search`, `client:find_by_name`, `client:list_dir`, `client:view_file`, `client:replace_file_content`, `client:write_to_file`, and offline `client:run_command` (`RequiresNetworkAccess: false`, invoking `dev_turbo.py` / `patch_engine.py` / `.gemini-devkit.json` hooks).
   - Do **not** invoke external MCP calls via `client:execute_mcp` (`agy-fast:batch_search`, `ast-grep:*`, etc.) unless the user explicitly `@mentions` that MCP server or `dev-turbo` zero-popup MCP is explicitly requested.
2. **Sidebar Task Checklist Discipline**:
   - Track every multi-step run in `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`), updating `- [/]` and `- [x]` in real time at each wave boundary.

## Core 4-Step Workflow

### 1. Turn-1 One-Shot Local Probe (<0.5s, With All-Caller & Sibling Expansion)

Run one offline probe (`RequiresNetworkAccess: false`):

```bash
python3 <devkit>/engine/dev_turbo.py ctx <module_or_keywords...> --files <known_paths...>
python3 <devkit>/engine/dev_turbo.py trace "<symbol>" --callers-only
```

- Load matched repository-local SSOT skills (`.claude/skills/`, `.cursor/skills/`, `.agents/skills/`) via `repo-skill-router`.
- **All-Caller Default-Arg & Sibling-Handler Closure**: Audit what every production caller actually passes (e.g., `scope=None` defaults that could bypass fast paths only active in tests), cover all sibling entrypoints (`moveSingle` + `moveMulti`, HTTP route + batch worker), and verify actual upstream event timing (`pointerup` drop-only vs `pointermove` live-frame).

### 2. `/plan` Gate — Contract Blueprints & 6 Structural Anti-Miss Locks

1. When 2–4 bounded architectural trade-offs exist, call `ask_question` with recommended defaults before editing code.
2. Append post-audit refinements in-place to existing `docs/design/*.md` files rather than creating duplicate `-v2.md` files, and verify every cited file path exists on disk (`dev_turbo.py check-docs`).
3. Lock the **6 Structural Anti-Miss Contracts**:
   - **Existing-Index Leading-Column & Non-Deferrable FK Order**: Match rewritten `WHERE`/`IN`/JSONB predicates against existing migration index leading columns; insert parent rows before updating non-deferrable child FKs.
   - **Module Boundary & Dependency Manifest Floor**: Respect cross-module boundary gates (`hooks.gate_cmds`) and tighten `requirements*.txt` / `package.json` minimum floor versions whenever using newer third-party APIs (e.g. `ortools>=9.9`).
   - **Target-Scale Complexity ($N_{\text{target}}$)**: Avoid Python big-int bit-peeling (`while m: m & -m`) at bit-widths `> 1,000` (use 64-bit word chunking or `int.bit_count()`), and prune $O(N^2)$ solver arcs.
   - **3D WebGL & 60fps Canvas Isolation**: Cache undeformed rest-pose bounding boxes once; key cloned materials by `${partId}::${material.uuid}`; never clear `clippingPlanes` / `needsUpdate = true` inside slider `useEffect` cleanups.

### 3. Speed-Tiered Execution (`/fast` vs. `/swarm`)

- **Approved Spec Precedence**: Never silently drop or stub committed `docs/design/` clauses under YAGNI/`ponytail`; document genuine ceilings with `# shortcut: <limit>, <when to upgrade>`.
- **Tier 1 — Direct `/fast` (`1–6` files)**: Harvest slices once (`dev_turbo.py pack --slices` or `client:view_file(StartLine, EndLine)`) and apply atomic edits (`patch_engine.py` or `client:replace_file_content`).
- **Tier 2 — Parallel `/swarm` (`7+` files or `>25`-file Wave A+B)**: Activate `antigravity-swarm` with disjoint `owned_files` and locked `CONTRACTS.md`.

### 4. Concurrent Verification + `hooks.gate_cmds` + Real-Entrypoint DoD (<10s)

```bash
python3 <devkit>/engine/dev_turbo.py verify <changed_files...> --pytest "tests/..." --vitest "..."
```

- Automatically checks Python syntax, Ruff `F821`, TypeScript relative imports, zero `: any`, `<= 1000`-line caps, Markdown doc code-path existence (`MISSING_DOC_CODE_PATH`), **and** all repository `hooks.gate_cmds` alongside `hooks.verify_cmd`.
- Verify every Definition-of-Done clause against the **real production entrypoint** (never helper-only or unconstrained mock substitutes) and benchmark at **$N_{\text{target}}$**.
