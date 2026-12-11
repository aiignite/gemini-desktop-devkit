---
name: antigravity-swarm
description: Orchestrate autonomous, zero-popup parallel multi-agent swarms in Gemini Desktop Task mode with a Coordinator, disjoint Named Workers, Wave 0 All-Caller/Sibling Locking, Wave 0.5 Boundary/Index/FK/3D & Manifest-Floor Contract Locking, Target-Scale Real-Entrypoint Gate TDD, and Cold-Start Verifier Clause Auditing.
---

# antigravity-swarm

Run an autonomous team of named parallel workers (`@backend`, `@frontend`, `@tests`, etc.) and an independent read-only quality gate (`@verifier`) backed by `BOARD.md` + `CONTRACTS.md`, with **zero confirmation popups** and **zero dropped spec clauses**.

## Zero-Popup & Runtime Topology Rules

1. **Zero Unrequested MCP Popups**: Workers and coordinators must use confirmation-free built-in `client:*` file/search tools and offline `RequiresNetworkAccess: false` scripts (`dev_turbo.py`, `swarm_ctl.py`), never unrequested `client:execute_mcp` calls.
2. **10KB Cloud Subagent Output Cap**:
   - Local disk tools exist only in the main Desktop conversation; cloud `invoke_subagent` containers have no local disk access and truncate transcripts above `~15 KB`.
   - Prefer **Local Direct Dispatch** (`swarm_ctl.py dispatch`) when a local API key is configured, or cap each cloud `invoke_subagent` output to **`<= 10 KB` (~250 lines)** of compact `hunks`/`ast_ops` or read-only audit findings.
3. **Two-Wave Split for Large Builds (`> 4` Epics or `> 25` Files)**:
   - Split execution into **Wave A** (DB/index migrations, cross-module API/DTO spine, FK-safe persistence, core algorithms) and **Wave B** (UI components, sibling event handlers, 3D/Canvas interactions, shortcuts & polish).

## Wave 0 & Wave 0.5 Contract Lock (`CONTRACTS.md`)

Before dispatching parallel workers, lock these invariants in `CONTRACTS.md`:
1. **All-Caller Default-Arg & Sibling-Handler Trace**: Run `dev_turbo.py trace "<symbol>" --callers-only` to verify default parameters passed by every production caller, cover all sibling entrypoints (`single` + `multi`, `route` + `batch`), and verify upstream pointer/lifecycle timing (`pointerup` vs `pointermove`).
2. **Exact Cross-Shard Signatures, ORM Traps & FK Write Order**:
   - Lock exact service method names/args, API DTO `snake_case <-> camelCase` mappings, and exported TypeScript `interface Props`.
   - Honor `[PK != id]` and `[STR-UUID-TRAP]`, verify existing migration index **leading columns** on rewritten queries, and enforce constraint-safe parent-before-child write ordering on non-deferrable FKs.
3. **Module Boundaries, Manifest Floors & 3D/60fps Hygiene**:
   - Keep cross-module imports clean of `hooks.gate_cmds` boundary violations; tighten minimum package versions in `requirements*.txt` / `package.json` whenever calling newer third-party APIs.
   - Enforce rest-pose bounds caching, `${partId}::${material.uuid}` cloned-material keys, and zero `clippingPlanes` / `needsUpdate = true` resets inside slider `useEffect` cleanups.
4. **Target-Scale ($N_{\text{target}}$) & Real-Entrypoint DoD Map**:
   - Map every spec acceptance clause 1:1 to a test invoking the **real production entrypoint** (never helper-only substitutes or unconstrained mock sessions) plus an $N_{\text{target}}$ scale assertion.

## Role Contracts

1. **`@coordinator`**: Partition 100% of touched files (including sibling handlers, `requirements*.txt`, migrations, and docs) into strictly **disjoint `owned_files`**; mirror progress to `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md`.
2. **`@<domain>` Worker**: Stay strictly inside `owned_files`, implement every assigned spec clause without silent YAGNI drops (tag genuine ceilings with `# shortcut: <limit>, <upgrade trigger>`), and keep files `<= 1000` lines.
3. **`@verifier` (Cold-Start Read-Only Gate)**:
   - For waves touching **`>= 15` files**, spawn a cold-start read-only subagent (`invoke_subagent`) to audit clause-by-clause spec traceability, caller/sibling parity, `dev_turbo.py verify` + `hooks.gate_cmds`, and `dev_turbo.py debt --strict` before marking any design spec `implemented`.
