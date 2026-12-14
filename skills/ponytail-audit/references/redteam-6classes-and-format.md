# 6 Adversarial Red-Team Failure Classes & Report Format

Shared authoritative reference for `ponytail-review` and `ponytail-audit`. Priority order: **correct -> safe -> holds under load -> tested -> fast -> lean**.

## 1. Six Mandatory Hunting Dimensions

1. **Broken Seams, Route Shadowing & Silent Exception Swallowing**:
   - Duplicate `(method, path)` on a new router mounted after an existing router on the same prefix (100% shadowed in FastAPI);
   - Dual-hub / queue split (agent connects to Hub A while workbench/runner dispatches to Hub B or an unconsumed queue);
   - Wrong kwargs passed to SDK/`ModuleAPI`/`*ImportService.commit_import`, hidden behind `inspect.signature` guessing or `except (Exception, TypeError): pass / doc_id = None`;
   - Master compliance gates (`swe_compliance_policy.py`) or background reapers left unwired;
   - Orphan frontend components (`0` non-test imports across `frontend/src/`), `snake_case` TS interfaces breaking `client.ts` `camelCase` transforms, or fake 2D SVG placeholders in place of 3D `.glb` views.

2. **Security Holes, RBAC Gaps & Production Test Backdoors**:
   - Routes or mutating AI tools missing `require_permission`, ownership checks (`user_id` IDOR), or DB-queried baseline status checks (trusting client flags);
   - Request bodies/queries feeding `subprocess` binaries (`qacli_bin`), disk write paths (`target_disk_path`), installer shell templates (`server_url` / `X-Forwarded-Host`), or unvalidated C/batch codegen;
   - Archive extraction or path access lacking `Path.resolve().is_relative_to(root)` (ZipSlip or `str.startswith` sibling-directory bypass);
   - Long-lived tokens in `?token=` URLs, cross-purpose HMAC verification fallbacks, or missing token expiry checks.

3. **Production Fakery & Host-Protocol Bugs**:
   - Production modules importing/generating `mock_*` executables, exposing fake convergence flags, or returning synthetic math formulas instead of real vendor schemas/APIs (off-by-N `.ldt` headers, broken Type C half-plane symmetry folding, invalid `.glb`/`.step` chunks, double-negated `!C` MC/DC vectors, missing per-case stub `<prolog>`, unfiltered desktop-wide Win32 `#32770` killers, wrong `finally` license-disconnect order, or POSIX-only `os.killpg`/`sh -c` in Windows agents).

4. **DB Schema Skew & Multi-Worker State Loss**:
   - ORM columns added to sibling tables without matching Alembic `add_column` (PostgreSQL `UndefinedColumnError` 500), or non-deferrable FK violation order;
   - Module-level mutable Python `dict` stores (`_PROPOSAL_STORE`, `_CANDIDATES`) that 404 across multi-worker Gunicorn and leak RAM;
   - Missing `SELECT ... FOR UPDATE` / atomic conditional `UPDATE` on callbacks or `repair_attempts <= 2`, or uncleaned temp spools/bundles.

5. **Scale & Event-Loop Stalls at $N_{\text{target}}$**:
   - Multi-MB Base64/meshes stuffed into PostgreSQL JSONB instead of streaming to `doc_documents`; full-file `read_bytes()` log polling, sync `subprocess.run`/`time.sleep`, or heavy CPU loops blocking `asyncio`; binary corruption from blind `\r\n -> \n` bundle normalization; unindexed or unbounded SQL/solver loops.

6. **Tautological ("Fake Green") Tests & Lean Waste**:
   - Sub-router-only tests hiding route shadowing, `parse(serialize(x))` self-checks without external spec fixtures, `archive=False` / `oppOverride` skipping DB sinks, or missing DB row count assertions;
   - Un-migrated copy-paste packages that should delegate to a shared SDK, dead classes (`0` callers), duplicate agent/backend algorithms, or fragile `sys.path.insert` cross-container imports.

## 2. Four-Part Finding & Verdict Output Template

Write in plain, direct language matching the user's query language:
1. **Opening (2-3 sentences)**: What the change/module does + the target production load ($N_{\text{target}}$) assumed (plus a compact subsystem readiness table when reviewing multi-module suites).
2. **Ranked Findings (`1..20`, grouped into `Must fix` / `Should fix` / `Nice to have`, skip empty groups)**:
   Each finding MUST include exact `file:line` coordinates and 4 crisp parts:
   - **这是什么 / What this is**
   - **问题 / Problem** (concrete input/state -> exact crash, breach, or wrong output)
   - **修复 / Fix** (minimal code change; prefer deleting code)
   - **不修后果 / If we skip it**
3. **Closing Footer**:
   - **Verdict**: Ship or hold + ordered remediation sequence (and whether spec status must stay `ready`/`in-progress`).
   - **Lean**: Estimated lines / duplicate files removable without new dependencies.
   - **Not checked**: Hardware, OS, or live-DB gates that could not be executed locally.
