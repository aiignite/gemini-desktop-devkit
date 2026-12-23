#!/usr/bin/env python3
"""Zero-dependency Markdown / CSV / JSON / Text -> pure-static Canvas HTML renderer.

Storage vs. Presentation Contract:
- Storage format on disk: pure Markdown (`.md` under `docs/design/`, `docs/reports/`, `docs/audit/`).
- Presentation format for Gemini Canvas: pure static HTML + CSS (`.html`, ZERO `<script>`, ZERO
  duplicate raw-Markdown `<pre>` block, ZERO `height:100vh; overflow:hidden` iframe scroll traps).

Usage:
  python3 md_to_canvas_html.py <file1> [file2 ...] --out <output.html> [--title "Title"]
"""
from __future__ import annotations

import argparse
import base64
import csv
import html
import io
import json
import re
import sys
from pathlib import Path

_LATEX_SYMBOLS: tuple[tuple[str, str], ...] = (
    (r"\cap", "∩"),
    (r"\cup", "∪"),
    (r"\subseteq", "⊆"),
    (r"\supseteq", "⊇"),
    (r"\subset", "⊂"),
    (r"\supset", "⊃"),
    (r"\in", "∈"),
    (r"\notin", "∉"),
    (r"\leq", "≤"),
    (r"\le", "≤"),
    (r"\geq", "≥"),
    (r"\ge", "≥"),
    (r"\neq", "≠"),
    (r"\ne", "≠"),
    (r"\approx", "≈"),
    (r"\times", "×"),
    (r"\cdot", "·"),
    (r"\rightarrow", "→"),
    (r"\to", "→"),
    (r"\leftarrow", "←"),
    (r"\Rightarrow", "⇒"),
    (r"\Leftrightarrow", "⇔"),
    (r"\forall", "∀"),
    (r"\exists", "∃"),
    (r"\emptyset", "∅"),
    (r"\infty", "∞"),
)


def _render_latex_math(expr: str) -> str:
    """Convert common inline LaTeX math expressions to clean offline HTML typography."""
    s = expr.strip()
    # Unwrap \text{...}, \mathrm{...}, \mathbf{...}
    for _ in range(3):
        s = re.sub(r"\\textbf\{([^{}]*)\}", lambda m: f"\x01B{m.group(1)}\x02", s)
        s = re.sub(r"\\(?:text|mathrm|operatorname)\{([^{}]*)\}", r"\1", s)
    for src, dst in _LATEX_SYMBOLS:
        s = re.sub(re.escape(src) + r"(?![A-Za-z])", dst, s)
    s = s.replace(r"\{", "{").replace(r"\}", "}").replace(r"\_", "_")
    escaped = html.escape(s)
    escaped = re.sub(r"\x01B([^\x02]*)\x02", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"_\{([^{}]+)\}", r"<sub>\1</sub>", escaped)
    escaped = re.sub(r"\^\{([^{}]+)\}", r"<sup>\1</sup>", escaped)
    return f'<span class="math-expr">{escaped}</span>'



_ACTIVE_BASE_DIR: Path | None = None
_IMG_MIMES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}


def _render_md_image(alt_escaped: str, src_raw: str) -> str:
    src = src_raw.strip()
    img_src = ""
    if src.startswith(("https://", "http://", "data:image/")):
        img_src = src
    elif _ACTIVE_BASE_DIR is not None:
        cand = (_ACTIVE_BASE_DIR / src).resolve()
        mime = _IMG_MIMES.get(cand.suffix.lower())
        if mime and cand.is_file() and cand.stat().st_size <= 8 * 1024 * 1024:
            b64 = base64.b64encode(cand.read_bytes()).decode("ascii")
            img_src = f"data:{mime};base64,{b64}"
    if not img_src:
        return f'<span class="file-ref" title="{html.escape(src)}">🖼 {alt_escaped or html.escape(src)}</span>'
    cap = f"<figcaption>{alt_escaped}</figcaption>" if alt_escaped else ""
    return f'<figure class="md-figure"><img src="{img_src}" alt="{alt_escaped}" loading="lazy" />{cap}</figure>'


def _inline_md(text: str) -> str:
    """Convert inline markdown (code, math, bold, italic, strike, links) safely."""
    tokens: list[str] = []

    def _stash(fragment: str) -> str:
        idx = len(tokens)
        tokens.append(fragment)
        return f"\x00TOK{idx}\x00"

    # 1. Inline code `...` (also unescape \| inside table cells before rendering code)
    s = re.sub(
        r"`([^`]+)`",
        lambda m: _stash(f"<code>{html.escape(m.group(1).replace(chr(92) + '|', '|'))}</code>"),
        text,
    )
    # 2. Inline math $...$ (non-greedy, non-currency)
    s = re.sub(
        r"(?<!\\)\$([^\$\n]+?)\$(?!\d)",
        lambda m: _stash(_render_latex_math(m.group(1))),
        s,
    )
    # Unescape escaped pipes \| outside code spans
    s = s.replace(r"\|", "|")
    s = html.escape(s)

    # 2.5 Images ![alt](src) — inline local assets as Base64 data URIs for self-contained Canvas HTML
    s = re.sub(
        r"!\[([^\]]*)\]\(([^)\s]+)\)",
        lambda m: _stash(_render_md_image(m.group(1), html.unescape(m.group(2)))),
        s,
    )
    # 3. Links [label](url)
    s = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)\)",
        lambda m: (
            f'<a href="{m.group(2)}" target="_blank" rel="noopener">{m.group(1)}</a>'
            if m.group(2).startswith(("http://", "https://", "#"))
            else f'<span class="file-ref" title="{m.group(2)}">{m.group(1)}</span>'
        ),
        s,
    )
    # 4. Bold + italic / bold / italic / strike
    s = re.sub(r"\*\*\*([^*]+)\*\*\*", r"<strong><em>\1</em></strong>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)

    for idx, frag in enumerate(tokens):
        s = s.replace(f"\x00TOK{idx}\x00", frag)
    return s


def _split_table_row(line: str) -> list[str]:
    """Split a GFM table row on unescaped `|` only (preserving `\\|` and `|` inside `` `...` ``)."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith(r"\|"):
        s = s[:-1]

    cells: list[str] = []
    buf: list[str] = []
    in_code = False
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "`":
            in_code = not in_code
            buf.append(ch)
            i += 1
        elif ch == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            buf.append(r"\|")
            i += 2
        elif ch == "|" and not in_code:
            cells.append("".join(buf).strip())
            buf = []
            i += 1
        else:
            buf.append(ch)
            i += 1
    cells.append("".join(buf).strip())
    return cells


def _is_table_sep(line: str) -> bool:
    s = line.strip()
    if "|" not in s:
        return False
    cells = _split_table_row(s)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in cells)


def _clean_mermaid_label(raw_label: str) -> str:
    txt = raw_label.strip().strip('"').strip("'")
    parts = re.split(r"<br\s*/?>|\\n", txt, flags=re.IGNORECASE)
    return "<br/>".join(html.escape(p.strip()) for p in parts if p.strip())


def _render_mermaid_block(code_lines: list[str]) -> str:
    """Render Mermaid flowchart / sequence blocks offline into clean visual HTML diagram cards."""
    non_empty = [ln.strip() for ln in code_lines if ln.strip() and not ln.strip().startswith("%%")]
    if not non_empty:
        return ""
    header = non_empty[0]
    if not re.match(r"^(?:flowchart|graph)\b", header, flags=re.IGNORECASE):
        return (
            '<div class="code-wrap"><span class="code-lang">diagram</span>'
            f"<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre></div>"
        )

    nodes: dict[str, str] = {}
    node_order: list[str] = []
    edges: list[tuple[str, str, str]] = []

    node_def_re = re.compile(r'^([A-Za-z0-9_]+)\s*(?:\["?(.+?)"?\]|\("?(.+?)"?\)|\{"?(.+?)"?\})$')
    edge_re = re.compile(
        r"^([A-Za-z0-9_]+)(?:\s*(?:\[.+?\]|\(.+?\)|\{.+?\}))?\s*"
        r"[-=.]+>(?:\|([^|]+)\|)?\s*"
        r"([A-Za-z0-9_]+)(?:\s*(?:\[(.+?)\]|\((.+?)\)|\{(.+?)\}))?$"
    )

    def _register_token(raw_tok: str) -> str:
        tok = raw_tok.strip()
        m = re.match(r"^([A-Za-z0-9_]+)\s*(?:\[(.+)\]|\((.+)\)|\{(.+)\})?$", tok)
        if not m:
            return tok
        nid = m.group(1)
        lbl = m.group(2) or m.group(3) or m.group(4)
        if nid not in node_order:
            node_order.append(nid)
        if lbl:
            nodes[nid] = _clean_mermaid_label(lbl)
        elif nid not in nodes:
            nodes[nid] = html.escape(nid)
        return nid

    for ln in non_empty[1:]:
        if ln.lower().startswith(("subgraph", "end", "style ", "classdef ", "class ")):
            continue
        # Split inline arrow statement manually for reliability with brackets/pipes
        arrow_m = re.search(r"\s*[-=.]+>(?:\|([^|]*)\|)?\s*", ln)
        if arrow_m:
            lhs = ln[: arrow_m.start()].strip()
            edge_lbl = (arrow_m.group(1) or "").strip()
            rhs = ln[arrow_m.end() :].strip()
            src_id = _register_token(lhs)
            dst_id = _register_token(rhs)
            edges.append((src_id, edge_lbl, dst_id))
            continue
        nm = node_def_re.match(ln)
        if nm:
            nid = nm.group(1)
            lbl = nm.group(2) or nm.group(3) or nm.group(4) or nid
            if nid not in node_order:
                node_order.append(nid)
            nodes[nid] = _clean_mermaid_label(lbl)

    if not edges:
        return (
            '<div class="code-wrap"><span class="code-lang">mermaid</span>'
            f"<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre></div>"
        )

    rows_html: list[str] = []
    for src_id, edge_lbl, dst_id in edges:
        src_html = nodes.get(src_id, html.escape(src_id))
        dst_html = nodes.get(dst_id, html.escape(dst_id))
        badge_html = (
            f'<span class="flow-cond">{html.escape(edge_lbl)}</span>' if edge_lbl else ""
        )
        rows_html.append(
            '<div class="flow-edge">'
            f'<div class="flow-node"><span class="flow-id">{html.escape(src_id)}</span><div>{src_html}</div></div>'
            f'<div class="flow-arrow">{badge_html}<span class="flow-line">→</span></div>'
            f'<div class="flow-node flow-node-dst"><span class="flow-id">{html.escape(dst_id)}</span><div>{dst_html}</div></div>'
            "</div>"
        )

    return (
        '<figure class="flow-diagram">'
        '<figcaption class="flow-caption">架构与状态流转图（离线矢量渲染）</figcaption>'
        f'<div class="flow-grid">{"".join(rows_html)}</div>'
        "</figure>"
    )


_LIST_ITEM_RE = re.compile(r"^(\s*)([-*+]|\d+\.)\s+(.*)$")


def _render_list_item_body(item_raw: str) -> tuple[str, bool]:
    chk = re.match(r"^\[([ xX/])\]\s+(.+)$", item_raw)
    if chk:
        state = chk.group(1)
        cls = "chk-done" if state in ("x", "X") else ("chk-wip" if state == "/" else "chk-todo")
        mark = "✓" if state in ("x", "X") else ("◐" if state == "/" else "○")
        return f'<span class="chk {cls}">{mark}</span><span>{_inline_md(chk.group(2))}</span>', True
    return _inline_md(item_raw), False


def _parse_list_block(lines: list[str], start: int, base_indent: int) -> tuple[str, int]:
    """Recursively render ordered/unordered Markdown lists with 2-level+ indentation support."""
    first_m = _LIST_ITEM_RE.match(lines[start])
    assert first_m is not None
    ordered = first_m.group(2).endswith(".")
    tag = "ol" if ordered else "ul"
    items_html: list[str] = []
    i = start
    n = len(lines)

    while i < n:
        if not lines[i].strip():
            # Look ahead: if next non-empty line is still indented list item, continue; else break
            j = i + 1
            while j < n and not lines[j].strip():
                j += 1
            if j < n and _LIST_ITEM_RE.match(lines[j]):
                next_indent = len(_LIST_ITEM_RE.match(lines[j]).group(1).expandtabs(4))  # type: ignore[union-attr]
                if next_indent >= base_indent:
                    i = j
                    continue
            break

        m = _LIST_ITEM_RE.match(lines[i])
        if not m:
            break
        indent = len(m.group(1).expandtabs(4))
        if indent < base_indent:
            break
        if indent > base_indent:
            sub_html, i = _parse_list_block(lines, i, indent)
            if items_html:
                items_html[-1] = items_html[-1][:-5] + sub_html + "</li>"
            else:
                items_html.append(f"<li>{sub_html}</li>")
            continue

        item_ordered = m.group(2).endswith(".")
        if item_ordered != ordered and items_html:
            break

        body_html, is_task = _render_list_item_body(m.group(3))
        li_cls = ' class="task-item"' if is_task else ""
        i += 1

        # Attach nested child list immediately if next line is deeper indent
        sub_chunks: list[str] = []
        while i < n:
            if not lines[i].strip():
                break
            nm = _LIST_ITEM_RE.match(lines[i])
            if nm and len(nm.group(1).expandtabs(4)) > base_indent:
                sub_html, i = _parse_list_block(lines, i, len(nm.group(1).expandtabs(4)))
                sub_chunks.append(sub_html)
            else:
                break

        items_html.append(f"<li{li_cls}>{body_html}{''.join(sub_chunks)}</li>")

    return f"<{tag}>{''.join(items_html)}</{tag}>", i


def _strip_yaml_frontmatter(md_text: str) -> tuple[dict[str, str], str]:
    """Extract optional top YAML frontmatter into metadata pills instead of broken <hr/>."""
    if not md_text.startswith("---\n"):
        return {}, md_text
    end = md_text.find("\n---\n", 4)
    if end == -1:
        return {}, md_text
    fm_raw = md_text[4:end]
    meta: dict[str, str] = {}
    for ln in fm_raw.splitlines():
        if ":" in ln and not ln.startswith((" ", "\t", "-")):
            k, v = ln.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, md_text[end + 5 :]


def render_markdown(md_text: str, id_prefix: str = "s", base_dir: Path | None = None) -> tuple[str, list[tuple[int, str, str]], str]:
    """Render GFM Markdown to pure static HTML and return (html_body, toc_entries, extracted_h1)."""
    global _ACTIVE_BASE_DIR
    prev_base = _ACTIVE_BASE_DIR
    _ACTIVE_BASE_DIR = base_dir
    try:
        return _render_markdown_impl(md_text, id_prefix)
    finally:
        _ACTIVE_BASE_DIR = prev_base


def _render_markdown_impl(md_text: str, id_prefix: str = "s") -> tuple[str, list[tuple[int, str, str]], str]:
    fm_meta, body_src = _strip_yaml_frontmatter(md_text.replace("\r\n", "\n"))
    lines = body_src.split("\n")
    out: list[str] = []
    toc: list[tuple[int, str, str]] = []
    extracted_h1 = fm_meta.get("title", "")

    if fm_meta:
        badges = "".join(
            f'<span class="fm-pill"><strong>{html.escape(k)}:</strong> {html.escape(v)}</span>'
            for k, v in fm_meta.items()
            if v
        )
        if badges:
            out.append(f'<div class="fm-bar">{badges}</div>')

    i = 0
    n = len(lines)
    h_idx = 0

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Display math block $$...$$
        if stripped.startswith("$$"):
            if stripped.endswith("$$") and len(stripped) > 4:
                expr = stripped[2:-2]
                i += 1
            else:
                math_lines: list[str] = []
                i += 1
                while i < n and not lines[i].strip().startswith("$$"):
                    math_lines.append(lines[i])
                    i += 1
                if i < n:
                    i += 1
                expr = " ".join(math_lines)
            out.append(f'<div class="math-block">{_render_latex_math(expr)}</div>')
            continue

        # Fenced code block (with offline visual Mermaid support)
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            if lang.lower() == "mermaid":
                out.append(_render_mermaid_block(code_lines))
            else:
                badge = f'<span class="code-lang">{html.escape(lang)}</span>' if lang else ""
                out.append(
                    f'<div class="code-wrap">{badge}<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre></div>'
                )
            continue

        # Horizontal rule
        if re.fullmatch(r"([-*_])\1{2,}", stripped):
            out.append("<hr/>")
            i += 1
            continue

        # Heading
        hm = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            raw_title = hm.group(2).strip()
            clean_lbl = re.sub(r"[`*_\[\]]", "", raw_title)
            if lvl == 1 and not extracted_h1:
                extracted_h1 = clean_lbl
            h_idx += 1
            hid = f"{id_prefix}-h{h_idx}"
            if lvl <= 3:
                toc.append((lvl, hid, clean_lbl))
            out.append(f'<h{lvl} id="{hid}">{_inline_md(raw_title)}</h{lvl}>')
            i += 1
            continue

        # GFM Table
        if "|" in stripped and i + 1 < n and _is_table_sep(lines[i + 1]):
            headers = _split_table_row(line)
            i += 2
            rows: list[list[str]] = []
            while i < n and "|" in lines[i] and lines[i].strip():
                rows.append(_split_table_row(lines[i]))
                i += 1
            ths = "".join(f"<th>{_inline_md(c)}</th>" for c in headers)
            trs = []
            for r in rows:
                padded = r + [""] * max(0, len(headers) - len(r))
                tds = "".join(f"<td>{_inline_md(c)}</td>" for c in padded[: len(headers)])
                trs.append(f"<tr>{tds}</tr>")
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{ths}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>'
            )
            continue

        # Blockquote
        if stripped.startswith(">"):
            bq: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                bq.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(f'<blockquote>{"<br/>".join(_inline_md(x) for x in bq)}</blockquote>')
            continue

        # Nested Unordered / Ordered list
        lm = _LIST_ITEM_RE.match(line)
        if lm:
            base_indent = len(lm.group(1).expandtabs(4))
            list_html, i = _parse_list_block(lines, i, base_indent)
            out.append(list_html)
            continue

        # Paragraph
        para: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith(("```", "#", ">", "$$"))
            and not re.fullmatch(r"([-*_])\1{2,}", lines[i].strip())
            and not _LIST_ITEM_RE.match(lines[i])
            and not ("|" in lines[i] and i + 1 < n and _is_table_sep(lines[i + 1]))
        ):
            para.append(lines[i].strip())
            i += 1
        out.append(f"<p>{_inline_md(' '.join(para))}</p>")

    return "\n".join(out), toc, extracted_h1


def render_file_doc(path: Path, idx: int) -> dict:
    raw = path.read_text(encoding="utf-8", errors="replace")
    ext = path.suffix.lower()
    extracted_title = ""
    if ext in (".md", ".markdown"):
        body_html, toc, extracted_title = render_markdown(raw, id_prefix=f"f{idx}", base_dir=path.parent)
        kind = "Markdown 架构文档"
    elif ext == ".csv":
        reader = list(csv.reader(io.StringIO(raw)))
        if reader:
            ths = "".join(f"<th>{html.escape(c)}</th>" for c in reader[0])
            trs = "".join(
                "<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>"
                for r in reader[1:]
            )
            body_html = f'<div class="table-wrap"><table><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table></div>'
        else:
            body_html = "<p><em>(空 CSV 文件)</em></p>"
        toc = []
        kind = "CSV"
    elif ext == ".json":
        try:
            pretty = json.dumps(json.loads(raw), ensure_ascii=False, indent=2)
        except Exception:
            pretty = raw
        body_html = f'<div class="code-wrap"><span class="code-lang">json</span><pre><code>{html.escape(pretty)}</code></pre></div>'
        toc = []
        kind = "JSON"
    else:
        lang = ext.lstrip(".") or "text"
        body_html = f'<div class="code-wrap"><span class="code-lang">{html.escape(lang)}</span><pre><code>{html.escape(raw)}</code></pre></div>'
        toc = []
        kind = lang.upper()
    return {
        "name": path.name,
        "path": str(path),
        "title": extracted_title or path.stem,
        "kind": kind,
        "lines": raw.count("\n") + 1,
        "body_html": body_html,
        "toc": toc,
    }


def build_html(docs: list[dict], title: str) -> str:
    """Build 100% pure static HTML + CSS (0 <script>, 0 raw-MD duplicate blocks, natural scroll)."""
    jump_bar = ""
    if len(docs) > 1:
        jump_bar = (
            '<nav class="file-jump">'
            + "".join(
                f'<a class="file-chip" href="#doc-{i}">{html.escape(d["name"])}'
                f'<span class="ft-badge">{html.escape(d["kind"])}</span></a>'
                for i, d in enumerate(docs)
            )
            + "</nav>"
        )

    all_toc_links: list[str] = []
    doc_sections: list[str] = []
    for i, d in enumerate(docs):
        if len(docs) > 1:
            all_toc_links.append(
                f'<a class="toc-file" href="#doc-{i}">{html.escape(d["name"])}</a>'
            )
        for lvl, hid, lbl in d["toc"]:
            if lvl == 1 and len(docs) == 1:
                continue
            all_toc_links.append(
                f'<a class="toc-l{lvl}" href="#{hid}">{html.escape(lbl)}</a>'
            )
        doc_sections.append(
            f'<section class="doc-section" id="doc-{i}">'
            f'<div class="doc-meta">'
            f'<span class="meta-pill">{html.escape(d["kind"])}</span>'
            f'<span>SSOT 存储源：<code class="meta-code">{html.escape(d["name"])}</code></span>'
            f'<span>{d["lines"]} 行</span>'
            f"</div>"
            f'<article class="rendered-view">{d["body_html"]}</article>'
            f"</section>"
        )

    toc_aside = ""
    if all_toc_links:
        toc_aside = (
            '<aside class="sidebar">'
            '<div class="toc-hdr">章节导航</div>'
            f'<nav class="toc-nav">{"".join(all_toc_links)}</nav>'
            "</aside>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{html.escape(title)}</title>
<style>
:root {{
  --bg: #f8fafc;
  --panel: #ffffff;
  --sidebar: #f1f5f9;
  --border: #e2e8f0;
  --text: #0f172a;
  --ink2: #334155;
  --muted: #64748b;
  --accent: #1d4ed8;
  --accent-soft: #eff6ff;
  --code-bg: #0f172a;
  --code-fg: #e2e8f0;
  --inline-bg: #eff6ff;
  --inline-fg: #1e40af;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: #0b1120;
    --panel: #111827;
    --sidebar: #0f172a;
    --border: #1e293b;
    --text: #f1f5f9;
    --ink2: #cbd5e1;
    --muted: #94a3b8;
    --accent: #60a5fa;
    --accent-soft: #1e293b;
    --code-bg: #020617;
    --code-fg: #e2e8f0;
    --inline-bg: #1e293b;
    --inline-fg: #93c5fd;
  }}
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  background: var(--bg);
  color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Segoe UI", sans-serif;
  font-size: 15px;
  line-height: 1.72;
  -webkit-font-smoothing: antialiased;
}}
.topbar {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 24px;
  background: var(--panel);
  border-bottom: 1px solid var(--border);
}}
.title-wrap {{ display: flex; align-items: center; gap: 10px; min-width: 0; }}
.pill {{
  font-size: 11px;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
  white-space: nowrap;
}}
.title {{ font-size: 15px; font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.file-jump {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 24px;
  background: var(--sidebar);
  border-bottom: 1px solid var(--border);
}}
.file-chip {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--panel);
  color: var(--text);
  text-decoration: none;
  font-size: 12px;
}}
.ft-badge {{ font-size: 10px; color: var(--muted); }}
.layout {{
  display: flex;
  align-items: flex-start;
  max-width: 1320px;
  margin: 0 auto;
}}
.sidebar {{
  width: 248px;
  flex-shrink: 0;
  position: sticky;
  top: 0;
  max-height: 100vh;
  overflow-y: auto;
  padding: 20px 14px;
  border-right: 1px solid var(--border);
}}
.toc-hdr {{
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--muted);
  margin: 0 0 10px 8px;
}}
.toc-nav {{ display: flex; flex-direction: column; gap: 2px; }}
.toc-nav a {{
  display: block;
  text-decoration: none;
  color: var(--ink2);
  font-size: 12.5px;
  padding: 5px 8px;
  border-radius: 6px;
  line-height: 1.38;
}}
.toc-nav a:hover {{ background: var(--accent-soft); color: var(--accent); }}
.toc-file {{ font-weight: 700; color: var(--accent) !important; margin-top: 8px; }}
.toc-l2 {{ font-weight: 600; }}
.toc-l3 {{ padding-left: 18px !important; font-size: 12px !important; color: var(--muted) !important; }}
.main {{
  flex: 1;
  min-width: 0;
  padding: 28px clamp(20px, 4vw, 48px) 64px;
}}
.doc-section {{
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: clamp(22px, 3.5vw, 40px);
  margin-bottom: 28px;
}}
.doc-meta {{
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  font-size: 12px;
  color: var(--muted);
  margin-bottom: 18px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border);
}}
.meta-pill {{
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 5px;
}}
.meta-code {{
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  background: var(--sidebar);
  padding: 1px 6px;
  border-radius: 4px;
  color: var(--ink2);
}}
.fm-bar {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }}
.fm-pill {{
  font-size: 12px;
  padding: 3px 9px;
  border-radius: 6px;
  background: var(--sidebar);
  border: 1px solid var(--border);
}}
.rendered-view h1 {{
  font-size: clamp(22px, 2.6vw, 28px);
  line-height: 1.28;
  margin: 0 0 16px;
  padding-bottom: 12px;
  border-bottom: 2px solid var(--border);
}}
.rendered-view h2 {{
  font-size: 18.5px;
  line-height: 1.35;
  margin: 30px 0 12px;
  padding-left: 11px;
  border-left: 3.5px solid var(--accent);
}}
.rendered-view h3 {{ font-size: 15.5px; margin: 20px 0 8px; color: var(--ink2); }}
.rendered-view h4 {{ font-size: 14.5px; margin: 16px 0 6px; }}
.rendered-view p {{ margin: 0 0 12px; color: var(--ink2); }}
.rendered-view ul, .rendered-view ol {{ margin: 4px 0 14px; padding-left: 22px; }}
.rendered-view li {{ margin: 5px 0; color: var(--ink2); }}
.rendered-view li > ul, .rendered-view li > ol {{ margin: 6px 0 6px; }}
.rendered-view hr {{ border: none; border-top: 1px solid var(--border); margin: 24px 0; }}
.task-item {{ list-style: none; margin-left: -18px; display: flex; align-items: flex-start; gap: 8px; }}
.chk {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 17px;
  height: 17px;
  border-radius: 4px;
  font-size: 11px;
  flex-shrink: 0;
  margin-top: 4px;
  font-weight: 700;
}}
.chk-done {{ background: #dcfce7; color: #15803d; }}
.chk-wip {{ background: #dbeafe; color: #1d4ed8; }}
.chk-todo {{ background: var(--sidebar); color: var(--muted); }}
.rendered-view code {{
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12.5px;
  background: var(--inline-bg);
  color: var(--inline-fg);
  padding: 1.5px 5.5px;
  border-radius: 4px;
}}
.math-expr {{
  font-family: "Cambria Math", "STIX Two Math", Georgia, serif;
  font-size: 14.5px;
  background: var(--sidebar);
  padding: 1px 7px;
  border-radius: 4px;
  border: 1px solid var(--border);
}}
.math-block {{
  margin: 14px 0;
  padding: 12px 16px;
  background: var(--sidebar);
  border-radius: 8px;
  text-align: center;
}}
.file-ref {{
  color: var(--accent);
  text-decoration: underline;
  text-decoration-style: dotted;
}}
.code-wrap {{
  position: relative;
  margin: 14px 0 18px;
  border-radius: 9px;
  overflow: hidden;
  background: var(--code-bg);
}}
.code-lang {{
  position: absolute;
  top: 7px;
  right: 12px;
  font-size: 10.5px;
  color: #94a3b8;
  text-transform: uppercase;
}}
.code-wrap pre {{
  margin: 0;
  padding: 15px 18px;
  overflow-x: auto;
  color: var(--code-fg);
  font-size: 12.5px;
  line-height: 1.58;
}}
.code-wrap code {{ background: transparent; color: inherit; padding: 0; }}
.flow-diagram {{
  margin: 16px 0 22px;
  padding: 16px 18px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--sidebar);
}}
.flow-caption {{
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
  margin-bottom: 12px;
}}
.flow-grid {{ display: flex; flex-direction: column; gap: 8px; }}
.flow-edge {{
  display: grid;
  grid-template-columns: minmax(160px, 1fr) auto minmax(160px, 1fr);
  align-items: center;
  gap: 10px;
}}
.flow-node {{
  background: var(--panel);
  border: 1px solid var(--border);
  border-left: 3px solid var(--accent);
  border-radius: 7px;
  padding: 8px 11px;
  font-size: 12.5px;
  line-height: 1.45;
}}
.flow-node-dst {{ border-left-color: #0f766e; }}
.flow-id {{
  display: inline-block;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 10.5px;
  font-weight: 700;
  color: var(--accent);
  margin-bottom: 2px;
}}
.flow-arrow {{
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-width: 72px;
  color: var(--muted);
}}
.flow-cond {{
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  white-space: nowrap;
  margin-bottom: 2px;
}}
.flow-line {{ font-size: 16px; font-weight: 700; color: var(--accent); line-height: 1; }}
.table-wrap {{
  overflow-x: auto;
  margin: 14px 0 18px;
  border: 1px solid var(--border);
  border-radius: 8px;
}}
table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
th, td {{ padding: 9px 12px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }}
th {{ background: var(--sidebar); font-weight: 600; color: var(--text); }}
tr:last-child td {{ border-bottom: none; }}
blockquote {{
  margin: 14px 0;
  padding: 10px 15px;
  border-left: 3.5px solid var(--accent);
  background: var(--accent-soft);
  border-radius: 0 8px 8px 0;
}}
a {{ color: var(--accent); }}
@media (max-width: 900px) {{
  .layout {{ flex-direction: column; }}
  .sidebar {{
    position: static;
    width: 100%;
    max-height: none;
    border-right: none;
    border-bottom: 1px solid var(--border);
    padding: 14px 20px;
  }}
  .flow-edge {{ grid-template-columns: 1fr; }}
  .flow-arrow {{ flex-direction: row; gap: 6px; justify-content: flex-start; }}
}}
.md-figure {{ margin: 18px 0; padding: 12px; background: #fff; border: 1px solid var(--border); border-radius: 10px; text-align: center; box-shadow: 0 2px 8px rgba(15,23,42,.05); }}
.md-figure img {{ max-width: 100%; height: auto; border-radius: 6px; display: block; margin: 0 auto; }}
.md-figure figcaption {{ margin-top: 8px; font-size: 12.5px; color: var(--muted); }}
</style>
</head>
<body>
<header class="topbar">
  <div class="title-wrap">
    <span class="pill">架构与报告视图</span>
    <span class="title">{html.escape(title)}</span>
  </div>
</header>
{jump_bar}
<div class="layout">
  {toc_aside}
  <main class="main">
    {"".join(doc_sections)}
  </main>
</div>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="Convert Markdown/CSV/JSON/Text to pure-static Canvas HTML.")
    ap.add_argument("files", nargs="+", help="Input file path(s)")
    ap.add_argument("--out", required=True, help="Output .html file path")
    ap.add_argument("--title", default="", help="Optional reader title")
    args = ap.parse_args()

    paths = [Path(f).expanduser().resolve() for f in args.files]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        print(f"ERROR: missing input file(s): {', '.join(missing)}", file=sys.stderr)
        return 2

    docs = [render_file_doc(p, i) for i, p in enumerate(paths)]
    title = args.title.strip() or (
        docs[0]["title"] if len(docs) == 1 else f"{docs[0]['title']} 等 {len(docs)} 份文档"
    )
    out_path = Path(args.out).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    html_text = build_html(docs, title)
    out_path.write_text(html_text, encoding="utf-8")
    kb = out_path.stat().st_size / 1024
    print(f"OK: {out_path} ({len(docs)} file(s), {kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
