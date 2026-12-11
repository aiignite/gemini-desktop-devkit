---
name: design-fast
description: High-speed Antigravity /plan-style architecture and feature design skill for any polyglot repository. Replaces multi-turn exploration with a <0.5s dev_turbo.py probe and produces contract-first Executable Blueprints with Wave A+B splitting, existing-index & FK-order audits, all-caller default-arg & sibling-handler tracing, 3D/60fps & manifest floor rules, and 1:1 real-entrypoint DoD test maps.
---

# design-fast

Deliver Antigravity `/plan`-speed feature analysis and `docs/design/` specifications in 2 turns across **any repository** by collapsing exploration into a single `<0.5s` offline `dev_turbo.py` probe and writing compact, contract-first Executable Blueprints.

## When to Use

- Analyzing feature requirements or auditing multi-file module gaps to design an optimization/refactor plan
- Drafting or updating specifications under `docs/design/` or `docs/plans/`
- Preparing a disjoint file-sharded Swarm blueprint before `/fast`, `/swarm`, or `/run-workflow` execution

## Core Steps

### 1. Turn-1 One-Shot Design Probe (<0.5s, Zero Popups)

1. Initialize `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`).
2. Run **one** offline probe (`RequiresNetworkAccess: false`):
   ```bash
   python3 <devkit>/engine/dev_turbo.py ctx <keywords...> --files <target_files...>
   python3 <devkit>/engine/dev_turbo.py trace "<symbol>" --callers-only
   ```
   (Automatically invokes `.gemini-devkit.json` `hooks.design_pack_cmd` when configured, and discovers matching local skills in `.claude/skills/`, `.cursor/skills/`, `.agents/skills/`.)
3. **In-Place Audit & Iteration Rule**:
   - When remediating audit/review findings for a feature that already has a `docs/design/*.md` spec, **append an incremental versioned appendix in-place** instead of creating duplicate `-v2.md` files, and verify every cited file path exists on disk (`dev_turbo.py check-docs`).
4. **Scope Tiering & Two-Wave Split**:
   - **Standard Scope (`1–4` epics / `< 20` files)**: Single compact blueprint (`<= 350` lines).
   - **Large Multi-Epic / Greenfield (`> 4` epics or `> 25` files)**: Up to `<= 450` lines with mandatory **Wave A** (migrations/indexes, cross-module API/DTO spine, FK-safe persistence, core algorithms) + **Wave B** (UI components, sibling handlers, 3D/Canvas interactions, shortcuts).
5. **Enforce All 6 Structural Anti-Miss Locks**:
   - **All-Caller Default-Arg & Sibling-Handler Closure**: Check what every production caller actually passes (e.g. `scope=None` defaults), include all sibling entrypoints (`single` + `multi`, HTTP route + batch worker), and verify actual upstream event timing (`pointerup` drop-only vs `pointermove` per-frame).
   - **Existing-Index Leading-Column & Non-Deferrable FK Order**: Match rewritten `WHERE`/`IN`/JSONB predicates against existing migration index leading columns; sequence parent inserts before child FK updates on non-deferrable FKs.
   - **Module Boundaries & Dependency Manifest Floors**: Route cross-module calls through public API/DTO boundaries (`hooks.gate_cmds` clean) and tighten minimum version bounds in `requirements*.txt` / `package.json` whenever adopting newer library APIs.
   - **Target-Scale Complexity ($N_{\text{target}}$)**: State explicit production cardinalities ($N_{\text{target}}$); avoid Python big-int bit-peeling (`while m: m & -m`) at bit-widths `> 1,000` (use 64-bit word chunking or `int.bit_count()`), and prune $O(N^2)$ solver arcs.
   - **3D WebGL & 60fps Canvas Isolation**: Snapshot undeformed rest-pose bounding boxes once; key cloned materials by `${partId}::${material.uuid}`; mutate `THREE.Plane` in-place without clearing `clippingPlanes` / `needsUpdate = true` inside slider `useEffect` cleanups.

### 2. Clarify Bounded Trade-Offs via `ask_question`

If 2–4 genuine architectural choices exist, call `ask_question` with recommended defaults right after Turn 1; otherwise write the blueprint directly.

### 3. Write 9-Section Executable Blueprint

1. **Header, Target-Load Baseline ($N_{\text{target}}$) & Decisions (`D1–Dn`)**
2. **Current State Audit & Gap Matrix (`F01–Fn`)** (`file:line`, all callers & sibling handlers)
3. **Data Model, Existing-Index Parity & FK-Safe Write Contract Table**
4. **Cross-Language Canonical IDs, Public Module API / HTTP / IPC & Manifest Floor Table**
5. **Frontend Type Delta Summary** (zero `any`, `<= 1000` lines/file)
6. **Frontend UI, 3D/Canvas Lifecycle & Keyboard Shortcut Contract**
7. **AI / Worker / Cloud / Runtime Topology Hooks**
8. **Swarm Sharded Manifest (`owned_files`), 1:1 Real-Entrypoint DoD Test Map & Zero-Rework Contracts**
9. **Changelog & Ready-to-Run `/run-workflow` Handoff Command**
