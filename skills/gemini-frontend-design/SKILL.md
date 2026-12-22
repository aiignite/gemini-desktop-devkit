---
name: gemini-frontend-design
description: >-
  Visual direction, typography, and motion craft for greenfield web UIs, bespoke dashboards, visual canvases/editors, and custom engineering workbenches. Skip ONLY on standard CRUD list/form tabs inside repos that already enforce a local UI design system (e.g. plm-ui-design-system / check-code-reuse.mjs).
---
# gemini-frontend-design

Establish cohesive visual hierarchy, dual-theme parity, and crisp numerical typography for bespoke web UIs and engineering workbenches.

## Trigger Boundary

- **Load**: Greenfield web UIs, bespoke dashboards, visual canvases/flow editors, and custom multi-pane engineering workbenches—even inside repos with a local design system (pair repo design tokens with workbench craft).
- **Skip**: Standard CRUD list/form tabs inside repos that already enforce a local UI design system (`plm-ui-design-system` / `check-code-reuse.mjs`).

## Core Principles

1. **Local Design System First**: Always reuse existing repo shared components, tokens, and layout modes (`DataTable`, `Modal`, `StatusBadge`, `ProjectSectionHeader`) verbatim before inventing custom chrome.
2. **Dual-Theme Contrast & Density**: Maintain deliberate light/dark parity and clean visual hierarchy without washed-out decorative clutter in high-density engineering tools.
3. **Typography & Tabular Numerals**: Use at most 2 font families, apply `tabular-nums` to all KPIs, counters, timestamps, and numeric columns, and cap body prose at `<= 65ch`.
4. **Compositor-Only Motion & Layout Check**: Keep transitions `140ms–240ms` on `transform`/`opacity` only (**never** `transition-all`), and verify zero horizontal overflow, clean empty/loading states, and single-line navigation before shipping.
