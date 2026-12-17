---
name: ponytail-review
description: 'Quality review of a change or design blueprint: is the logic right, is it safe, does it hold under real load, is risky code tested, is it fast enough, and is every line needed. Reads the connected 3-hop code, not only the diff or spec. Each finding is explained in plain English. Use for "review this", "code review", "review the last commit", "review my PR", "review this blueprint/design", "is this over-engineered", /ponytail-review.'
---
# ponytail-review

Review uncommitted changes, a commit, a PR, **or a `docs/design/` blueprint (Stage 1.5 Spec Review)** like the senior developer who will be paged at 3 a.m. when it breaks. Read-only one-shot report; change no code. Follow `plm-fast-file-ops` for zero-popup offline execution.

## When to Use

- **Code Review Mode**: Reviewing uncommitted workspace changes, recent commits, PR diffs, or Stage 3 of `run-workflow` / `antigravity-swarm`.
- **Spec Review Mode (Stage 1.5)**: Auditing a drafted `docs/design/*.md` blueprint (or multi-volume suite) against real on-disk source code, permissions, callers, and tests **before** any implementation starts.

## Steps

1. **Build the Deterministic 3-Hop Review Pack Locally (`RequiresNetworkAccess: false`)**:
   - Execute resident local scripts directly (zero `get_skill_resources` token waste):
     - `BUILD_PACK="/Users/wyh/Documents/AIIgnite/AIIgnitePLM/packages/gemini-desktop-devkit/skills/ponytail-review/scripts/build_3hop_review_pack.py"`
     - `SEAM_SCRIPT="/Users/wyh/Documents/AIIgnite/AIIgnitePLM/packages/gemini-desktop-devkit/skills/fast-file-ops/scripts/verify_seams_and_gates.py"`
     - **Code Review Mode**:
       `python3 "$BUILD_PACK" --repo <repo_root> --seam-script "$SEAM_SCRIPT" --out "$GEMINI_WORKSPACE_DIR/review_3hop.md"`
     - **Spec Review Mode (Stage 1.5)**:
       `python3 "$BUILD_PACK" --repo <repo_root> --spec <docs/design/path_or_dir> --out "$GEMINI_WORKSPACE_DIR/review_3hop_spec.md"`
   - Only read `$DEVKIT_SKILLS/ponytail-review/references/redteam-6classes-and-format.md` (or fall back to `get_skill_resources`) if needed for the exact report template.

2. **Verify Deep 3-Hop Sinks & Target Load ($N_{\text{target}}$)**:
   - Start by reading `review_3hop.md` (or `review_3hop_spec.md`), then run targeted batched reads/greps (preferring `plm_turbo.py pack --slices` / `trace`) on only the suspected host files (permission maps, session revocation, unowned `*Service` files, `frontend/src/pages/*.tsx`, test mocks, module boundaries).
   - **Local Review Default (`<= 15` files, non-P0 security/auth/migration)**: Run review locally via `client:*` with no cloud snapshot upload.

3. **Confirm Every Finding on Disk & Emit Report**:
   - Re-check exact `file:line` numbers on disk so zero stale or guessed findings appear, then output the ranked `Must fix / Should fix / Nice to have / Verdict / Lean / Not checked` report.
   - **Blocking Verdict Threshold**: For routine runs, block approval only on **`Must fix > 0`** and record `Should fix` items as tracked follow-up debt (`ponytail-debt`); under `--strict` or P0 security/auth/migration/architecture gates, block on both `Must fix > 0` and `Should fix > 0`.

## Cloud Subagent Budget & Delta Re-Verify (Mandatory for `--strict` / High-Risk Reviews)

- **Hard Step Cap (`<= 15` Steps)**: When running as a cold-start Cloud subagent, read `review_3hop.md` first, inspect only `--scope` snapshot files relevant to the diff/3-hop seams (batching checks into `execute_bash` scripts), and finish within **`<= 15` read-only tool steps** (never roam unrelated modules or copy/rebuild local build toolchains like NuGet/.venv/node_modules).
- **Fresh Delta Re-Verify (`<= 8` Steps)**: After fixing blocking Round-1 findings and passing local deterministic gates, verify fixes with a **new lightweight subagent (`<= 8` steps)** given only `delta.patch`, the Round-1 findings list, and the concise local test output. **NEVER** `send_message` onto an existing `50+`-step review subagent history.
