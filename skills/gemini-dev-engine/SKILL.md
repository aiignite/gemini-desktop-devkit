---
name: gemini-dev-engine
description: >-
  Phase 2 high-integrity batch implementation & anti-tautological TDD. Load ONLY when: (a) implementing an approved docs/design/*.md spec, (b) executing a direct <=2-file fix, or (c) prompt explicitly says "规划并实施"/"设计并实施"/"plan and implement". Do NOT load during Phase-1-only planning.
---
# gemini-dev-engine

Single source of truth (SSOT) for **production coding integrity** and **anti-tautological TDD** (`1–20` files directly, or per-worker inside `gemini-swarm`). Pair with `gemini-file-ops` for batch writes and 1-command verification.

## Steps (Target `<= 5` Tool Turns in Phase 2)

1. **Lock Signatures & Batch-Write Files**:
   - Verify exact callee signatures (`ModuleAPI`, ORM models like `User`, shared-prefix routers) before coding; load `references/trust-boundary-and-host-io.md` when touching uploads, archives, subprocesses, or desktop agents.
   - Write or patch `>= 4` files in **1** local batch script (per `gemini-file-ops`), keeping every file `<= 1,000L` (extract helpers proactively when an existing facade/router is `>= 900L`).
2. **Enforce Production Integrity & Cross-DB/Test Parity**:
   - **Fail-Closed & Exact Calls**: Never guess kwargs via `inspect.signature`, never swallow errors with `except Exception: pass/None`, and fail closed on empty allowlists or omitted keys without early-return bypasses ahead of tail guards.
   - **Stateless Multi-Worker, Typed JSONB & SQLite/PG Parity**: Zero module-level mutable `dict` caches in `services/`; parse typed JSONB via `Model.model_validate(...)` (ban bare `dict.get`); use `.is_distinct_from(...)` instead of `.is_not(<literal>)`; guard dynamic `Decimal` with `.is_finite()`; catch unique `IntegrityError` via `db.begin_nested()` SAVEPOINT -> `ConflictException` (409); and **always pair `postgresql_where=text(...)` with `sqlite_where=text(...)` (`is_deleted = 0`)** on SQLAlchemy unique `Index(...)` definitions so SQLite test DDL never degrades into unconditional `UNIQUE`.
   - **Bounded Async IO**: Use `read_upload_bounded` (HTTP 413 cap) on `UploadFile` and offload `openpyxl` / `zipfile` / disk reads via `asyncio.to_thread`.
3. **Verify with Anti-Tautological TDD in One Combined Gate Run**:
   - Hit real write endpoints (`POST`/`PUT`/`PATCH`/`DELETE`) through `app.main:app` (including `APIPermissionMiddleware` and explicit `require_permission` + `require_project_permission`), `SELECT` real DB rows, include adversarial negative cases (`400`/`403`/`404`/`409`), and test real binary/external fixtures (never `parse(serialize(x))` or `SimpleNamespace` fake `User`).
   - In frontend Vitest files mocking `AppContext`, always use `vi.mock('.../contexts/AppContext', async (importOriginal) => ({ ...(await importOriginal()), useApp: ... }))` so `AppContextInstance` remains defined for `DataTable`.
   - **Real-Template, Real-Executor & Post-Rollback Audit Parity**: Multi-step workflow/state-machine tests MUST import real registered templates and run full transitions with distinct actor accounts; authorization/delegation/tool tests MUST execute through the real resolver -> unified tool-executor pipeline; and security-block/audit tests MUST query the DB *after* executor return to assert audit logs survived rollback/settlement, symmetrically covering REST and AI Tool dual entrypoints.
   - Run backend `pytest` (touched + domain regression) + incremental `tsc` + `vitest` + `verify_seams_and_gates.py` in **1** combined offline command until exit `0`, and disclose any unverified runtime gaps under `Not checked`.
