---
name: gemini-design
description: >-
  Phase 1 contract-first feature & architecture design (/plan). Default for >=3-file features: run 1-command bilingual preflight, write depth-tiered docs/design/*.md (with 1 flow diagram + 6-point contract check) + md_to_canvas_html.py preview, and STOP for user approval—UNLESS prompt explicitly says "规划并实施"/"设计并实施"/"plan and implement". Do NOT co-load gemini-dev-engine when stopping at Phase 1.
---
# gemini-design

Contract-first `/plan` design skill (`<= 20` source files per volume). Pair with `gemini-file-ops` for zero-popup batch execution.

## Phase Gate Rule (Plan-First Default vs. Explicit "规划并实施" Override)

- **Default Plan-First Gate (`>= 3` files / cross-stack / new API or UI)**: Unless the prompt explicitly instructs combined execution, execute **Phase 1 ONLY**: load `gemini-design` + `gemini-file-ops` only (do **not** load `gemini-dev-engine` or `gemini-workflow`), write the blueprint, open its 0-token `md_to_canvas_html.py` Canvas preview, and **STOP via `ask_question`** (`确认方案，立即按此实施` / `调整设计细节` / `仅归档方案暂不改码`).
- **Explicit Combined Override ("规划并实施" / "设计并实施" / "plan and implement")**: When the user explicitly requests both planning and implementation in the same prompt, co-load `gemini-dev-engine` in Turn 1 and proceed directly from Step 3 into Phase 2 batch implementation without pausing.

## Core Invariants

- **Single-Volume Scope Cap (`<= 20` Files)**: Finish foundation volume `00` (`Must fix == 0`) before `01..N`; split `> 15`-file volumes into Wave A (DB/Core) + Wave B (Routes/UI). Append audit updates in-place (never `*-v2.md`).
- **Zero Guessed Facts & Authoritative Spine**: Line budgets (`<= 1,000L` & `monolith_line_baseline.json`), `api_permission_map.py` rules, callers, and exact parent `frontend/src/pages/*.tsx` mounts MUST come from Step 1 preflight. Include a 1:1 backend/frontend **Cross-Stack Parity** table for shared constants/enums, and a **Parent-Spec RTM** (zero silent downgrades; record any approved deferral under `## Deliberate Deferrals`). Freeze prior-volume JSONB/Pydantic schemas via `freeze_signatures.py`.

## Steps (Target `<= 3` Tool Turns in Phase 1)

1. **Single-Command Bilingual Preflight (`RequiresNetworkAccess: false`, `< 5s`)**:
   - Run `design_preflight.py` + `freeze_signatures.py` in **1** combined `client:run_command`:
     `python3 "$DEVKIT_SKILLS/gemini-design/scripts/design_preflight.py" --repo <repo> --files <targets...> --keywords <zh_terms...> <en_terms...> && python3 "$DEVKIT_SKILLS/gemini-design/scripts/freeze_signatures.py" --repo <repo> --files <targets...>`
   - **Mandatory Bilingual `--keywords`**: Always pass **both Chinese business terms and English technical terms** (e.g. `--keywords 立项 文档 charter ufms archive`) so repo-local `.claude/.cursor/.agents/skills/*` and `docs/spec-design-index.md` slices never miss cross-language matches. Read only the 1–2 matched local `SKILL.md`s (never `view_file` the full 800L+ index or load `gemini-domain-router`). For CAD/CAE/EDA/CLI agents or 3D/WebGL, read `references/host-agent-and-3d-rules.md`.
2. **Clarify Bounded Ambiguities**: Call `ask_question` once only if 2–4 genuine architectural trade-offs remain open.
3. **Author Depth-Tiered Blueprint + Local 3-Hop Check + 0-Token Canvas Preview**:
   - **Dynamic Blueprint Depth** (`docs/design/<topic>.md`, schema in `references/blueprint-9section-spec.md`):
     - **Lightweight (`3–6` files)**: `120–180L` concise contract card.
     - **Medium/Large cross-stack (`7–20` files)**: `220–350L` full 9-section contract.
   - **Mandatory Flow Diagram & 6-Point Completeness Check (Before Sign-Off)**: Include **1** concise architecture/data-flow diagram (Mermaid) and verify all **6 hard contracts** are explicit: (1) reuse boundary & existing invariants, (2) data/SSOT & storage contracts, (3) API/RBAC/concurrency & idempotency, (4) frontend IA, routes & exact parent mounts, (5) error/fallback/compatibility rules, (6) disjoint `owned_files` + DoD verification tests.
   - Append the index row to `docs/spec-design-index.md`, and run `python3 "$DEVKIT_SKILLS/gemini-ponytail-review/scripts/build_3hop_review_pack.py" --repo <repo> --spec <blueprint>` locally (`Must fix == 0`).
   - If stopping at Phase 1, convert the blueprint via `md_to_canvas_html.py` into Canvas and ask for implementation sign-off; if under the **"规划并实施"** override, proceed straight into `gemini-dev-engine` Phase 2 batch coding.
