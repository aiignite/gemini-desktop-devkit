---
name: gemini-workflow
description: 'Executable multi-stage workflow engine (.agent/workflows/*.md) with Cloud-testable snapshot packing and auto single-agent vs swarm routing. Load when saving/replaying reusable workflows or running end-to-end Plan->Code->Review pipelines (保存工作流/自动化流水线/多阶段编排). Skip for ad-hoc single-step edits or pure Q&A.'
---
# gemini-workflow

Reusable pipeline engine mirroring Antigravity `.agent/workflows/` conventions for Gemini Desktop Task Mode.

## 1. Resident Tools
- `DEVKIT="${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}"` (fallback `<repo>/packages/gemini-desktop-devkit`).
- `workflow_runner.py` (`$DEVKIT/skills/gemini-workflow/scripts/workflow_runner.py`): `list`, `save`, `plan`, `run-stage` offline against `<repo>/.agent/workflows/*.md`.
- `pack_repo_snapshot.py` (`$DEVKIT/skills/gemini-workflow/scripts/pack_repo_snapshot.py`): deterministic `.tar.gz` / `.md` snapshot packer with `--auto-3hop`, `--cloud-testable`, `--extra-file`, and SHA-256 cache reuse.
- Format spec: read `references/workflow-file-schema.md` only when creating or editing a workflow file.

## 2. Automatic Execution Routing (`workflow_runner.py plan`)
Evaluate quantitative scope before choosing between single-agent `gemini-code` and parallel `gemini-swarm`:
- **Single-Agent (`gemini-code`)**: `<= 15` files, `1` volume, `< 3` disjoint modules, not `--strict` high-risk.
- **Auto-Escalate (`gemini-swarm`)**: ANY of:
  - `> 15` files or `>= 2` volumes
  - `>= 3` disjoint modules with `>= 6` files
  - `--strict` high-risk isolation or explicit `--multi-agent` / `auto_swarm: true` in frontmatter

## 3. Standard End-to-End Pipeline
1. **Turn-1 Skill Freeze & Workflow Discovery**:
   - Batch-load all required stage skills in Turn 1 (`gemini-workspace` + `gemini-plan` / `gemini-code` / `gemini-swarm` / `gemini-review`) to preserve Prefix KV-Cache across stages—avoid mid-pipeline `lookup_skills`.
   - `python3 "$DEVKIT/skills/gemini-workflow/scripts/workflow_runner.py" list --repo .`
   - To persist a repeatable pipeline (with optional companion scripts stored in `.agent/workflows/scripts/`), run `workflow_runner.py save --name <slug> --stage "Title|run_cmd|gate_cmd" ...`.
2. **Plan & Route**:
   - Run `workflow_runner.py plan --repo . --name <slug> --files <targets>` to confirm `recommended_execution_skill` (`gemini-code` vs `gemini-swarm`).
3. **Execute Stages & Gates**:
   - Run offline stage commands via `workflow_runner.py run-stage --repo . --name <slug> --stage <id>` (supports `--dry-run`).
   - Chain `Plan (gemini-plan)` -> `Implement (gemini-code / gemini-swarm)` -> `Review (gemini-review)` with real gate verification at each boundary.
4. **Cloud Snapshot Packaging (Zero-Token Broadcast)**:
   - For Cloud read-only reviews/audits, pack plain-text bundle (`--format bundle-md --auto-3hop`) or sharded `.tar.gz`.
   - For Cloud testable dev workers (`gemini-swarm`), pass `--auto-3hop --cloud-testable` so matching unit tests, `conftest.py`, `pyproject.toml`, and `_ast_probes.py` are bundled automatically.
