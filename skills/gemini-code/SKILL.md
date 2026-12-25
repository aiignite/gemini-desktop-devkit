---
name: gemini-code
description: 'High-integrity coding engine fusing anti-tautological TDD, cross-layer parity, security & lean YAGNI (--lean/--strict). Load for <=10-file implementation, bugfixes, refactors (写代码/修bug/重构/实现功能), or as per-worker contract in gemini-swarm. Skip when Phase 1 planning stops before coding, for read-only reviews, or >10-file multi-tier swarms.'
---
# gemini-code

Phase-2 coding engine unifying engineering integrity, real-persistence TDD, and lean YAGNI minimalism. Pair with `gemini-workspace` for batched writes and verification.

## 1. Execution Modes & Topology Routing
- **Default (`--standard`)**: Smallest complete change that solves the root cause, strict parity, real tests, zero speculative abstractions.
- **Lean (`--lean` / YAGNI / bugfix)**: Minimal surgical diff; skip unnecessary wrapper classes, premature config knobs, or defensive boilerplate. Mark any deliberate deferral with `shortcut: <reason>; upgrade when <measurable trigger>`.
- **Strict (`--strict` / auth, DB migrations, host I/O, concurrency)**: Additionally read `references/trust-boundary-and-host-io.md` before writing code and enforce cold-start review (`gemini-review`) after verification.

| Scope | Execution Mode | Mandatory Verification |
|-------|---------------|------------------------|
| `<= 5` files, single layer | Direct batched local edit | Local tests + `verify_seams_and_gates.py` |
| `6–10` files, single layer | 2-wave local edit (Core -> API/UI) | Local gates + 1 cold-start `gemini-review` pass |
| `> 10` files or cross-tier (`Agent/BE/FE`) | Escalate to `gemini-swarm` | Cloud VM worker tests + Local `apply-patch` + `gemini-review` |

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

## 3. Batched Execution & Gate Loop
1. Write/patch all wave files in 1 atomic `dev_ast_patch` or Python batch script; update `task.md` via `dev_turbo.py task-tick`.
2. Run 1 combined local verify command (`pytest -q --tb=short` + `tsc` / `vitest` + `verify_seams_and_gates.py --repo . --stable-output`). Fix every failure before re-running.
3. **Pre-`implemented` Parity Gate**: Before marking any blueprint/spec `implemented`, verify every planned `F`-item and DoD clause against the live diff (explicitly split unimplemented items into the next version—zero silent downgrades), test real glue entrypoints (`cli.run_cli`, `app.main:app` + `403` RBAC, new UI panels), and sync any configured static distribution mirrors per `.gemini-devkit.json` with aligned `__version__`.
4. For `> 5` files or `--strict` changes, invoke `gemini-review` (`Must fix == 0`) before reporting completion.
