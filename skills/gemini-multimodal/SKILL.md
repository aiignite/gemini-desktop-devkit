---
name: gemini-multimodal
description: 'Multimodal engineering intake & media pipeline using Gemini native vision/PDF/audio: parse PDF specs, architecture diagrams, wireframes & bug screenshots into requirements, and validate/archive generated images/audio/video (解析PDF/看图开发/截图排错/归档图片视频音频). Skip for pure text/code tasks without visual or media assets.'
---
# gemini-multimodal

Unified multimodal skill exploiting Gemini's native visual, document, and audio comprehension across both **engineering intake** and **media deliverable packaging**.

## 1. Engineering Intake (PDFs, Diagrams, Wireframes, Screenshots)
Use when the user supplies visual/document inputs to drive code, specs, or bug fixes:
1. **PDF Technical Specs & Datasheets**: Fetch remote specs cleanly via `ops_http_download` when allowlisted; extract structured field tables, protocols, state machines, edge constraints, and exact constants into a concise Markdown spec (`docs/` or `$GEMINI_WORKSPACE_DIR/_intake_spec.md`) before handing off to `gemini-plan` or `gemini-code`.
2. **UI Wireframes & Bug Screenshots**: Identify exact layout regions, visual states, error strings, and component hierarchy; map directly to repo source files via `dev_batch_search` / `dev_domain_pack` MCP (expand via `retriever:expand_tools` if deferred; CLI fallback `git grep -n`).
3. **Architecture & Sequence Diagrams**: Translate visual flows into explicit module boundaries, API contracts, and ownership lists.

## 2. Generated Media Archival & Quality Verification
Use when generating, editing, or reviewing images, TTS audio, or video clips:
1. **Standard Archival Layout**: Save generated assets under `<repo>/outputs/inbox/<YYYY-MM-DD>-<slug>/` (or user-specified output path) with a concise `manifest.json` recording prompt/source, dimensions/duration, and format.
2. **Objective Local Media Verification (1 Command)**:
   - Check file integrity, resolution, codec, and duration via `ffprobe` / `file` / Python PIL (never assume a generated asset is valid without checking non-zero bytes and dimensions).
3. **Visual Spot-Check (KV-Cache Hygiene)**:
   - In short sessions (`< 100k` tokens), spot-check `<= 2` key images/thumbnails directly with Gemini vision; in long sessions (`> 100k` tokens) or bulk media QA, delegate image inspection to a read-only Cloud subagent returning text-only verdicts to avoid multimodal KV-cache resets. Verify text legibility, framing, aspect ratio, and absence of visual artifacts before presenting to the user.
   - Present final visual artifacts via `client:view_file(AsUri=true)` or clean file links.
