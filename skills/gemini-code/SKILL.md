---
name: gemini-code
description: 'High-integrity coding engine fusing anti-tautological TDD, cross-layer parity, security & lean YAGNI (--lean/--strict). Load for <=15-file implementation, bugfixes, refactors (写代码/修bug/重构/实现功能), or as per-worker contract in gemini-swarm. Skip when Phase 1 planning stops before coding, for read-only reviews, or >15-file multi-tier swarms.'
---
# gemini-code

Phase-2 coding engine unifying engineering integrity, real-persistence TDD, and lean YAGNI minimalism. Pair with `gemini-workspace` for batched writes and verification.

## 1. Execution Modes & Topology Routing
- **Default (`--standard`)**: Smallest complete change that solves the root cause, strict parity, real tests, zero speculative abstractions.
- **Lean (`--lean` / YAGNI / bugfix)**: Minimal surgical diff; skip unnecessary wrapper classes, premature config knobs, or defensive boilerplate. Mark any deliberate deferral with `shortcut: <reason>; upgrade when <measurable trigger>`.
- **Strict (`--strict` / auth, DB migrations, host I/O, concurrency)**: Additionally read `references/trust-boundary-and-host-io.md` before writing code and enforce cold-start review (`gemini-review`) after verification.

| Scope | Execution Mode | Mandatory Verification |
|-------|---------------|------------------------|
| `<= 5` files, single layer | 1-turn `dev_ast_patch(..., run_verify=True, verify_seams=True)` | Local tests + seams gate |
| `6–15` files, single/dual layer | 2-wave local `dev_ast_patch(best_effort=True, run_verify=True)` (avoids Cloud bridge tax) | Local gates + 1 cold-start `gemini-review` pass |
| `> 15` files or `>= 3` weakly-coupled tiers (`Agent/BE/FE`) | Escalate to `gemini-swarm` (or zero-bridge `dev_swarm_dispatch` for 10–15 files with API key) | Cloud VM worker tests + Local `dev_apply_patch` + Wave-3 Dual Red-Team |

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
1. Prefer **1-turn edit + verify** via `dev_ast_patch(edits=..., best_effort=True, run_verify=True, verify_pytest=..., verify_seams=True)` (cuts 1 full LLM round-trip per wave); update `task.md` via `dev_task_tick` MCP.
2. If running additional frontend/monorepo gates, combine via `dev_run_checks` or `dev_fast_verify(include_seams=True)` (CLI fallback only when MCP unavailable). Fix every failure before re-running.
3. **Pre-`implemented` Parity Gate**: Before marking any blueprint/spec `implemented`, verify every planned `F`-item and DoD clause against the live diff (explicitly split unimplemented items into the next version—zero silent downgrades), test real glue entrypoints (`cli.run_cli`, `app.main:app` + `403` RBAC, new UI panels), and sync any configured static distribution mirrors per `.gemini-devkit.json` with aligned `__version__`.
4. For `> 5` files or `--strict` changes, invoke `gemini-review` (`Must fix == 0`) before reporting completion.
