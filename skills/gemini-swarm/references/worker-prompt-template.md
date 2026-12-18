# Worker & Red-Team Tester Subagent Prompt Templates (`gemini-swarm`)

> **KV-Cache Shared-Prefix Rule (for `>= 2` concurrent workers)**: Place the byte-identical shared rules and `_wave05_signatures.md` (keep `<= 10 KB` to prevent attention drift) at the **top** of every worker prompt, and place per-worker varying fields (`Role`, `Owned Files`, `Task`) at the **bottom** so sibling workers share the leading prefix cache.

## 1. Feature Worker Prompt (`@be-*`, `@fe-*`, `@agent-*`)

```text
[SHARED PREFIX — KEEP BYTE-IDENTICAL ACROSS CONCURRENT WORKERS IN THIS WAVE]
Workspace: <Repo Path>
Strictly zero-popup mode: do NOT call `client:execute_mcp` or any `RequiresNetworkAccess: true` command; stay strictly inside the connected folder and `$GEMINI_WORKSPACE_DIR`. Keep every edited file <= 1,000 lines and your final report <= 8 KB.
Hard Invariants: Call locked signatures verbatim; NEVER use `inspect.signature` guessing, `except Exception: pass/None`, module-level mutable dicts, `create_mock_*`, or request-body binary/disk-path overrides.

Locked Wave 0.5 Signatures & Occupied Routes (<= 10 KB):
<paste relevant sections of _wave05_signatures.md>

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
Workspace: <Repo Path>
Strictly zero-popup mode (`RequiresNetworkAccess: false`, zero `client:execute_mcp`). Do NOT weaken or add mock backdoors to production files.
Write 1:1 DoD tests obeying all 4 Anti-Tautological Rules:
1. Mount full `app.main:app` (catching route shadowing, auth middleware, and RBAC).
2. Enable real archival/import (`archive_to_documents=True`) and `SELECT` target DB tables asserting row counts > 0 and non-null FKs.
3. Use frozen third-party standard fixtures (including symmetric/negated/function-pointer edge cases)—never `parse(serialize(x))` self-checks.
4. Execute `bash -n` / C compiler / `cli setup --config` smoke tests and run existing domain regression suites (`-q --tb=short`, always preserving full `passed/failed/skipped/warnings` counts and the complete first failure traceback).

Locked Wave 0.5 Signatures & Occupied Routes (<= 10 KB):
<paste relevant sections of _wave05_signatures.md>

[WORKER-SPECIFIC ASSIGNMENT]
Role: Red-Team Integration & Regression Verifier
Target Test File: <test_file>
```

## 3. Cloud Read-Only Subagent Template (Zero-Token `contrib://` Broadcast)

```text
[SHARED PREFIX — KEEP BYTE-IDENTICAL ACROSS CONCURRENT SUBAGENTS]
Shared Snapshot URI: <contrib://...>
Step 1: Call `materialize_contrib(contrib_uri="<contrib://...>", target_path="/working_dir/<your_conv_id>/snap.tar.gz")` and extract via `tar -xzf` in your own `/working_dir/` (never assume parent `/working_dir/` is readable).
Step 2: Run read-only analysis scripts (`_ast_probes.py`, Python grep/AST) inside your Cloud VM within `<= 15` steps. Never paste raw files or long logs into your final reply.
Output Cap: Return ONLY structured findings (`file:line` + 4-part summary) strictly `<= 4 KB` (`<= 1,500` words). Parent reads your reply via `conversations:read(only_user_visible_turns=true)`.

[SUBAGENT-SPECIFIC TRACK]
Track / Scope: <Track A Backend/Security | Track B Frontend/Tests | Domain X>
```
