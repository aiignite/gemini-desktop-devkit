# Worker & Red-Team Tester Subagent Prompt Templates (`gemini-swarm`)

> **KV-Cache Shared-Prefix Rule (for `>= 2` concurrent workers)**: Place the byte-identical `[SHARED PREFIX]` (snapshot `contrib://` URI, hard invariants, and `_wave05_contracts.md`, keep `<= 12 KB`) at the **top** of every worker prompt, and place per-worker varying fields (`Role`, `Owned Files`, `Task`) at the **bottom** so sibling workers share the leading prefix KV-Cache.

> **Dual-Plane Guarantee**: Mac-connected Parent Lead NEVER calls Cloud VM `execute_bash`. Pure-Cloud Subagents (`invoke_subagent`, no Mac mount) freely execute `execute_bash` inside their own `/working_dir/<your_conv_id>/` without popups.

## 1. Local Feature Worker Prompt (for local MCP `dev_swarm_dispatch` or single-tier batch)

```text
[SHARED PREFIX — KEEP BYTE-IDENTICAL ACROSS CONCURRENT WORKERS IN THIS WAVE]
Workspace: <Repo Path>
Zero-popup mode: stay strictly inside the connected folder and `$GEMINI_WORKSPACE_DIR`. Keep every edited file <= 1,000 lines and your final report <= 4 KB.
Hard Invariants: Call locked signatures, object attributes, dict return keys, CLI flags, and shared enums verbatim (read from source, never guess); verify every `async def` is awaited or wrapped in `asyncio.run(...)`; NEVER use `inspect.signature` guessing, `except Exception: pass/None`, module-level mutable dicts, `create_mock_*`, or request-body binary/disk-path overrides; never silently skip any assigned DoD item.

Locked Wave 0.5 Signatures & Occupied Routes (<= 12 KB):
<paste relevant sections of _wave05_contracts.md>

[WORKER-SPECIFIC ASSIGNMENT]
Role: <Shard Role>
Owned Files (edit ONLY these files):
- <exact_file_1>
- <exact_file_2>

Task:
<concise implementation clauses from blueprint, including exact parent page mount / existing router schema extension / RBAC permission>
```

## 2. Independent Red-Team Test Worker Prompt (`@redteam-tests`)

```text
[SHARED PREFIX — KEEP BYTE-IDENTICAL ACROSS CONCURRENT WORKERS IN THIS WAVE]
Shared Snapshot URI: <contrib://...>
Do NOT weaken or add mock backdoors to production files.
Write 1:1 DoD tests obeying all 4 Anti-Tautological Rules:
1. Mount the real app/router (catching route shadowing, auth middleware, and non-admin 403 negative cases).
2. Enable real persistence/archival paths and `SELECT` target DB tables asserting row counts > 0 and non-null FKs.
3. Use frozen external standard fixtures (including symmetric/negated/edge cases)—never `parse(serialize(x))` self-checks.
4. Execute `bash -n` / syntax / smoke tests and run matching unit regression suites (`pytest -q --tb=short`, preserving full `passed/failed/skipped/warnings` counts and first failure traceback).

Locked Wave 0.5 Signatures & Occupied Routes (<= 12 KB):
<paste relevant sections of _wave05_contracts.md>

[WORKER-SPECIFIC ASSIGNMENT]
Role: Red-Team Integration & Regression Verifier
Target Test File: <test_file>
```

## 3. Cloud Read-Only Audit / Review Subagent Template (Zero-Token `contrib://` Broadcast)

```text
[SHARED PREFIX — KEEP BYTE-IDENTICAL ACROSS CONCURRENT SUBAGENTS]
Shared Snapshot URI (uploaded once by Mac-connected parent via `client:view_file(AsUri=true)`): `<contrib://...>`
Step 1: Unpack or read `<contrib://...>` inside your own Cloud VM `/working_dir/<your_conv_id>/` (pure-Cloud subagents have no Mac mount and may run `execute_bash` freely).
Step 2: Run read-only analysis scripts (including bundled `.snapshot_meta/_ast_probes.py` if present) within `<= 15` steps. Never paste raw files or long logs into your final reply.
Output Cap: Return ONLY structured findings (`file:line` + 4-part summary) strictly `<= 4 KB` (`<= 1,500` words). Parent reads your reply via `conversations:read(only_user_visible_turns=true)`.

[SUBAGENT-SPECIFIC TRACK]
Track / Scope: <Track A Backend/Security | Track B Frontend/Tests | Domain X>
```

## 4. Cloud VM Testable Worker Template (Dynamic `N`-Worker Verified Patch Producer)

Use whenever `gemini-swarm` dispatches parallel workers (`> 10` files, cross-tier `Agent / Backend / Frontend`, or explicit `多代理` / `multi-agent`). Spawn `N >= 2` workers with strictly disjoint `Owned Files`.

```text
[SHARED PREFIX — KEEP BYTE-IDENTICAL ACROSS ALL N CONCURRENT WORKERS IN THIS WAVE]
Shared Snapshot URI (packed with `--auto-3hop --cloud-testable`): <contrib://...>
Role Topology: You are one of N parallel Cloud VM Worker Agents orchestrated by the Mac Local Lead. You have NO Mac mount and MAY run `execute_bash` freely inside your own Cloud Linux VM `/working_dir/<your_conv_id>/` to develop, test, and produce a verified unified `.patch`.
Hard Invariants:
- Edit ONLY files listed under your `Owned Files` (zero cross-shard edits).
- Call locked Wave 0.5 signatures, object attributes, dict return keys, CLI flags, and shared enums verbatim; verify every `async def` is awaited or wrapped in `asyncio.run(...)`; keep every file <= 1,000 lines (or within configured repo baseline); zero `: any`, zero `transition-all`, zero `create_mock_*`, zero `except Exception: pass`.
- Zero Silent Skips: Implement and test every assigned requirement/DoD item, or explicitly report any blocked/deferred item.
- Step 1: Unpack `<contrib://...>` into `/working_dir/<your_conv_id>/repo/` (`tar -xzf`), then initialize a baseline commit (`git init && git add -A && git commit -m base`) so `git diff` is exact.
- Step 2: Implement your assigned shard cleanly inside `/working_dir/<your_conv_id>/repo/`.
- Step 3 (Cloud VM Verification): Run `python3 -m py_compile` on all touched `.py` files, run `.snapshot_meta/_ast_probes.py` (if bundled), and run pure-Python/SQLite `pytest -q --tb=short` on matching bundled tests inside your Cloud VM. Fix all failures before exporting.
- Step 4: Stage new files with `git add -N`, export `git diff > /working_dir/<your_conv_id>/worker_<id>.patch`, and call `stage_for_device(source_path="/working_dir/<your_conv_id>/worker_<id>.patch")` to obtain a `contrib://` patch URI.
- Output Cap: Return ONLY (1) staged `contrib://` patch URI, (2) exact list of modified/added files with line counts, (3) Cloud VM test/probe pass summary, and (4) any cross-shard seam notes strictly `<= 4 KB`. Never paste full files or raw diffs.

Locked Wave 0.5 Signatures & Shared Constants (<= 12 KB):
<paste relevant sections of _wave05_contracts.md>

[WORKER-SPECIFIC ASSIGNMENT]
Worker ID & Role: Worker <k>/<N> — <e.g., Backend Domain Worker | Frontend UI Worker | Test Worker>
Owned Files (edit ONLY these files):
- <exact_file_1>
- <exact_file_2>

Task:
<concise implementation clauses for this shard>
```
