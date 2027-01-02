---
name: gemini-code
description: High-integrity coding engine fusing 1-turn symbol slicing, batched AST patch+verify, anti-tautological TDD, cross-layer parity, security & lean YAGNI (--lean/--strict). Load for <=15-file implementation, bugfixes, refactors (写代码/修bug/重构/实现功能), or as per-worker contract in gemini-swarm. Skip when Phase 1 planning stops before coding, for read-only reviews, or >15-file multi-tier swarms.
---
# gemini-code

Phase-2 coding engine unifying engineering integrity, real-persistence TDD, and lean YAGNI minimalism.
- **Prerequisite**: Batch-expand `dev-turbo`/`dev_turbo` MCP tools (`dev_*`) via `retriever:expand_tools` on Turn 1 / after compaction. If `dev_*` is absent, immediately use `gemini-workspace`'s **Single-Command Batch CLI Fast Path** (never paginate via serial `client:view_file`).

## 1. Turn-1 Scope Escalation Gate, Modes & Topology Routing
- **Turn-1 Scope Escalation Gate (BEFORE Editing File #1)**:
  - **`<= 5` files** (non-`--strict`): Stay in `Self` (**never** spawn Cloud subagents, saving 25–45s cold-start) and execute a **3–5 turn loop** (Turn 1 expand + symbol-slice -> Turn 2 `dev_ast_patch(run_verify=True, verify_seams=True)` -> Turn 3 reply).
  - **`> 15` files**, **`>= 3` stack tiers** (Agent/Provider/BE/FE), OR **`>= 10` cross-layer review-fix items**: **IMMEDIATELY hand off to `gemini-swarm`** (2–3 parallel workers on Turn 1–2)—NEVER grind serially in `gemini-code`.
- **Modes**: `--standard` (smallest complete root-cause fix + real tests); `--lean` (surgical diff, tag deferrals with `shortcut: <reason>; upgrade when <measurable trigger>`); `--strict` (auth/DB/host I/O/concurrency: read `references/trust-boundary-and-host-io.md` + cold-start Cloud `gemini-review`).

| Scope | Execution Mode | Mandatory Verification & Review Tier |
|-------|---------------|--------------------------------------|
| `<= 5` files, single layer | 1-turn `dev_ast_patch(..., run_verify=True, verify_seams=True)` (or parallel `replace_file_content` + 1 chained CLI check) | Local tests + incremental `tsc` (if FE) + seams gate |
| `6–10` files, pure same-layer refactor/split (no auth/DB/contract change) | 2-wave local `dev_ast_patch(best_effort=True, run_verify=True)` (or batched Python patcher) | Local `dev_fast_verify(include_seams=True)` + `dev_audit_pack` + incremental `tsc`/tests (skip Cloud bridge) |
| `> 10` files, cross-layer contract change, or ANY `--strict` high-risk change | 2-wave local (`<= 15` files) or `gemini-swarm` (`> 15` files / `>= 3` tiers) | Local gates + **mandatory cold-start Cloud `gemini-review`** (`Must fix == 0`) |

## 2. Hard Coding & Anti-Tautological TDD Invariants
1. **Verbatim Signatures & Zero Speculative Glue**:
   - Read target contracts (`dev_pack_slices` symbol slices / `domain-pack` / `freeze_signatures.py`) before editing; never guess kwargs, dict keys, ORM columns, or enums.
   - Ban `inspect.signature` probing, `except Exception: pass/None`, silent stubs (`return []` / `TODO`), `create_mock_*` in prod, TypeScript `: any`, and CSS `transition-all`.
2. **Cross-Layer & Multi-Worker Safety**:
   - Async SQLAlchemy: re-query with `selectinload(...)` after `commit()` (never `db.refresh()` then access relationships).
   - Multi-worker state: never store locks/caches/sessions in module-level `dict`s; use DB row locks (`with_for_update()`), atomic conditional `UPDATE`, or Redis.
   - Savepoints: wrap optional sub-writes in `async with db.begin_nested():`—never bare `db.rollback()` in shared transactions. Keep every touched file `<= 1,000` lines.
3. **Anti-Tautological Tests & Honest Capabilities**:
   - Mount the real app/router (catching middleware, route shadowing, and non-admin `403` negative cases); assert real persistence (`SELECT` count `> 0`, non-null FKs), frozen fixtures, and negative scope guards—never `parse(serialize(x))` self-checks.
   - Never fabricate metrics on zero samples (`None` + `no_sample`), never claim external solvers solely from `find_spec`, and wire every new helper into a real entrypoint.

## 3. Anti-Pagination Read Budget, 1-Turn Edit+Verify & Gate Loop
1. **Hard Read Budget (`<= 2` Read Turns)**: With MCP, call `dev_batch_search` + `dev_pack_slices(slices=["path/file.py:SymbolName", "path/file.py:10-90"])` (complete AST/brace bodies in 1 turn). Without MCP, run **1** offline `client:run_command` (`git grep -n` + inline `python3` slicer) — NEVER paginate via serial `client:view_file`.
2. **1-Turn Batched Edit + Concurrent Verify (Zero Duplicate Checks)**: Call `dev_ast_patch(edits=..., best_effort=True, run_verify=True, verify_pytest=..., verify_seams=True)` (runs `pytest` + `seams` concurrently; skip redundant `dev_fast_verify` when `verify.ok == True`). Without MCP, emit parallel file edits in 1 turn + 1 chained CLI check.
3. **Wave-Boundary Local `task.md` Sync**: Co-emit Mac-local `artifacts/planner/task.md` updates in parallel with wave actions via `dev_task_tick` or **`client:write_to_file(..., IsArtifact=true, Overwrite=true)`** (NEVER Cloud `write_to_file`).
4. **Frontend Incremental `tsc`**: Always run `tsc --noEmit --incremental --tsBuildInfoFile /tmp/devkit-tsc.tsbuildinfo` + targeted `vitest run` via `dev_run_checks` (keep each MCP call `< 10s`).
5. **Parity & Tiered Review Gate**: Verify every planned `F`-item/DoD clause and mirror rules before marking specs `implemented`; run local `dev_fast_verify(include_seams=True)` + `dev_audit_pack` for `6–10` same-layer files, and cold-start `gemini-review` (`Must fix == 0`, `dev_inline_shards` FIRST + overlapped local verify) for `> 10` files, cross-layer contracts, or `--strict`.
