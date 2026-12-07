---
name: antigravity-swarm
description: Orchestrate autonomous, zero-approval parallel multi-agent swarms in Gemini Desktop Task mode with a Coordinator, disjoint Named Workers, an independent Adversarial Verifier, AST Contract Locking, and atomic batch writing. Use when invoked via /swarm or for 7+ file cross-module implementations and multi-angle audits.
---

# antigravity-swarm

Run an autonomous team of named parallel workers (`@backend`, `@frontend`, `@tests`, etc.), an independent read-only quality gate (`@verifier`), and a deterministic stall checker (`@monitor`) backed by a shared board (`BOARD.md` + `CONTRACTS.md`).

## Critical Runtime Topology Boundary

- Local disk tools (`client:*`, `dev-turbo:*`, local file paths) exist **only in the main Desktop conversation**.
- Cloud `invoke_subagent` containers run in isolated Linux sandboxes with **no access to local host paths**.
- Therefore, large multi-file swarms MUST feed `< 4 KB` pre-extracted contracts/slices inline to workers and apply returned edits atomically from the main turn (or use `dev-turbo:dev_swarm_dispatch` when a local LLM API key is configured).

## Execution Modes

| Mode | Scope | Mechanism |
| :--- | :--- | :--- |
| **Mode A (Local Parallel)** | `<= 6` files | Main turn locks AST contracts -> single-turn parallel edits -> `@verifier` runs `dev_fast_verify`. |
| **Mode A+ (Cloud Fan-Out + Atomic Apply)** | `7+` files / `800+` lines | Turn 1: `swarm_ctl.py init` + `register` (disjoint `owned_files`) + `inspect-contracts` -> dispatch 2–4 concurrent cloud `invoke_subagent` workers returning pure JSON `[{"path": "...", "content": "..."}]` (or `hunks`). Turn 2: collect JSON -> `swarm_ctl.py apply-batch` -> `@verifier` -> `close`. |
| **Mode A++ (Local Direct Dispatch)** | `7+` files with local API key | Single call to `dev-turbo:dev_swarm_dispatch`: reads slices locally, streams 2–6 LLM workers in parallel, enforces `owned_files`, writes atomically, returns compact line deltas. |
| **Mode B (Parallel Read-Only Audit)** | Multi-angle codebase review | Main turn harvests slices once -> dispatches parallel read-only audit subagents (security, perf, types, tests) -> synthesizes `file:line` findings. |

## Role Contracts

1. **`@coordinator`**: Partition work into strictly **disjoint `owned_files`** (never let two workers edit the same file or generate DB migrations concurrently). Lock contracts in `CONTRACTS.md` before dispatching, mirror progress to `$GEMINI_WORKSPACE_DIR/artifacts/swarm/BOARD.md`, and run `swarm_ctl.py close` only after `@verifier` approves.
2. **`@<domain>` Worker**: Stay strictly inside `owned_files`, follow locked contracts verbatim, and return clean JSON edits compatible with `dev_ast_patch`.
3. **`@verifier` (Independent Read-Only Gate)**: Never modify production code. Run `dev-turbo:dev_fast_verify` + diff inspection (`dev_git_safe_diff`), and issue either `[approved]` or `[changes-requested]` with exact `file:line` evidence.
4. **`@monitor`**: Run `swarm_ctl.py monitor` to confirm zero unapproved workers remain before closure.
