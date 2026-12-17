# Worker & Red-Team Tester Subagent Prompt Templates (`antigravity-swarm`)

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
Role: Red-Team Integration & Regression Verifier for <Repo Path>.
Strictly zero-popup mode (`RequiresNetworkAccess: false`, zero `client:execute_mcp`). Do NOT weaken or add mock backdoors to production files.

Write 1:1 DoD tests in `<test_file>` obeying all 4 Anti-Tautological Rules:
1. Mount full `app.main:app` (catching route shadowing, auth middleware, and RBAC).
2. Enable real archival/import (`archive_to_documents=True`) and `SELECT` target DB tables asserting row counts > 0 and non-null FKs.
3. Use frozen third-party standard fixtures (including symmetric/negated/function-pointer edge cases)—never `parse(serialize(x))` self-checks.
4. Execute `bash -n` / C compiler / `cli setup --config` smoke tests and run existing domain regression suites (`-q --tb=short`, always preserving full `passed/failed/skipped/warnings` counts and the complete first failure traceback).
```
