---
name: gemini-plan
description: Contract-first /plan architect producing executable blueprints with dual-shape comparison, AST-frozen signatures, 3-hop preflight & PDF/wireframe intake. Load for >=3-file features, cross-stack designs, or /plan (方案设计/架构规划/写设计文档/双形态比选). Default Phase 1 stops for approval unless prompt says "规划并实施"/"plan and implement". Skip for <=2-file quick fixes.
---
# gemini-plan

Contract-first architecture skill (`<= 20` source files per volume).
- **Prerequisite**: Ensure `dev-turbo`/`dev_turbo` MCP tools (`dev_plan_pack`, `dev_batch_search`, `dev_domain_pack`, `dev_run_checks`) are batch-expanded via `retriever:expand_tools` on Turn 1 (see `gemini-workspace` for `DEVKIT` single-command CLI fallback & offline HTML preview when `@dev-turbo` is unmounted).

## 1. Execution Mode Gate (Plan-First vs Combined)
- **Default Phase 1 Only**: Unless the user explicitly requests combined execution (`规划并实施` / `设计并实施` / `plan and implement`), load ONLY `gemini-plan` + `gemini-workspace`, produce the verified blueprint + HTML preview, and **STOP for user approval**.
- **Explicit Combined Override**: Co-load `gemini-code` (or `gemini-swarm` if `> 15` files / `>= 3` tiers) in Turn 1 and transition directly from Step 3 into implementation.

## 2. Hard Design Invariants
- **Zero Guessed Facts**: Every file path, line count (`<= 1,000L` or `.gemini-devkit.json` baseline), API route, ORM column, auth/permission rule, and downstream callee MUST come from deterministic script output—never from memory.
- **Dual Data-Shape Comparison & Single-State-Owner Gate (`Shape A vs Shape B`)**: Before locking `>= 4`-file, stateful, or cross-module boundaries, sketch two distinct data/module shapes (types, state/table owner, call boundaries, legacy subtraction) and pick the shape where **each state has one owner, illegal states are unrepresentable in types/constraints, callers know least, and dead wrappers/legacy APIs are subtracted before adding new layers** (redesign from first principles if workarounds repeat).
- **Volume Slicing**: Split `> 20` source files into sequential volumes (`<= 20` files each) with a `1–2` page Master Overview (`README.md`) and explicit cross-volume contract freeze.
- **Multimodal Spec Intake**: When the user attaches PDFs, architecture diagrams, or UI wireframes, inspect them directly with Gemini's native multimodal vision to extract field tables, state transitions, and layout invariants before probing code.
- **Host Agents & 3D/WebGL**: Only when touching desktop host agents, commercial CAD/CAE/CLI drivers, or 3D/WebGL canvases, read `references/host-agent-and-3d-rules.md`.

## 3. 3-Step Fast Pipeline (`<= 4` Turns Total for Phase 1)
1. **Step 1 — 1-Turn Plan Preflight Pack (MCP First, Zero Extra Read Turn)**:
   - **Preferred (1 MCP Call -> Direct into 1M+ Context)**: Call `dev_plan_pack(targets=[...], contract_files=[...], budget_kb=120)` — runs `domain-pack` + `design_preflight.py` + `freeze_signatures.py` in parallel and returns all facts in 1 turn without writing/re-reading temp files (use `dev_pack_slices(slices=["file.py:SymbolName"])` if any specific method body needs closer inspection).
   - **CLI Fallback (if `@dev-turbo` unmounted)**: Run **1** chained offline `client:run_command` (`domain-pack` + `design_preflight.py` + `freeze_signatures.py`) — never paginate through files via serial `client:view_file`.
   - Inspect only matched local repo skills (`dev_turbo.py skills <keyword>`) and existing doc indexes (`<repo>/docs/spec-design-index.md` / `<repo>/docs/INDEX.md` if present).
2. **Step 2 — Author Lite Contract Card (`3–5` files) or Full 9-Section Blueprint (`>= 6` files)**:
   - **Lite vs Full Blueprint Tiering**:
     - **Lite (`3–5` files, single layer, no new DB table/state machine)**: Write a crisp **`<= 80`-line contract card** (target files + AST-frozen signatures + 1:1 DoD tests) — skip the 9-section template and `Shape A vs Shape B` table to keep Phase 1 fast.
     - **Full (`>= 6` files, new schema/state machine, or cross-module boundaries)**: Use `references/blueprint-9section-spec.md` + `Shape A vs Shape B` table (`<= 350` lines; `<= 450` lines for multi-wave volumes).
   - For `>= 4` target files, record explicit cross-stack parity rows (ORM <-> Migration <-> Schema <-> Frontend types <-> Permission rules).
3. **Step 3 — 1-Call Preflight Check + Offline HTML Preview & Structured Sign-Off**:
   - Batch `design_preflight.py --spec <blueprint.md>`, `dev_turbo.py check-docs <blueprint.md>`, AND `md_to_canvas_html.py <blueprint.md> --out "$GEMINI_WORKSPACE_DIR/<name>.html"` into **1 parallel `dev_run_checks` (or single chained CLI) call** so verification + HTML rendering complete in **1 turn**.
   - Return local `[<blueprint>.html](file:///...)` link by default (use `google:show_file` only if explicitly requested and available).
   - Use `ask_question` (when declared) for bounded `D1..Dn` architecture choices or Phase-1 approval sign-off before proceeding to `gemini-code` / `gemini-swarm`.
