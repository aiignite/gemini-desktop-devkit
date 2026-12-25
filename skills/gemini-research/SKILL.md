---
name: gemini-research
description: 'Multi-angle deep research & comparative technical investigation with parallel Cloud subagents, evidence matrix & offline Canvas HTML report. Load for broad technical surveys, architecture comparisons, or ecosystem evaluations (深度调研/技术选型/方案对比/竞品分析). Skip for quick single-fact lookups or direct code edits.'
---
# gemini-research

Structured multi-perspective research skill for complex technical investigations, vendor/library comparisons, and architecture trade-off studies.

## 1. Research Strategy
1. **Scope & Decomposition**:
   - Decompose the question into 2–4 orthogonal research tracks (e.g., Official Docs & API Constraints, Production Benchmarks & Failure Modes, Alternative Architectures & Ecosystem Trade-offs).
   - For repo-grounded investigations, run `dev_turbo.py domain-pack` or `pack_repo_snapshot.py --auto-3hop` first so external research aligns with actual codebase constraints.
2. **Parallel Cloud Research Fan-Out**:
   - When `>= 3` independent angles or large source bundles exist, dispatch parallel Cloud subagents (`invoke_subagent`) with a **byte-identical `[SHARED PREFIX]`** (research brief + rubric + `<= 4 KB` output cap) and distinct track assignments at the bottom.
   - Require every claim to cite primary sources (official docs, RFCs, benchmarks, or exact repo `file:line`). Explicitly label unverified assumptions or missing data—never fabricate metrics or URLs.

## 2. Synthesis & Deliverable Format
1. **Executive Decision Matrix**: Start with a 1-table comparison across concrete criteria (latency, complexity, compatibility, maintenance cost, risks) and a clear recommendation.
2. **Evidence-Backed Deep Dive**: Organize by decision dimension rather than raw search log; surface concrete code/config snippets and edge cases.
3. **Zero-Token Canvas Report**:
   - Archive pure Markdown to `<repo>/docs/reports/<slug>.md` (or `$GEMINI_WORKSPACE_DIR/report.md`).
   - Convert offline via `python3 "${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}/skills/gemini-workspace/scripts/md_to_canvas_html.py" <report.md> --out "$GEMINI_WORKSPACE_DIR/<slug>.html"`, then display via `client:view_file(AsUri=true)` -> `render_artifact`.
