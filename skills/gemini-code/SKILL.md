---
name: gemini-code
description: 'High-integrity coding engine fusing anti-tautological TDD, cross-layer parity, security & lean YAGNI (--lean/--strict). Load for <=15-file implementation, bugfixes, refactors (写代码/修bug/重构/实现功能), or as per-worker contract in gemini-swarm. Skip when Phase 1 planning stops before coding, for read-only reviews, or >15-file multi-tier swarms.'
---
# gemini-code

Phase-2 coding engine unifying engineering integrity, real-persistence TDD, and lean YAGNI minimalism.
- **Prerequisite**: Ensure `dev-turbo`/`dev_turbo` MCP tools (`dev_*`) are batch-expanded via `retriever:expand_tools` on Turn 1 / after compaction (see `gemini-workspace` for core 6-pack & `DEVKIT` fallback).

## 1. Turn-1 Scope Gate, Execution Modes & Topology Routing
- **Turn-1 Scope Escalation Gate (BEFORE Editing File #1)**: Count total target files and stack tiers first. If **`> 15` files**, **`>= 3` stack tiers** (e.g., Agent/Provider/BE/FE), OR **`>= 10` cross-layer review-fix items**, **IMMEDIATELY hand off to `gemini-swarm`** to dispatch 2–3 parallel workers on Turn 1–2—NEVER grind serially in `gemini-code` for 20+ files.
- **Default (`--standard`)**: Smallest complete change that solves the root cause, strict parity, real tests, zero speculative abstractions.
- **Lean (`--lean` / YAGNI / bugfix)**: Minimal surgical diff; skip unnecessary wrapper classes, premature config knobs, or defensive boilerplate. Mark any deliberate deferral with `shortcut: <reason>; upgrade when <measurable trigger>`.
- **Strict (`--strict` / auth, DB migrations, host I/O, concurrency)**: Additionally read `references/trust-boundary-and-host-io.md` before writing code and enforce cold-start Cloud `gemini-review` after verification.

| Scope | Execution Mode | Mandatory Verification & Review Tier |
|-------|---------------|--------------------------------------|
| `<= 5` files, single layer | 1-turn `dev_ast_patch(..., run_verify=True, verify_seams=True)` | Local tests + incremental `tsc` (if FE) + seams gate |
| `6–10` files, pure same-layer refactor/split (no auth/DB/contract change) | 2-wave local `dev_ast_patch(best_effort=True, run_verify=True)` | Local `dev_fast_verify(include_seams=True)` + `dev_audit_pack` + incremental `tsc`/tests (skip Cloud bridge) |
| `> 10` files, cross-layer contract change, or ANY `--strict` high-risk change | 2-wave local (`<= 15` files) or `gemini-swarm` (`> 15` files / `>= 3` tiers) | Local gates + **mandatory cold-start Cloud `gemini-review`** (`Must fix == 0`) |

## 2. Hard Coding & Anti-Tautological TDD Invariants
1. **Verbatim Signatures & Zero Speculative Glue**:
   - Always read target contracts (`domain-pack` / `freeze_signatures.py`) before editing; never guess argument names, dict keys, ORM columns, or enum values.
   - Ban `inspect.signature` probing, `except Exception: pass/None`, silent stubs (`return []` / `TODO` placeholders), `create_mock_*` in production paths, TypeScript `: any`, and CSS `transition-all`.
2. **Cross-Layer & Multi-Worker Safety**:
   - Async SQLAlchemy: re-query with `selectinload(...)` after `commit()` (never `db.refresh()` then access relationships).
   - Multi-worker state: never store locks/caches/sessions in module-level `dict` or `asyncio.Lock` dicts; use DB row locks (`with_for_update()` on PostgreSQL), atomic conditional `UPDATE`, or Redis.
   - Savepoints: wrap optional/catchable sub-writes inside `async with db.begin_nested():`—never call bare `db.rollback()` inside a shared transaction.
   - File cap: keep every new/edited file `<= 1,000` lines (proactively extract cohesive helpers when touching `>= 900L` files).
3. **Anti-Tautological Tests & Honest Capabilities**:
   - Mount the real app/router (catching middleware, route shadowing, and non-admin `403` negative cases); never test only a mocked service function in isolation.
   - Assert real persistence (`SELECT` row count `> 0`, non-null FKs), frozen external spec fixtures, and **negative security/scope guards** (invalid provenance -> HTTP 400 + 0 DB rows; all-empty optional scope filters -> zero cross-project table scan)—never `parse(serialize(x))` self-checks.
   - Never fabricate metrics (`100.0` on zero samples -> return `None` + `no_sample`), never claim an external solver/backend (e.g., `z3_smt`) solely from `importlib.util.find_spec` without executing it, and never leave new `*_agent/` or service helpers unwired from a real runtime entrypoint.

## 3. 1-Turn Batched Edit+Verify & Gate Loop
1. Prefer **1-turn edit + verify** via `dev_ast_patch(edits=..., best_effort=True, run_verify=True, verify_pytest=..., verify_seams=True)` (cuts 1 full LLM round-trip per wave); read only `<= 150`-line slices (`dev_pack_slices`) around target symbols instead of full `> 400`-line files (prevents mid-session compaction).
2. **Mandatory Per-Wave Local `task.md` Sync**: After every wave (or every 3–5 files), update Mac-local `artifacts/planner/task.md` via `dev_task_tick` MCP—or when MCP is absent, via **`client:write_to_file`** (NEVER unprefixed Cloud `write_to_file`, which freezes Overview).
3. For frontend TypeScript verification, always run incremental `tsc --noEmit --incremental --tsBuildInfoFile /tmp/devkit-tsc.tsbuildinfo` + targeted `vitest run` via `dev_run_checks` (avoid 40+s full `tsc`); combine backend/monorepo gates into 1 `dev_fast_verify(include_seams=True)` call once a wave finishes (never re-run full gates after every single file).
4. **Pre-`implemented` Parity Gate**: Before marking any blueprint/spec `implemented`, verify every planned `F`-item and DoD clause against the live diff (explicitly split unimplemented items into the next version—zero silent downgrades), test real glue entrypoints (`cli.run_cli`, `app.main:app` + `403` RBAC, new UI panels), and sync any configured static distribution mirrors per `.gemini-devkit.json` with aligned `__version__`.
5. **Tiered Review Gate**: For `6–10` pure same-layer refactor files (zero auth/DB/cross-layer contract changes), local `dev_fast_verify(include_seams=True)` + `dev_audit_pack` suffices; for `> 10` files, cross-layer contract edits, or any `--strict` change, invoke cold-start `gemini-review` (`Must fix == 0`, dispatching `dev_inline_shards` FIRST and overlapping local verification during the 20s Cloud window).
