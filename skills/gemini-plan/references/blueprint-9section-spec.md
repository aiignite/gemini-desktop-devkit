# 9-Section Executable Blueprint Template (`gemini-plan`)

Keep standard blueprints `<= 350` lines (`<= 450` lines for two-wave `> 15`-file volumes). Use delta tables and AST-frozen signatures from `scripts/freeze_signatures.py` rather than pasting full source files:

1. **Header, Target Load ($N_{\text{target}}$), Dual-Shape Comparison & Decisions (`D1..Dn`)**:
   - `> 版本: 1.0 | 日期: YYYY-MM-DD | 状态: ready | 适用范围: ...`
   - Explicit $N_{\text{target}}$ (concurrent users, Gunicorn workers, file sizes, data cardinalities).
   - **Dual Data-Shape Gate (`Shape A vs Shape B`)**: For stateful, schema, or cross-module changes (`>= 4` files), compare 2 candidate shapes in a compact 2-row table (`Shape | State & Table Owner | Call Boundary & Caller Coupling | Legacy Subtraction / Migration Cost | Verdict`) and lock the single-owner shape where callers know least and dead paths/wrappers are deleted rather than layered over.

2. **Current State Audit & 3-Hop Seam Matrix (`F01..Fn`)**:
   - Exact `file:line` evidence, all upstream callers & default arguments, occupied routes on shared prefixes, active hub/compliance-gate targets, and priority.

3. **Data Model, Domain State Encoding, Index Leading-Column & Stateless Storage Contract**:
   - **Domain & Type Discipline**: Encode branching workflows and invariants in explicit structures (typed state machine / transition table / discriminated union / DB check or partial unique index) so illegal states are unrepresentable—never scatter implicit boolean flags across services.
   - Target table prefix check + 1:1 ORM-to-Alembic single-head column delta (`upgrade()` & `downgrade()`; zero edits to unrelated sibling tables).
   - Existing B-tree/GIN index leading-column check + `.limit(...)` bounds + non-deferrable PostgreSQL FK write order.
   - Multi-worker state stored in PostgreSQL/Redis with TTL reaper (ban module-level Python `dict` stores); `64 KB` / `4 MB` streaming to `doc_documents` + `.part` atomic rename (never store large blobs/Base64 in JSONB).

4. **Frozen Call-Signature, RBAC & Trust-Boundary Contract**:
   - **Verbatim Signature Table**: Exact Python/TS signatures from `freeze_signatures.py` for shared SDKs, `<Domain>ModuleAPI + DTO`, and existing `*ImportService` / compliance callees (migrating internal callers and deleting superseded internal APIs in one wave when feasible).
   - **RBAC & Security Table**: `require_permission(...)` + ownership/IDOR check + DB-queried baseline status (`draft` vs. `released`) per route; accurate `writes_db` + `required_permission` per AI tool; Header-only long-lived tokens; single-purpose HMAC tokens with expiry; strict Pydantic models (`Path.resolve().is_relative_to(root)`, URL/identifier allowlists, zero raw `Body()` dicts).

5. **Frontend `camelCase` DTO Delta**:
   - TypeScript interfaces aligned with `client.ts` automatic `camelCase` response conversion (`buildQuery()` params stay `snake_case`), zero `: any`.

6. **Frontend Parent-Page Mount, UX & Line-Budget Contract**:
   - Exact existing parent view in `frontend/src/pages/...` + `frontend/src/services/...` API module for every new component/drawer (zero orphan components) and `<= 1,000` lines/file budget.

7. **Async Non-Blocking, Row-Lock Concurrency & Scheduled Cleanup**:
   - Incremental `seek(offset)` log tailing and `asyncio.to_thread` for sync CPU/CLI work; `SELECT ... FOR UPDATE` / atomic conditional `UPDATE` for callbacks and `repair_attempts <= 2` (rejecting terminal-state overwrites); background reaper registration for temp spools/bundles/orphan runs.

8. **Disjoint `owned_files` Manifest & Anti-Tautological DoD Test Map**:
   - 100% ownership of root wiring files (`routers/__init__.py`, shared-prefix existing routers, `ai_tools/__init__.py`, RBAC permission map, master compliance policies, parent `.tsx` pages, migration head, `requirements*.txt`).
   - 1:1 mapping from each DoD clause to a full-`app.main:app` test with real DB row assertions, frozen external third-party fixtures, and $N_{\text{target}}$ latency bounds.

9. **Changelog & Single-Volume Closure Command**:
   - Index entry in project doc index (if present) + handoff command requiring `verify_seams_and_gates.py` (`exit 0`) and `gemini-review` (`Must fix == 0`) before setting status to `implemented`.
