---
name: ponytail-review
description: 'Quality review of a change: is the logic right, is it safe, does it hold under real load, is risky code tested, is it fast enough, and is every line needed. Reads the connected 3-hop code, not only the diff. Each finding is explained in plain English. Use for "review this", "code review", "review the last commit", "review my PR", "is this over-engineered", /ponytail-review.'
allowed-tools: client default_api
---
# ponytail-review

Review uncommitted changes, a commit, or a PR like the senior developer who will be paged at 3 a.m. when it breaks. Read-only one-shot report; change no code. Follow `fast-file-ops` for zero-popup offline execution.

## When to Use

- Reviewing uncommitted workspace changes, recent commits, PR diffs, or Stage 3 of `run-workflow` / `antigravity-swarm`.

## Steps

1. **Build the Deterministic 3-Hop Review Pack (`RequiresNetworkAccess: false`)**:
   - Load `scripts/build_3hop_review_pack.py` and `references/redteam-6classes-and-format.md` via `get_skill_resources` (plus `fast-file-ops`'s `scripts/verify_seams_and_gates.py` if available).
   - Stage and run offline:
     `python3 "$GEMINI_WORKSPACE_DIR/build_3hop_review_pack.py" --repo <repo_root> --seam-script "$GEMINI_WORKSPACE_DIR/verify_seams_and_gates.py" --out "$GEMINI_WORKSPACE_DIR/review_3hop.md"`
   - This automatically packs `git diff HEAD` (or `HEAD~1..HEAD`), new source files, **sibling untouched routers sharing prefixes**, **AST signatures of all imported existing host callees/ORM tables**, and the automated seam/security/route-shadowing radar.

2. **Verify Deep 3-Hop Sinks & Target Load ($N_{\text{target}}$)**:
   - Read `$GEMINI_WORKSPACE_DIR/review_3hop.md` and inspect any deeper host files (compliance policies, `*ImportService`, `frontend/src/pages/*.tsx`, Alembic migrations, `requirements*.txt`) via `client:view_file` / `client:grep_search`.
   - Hunt across all 6 failure classes in `references/redteam-6classes-and-format.md` against the spec's $N_{\text{target}}$ load.

3. **Confirm Every Finding on Disk & Emit Report**:
   - Re-check exact `file:line` numbers on disk so zero stale or guessed findings appear, then output the ranked `Must fix / Should fix / Nice to have / Verdict / Lean / Not checked` report per `references/redteam-6classes-and-format.md`.

## Gotchas

- Never run a Cloud review subagent without first feeding it `review_3hop.md` via `materialize_contrib`, or it will be blind to existing host files.
