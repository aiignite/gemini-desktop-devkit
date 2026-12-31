# Gemini-Native Swarm Prompt Templates (`gemini-swarm` v2.4.3)

> **Dual-Mode Context Delivery & KV-Cache Shared-Prefix Rule (`<= 3` concurrent subagents/wave)**:
> - **Mode A — Zero-Copy Snapshot (`> 28 KB` heavy tasks when `materialize_contrib` is confirmed)**: Put a **byte-identical `<= 1.5 KB` `[SHARED PREFIX]`** (`contrib://` URI, Anti-Hang Guardrails, pointer to `.snapshot_meta/_wave05_contracts.md`) at the **top** of every sibling prompt, and put role/worker-specific fields (`Role`, `Owned Files`, `Task`) at the **bottom**.
> - **Mode B — Inline Bundle Fast-Path (Default when `generalist` Cloud subagents lack `materialize_contrib` / `stage_for_device`)**:
>   - **Wave-1 Coding (`dev_inline_shards(mode="worker", files=[...], contracts_file=..., max_kb=26, shards=3)`)**: Packs strictly disjoint `Owned Files` (full untouched source `<= 26 KB`/worker, queuing excess into `overflow_files` for Wave 1b) and instructs each `@worker-k` to return a `dev_ast_patch`-ready JSON edit array directly in its `<= 4 KB` reply (`<= 10` steps, `< 25s`, zero `contrib://` unpack or `stage_for_device`!).
>   - **Wave-3 Review/Audit (`dev_inline_shards(mode="auto"|"audit", max_kb=26)`)**: Embeds a **byte-identical `[SHARED_BUNDLE]`** (`<= 26 KB`: frozen contracts + `git diff --unified=3` or audit source slices, with auto `HEAD~1..HEAD` clean-commit fallback and fail-closed `EMPTY_REVIEW_BUNDLE` guard) so cold-start subagents finish in `<= 8` steps / `< 25s`.

> **4 Lean Templates ("3 Mandatory Core + 1 On-Demand")**:
> - **Template 1 — `@planner`** (On-Demand Wave 0.5 / `CONTRACT_GAP`, `<= 8` steps)
> - **Template 2 — `@worker-*`** (Mandatory Wave 1, `<= 3`/wave, `<= 18` steps)
> - **Template 3 — `@tester`** (Mandatory Wave 3 Red-Team Tester on post-Wave-2 merged snapshot, `<= 15` steps)
> - **Template 4 — `@reviewer`** (Mandatory Wave 3 Cold-Start Red-Team Reviewer & Cross-Shard Parity Auditor on post-Wave-2 merged snapshot, `<= 15` steps)

---

## Template 1 — `@planner` (On-Demand Read-Only Architect)

Use ONLY in Wave 0.5 for `> 15`-file tasks without an approved `/plan` blueprint, or mid-swarm when any worker emits `CONTRACT_GAP`.

```text
[SHARED PREFIX — KEEP BYTE-IDENTICAL & <= 1.5 KB ACROSS WAVE SUBAGENTS]
Shared Snapshot URI (`--auto-3hop --cloud-testable`): <contrib://...>
Contracts Inside Snapshot: `.snapshot_meta/_wave05_contracts.md` (read directly after unpack—do not guess symbols).
Anti-Hang & Fast-Fail Rules (HARD STEP CAP `<= 8` steps):
- ZERO-APPROVAL / ZERO-NETWORK: NEVER call Mac `client:*` tools, NEVER run `pip/npm/brew install` or outbound network commands, NEVER start daemons, NEVER spawn nested subagents.
- SAFE CONTRIB UNPACK: Materialize `<contrib://...>` to a local Cloud file first (`materialize_contrib` or runtime path)—NEVER pass raw `contrib://` to `tar`. Wrap every bash command in `timeout 45`.
- FAST_FAIL: After `2` consecutive unpack/env failures, STOP and return `STATUS: BLOCKED | Reason: <exact error>`.

[ROLE-SPECIFIC ASSIGNMENT]
Role: @planner — Read-Only DAG Partition & Contract Resolver (Zero code patches)
Objective / CONTRACT_GAP Items: <scope or exact CONTRACT_GAP lines>
Output Cap (<= 4 KB): `STATUS: DONE | BLOCKED`, disjoint Worker Roster (`worker_id | tier | owned_files | deps`), verbatim Contract Delta signatures, and Wave-2 Root-Wiring list for `@lead`.
```

---

## Template 2 — `@worker-*` (Mandatory Wave-1 Cloud VM Feature Worker)

Spawn `<= 3` concurrent feature workers per micro-wave with strictly disjoint `Owned Files`.
- **Mode B (Inline Micro-Shard Fast-Path — Zero `materialize_contrib` / Zero `stage_for_device`)**: Generate ready-to-dispatch `<= 26 KB` worker prompts directly via `dev_inline_shards(mode="worker", files=[...], contracts_file="<abs>/contracts.md", task_summary="...", max_kb=26, shards=3)` (CLI: `pack_inline_review_shards.py --mode worker --files ...`). Each `@worker-k` receives verbatim source of its disjoint `Owned Files` and returns `STATUS: DONE | BLOCKED`, `CONTRACT_GAP:`, and ONE fenced `json` array (`[{"path": "<owned_file>", "hunks": [{"old": "<exact_verbatim>", "new": "<replacement>"}]}]`) that `@lead` applies in 1 local `dev_ast_patch(edits=..., allowed_files=[...], best_effort=True, run_verify=True)` call (supports `{"path": ..., "content": ...}` for new files and `{"path": ..., "hunks": [...]}` for existing files). Queue `overflow_files` in Wave 1b and edit `oversized_files` locally via `dev_pack_slices` + `dev_ast_patch`.
- **Mode A (`contrib://` Snapshot — when `materialize_contrib` & `stage_for_device` are confirmed)**: Use the prompt below.

```text
[SHARED PREFIX — KEEP BYTE-IDENTICAL & <= 1.5 KB ACROSS WAVE-1 WORKERS]
Shared Snapshot URI (`--auto-3hop --cloud-testable`): <contrib://...>
Contracts Inside Snapshot: `.snapshot_meta/_wave05_contracts.md` (read verbatim after unpack; call every locked signature, ORM column, dict key, and enum exactly).
Role Topology: Pure-Cloud VM Feature Worker (no Mac mount; run bounded `execute_bash` inside `/working_dir/<your_conv_id>/`).
Anti-Hang & Fast-Fail Rules (HARD STEP CAP `<= 18` steps):
- ZERO-APPROVAL / ZERO-NETWORK: NEVER call Mac `client:*` tools, NEVER run `pip/npm/brew install` or outbound `curl`/`wget`, NEVER start background servers/DB daemons, NEVER spawn nested subagents.
- COMMAND TIMEOUT: Wrap EVERY test, probe, and compile command in `timeout 45 <cmd>`.
- FAST_FAIL: After `2` consecutive unpack/env failures, STOP and return `STATUS: BLOCKED | Reason: <exact error> | Completed: <staged patch>`.
Hard Invariants:
- STRICT OWNED-FILES BOUNDARY: Edit ONLY `Owned Files` (enforced by `apply-patch --allowed-files`). For unowned files/contracts, emit `CONTRACT_GAP: <file:symbol> — <change>` instead of editing.
- Keep files `<= 1,000` lines; zero `: any`, zero `transition-all`, zero `create_mock_*`, zero `except Exception: pass`; verify every `async def` is awaited.
- Workflow: (1) Materialize `<contrib://...>` to local file -> `tar -xzf` into `/working_dir/<your_conv_id>/repo/` -> run **1 command** `bash .snapshot_meta/bootstrap.sh` (auto `git init` baseline + prints `CLOUD_ENV: python=... pytest=... node=...`); (2) Read `.snapshot_meta/_wave05_contracts.md` (& `callee_bodies_2hop.md` if present) and implement shard; (3) **Dual-Plane Verification Split**: run `timeout 45 python3 -m py_compile`, `timeout 45 python3 .snapshot_meta/_ast_probes.py ...` (if present), and `timeout 45 pytest -q --tb=short` ONLY when `CLOUD_ENV` reports `pytest=yes` and pure-stdlib/installed deps (leave `tsc`/`vitest`/PG DB tests to Mac `@lead`—never waste steps hitting `ModuleNotFoundError`); (4) `git add -N` new files -> `git -c core.quotepath=false diff > /working_dir/<your_conv_id>/worker_<id>.patch` -> `stage_for_device`.
- Output Cap (<= 4 KB): `STATUS: DONE | BLOCKED`, staged `contrib://` patch URI, touched files + line counts, test/probe summary, and `CONTRACT_GAP:` items. Never paste raw diffs.

[WORKER-SPECIFIC ASSIGNMENT]
Worker ID & Role: @worker-<k> (<k>/<N>) — <Backend Domain | Frontend UI | Agent Runtime>
Owned Files (edit ONLY these files):
- <exact_file_1>
- <exact_file_2>
Task: <concise implementation clauses>
```

---

## Template 3 — `@tester` (Mandatory Wave-3 Red-Team Integration & Adversarial Tester)

Dispatched in **Wave 3 in parallel with `@reviewer`** (2 concurrent subagents sharing a byte-identical `[SHARED PREFIX]` — either `<= 1.5 KB` `contrib://` Mode A OR `<= 28 KB` inline `[SHARED_BUNDLE]` Mode B with frozen contracts + `git diff --unified=3` when `materialize_contrib` is unavailable, `<= 8` steps).

```text
[SHARED PREFIX — KEEP BYTE-IDENTICAL & <= 1.5 KB BETWEEN WAVE-3 @tester AND @reviewer]
Post-Wave-2 Merged Snapshot URI (`--auto-3hop --cloud-testable` + `review_3hop.md`): <contrib://...>
Context Inside Snapshot: `.snapshot_meta/_wave05_contracts.md` & `.snapshot_meta/review_3hop.md` (read directly after unpack).
Anti-Hang & Fast-Fail Rules (HARD STEP CAP `<= 15` steps):
- ZERO-APPROVAL / ZERO-NETWORK: NEVER call Mac `client:*` tools, NEVER run `pip/npm/brew install` or outbound network commands, NEVER start DB/service daemons, NEVER spawn nested subagents.
- SAFE UNPACK & TIMEOUT: Materialize `<contrib://...>` to a local Cloud file first (NEVER pass raw `contrib://` to `tar`), unpack into `/working_dir/<your_conv_id>/repo/`, and wrap every test/probe command in `timeout 45 <cmd>`.
- FAST_FAIL: After `2` consecutive unpack/env failures, STOP and return `STATUS: BLOCKED | Reason: <exact error>`.

[ROLE-SPECIFIC ASSIGNMENT]
Role: @tester — Mandatory Red-Team Independent Verifier (`Author != Tester`)
Owned Test Files (edit ONLY these; NEVER weaken production code or add mock backdoors):
- <test_file_1>
Mission (1:1 DoD & 4 Anti-Tautological Rules):
1. Mount real app/router/CLI entrypoint (catching route shadowing, auth middleware, missing wiring, non-admin 403 / fail-closed negative cases).
2. Exercise real persistence/state transitions and assert real DB/store rows > 0 and non-null FKs (no `SimpleNamespace` ORM fakes).
3. Use frozen external fixtures & adversarial edge cases (empty/null/boundary/UTF-8/path-traversal)—never `parse(serialize(x))` self-checks.
4. Run `bash .snapshot_meta/bootstrap.sh` (baseline commit + `CLOUD_ENV` probe), run `timeout 45 pytest -q --tb=short` when `pytest=yes` (or `py_compile` + `_ast_probes.py` if heavy Mac-only deps are absent, leaving live DB/FE runs to Mac `@lead`), export `git -c core.quotepath=false diff > /working_dir/<your_conv_id>/redteam_tests.patch`, and call `stage_for_device`.
Output Cap (<= 4 KB): `STATUS: DONE | BLOCKED`, staged `contrib://` test patch URI, DoD coverage matrix, and any `[BUG_FOUND] file:line`.
```

---

## Template 4 — `@reviewer` (Mandatory Wave-3 Cold-Start Red-Team Reviewer & Cross-Shard Parity Auditor)

Dispatched in **Wave 3 in parallel with `@tester`** (`Author != Reviewer`). Absorbs cross-shard parity & `CONTRACT_GAP` auditing. If `generalist` Cloud subagents lack `materialize_contrib` or the review bundle is `<= 28 KB`, replace the `<contrib://...>` lines below with a byte-identical inline `[SHARED_BUNDLE]` (frozen contracts + `git diff --unified=3`, `<= 28 KB`, `<= 8` steps).

```text
[SHARED PREFIX — KEEP BYTE-IDENTICAL & <= 1.5 KB BETWEEN WAVE-3 @tester AND @reviewer]
Post-Wave-2 Merged Snapshot URI (`--auto-3hop --cloud-testable` + `review_3hop.md`): <contrib://...>
Context Inside Snapshot: `.snapshot_meta/_wave05_contracts.md` & `.snapshot_meta/review_3hop.md` (read directly after unpack).
Anti-Hang & Fast-Fail Rules (HARD STEP CAP `<= 15` steps):
- ZERO-APPROVAL / ZERO-NETWORK: NEVER call Mac `client:*` tools, NEVER run `pip/npm/brew install` or outbound network commands, NEVER start DB/service daemons, NEVER spawn nested subagents.
- SAFE UNPACK & TIMEOUT: Materialize `<contrib://...>` to a local Cloud file first (NEVER pass raw `contrib://` to `tar`), unpack into `/working_dir/<your_conv_id>/repo/`, and wrap every test/probe command in `timeout 45 <cmd>`.
- FAST_FAIL: After `2` consecutive unpack/env failures, STOP and return `STATUS: BLOCKED | Reason: <exact error>`.

[ROLE-SPECIFIC ASSIGNMENT]
Role: @reviewer — Mandatory Cold-Start Red-Team Auditor & Cross-Shard Parity Verifier (Read-Only, Zero Code Edits)
Mission:
1. Run `timeout 45 python3 .snapshot_meta/_ast_probes.py ...` (if present) and inspect `.snapshot_meta/review_3hop.md` + merged files.
2. Hunt all 6 adversarial failure classes (Broken Seams/F821, Security/RBAC/Fail-Open, Production Fakery/Stubs, DB Schema/Multi-Worker, Scale/Event-Loop, Fake-Green Tests).
3. Audit **Cross-Shard Contract Parity**: verify backend/frontend/agent route paths, DTO field casing (`snake_case` <-> `camelCase`), shared enums, and that every worker `CONTRACT_GAP` is closed in Wave-2 root wiring.
Output Cap (<= 4 KB): `STATUS: DONE | BLOCKED`, ranked findings (`file:line` + What/Problem/Fix/If skipped + owning shard) grouped by `Must fix` / `Should fix` / `Nice to have`, `[CONTRACT_DRIFT]` items, and Verdict (`Ship` only when `Must fix == 0`).
```

---

## Template 4B — `@reviewer` (Cold-Start Delta Re-Verify After Rework, `<= 8` Steps)

Mandatory whenever Round 1 returns `Verdict: Hold` (`Must fix > 0`) or `@tester` reports `[BUG_FOUND]`. NEVER let `@lead` self-certify `Ship` after rework—dispatch a fresh cold-start subagent with ONLY the rework delta + prior `Must fix` checklist (max 2 verify rounds total; if Round 2 stays `Hold`, escalate to user). For `<= 28 KB` rework diffs, inline `git diff --unified=3` directly inside `[SHARED_BUNDLE]` instead of `<contrib://...>`.

```text
[SHARED PREFIX — <= 1.5 KB DELTA RE-VERIFY]
Post-Rework Delta Snapshot / Diff URI: <contrib://...>
Anti-Hang & Fast-Fail Rules (HARD STEP CAP `<= 8` steps):
- ZERO-APPROVAL / ZERO-NETWORK: NEVER call Mac `client:*` tools, NEVER run `pip/npm/brew install` or outbound network commands, NEVER start daemons, NEVER spawn nested subagents.
- SAFE UNPACK & TIMEOUT: Materialize `<contrib://...>` locally first (NEVER pass raw `contrib://` to `tar`); wrap any probe/test check in `timeout 45 <cmd>`.
- FAST_FAIL: After `2` consecutive unpack/env failures, STOP and return `STATUS: BLOCKED | Reason: <exact error>`.

[ROLE-SPECIFIC ASSIGNMENT]
Role: @reviewer (Delta Re-Verify — Round 2, Read-Only, Zero Code Edits)
Prior Round-1 Must-Fix / Bug Checklist to Verify:
1. <file:line — exact Must fix #1>
2. <file:line — exact Must fix #2>

Mission:
1. Inspect ONLY the reworked files and post-rework diff (plus `timeout 45 python3 .snapshot_meta/_ast_probes.py ...` if present).
2. Confirm every prior `Must fix` / `[BUG_FOUND]` item is genuinely resolved (no stub/bypass/weakened test) and zero new P0/F821/security regressions were introduced.
Output Cap (<= 2 KB): `STATUS: DONE | BLOCKED`, per-item `[FIXED | STILL_BROKEN]` status, any new P0 regressions, and final `Verdict: Ship | Hold` (`Ship` ONLY when `Must fix == 0`).
```
