---
name: gemini-review
description: 'Unified read-only red-team quality gate with 4 modes: diff review, blueprint review (--spec), repo audit (--audit), and shortcut debt (--debt). Hunts 6 failure classes across 3-hop context via cold-start Cloud subagents (代码审查/审查PR/审蓝图/全仓体检/查技术债). Skip when editing or implementing production code.'
---
# gemini-review

Unified read-only adversarial review, architecture audit, and technical-debt ledger skill. Never edits production code. Priority order: **correct -> safe -> holds under load -> tested -> fast -> lean**.
- **Prerequisite**: Ensure `dev-turbo`/`dev_turbo` MCP tools (`dev_inline_shards`, `dev_audit_pack`, `dev_batch_search`, `dev_snapshot_pack`, `dev_fast_verify`, `dev_debt_scan`) are batch-expanded via `retriever:expand_tools` (see `gemini-workspace` for `DEVKIT` fallback & offline HTML preview).

## 1. Four Operating Modes
- **Mode 1 — `diff` (Default)**: Review staged/unstaged changes or a PR/commit range with 3-hop caller/callee & route-shadowing verification.
- **Mode 2 — `spec` (`--spec <blueprint.md|dir>`)**: Review a design blueprint before coding; checks line budgets, permission rules, sibling routers, and unowned downstream callees.
- **Mode 3 — `audit` (`--audit [path|repo]`)**: Whole-repo or subsystem red-team audit with parallel Cloud read-only tracks (Backend/Security, Frontend/UI, DB/Tests/Bloat).
- **Mode 4 — `debt` (`--debt [paths...]`)**: Scan `shortcut:` / `ponytail:` comments via `dev_debt_scan` MCP (CLI fallback `dev_turbo.py debt --json`), flagging any entry missing a measurable upgrade trigger.

## 2. Turn 1–2 Overlapped Parallel Cloud Review (`Author != Reviewer`)
1. **Turn 1 (< 1s) — Deterministic `<= 26 KB` Inline Sharding (Dispatch FIRST, Never Block on Local Tests)**:
   - For `debt`: call `dev_debt_scan` MCP (fallback `dev_turbo.py debt --repo . --json`; report directly, no Cloud subagent needed).
   - For `diff`: immediately call `dev_inline_shards(mode="diff", max_kb=26, shards=3, workspace_dir="<abs_workspace_dir>")` (CLI fallback: `python3 "$DEVKIT/engine/dev_turbo.py" inline-shards --mode diff --max-kb 26 --shards 3 --json` or `pack_inline_review_shards.py`) to generate 1–3 strictly bounded `<= 26 KB` (`<= 28 KB` hard ceiling) `--unified=3` bundles (`@rev-seams`, `@rev-security`, `@rev-tests`) in `< 1s`.
   - For `audit` (whole-repo OR `--audit <dir>`): MUST pass `mode="audit"` explicitly (`dev_inline_shards(mode="audit", files=[...], max_kb=26, shards=3, workspace_dir="<abs_workspace_dir>")`, CLI `--mode audit`) so clean repos audit the full source tree rather than falling back to `HEAD~1..HEAD`!
     - **Clean-Commit Auto-Fallback & Fail-Closed Empty Guard**: On a clean post-commit tree (`HEAD` has no uncommitted diff), `dev_inline_shards` automatically falls back to `HEAD~1..HEAD` (`fallback_reason: "clean_worktree_used_last_commit"`); for directory targets (`--audit <dir>`), it auto-switches to numbered source sampling; if `ok == False` (`EMPTY_REVIEW_BUNDLE`), **STOP immediately** and pass explicit `base` or `files`—NEVER dispatch empty Cloud subagents.
   - For `spec`: run `build_3hop_review_pack.py --repo . --spec <path> --out "$GEMINI_WORKSPACE_DIR/review_3hop.md"` (or inline directly if `<= 28 KB`).
2. **Turn 1–2 — Immediate Cloud Fan-Out + Overlapped Local Verification**:
   - **Dispatch 1–3 cold-start Cloud subagents FIRST** (`invoke_subagent` with `prompt_bundle` from `dev_inline_shards`, `<= 8`-step cap, `< 25s` turnaround, zero `contrib://` unpack retries) and immediately update Mac-local `artifacts/planner/task.md` via **`client:write_to_file`** (NEVER unprefixed Cloud `write_to_file`, which freezes right-side Overview).
   - **During the ~20s Cloud review window**, overlap local `dev_fast_verify(include_seams=True)` + `dev_audit_pack` + `dev_batch_search` on Mac instead of running local heavy checks serially beforehand.
   - **Large Snapshot Fallback (`> 28 KB` full-file audit when `materialize_contrib` is confirmed)**: Call `dev_snapshot_pack(out="<abs_workspace_dir>/audit_snapshot.tar.gz", auto_3hop=True)` -> `client:view_file(AsUri=true)` -> `contrib://...` (`<= 15` steps, `timeout 45`, ban Mac `client:*`/installs/nested subagents, `FAST_FAIL` -> `STATUS: BLOCKED` after 2 env errors; Partial Quorum if any track stalls `> 180s`).
   - Parent NEVER calls Cloud VM `execute_bash`. Each subagent hunts all 6 failure classes from `references/redteam-6classes-and-format.md` and returns `<= 4 KB` ranked findings.

## 3. Output Contract
- Always follow `references/redteam-6classes-and-format.md` (exact `file:line` + 4-part finding: What / Problem / Fix / If skipped + Verdict / Lean / Not checked).
- For long audit reports, generate offline HTML per `gemini-workspace` (`[<report>.html](file:///...)` link by default; optional `google:show_file` only if explicitly requested and available).
