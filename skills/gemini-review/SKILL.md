---
name: gemini-review
description: 'Unified read-only red-team quality gate with 4 modes: diff review, blueprint review (--spec), repo audit (--audit), and shortcut debt (--debt). Hunts 6 failure classes across 3-hop context via cold-start Cloud subagents (代码审查/审查PR/审蓝图/全仓体检/查技术债). Skip when editing or implementing production code.'
---
# gemini-review

Unified read-only adversarial review, architecture audit, and technical-debt ledger skill. Never edits production code. Priority order: **correct -> safe -> holds under load -> tested -> fast -> lean**.
- **Prerequisite**: Ensure `dev-turbo`/`dev_turbo` MCP tools (`dev_audit_pack`, `dev_batch_search`, `dev_snapshot_pack`, `dev_fast_verify`, `dev_debt_scan`) are batch-expanded via `retriever:expand_tools` (see `gemini-workspace` for `DEVKIT` fallback & offline HTML preview).

## 1. Four Operating Modes
- **Mode 1 — `diff` (Default)**: Review staged/unstaged changes or a PR/commit range with 3-hop caller/callee & route-shadowing verification.
- **Mode 2 — `spec` (`--spec <blueprint.md|dir>`)**: Review a design blueprint before coding; checks line budgets, permission rules, sibling routers, and unowned downstream callees.
- **Mode 3 — `audit` (`--audit [path|repo]`)**: Whole-repo or subsystem red-team audit with parallel Cloud read-only tracks (Backend/Security, Frontend/UI, DB/Tests/Bloat).
- **Mode 4 — `debt` (`--debt [paths...]`)**: Scan `shortcut:` / `ponytail:` comments via `dev_debt_scan` MCP (CLI fallback `dev_turbo.py debt --json`), flagging any entry missing a measurable upgrade trigger.

## 2. Deterministic Context Packing & Cold-Start Cloud Review
1. **Local Fact Gathering (Persistent MCP First, Zero Popups)**:
   - For `diff` / `spec`: run `build_3hop_review_pack.py --repo . [--base HEAD~1..HEAD | --spec <path>] --out "$GEMINI_WORKSPACE_DIR/review_3hop.md"` (via `DEVKIT` in `gemini-workspace`) plus `dev_fast_verify(include_seams=True)` and `dev_batch_search` for sibling callers.
   - For `audit`: call `dev_audit_pack` + `dev_snapshot_pack(out="<abs_workspace_dir>/audit_snapshot.tar.gz", auto_3hop=True)` + `dev_fast_verify(include_seams=True)` (CLI fallback only if MCP unavailable; pass resolved absolute path to MCP args, never literal `$GEMINI_WORKSPACE_DIR`).
   - For `debt`: call `dev_debt_scan` MCP (fallback `dev_turbo.py debt --repo . --json`; report directly, no Cloud subagent needed).
2. **Cold-Start Cloud Subagent Verification (`Author != Reviewer`)**:
   - **Fast-Path Inline Bundle (`<= 28 KB`, Preferred When Subagent Lacks `materialize_contrib`)**: When the 3-hop diff/contract pack fits in `<= 28 KB` (or when `generalist` Cloud subagents do not expose `materialize_contrib`), pass a byte-identical inline `[SHARED_REVIEW_BUNDLE]` (`git diff --unified=3` + frozen contracts) directly in `invoke_subagent` with a `<= 8`-step cap (`< 25s` completion, zero `contrib://` unpack retry overhead).
   - **Large Snapshot Fallback (`> 28 KB`)**: Upload `$GEMINI_WORKSPACE_DIR/review_3hop.md` (or `audit_snapshot.tar.gz`) zero-token via `client:view_file(AsUri=true)` -> `contrib://...`.
   - Parent NEVER calls Cloud VM `execute_bash`. Spawn 1 (diff/spec) or `<= 3` parallel (audit) pure-Cloud read-only subagents with a **byte-identical `[SHARED PREFIX]`** (KV-Cache friendly).
   - **Anti-Hang & Partial Quorum Guard**: Cap every review subagent at `<= 15` steps, wrap any Cloud probe in `timeout 45`, ban Mac `client:*` tools / network installs / nested subagents, and require `FAST_FAIL` (`STATUS: BLOCKED` after 2 consecutive unpack/env errors). If any parallel track disconnects or stalls (`> 180s`), NEVER block forever—synthesize the completed tracks immediately and cover the missed track locally via offline `dev_audit_pack` / `client:run_command`.
   - Each Cloud subagent materializes/reads `<contrib://...>` inside `/working_dir/`, hunts all 6 failure classes from `references/redteam-6classes-and-format.md`, and returns `<= 4 KB` structured findings.

## 3. Output Contract
- Always follow `references/redteam-6classes-and-format.md` (exact `file:line` + 4-part finding: What / Problem / Fix / If skipped + Verdict / Lean / Not checked).
- For long audit reports, generate offline HTML per `gemini-workspace` (`[<report>.html](file:///...)` link by default; optional `google:show_file` only if explicitly requested and available).
