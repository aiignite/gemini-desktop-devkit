# Custom Project Workflow File Schema (`.agent/workflows/<name>.md`)

When running `/gemini-workflow save <name>` (or `workflow_runner.py save`), write a concise Markdown workflow definition to `<connected_repo>/.agent/workflows/<name>.md` and store any reusable helper scripts under `<connected_repo>/.agent/workflows/scripts/`:

```markdown
---
name: <kebab-case-name>
description: <1-sentence trigger and purpose>
auto_swarm: false
max_files_per_volume: 20
scripts: [.agent/workflows/scripts/<helper>.py]
---
# <Workflow Title>

## Stages
1. **Plan, Preflight & Signature Freeze** (`gemini-plan`, `gemini-ponytail`):
   - run: `python3 .agent/workflows/scripts/<helper>.py --check`
   - Run `design_preflight.py` and `freeze_signatures.py` on candidate `owned_files`.
1.5. **Blueprint 3-Hop Red-Team Gate** (`gemini-ponytail-review --spec`):
   - Run `build_3hop_review_pack.py --spec <blueprint>`; require `Must fix == 0` before coding starts.
2. **Implementation & Seam Gate** (`gemini-dev-engine` / auto-escalated `gemini-swarm`, `gemini-file-ops`):
   - gate: `python3 packages/gemini-desktop-devkit/skills/gemini-file-ops/scripts/verify_seams_and_gates.py --repo .`
3. **Zero-Popup Snapshot + Cold-Start Adversarial Review** (`gemini-ponytail-review`):
   - Pack plain-text snapshot via `pack_repo_snapshot.py --auto-3hop --out "$GEMINI_WORKSPACE_DIR/review_pkg.md"` (auto-includes `AGENTS.md` + 2-hop callee bodies), materialize into Cloud VM, and run cold-start subagent review; require `Must fix == 0` & `Should fix == 0`.
4. **Closure** (`gemini-ponytail-debt`):
   - Re-verify gates after fixes; update `docs/design/*.md` in-place to `implemented`.
```
