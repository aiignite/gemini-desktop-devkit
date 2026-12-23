---
name: gemini-ponytail-audit
description: 'Read-only module or full-repo red-team quality audit: full-repo gate radar, Four-Point Penetration Rubric, Cloud VM parallel subagent sweeps, and ranked plain-language findings. Load ONLY for explicit module/full-repo audits or pre-release red-team sweeps; do NOT load for single-file bugfixes, diff reviews, or script/doc formatting checks.'
allowed-tools: client default_api
---
# gemini-ponytail-audit

Audit a target module, subsystem, or entire repository like the senior developer who will be paged when it breaks. Read-only one-shot report; change no code. Follow `gemini-file-ops` for dual-plane execution.

## Steps

1. **Run Full-Repo Deterministic Gate Radar First (`RequiresNetworkAccess: false`)**:
   - Load `references/redteam-6classes-and-format.md` via `get_skill_resources` (lands directly on Cloud VM for subagents too).
   - Run `verify_seams_and_gates.py --repo <repo_root> --all-gates` locally to surface ALL discovered `scripts/check_*.py` failures, `check_docs_stats.py`, and `_ast_probes.py` findings—never judge repo health from only 3-5 headline scripts.

2. **Choose Execution Plane by Scope Size**:
   - **Small/Single-Module Scope (`< 5,000` LOC)**: Run `dev_turbo.py audit-pack <targets...>` locally and perform 3-Hop Dual-Track sweep via `client:*`.
   - **Large/Full-Repo Scope (`>= 5,000` LOC — Gemini App Cloud Parallel Mode)**:
     1. Run `_ast_probes.py` locally offline into `$GEMINI_WORKSPACE_DIR/ast_probes.txt`, then pack a zero-popup plain-text snapshot via `pack_repo_snapshot.py --repo <repo_root> --extra-file "$GEMINI_WORKSPACE_DIR/ast_probes.txt" --out "$GEMINI_WORKSPACE_DIR/audit_bundle.md" --json` and upload once via `client:view_file(AsUri=true)` to obtain a single `contrib://` URI (0 Token).
     2. Parent agent materializes once on Cloud VM (`materialize_contrib`) directly to `/working_dir/<parent_conv_id>/audit_bundle.md` (zero Cloud VM `execute_bash`, no `.tar.gz` unpack or `chmod`).
     3. **Zero-Token Broadcast**: Dispatch **2-4 parallel read-only Cloud subagents** (`invoke_subagent`) passing that `/working_dir/<parent_conv_id>/audit_bundle.md` path directly (Cloud subagents may not have `materialize_contrib` declared; never paste source into prompts). Cap each subagent reply at `<= 4 KB` and read results with `conversations:read(only_user_visible_turns=true)`. When auditing completion against a master spec (`docs/analysis/*.html`), include extracted spec text in the snapshot and verify every requirement against the master spec—not downgraded volume summaries.

3. **Enforce Four-Point Penetration Gate & Master-Spec Parity Matrix (Before Marking Any Module "Complete")**:
   1. *Production Entry Wired*: Routes, middleware hooks, schedulers, workers, write-side gate enforcement (not evaluate-only `_check_*` in `*_gates.py`), registered template scenes (`backend/app/seeds/` or `backend/app/services/template/`), and tracked Alembic `down_revision` parents are wired under production defaults (not `observe`-only or `False`-by-default).
   2. *Function Body Real & Runtime-Safe*: Read actual implementation bodies (not filenames/imports) to rule out ignored-`db` constant-dict stubs, single-arg `require_permission("a:b")`, `Query(default=True)` gate params, PostgreSQL-illegal `.is_not(<literal>)`, invalid `bytes` regex `\u` escapes, direct `.file_path` disk reads or AI tool schema-parameter drift, unguarded `Decimal(...)` non-finite inputs, bare `dict.get("key")` on typed JSONB, and `window.prompt`/`confirm`/`alert` in frontend code.
   3. *Consumer, UI & Master-Spec Parity*: Non-test runtime callers, active event subscribers (`0` dead publishes), reachable UI pages, and an explicit **Master-Spec Item-by-Item Parity Matrix** comparing delivered code against the original master spec (`docs/analysis/*.html` or root blueprint) to catch silent requirement downgrades. **Cross-Page Deep-Link 3-Hop Check**: For every newly added `navigate('/...?tab=...&section=...')` button or link, trace all 3 hops on the target page: (1) URL param -> lifecycle/profile resolver, (2) section/tab helper & merge logic, and (3) sidebar `moduleConfig.groups` / visibility filter across both legacy persisted configs and newly introduced prefixes/asset types.
   4. *Anti-Fake-Green Spot-Check*: Inspect at least 1 test/eval harness per domain to verify real DB/business assertions, write-endpoint gate `400`/`409` assertions, and real binary/deep-branch fixtures rather than regex self-checks or mock tautologies.

4. **Verify Findings on Disk & Emit Report**:
   - Confirm exact `file:line` triggers, respect explicit `shortcut: <limit>, <upgrade trigger>` comments unless $N_{\text{target}}$ crosses `<limit>`, and emit the ranked `Must fix / Should fix / Nice to have / Verdict / Lean / Not checked` report (always populating `Not checked` honestly for any untested runtime such as live PostgreSQL, real ActiveX binary samples, or live browser; for large multi-domain audits in Mac-connected sessions, store pure `.md` under `docs/audit/*.md` and generate the static `.html` Canvas presentation via `md_to_canvas_html.py` -> `google:show_file`).
