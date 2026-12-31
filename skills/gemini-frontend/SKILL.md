---
name: gemini-frontend
description: 'Design, build & visually verify bespoke web UIs, dashboards, canvases, and workbenches using Playwright screenshots -> Gemini multimodal visual self-critique (前端设计/做页面/看板UI/界面重构/视觉优化). Honors repo design systems first. Skip for backend-only, CLI, or trivial text/logic fixes.'
---
# gemini-frontend

Bespoke frontend engineering skill pairing disciplined UI craftsmanship with Gemini's native multimodal vision loop.

## 1. Local Design System First
- Before inventing custom chrome, inspect the repo's existing shared components, design tokens, theme context, and lint/reuse gates (e.g., `AGENTS.md`, `components/`, Tailwind config, CSS variables).
- Reuse existing table, modal, badge, and layout primitives verbatim when working inside an established app; reserve bespoke visual systems for new landing pages, dashboards, visual editors, or standalone workbenches.
- Maintain strict TypeScript hygiene: zero `: any`, zero `transition-all` (animate explicit properties like `transition-colors`/`transition-transform`), accessible contrast, responsive layouts, and dark/light theme parity when supported.

## 2. Gemini Multimodal Visual Self-Critique Loop
When building or significantly redesigning UI in a runnable frontend project:
1. **Build & Incremental Type-Check First**: Run incremental `npx tsc --noEmit --incremental --tsBuildInfoFile /tmp/devkit-tsc.tsbuildinfo` and targeted `vitest run` via `dev_run_checks` MCP (CLI fallback if MCP unavailable).
2. **Capture Real Rendered Screenshots**:
   - Probe local dev/preview servers fast via `ops_service_probe(action="ports")` / `ops_http_request` before capturing desktop (`1440x900`) and mobile/narrow (`390x844`) PNG screenshots into `$GEMINI_WORKSPACE_DIR/ui_check/` (using local Playwright/Chromium or headless Cloud VM browser for standalone HTML).
3. **Multimodal Visual Critique (Gemini Native Strength + KV-Cache Hygiene)**:
   - In short sessions (`< 100k` tokens), inspect `<= 2` key PNGs directly via `client:view_file(AbsolutePath=..., AsUri=true)`. In long coding sessions (`> 100k` tokens) or bulk multi-page screenshot QA, delegate visual inspection to a read-only Cloud subagent returning text-only findings to avoid multimodal KV-cache invalidation and 3–7× TTFT spikes. Explicitly check:
     - Layout alignment, clipping, horizontal overflow, z-index/modal stacking
     - Typography hierarchy, contrast ratios, empty/loading/error states, and dark-mode legibility
     - Information density and visual polish (no generic placeholder cards or unaligned controls)
   - Fix every visual defect in 1 batched patch and re-verify before delivery.

## 3. Standalone Static HTML / Prototype Delivery
- Write standalone prototypes to `$GEMINI_WORKSPACE_DIR/<name>.html` and follow `gemini-workspace`'s HTML Presentation Rule (clickable local link by default; never call non-existent `render_artifact`).
