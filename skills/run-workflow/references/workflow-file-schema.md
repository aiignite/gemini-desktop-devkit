# Custom Project Workflow File Schema (`.agent/workflows/<name>.md`)

When running `/run-workflow save <name>`, write a concise Markdown workflow definition to `<connected_repo>/.agent/workflows/<name>.md`:

```markdown
---
name: <kebab-case-name>
description: <1-sentence trigger and purpose>
max_files_per_volume: 20
---
# <Workflow Title>

## Stages
1. **Design & Signature Freeze** (`plm-design-fast`, `ponytail`):
   - Run `freeze_signatures.py` on target host services/ORM/routers.
2. **Implementation & Seam Gate** (`antigravity-dev-engine` / `antigravity-swarm`, `plm-fast-file-ops`):
   - Gate: `plm_turbo.py verify --strict-lines` == 0 AND `verify_seams_and_gates.py` == 0.
3. **3-Hop Adversarial Review** (`ponytail-review`):
   - Pack 3-hop host context via `build_3hop_review_pack.py`; require `Must fix == 0` & `Should fix == 0`.
4. **Closure** (`ponytail-debt`):
   - Re-verify gates after fixes; update `docs/design/*.md` in-place to `implemented`.
```
