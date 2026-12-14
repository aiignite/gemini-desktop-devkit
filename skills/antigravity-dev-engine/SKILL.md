---
name: antigravity-dev-engine
description: High-integrity software implementation and anti-tautological TDD engine for Gemini Desktop Task mode. Enforces exact cross-layer signature fidelity, multi-worker statelessness, full-stack page/gate wiring, and full-app real-persistence testing.
allowed-tools: client default_api conversations
---
# antigravity-dev-engine

Single source of truth (SSOT) for **production coding integrity** and **anti-tautological TDD** (`1-20` files directly, or per-worker inside `antigravity-swarm`). Pair with `fast-file-ops` for zero-popup tool routing and `verify_seams_and_gates.py` verification.

## When to Use

- Implementing, fixing, or refactoring backend, agent, or frontend code from a user request or `docs/design/` spec.
- Writing unit, integration, or golden evaluation tests for new or modified features.

## Steps

1. **Track Progress & Lock Signatures Upfront**:
   - Maintain live hierarchical checkboxes (`- [ ]` / `- [/]` / `- [x]`) in `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md` (`IsArtifact: true`), checking items off immediately as each step completes.
   - Read exact signatures of every existing callee (`ModuleAPI`, `*ImportService`, SDK, ORM model, shared-prefix router) before writing callers. When touching file uploads, archive extraction, shell/C codegen, subprocesses, or desktop agents, load `references/trust-boundary-and-host-io.md` via `get_skill_resources`.

2. **Implement Without Defensive Fakery or Seam Drift**:
   - **Exact Calls**: Never use `inspect.signature` to guess internal kwargs, and never wrap persistence/archival/import calls in `except (Exception, TypeError): pass / None`.
   - **Single Spine & Real Mounts**: Extend existing route schemas on shared prefixes (zero duplicate shadowed paths), wire checks into the active hub and master compliance gate, delegate duplicate agent code to shared SDK re-exports, and mount every new UI component (`camelCase` props, zero `: any`, zero `transition-all`) into its parent `frontend/src/pages/*.tsx` view.
   - **Stateless Multi-Worker & ORM Precision**: Store cross-request state in PostgreSQL/Redis with TTL (zero module-level mutable `dict`s in `services/`), modify only ORM columns backed by the active Alembic migration, use `SELECT ... FOR UPDATE` on callbacks/`repair_attempts <= 2`, keep soft-delete filters, timezone-aware timestamps, domain exceptions, and `<= 1,000` lines/file.

3. **Verify with 4 Anti-Tautological TDD Rules**:
   - **Full-App Router Graph**: Hit endpoints through `app.main:app` (never an isolated sub-router).
   - **Real DB & Document Sinks**: Keep archival/import enabled and `SELECT` target DB rows asserting non-null FKs and row counts `> 0`.
   - **Frozen External Spec Fixtures**: Test parsers/solvers against hand-verified third-party fixtures (including edge cases like symmetric half-planes, negated `!C` booleans, function pointers)—never `parse(serialize(x))` self-checks.
   - **Real Subprocess & Exit Gates**: Run `dev_turbo.py verify` (or repo-native test/lint) + `verify_seams_and_gates.py` + domain regression suites until exit `0`.

## Gotchas

- Never place `create_mock_*` fallbacks, synthetic physics formulas, or request-body binary/disk-path overrides (`qacli_bin`, `target_disk_path`, `simulate_converged_on_attempt`) inside production code.
