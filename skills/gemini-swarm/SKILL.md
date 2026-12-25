---
name: gemini-swarm
description: 'Multi-agent parallel Cloud VM orchestrator dispatching testable workers with shared KV-Cache prefix, disjoint Owned Files & atomic Mac patch merge. Load for >10-file features, multi-tier (Agent/BE/FE) stacks, or explicit multi-agent tasks (多代理/多智能体/并行开发/蜂群). Skip for <=10-file single-layer edits or read-only reviews.'
---
# gemini-swarm

Parallel Cloud VM development orchestrator. Turns Gemini Desktop's Cloud Linux VM into a parallel build/test farm while keeping the Mac-connected parent agent strictly popup-free.

## 1. Strict Dual-Plane Topology (Zero-Popup Guarantee)
- **Mac-Connected Parent Lead (NEVER calls Cloud VM `execute_bash`)**:
  - Owns Wave 0.5 contract freeze, offline snapshot packing, `contrib://` upload (`client:view_file(AsUri=true)`), receiving `.patch` URIs (`client:write_to_file(ContribUri=...)`), atomic local `dev_turbo.py apply-patch`, integration wiring, and final local gates.
- **Pure-Cloud VM Workers (`invoke_subagent`, NO Mac mount)**:
  - Each worker gets an isolated Cloud Linux VM `/working_dir/` where it unpacks the snapshot, `git init`, implements its disjoint `Owned Files`, runs pure-Python/SQLite `pytest` + `_ast_probes.py`, and exports a verified unified `.patch` via `stage_for_device`.
- **Zero-Popup Layered-Wave Fallback (Desktop Approval Guard)**:
  - If parallel Cloud VM workers enter `CONVERSATION_STATUS_BLOCKED` awaiting per-worker sidebar approval and the user prefers zero manual confirmations, fall back immediately to **Local Layered Waves** on Mac: execute strictly disjoint tier waves sequentially (**Wave 1 Agent -> immediate pytest -> Wave 2 Backend -> immediate pytest -> Wave 3 Frontend/Blueprint -> immediate vitest + `_ast_probes.py`**) while keeping tightly coupled same-package modules in the same wave, followed by 1 independent verification pass.

## 2. Dynamic Sizing & Disjoint Ownership
- Trigger when: `> 10` source files, `>= 2` weakly-coupled tiers (`Agent` / `Backend` / `Frontend` / `Tests`), or user explicitly requests `multi-agent` / `多代理` / `swarm`.
- Spawn `N >= 2` workers along natural tier boundaries—never split tightly coupled modules in the same package across two workers.
- Every worker receives a **strictly disjoint** `Owned Files` list. Shared root wiring (`main.py`, `routers/__init__.py`, `App.tsx`, Alembic heads) belongs ONLY to the Lead in Wave 2.

## 3. 4-Wave Cloud Swarm Pipeline
1. **Wave 0.5 — Contract Freeze & Testable Snapshot (Parent, Local Mac)**:
   - Run `freeze_signatures.py` + `dev_turbo.py domain-pack <core_contracts> --budget-kb 60` to create a byte-deterministic `_wave05_contracts.md`.
   - Pack a **Cloud-testable snapshot** in 1 command:
     `python3 "$DEVKIT/skills/gemini-workflow/scripts/pack_repo_snapshot.py" --repo . --auto-3hop --cloud-testable --extra-file "$GEMINI_WORKSPACE_DIR/_wave05_contracts.md" --out "$GEMINI_WORKSPACE_DIR/swarm_snapshot.tar.gz"`
   - Upload zero-token once via `client:view_file(AbsolutePath="$GEMINI_WORKSPACE_DIR/swarm_snapshot.tar.gz", AsUri=true)` -> `contrib://...`.
2. **Wave 1 — Parallel Cloud VM Workers (`invoke_subagent` fan-out)**:
   - Use `references/worker-prompt-template.md` Template 4.
   - **Prefix KV-Cache Discipline**: Put the byte-identical `[SHARED PREFIX]` (snapshot `contrib://` URI + invariants + locked `_wave05_contracts.md`) at the **top** of every worker prompt, and put per-worker `Owned Files` & `Task` at the **bottom**.
   - Each worker unpacks the snapshot in its own Cloud VM, edits ONLY `Owned Files`, runs syntax + `_ast_probes.py` + unit tests inside Cloud VM, and returns ONLY a `stage_for_device` `.patch` URI + `<= 4 KB` summary.
3. **Wave 2 — Atomic Patch Merge & Wiring (Parent, Local Mac)**:
   - Read worker summaries via `conversations:read(only_user_visible_turns=true)`.
   - Write each worker's `contrib://` `.patch` to `$GEMINI_WORKSPACE_DIR/patches/w<k>.patch` via `client:write_to_file(ContribUri=...)`.
   - Apply all patches atomically with rollback protection:
     `python3 "$DEVKIT/engine/dev_turbo.py" apply-patch "$GEMINI_WORKSPACE_DIR"/patches/*.patch --repo .`
   - Complete any root wiring (router registration, sidebar/routes, single-head migration) locally.
4. **Wave 3 — Local Full Verification & Cold-Start Review**:
   - Run 1 combined local verification command (`pytest` + `tsc` + `vitest` + `verify_seams_and_gates.py --repo . --stable-output`).
   - Dispatch an independent cold-start Cloud Reviewer (`gemini-review`, `Author != Reviewer`) until `Must fix == 0`.
   - *Local API Fallback (No Cloud VM)*: When running purely locally with an LLM API key configured, use `dev_swarm_dispatch` MCP or `python3 "$DEVKIT/engine/swarm_ctl.py" dispatch --repo . --spec-json <workers.json>`.
