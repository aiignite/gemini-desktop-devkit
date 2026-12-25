---
name: gemini-plan
description: 'Contract-first /plan architect producing executable blueprints with AST-frozen signatures, 3-hop preflight & PDF/wireframe intake. Load for >=3-file features, cross-stack designs, or /plan (方案设计/架构规划/写设计文档). Default Phase 1 stops for approval unless prompt says "规划并实施"/"plan and implement". Skip for <=2-file quick fixes.'
---
# gemini-plan

Contract-first architecture skill (`<= 20` source files per volume). Pair with `gemini-workspace` for zero-popup probes and static HTML preview.

## 1. Execution Mode Gate (Plan-First vs Combined)
- **Default Phase 1 Only**: Unless the user explicitly requests combined execution (`规划并实施` / `设计并实施` / `plan and implement`), load ONLY `gemini-plan` + `gemini-workspace`, produce the verified blueprint + HTML preview, and **STOP for user approval**.
- **Explicit Combined Override**: Co-load `gemini-code` (or `gemini-swarm` if multi-tier `> 10` files) and transition directly from Step 3 into implementation.

## 2. Hard Design Invariants
- **Zero Guessed Facts**: Every file path, line count (`<= 1,000L` or `.gemini-devkit.json` baseline), API route, ORM column, auth/permission rule, and downstream callee MUST come from deterministic script output—never from memory.
- **Volume Slicing**: Split `> 20` source files into sequential volumes (`<= 20` files each) with a `1–2` page Master Overview (`README.md`) and explicit cross-volume contract freeze.
- **Multimodal Spec Intake**: When the user attaches PDFs, architecture diagrams, or UI wireframes, inspect them directly with Gemini's native multimodal vision to extract field tables, state transitions, and layout invariants before probing code.
- **Host Agents & 3D/WebGL**: Only when touching desktop host agents, commercial CAD/CAE/CLI drivers, or 3D/WebGL canvases, read `references/host-agent-and-3d-rules.md`.

## 3. 3-Step Fast Pipeline
1. **Step 1 — 1-Turn Domain Pack & Preflight**:
   - Resolve `DEVKIT="${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}"` (fallback `<repo>/packages/gemini-desktop-devkit`).
   - Run 1 chained local command:
     - `python3 "$DEVKIT/engine/dev_turbo.py" domain-pack <targets> --budget-kb 120 --out "$GEMINI_WORKSPACE_DIR/_domain_pack.md"`
     - `python3 "$DEVKIT/skills/gemini-plan/scripts/design_preflight.py" --repo . --files <targets>`
     - `python3 "$DEVKIT/skills/gemini-plan/scripts/freeze_signatures.py" --repo . --files <contracts>`
   - Inspect only matched local repo skills (`dev_turbo.py skills <keyword>`) and existing doc indexes (`docs/spec-design-index.md` / `docs/INDEX.md` if present).
2. **Step 2 — Author Executable Blueprint**:
   - Follow `references/blueprint-9section-spec.md`: delta tables + verbatim AST-frozen signatures + target load ($N_{\text{target}}$) + exact file ownership + `1:1` DoD test matrix (`<= 350` lines; `<= 450` lines for multi-wave volumes).
   - For `>= 4` target files, record explicit cross-stack parity rows (ORM <-> Migration <-> Schema <-> Frontend types <-> Permission rules).
3. **Step 3 — Preflight Self-Check, Offline Preview & Handoff**:
   - Re-run `design_preflight.py --spec <blueprint.md>` + `dev_turbo.py check-docs <blueprint.md>` until zero missing paths or budget violations.
   - Render offline HTML preview via `md_to_canvas_html.py` -> `client:view_file(AsUri=true)` -> `render_artifact`.
   - Ask targeted decision questions (`D1..Dn`) if any product ambiguity remains; otherwise stop and request approval to proceed to `gemini-code` / `gemini-swarm`.
