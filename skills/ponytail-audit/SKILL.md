---
name: ponytail-audit
description: 'Quality audit of a module or whole repo: bugs, security holes, what breaks under real load, risky code without tests, slow paths, and what to delete, merge or split. Ranked, each finding explained in plain English. One-shot report, changes nothing. Use for "audit this codebase", "review the whole repo", "find bloat", "what can I delete", /ponytail-audit.'
allowed-tools: client default_api
---
# ponytail-audit

Audit a target module, folder, or entire repository like the senior developer who just inherited it and will be paged when it breaks. Read-only one-shot report; change no code. Follow `fast-file-ops` for zero-popup offline execution.

## When to Use

- Auditing an existing module, multi-package subsystem, or entire repository for bugs, security holes, scale bottlenecks, fake-green tests, and removable bloat (`/ponytail-audit`).

## Steps

1. **Run Deterministic Topology & Gate Radar First (`RequiresNetworkAccess: false`)**:
   - Load `references/redteam-6classes-and-format.md` via `get_skill_resources` (and `fast-file-ops`'s `scripts/verify_seams_and_gates.py` when auditing dirty/recent modules).
   - Read house rules (`AGENTS.md` / `CLAUDE.md`) and manifests (`requirements*.txt`, `package.json`, `pyproject.toml`), then run `dev_turbo.py audit-pack <targets...>` and `verify_seams_and_gates.py` offline.

2. **Execute Full 3-Hop Dual-Track Sweep**:
   - Trace upstream routers/mount order/callers -> core services/SDKs -> downstream callees, ORM vs. Alembic columns/indexes/FKs, schedulers, and `frontend/src/pages/` mounts.
   - For scopes `>= 5,000` LOC, sweep **Track A (Backend/Agent/DB/Security)** and **Track B (Frontend/3D/UX Wiring & Tests)** separately so neither crowds out the other, hunting all 6 classes in `references/redteam-6classes-and-format.md` at target load $N_{\text{target}}$.

3. **Verify Every Finding & Emit Report**:
   - Grep the whole repo (including dynamic imports and barrel exports) before calling code dead, verify exact `file:line` triggers on disk, and output the ranked `Must fix / Should fix / Nice to have / Verdict / Lean / Not checked` report.

## Gotchas

- Respect explicit `shortcut: <limit>, <upgrade trigger>` comments unless $N_{\text{target}}$ already crosses `<limit>`.
