---
name: gemini-review
description: 'Unified read-only red-team quality gate with 4 modes: diff review, blueprint review (--spec), repo audit (--audit), and shortcut debt (--debt). Hunts 6 failure classes across 3-hop context with blast-radius probe falsification (代码审查/审查PR/审蓝图/爆炸半径/全仓体检/查技术债). Skip when editing or implementing production code.'
---
# gemini-review

Unified read-only adversarial review, architecture audit, blast-radius verification, and technical-debt ledger skill. Never edits production code. Priority order: **correct -> safe -> holds under load -> tested -> fast -> lean**.
- **Prerequisite**: Batch-expand available `dev-turbo`/`dev_turbo` MCP tools (`dev_inline_shards` if listed, `dev_audit_pack`, `dev_batch_search`, `dev_snapshot_pack`, `dev_fast_verify`, `dev_run_checks`, `dev_debt_scan`) via `retriever:expand_tools` on Turn 1 (see `gemini-workspace` for `DEVKIT` fallback & offline HTML preview).

## 1. Four Operating Modes
- **Mode 1 — `diff` (Default)**: Review staged/unstaged changes or a PR/commit range with 3-hop caller/callee, route-shadowing, and blast-radius probe verification.
- **Mode 2 — `spec` (`--spec <blueprint.md|dir>`)**: Review a design blueprint before coding; checks dual-shape single-owner boundaries, line budgets, permission rules, sibling routers, and unowned downstream callees.
- **Mode 3 — `audit` (`--audit [path|repo]`)**: Whole-repo or subsystem red-team audit with parallel Cloud read-only tracks (Backend/Security, Frontend/UI, DB/Tests/Bloat).
- **Mode 4 — `debt` (`--debt [paths...]`)**: Scan `shortcut:` / `ponytail:` comments via `dev_debt_scan` MCP (CLI fallback `dev_turbo.py debt --json`), flagging entries missing a measurable upgrade trigger.

## 2. Turn 1–2 Overlapped Parallel Cloud Review (`Author != Reviewer`)
1. **Turn 1 (< 1s) — Deterministic `<= 26 KB` Inline Sharding (Dispatch FIRST, Never Block on Local Tests)**:
   - For `debt`: call `dev_debt_scan` MCP (fallback `dev_turbo.py debt --repo . --json`; report directly, no Cloud subagent).
   - For `diff`: call `dev_inline_shards(mode="diff", max_kb=26, shards=3, workspace_dir="<abs_workspace_dir>")` (if absent from `<available_deferred_tools>`, immediately run `python3 "$DEVKIT/engine/dev_turbo.py" inline-shards --mode diff --max-kb 26 --shards 3 --json` or `pack_inline_review_shards.py` via `dev_run_checks` / 1 CLI call) to generate 1–3 bounded `<= 26 KB` (`<= 28 KB` ceiling) `--unified=3` bundles (`@rev-seams`, `@rev-security`, `@rev-tests`) in `< 1s`.
     - **Clean-Commit Auto-Fallback & Fail-Closed Empty Guard**: On a clean post-commit tree (`HEAD` has no uncommitted diff), `mode="diff"/"auto"` falls back to `HEAD~1..HEAD` (`fallback_reason: "clean_worktree_used_last_commit"`); if `ok == False` (`EMPTY_REVIEW_BUNDLE`), **STOP immediately** and pass explicit `base` or `files`—NEVER dispatch empty Cloud subagents.
   - For `audit` (whole-repo OR `--audit <dir>`): MUST pass `mode="audit"` explicitly (`dev_inline_shards(mode="audit", files=[...], max_kb=26, shards=3, workspace_dir="<abs_workspace_dir>")`, CLI `--mode audit`) so clean repos audit the source tree rather than `HEAD~1..HEAD`.
   - For `spec`: run `build_3hop_review_pack.py --repo . --spec <path> --out "$GEMINI_WORKSPACE_DIR/review_3hop.md"` (or inline if `<= 28 KB`).
2. **Turn 1–2 — Immediate Cloud Fan-Out + Overlapped Local Blast-Radius Probes**:
   - **Dispatch 1–3 cold-start Cloud subagents FIRST** (`invoke_subagent` with `prompt_bundle`, `<= 8`-step cap, `< 25s`, zero `contrib://` unpack retries) and co-emit Mac-local `artifacts/planner/task.md` via **`client:write_to_file(..., IsArtifact=true, Overwrite=true)`** (NEVER Cloud `write_to_file`).
   - **During the ~20s Cloud window**, overlap local `dev_fast_verify(include_seams=True)` + `dev_audit_pack` + `dev_batch_search`, AND run **read-only minimal runtime probes** (`dev_run_checks` `< 10s` per call with `python3 -c` or targeted `pytest -k`, zero working-tree edits) on the 1–2 load-bearing safety assumptions beyond grep callers (transactions, DTO coercion, RBAC, route order).
   - **Blast-Radius Falsification Gate (`Prove, Don't Speculate`)**: Push non-obvious `Must fix` claims to **Rung 4–5 (Executed Probe / App Repro)** in `references/redteam-6classes-and-format.md`; drop falsified claims under `Dropped / Falsified`.
   - **Large Snapshot Fallback (`> 28 KB` when `materialize_contrib` is confirmed)**: `dev_snapshot_pack(out="<abs_workspace_dir>/audit_snapshot.tar.gz", auto_3hop=True)` -> `client:view_file(AsUri=true)` -> `contrib://...` (`<= 15` steps, `timeout 45`, ban Mac `client:*`/installs/nested subagents, `FAST_FAIL -> STATUS: BLOCKED` after 2 env errors; Partial Quorum if stalled `> 180s`). Parent NEVER calls Cloud `execute_bash`; subagents return `<= 4 KB` ranked findings.

## 3. Output Contract
- Follow `references/redteam-6classes-and-format.md`: exact `file:line` + `[Rung 2..5]` + 4-part summary (What / Problem / Fix / If skipped) + Verdict / Dropped / Lean / Not checked; render long reports offline per `gemini-workspace`.
