---
name: design-fast
description: High-speed Antigravity /plan-style architecture and feature design skill for polyglot desktop/web/worker repos. Use whenever the user types /plan or asks to plan a software change, analyze requirements, audit module gaps, design a feature, optimize performance, or write/update a docs/design/ spec. Produces contract-first Executable Blueprints backed by AST-frozen signatures and deterministic preflight fact tables.
allowed-tools: client default_api
---
# design-fast

Author compact, contract-complete Executable Blueprints under `docs/design/` backed by deterministic disk facts. Follow `plm-fast-file-ops` for zero-popup local tool routing.

## Script Resolution (Zero `get_skill_resources` Waste)

Prefer resident local scripts directly via `client:run_command` (`RequiresNetworkAccess: false`) instead of calling `get_skill_resources` to read or rewrite script bodies:
- `DEVKIT_SKILLS="/Users/wyh/Documents/AIIgnite/AIIgnitePLM/packages/gemini-desktop-devkit/skills"`
- `design_preflight.py`: `$DEVKIT_SKILLS/design-fast/scripts/design_preflight.py`
- `freeze_signatures.py`: `$DEVKIT_SKILLS/design-fast/scripts/freeze_signatures.py`
- `build_3hop_review_pack.py`: `$DEVKIT_SKILLS/ponytail-review/scripts/build_3hop_review_pack.py`
Only fall back to `get_skill_resources` if a local script is missing, or when an optional reference (`references/blueprint-9section-spec.md`, `references/host-agent-and-3d-rules.md`) is specifically needed.

## When to Use

- Designing a new feature, brownfield refactor/performance optimization, or post-audit remediation appendix under `docs/design/`.
- Preparing a sharded, signature-locked blueprint before single-session coding or `antigravity-swarm`.

## Two-Track & Slice-First Reading Policy

- **Slice-First Discipline**: Always prefer `scripts/plm_turbo.py pack --slices` / `trace` (or `dev_turbo.py ctx`) over full-file reads of 20+ source files to prevent context bloat.
- **Track A — Greenfield Feature**: Complete discovery in `<= 2` read rounds using `plm_turbo.py` / `dev_turbo.py ctx`, `design_preflight.py`, and `freeze_signatures.py`.
- **Track B — Brownfield Refactor / Performance Optimization**: Read the full target function body (never infer bugs or bottlenecks from `grep` keywords like `setInterval`, `flushSync`, or raw `await` counts), inspect 1-hop upstream callers and downstream Services via targeted slices, and capture real baseline metrics (`/api/metrics`, `vite build`, or `EXPLAIN ANALYZE`) when feasible before proposing rewrites.

## Core Invariants

- **Single-Volume Scope Cap (`<= 20` Source Files)**: Never design a cross-volume big-bang wave. For multi-volume suites (`00` shared foundation + `01..N` domain modules), mandate completing and auditing `00` (`Must fix == 0`) before any domain volume starts, and split any `> 15`-file single volume into Wave A (DB/SDK/Core) + Wave B (Routes/UI/Hooks).
- **Zero Guessed Facts**: Every file line count (`--strict-lines` `<= 1,000L`), route permission (`api_permission_map.py` `ENFORCE_RULES` + `SENSITIVE_READ_RULES`), imported Service, upstream caller, and affected test file MUST come from `design_preflight.py` and disk reads.
- **In-Place Iteration**: Append post-audit remediations directly to existing `docs/design/*.md` files instead of creating `*-v2.md` duplicates.
- **Authoritative Spine & Zero Orphans**: Converge onto the single active hub, compliance gate, and router prefix (extend existing route schemas instead of creating shadowed duplicate paths), and name the exact parent `frontend/src/pages/*.tsx` mount for every UI component.

## Steps

1. **Deterministic Preflight & Signature Freeze (`RequiresNetworkAccess: false`)**:
   - Initialize `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`) and run `plm_turbo.py trace "<symbol>"` / `pack --slices` (or `dev_turbo.py ctx <domains...> --files <targets...>`).
   - Run resident local scripts directly on all candidate `owned_files`:
     - `python3 "$DEVKIT_SKILLS/design-fast/scripts/design_preflight.py" --repo <repo> --files <targets...>` -> outputs exact line counts, `api_permission_map.py` read/write rules, unowned downstream Services, upstream callers, affected test files, and hotspot reality hints.
     - `python3 "$DEVKIT_SKILLS/design-fast/scripts/freeze_signatures.py" --repo <repo> --files <targets...>` -> freezes verbatim Python/TS signatures, ORM columns, and occupied routes.
   - If the design integrates **desktop agents, commercial CAD/CAE/EDA/CLI software, or 3D/WebGL canvases**, read `$DEVKIT_SKILLS/design-fast/references/host-agent-and-3d-rules.md` (or fall back to `get_skill_resources`) and enforce its dual-track isolation rules.

2. **Clarify Bounded Trade-Offs**:
   - Call `default_api:ask_question` once if 2-4 genuine architectural choices remain open; otherwise draft directly.

3. **Write the 9-Section Executable Blueprint (`<= 350L` standard / `<= 450L` two-wave)**:
   - Follow `$DEVKIT_SKILLS/design-fast/references/blueprint-9section-spec.md` and populate all 9 sections using verbatim preflight facts, AST signatures, `camelCase` frontend DTOs, RBAC/trust-boundary tables (including `SENSITIVE_READ_RULES` and session revocation on privilege downgrade), disjoint `owned_files` (including called Services, host callers passing new props, and affected test mocks), and mathematically reachable 1:1 full-app DoD tests.

4. **Mandatory Stage 1.5 Local Pre-Coding Red-Team Gate**:
   - For multi-volume suites or high-risk refactors, run local `python3 "$DEVKIT_SKILLS/ponytail-review/scripts/build_3hop_review_pack.py" --repo <repo> --spec <blueprint>` (zero cloud subagent needed) and resolve all `Must fix` items in-place **before** starting Stage 2 coding.

## Gotchas

- Never touch sibling ORM tables lacking matching Alembic `add_column` migrations, and never design module-level Python `dict` state caches (use DB/Redis with scheduled TTL cleanup).
- Never recommend PostgreSQL-only SQL (`GROUPING SETS`, parenthesized `LIMIT UNION ALL`) without verifying SQLite compatibility for `backend/tests/`.
- Never enable global `DataTable` virtualization on unbounded/multi-line tables without `measureElement` + `sticky` headers, and never trust JWT role/staff_type claims without verifying `AuthService.revoke_all_user_sessions` on user updates.
