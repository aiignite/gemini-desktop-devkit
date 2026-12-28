---
name: gemini-research
description: 'Multi-angle deep research & comparative technical investigation with parallel Cloud subagents, evidence matrix & offline Canvas HTML report. Load for broad technical surveys, architecture comparisons, or ecosystem evaluations (深度调研/技术选型/方案对比/竞品分析). Skip for quick single-fact lookups or direct code edits.'
---
# gemini-research

Structured multi-perspective research skill for complex technical investigations, vendor/library comparisons, and architecture trade-off studies.

## 1. Research Strategy
1. **Scope & Decomposition**:
   - Decompose the question into 2–4 orthogonal research tracks (e.g., Official Docs & API Constraints, Production Benchmarks & Failure Modes, Alternative Architectures & Ecosystem Trade-offs).
   - For repo-grounded investigations, call `dev_domain_pack` / `dev_snapshot_pack(auto_3hop=True)` MCP (expand via `retriever:expand_tools` if deferred; CLI fallback `dev_turbo.py domain-pack` / `pack_repo_snapshot.py`) so external research aligns with actual codebase constraints.
2. **Bounded Parallel Cloud Research Fan-Out (Anti-Hang)**:
   - When `>= 3` independent angles or large source bundles exist, dispatch at most **`<= 3`** concurrent Cloud subagents per wave (`invoke_subagent`) with a **byte-identical `[SHARED PREFIX]`** (research brief + rubric + `<= 12` step cap + `<= 4 KB` output cap) and distinct track assignments at the bottom.
   - Ban Mac `client:*` tools, package installs, and nested subagents inside research subagents; require `FAST_FAIL` (`STATUS: BLOCKED` after 2 consecutive source/tool failures). If 1 track stalls or disconnects (`> 180s`), NEVER wait indefinitely—synthesize the completed tracks immediately (Partial Quorum) and list any unverified gap transparently in the Evidence Matrix.
   - Require every claim to cite primary sources (official docs, RFCs, benchmarks, or exact repo `file:line`). Explicitly label unverified assumptions or missing data—never fabricate metrics or URLs.

## 2. Synthesis & Deliverable Format
1. **Executive Decision Matrix**: Start with a 1-table comparison across concrete criteria (latency, complexity, compatibility, maintenance cost, risks) and a clear recommendation.
2. **Evidence-Backed Deep Dive**: Organize by decision dimension rather than raw search log; surface concrete code/config snippets and edge cases.
3. **Zero-Token Static HTML Report**:
   - Archive pure Markdown to `<repo>/docs/reports/<slug>.md` (or `$GEMINI_WORKSPACE_DIR/report.md`).
   - Convert offline via `python3 "${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}/skills/gemini-workspace/scripts/md_to_canvas_html.py" <report.md> --out "$GEMINI_WORKSPACE_DIR/<slug>.html"`. Return a clickable local link `[<slug>.html](file:///...)` by default; only if the user asks for right-side Canvas display AND `google:show_file` is present in active tools, run `client:view_file(AsUri=true)` -> `materialize_contrib` -> `google:show_file`.
