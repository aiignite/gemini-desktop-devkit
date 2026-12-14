---
name: design-fast
description: High-speed Antigravity /plan-style architecture and feature design skill for polyglot desktop/web/worker repos. Use whenever the user asks to analyze requirements, audit module gaps, design a feature, or write/update a docs/design/ spec. Produces contract-first Executable Blueprints backed by AST-frozen signatures.
allowed-tools: client default_api
---
# design-fast

Author compact, contract-complete Executable Blueprints under `docs/design/` in at most 2 read rounds. Follow `fast-file-ops` for zero-popup local tool routing.

## When to Use

- Designing a new feature, module overhaul, or post-audit remediation appendix under `docs/design/`.
- Preparing a sharded, signature-locked blueprint before single-session coding or `antigravity-swarm`.

## Core Invariants

- **Single-Volume Scope Cap (`<= 20` Source Files)**: Never design a cross-volume big-bang wave. For multi-volume suites (`00` shared foundation + `01..N` domain modules), mandate completing and auditing `00` (`Must fix == 0`) before any domain volume starts, and split any `> 15`-file single volume into Wave A (DB/SDK/Core) + Wave B (Routes/UI/Hooks).
- **In-Place Iteration**: Append post-audit remediations directly to existing `docs/design/*.md` files instead of creating `*-v2.md` duplicates.
- **Authoritative Spine & Zero Orphans**: Converge onto the single active hub, compliance gate, and router prefix (extend existing route schemas instead of creating shadowed duplicate paths), and name the exact parent `frontend/src/pages/*.tsx` mount for every UI component.

## Steps

1. **Turn-1 Probe & Deterministic Signature Freeze (`RequiresNetworkAccess: false`)**:
   - Initialize `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`) and run `dev_turbo.py ctx <domains...> --files <targets...>` + `trace "<symbol>" --callers-only`.
   - Load bundled `scripts/freeze_signatures.py` via `get_skill_resources`, stage it to `$GEMINI_WORKSPACE_DIR/freeze_signatures.py`, and run it on all existing callees, ORM models, and shared-prefix routers so every signature and occupied route in your spec comes verbatim from disk AST.
   - If the design integrates **desktop agents, commercial CAD/CAE/EDA/CLI software, or 3D/WebGL canvases**, load `references/host-agent-and-3d-rules.md` via `get_skill_resources` and enforce its dual-track isolation rules.

2. **Clarify Bounded Trade-Offs**:
   - Call `default_api:ask_question` once if 2-4 genuine architectural choices remain open; otherwise draft directly.

3. **Write the 9-Section Executable Blueprint (`<= 350L` standard / `<= 450L` two-wave)**:
   - Load `references/blueprint-9section-spec.md` via `get_skill_resources` and populate all 9 sections using verbatim AST signatures, `camelCase` frontend DTOs, RBAC/trust-boundary tables, disjoint `owned_files` (covering all root wiring files), and 1:1 full-app DoD tests.

## Gotchas

- Never touch sibling ORM tables lacking matching Alembic `add_column` migrations, and never design module-level Python `dict` state caches (use DB/Redis with scheduled TTL cleanup).
