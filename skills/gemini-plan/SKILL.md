---
name: gemini-plan
description: 'Phase 1 contract-first feature design (/plan) for >=3-file new features: run bilingual preflight, write depth-tiered docs/design/*.md (1 flow diagram + 6-point check) + md_to_canvas_html.py preview, and STOP for approval—UNLESS prompt says "规划并实施"/"设计并实施"/"plan and implement". Do NOT load for script/HTML/MD render debugging, <=2-file fixes, or inspecting skill wording; do NOT co-load gemini-dev-engine if stopping at Phase 1.'
---
# gemini-plan

Contract-first `/plan` design skill (`<= 20` source files per volume). Pair with `gemini-file-ops` for zero-popup batch execution.

## Phase Gate Rule (Plan-First Default vs. Explicit "规划并实施" Override)

- **Default Plan-First Gate (`>= 3` files / cross-stack / new API or UI)**: Unless the prompt explicitly instructs combined execution, execute **Phase 1 ONLY**: load `gemini-plan` + `gemini-file-ops` only (do **not** load `gemini-dev-engine` or `gemini-workflow`), write the blueprint, open its 0-token `md_to_canvas_html.py` Canvas preview, and **STOP via `ask_question`** (`确认方案，立即按此实施` / `调整设计细节` / `仅归档方案暂不改码`).
- **Explicit Combined Override ("规划并实施" / "设计并实施" / "plan and implement")**: When the user explicitly requests both planning and implementation in the same prompt, co-load `gemini-dev-engine` in Turn 1 and proceed directly from Step 3 into Phase 2 batch implementation without pausing.

## Core Invariants

- **Single-Volume Scope Cap (`<= 20` Files) & Zero-Growth Monolith Rule**: Finish foundation volume `00` (`Must fix == 0`) before `01..N`; split `> 15`-file volumes into Wave A (DB/Core) + Wave B (Routes/UI). Append audit updates in-place (never `*-v2.md`). Whenever `design_preflight.py` flags any target file as `OVER 1000L`, `NEAR 1000L`, or `FILE_GROWTH CAP` (`<= 50L left`), **extract new model/service/router files** so existing monoliths stay `<= 0` net line growth.
- **Zero Guessed Facts & Authoritative Spine**: Line budgets (`<= 1,000L` & `monolith_line_baseline.json`), `backend/app/shared/api_permission_map.py` rules, lock/editable status constants (`EDITABLE_STATUSES` / `LOCKED_STATUSES`), reverse FK tables, cross-module `ModuleAPI` consumers, and exact parent `frontend/src/pages/*.tsx` mounts MUST come from Step 1 preflight. Freeze Alembic `revision` IDs to `<= 32` chars (PostgreSQL `VARCHAR(32)`). Include a 1:1 backend/frontend **Cross-Stack Parity** table for shared constants/enums, and a **Parent-Spec RTM** (zero silent downgrades; record any approved deferral under `## Deliberate Deferrals`). Freeze prior-volume JSONB/Pydantic schemas via `freeze_signatures.py`.

## Steps (Target `<= 3` Tool Turns in Phase 1)

1. **Single-Command Bilingual Preflight (`RequiresNetworkAccess: false`, `< 5s`)**:
   - Run `design_preflight.py` + `freeze_signatures.py` in **1** combined `client:run_command`:
     `python3 "$DEVKIT_SKILLS/gemini-plan/scripts/design_preflight.py" --repo <repo> --files <targets...> --keywords <zh_terms...> <en_terms...> && python3 "$DEVKIT_SKILLS/gemini-plan/scripts/freeze_signatures.py" --repo <repo> --files <targets...>`
   - **Mandatory Bilingual `--keywords`**: Always pass **both Chinese business terms and English technical terms** (e.g. `--keywords 立项 文档 charter ufms archive`) so repo-local `.claude/.cursor/.agents/skills/*` and `docs/spec-design-index.md` slices never miss cross-language matches. Read only the 1–2 matched local `SKILL.md`s (never `view_file` the full 800L+ index or load `gemini-domain-router`). For CAD/CAE/EDA/CLI agents or 3D/WebGL, read `references/host-agent-and-3d-rules.md`.
2. **Clarify Bounded Ambiguities**: Call `ask_question` once only if 2–4 genuine architectural trade-offs remain open.
3. **Author Depth-Tiered Blueprint + Mandatory 3-Hop Self-Audit + 0-Token Canvas Preview**:
   - **Dynamic Blueprint Depth** (`docs/design/<topic>.md`, schema in `references/blueprint-9section-spec.md`):
     - **Lightweight (`3–6` files)**: `120–180L` concise contract card.
     - **Medium/Large cross-stack (`7–20` files)**: `220–350L` full 9-section contract.
   - **Visual Diagrams (Mermaid + Optional Gemini Banana `image_gen`)**: Always include **1** Mermaid diagram for exact data/state/sequence flows. For high-level architecture panoramas, UI/workbench wireframes, or executive closed-loop visuals, optionally generate a Simplified-Chinese labeled diagram via `image_gen:generate_image` (`16:9`), archive to `docs/design/assets/<topic>_*.png` (via `gemini-media-intake`), and reference with `![图题](assets/<topic>_*.png)`—`md_to_canvas_html.py` auto-inlines local images as Base64 for zero-popup Canvas preview.
   - **Mandatory Flow Diagram & 6-Point Completeness Check (Before Sign-Off)**: Include **1** concise architecture/data-flow diagram (Mermaid) and verify all **6 hard contracts** are explicit: (1) reuse boundary & existing invariants, (2) data/SSOT & storage contracts, (3) API/RBAC/concurrency & idempotency, (4) frontend IA, routes & exact parent mounts, (5) error/fallback/compatibility rules, (6) disjoint `owned_files` + DoD verification tests.
   - **Mandatory 3-Hop Self-Audit Gate (Do NOT Skip Reading the Pack)**: Append the index row to `docs/spec-design-index.md`, run `python3 "$DEVKIT_SKILLS/gemini-ponytail-review/scripts/build_3hop_review_pack.py" --repo <repo> --spec <blueprint> --out "$GEMINI_WORKSPACE_DIR/3hop-pack.md"`, **and inspect its extracted `unowned host callees`, `missing refs`, plus `design_preflight.py`'s reverse-FK / `ModuleAPI` / lock-status / line-budget warnings** before marking the blueprint `ready` (ensure `Must fix == 0`: no monolith cap breach, no unguarded FK soft-delete, no missing `selectinload`, no bypassed `ModuleAPI` consumer, no `> 32`-char Alembic `revision`).
   - If stopping at Phase 1, convert the blueprint via `md_to_canvas_html.py` into Canvas and ask for implementation sign-off; if under the **"规划并实施"** override, proceed straight into `gemini-dev-engine` Phase 2 batch coding.
