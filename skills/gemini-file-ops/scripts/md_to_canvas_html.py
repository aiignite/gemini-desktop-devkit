#!/usr/bin/env python3
"""Zero-dependency Markdown / CSV / JSON / Text -> single-file Canvas HTML reader.

Usage:
  python3 md_to_canvas_html.py <file1> [file2 ...] --out <output.html> [--title "Title"]

Designed for O(1)-token right-side Canvas preview in Gemini Desktop App:
- Pure Python stdlib (no pip installs, works identically on local Mac & Cloud VM).
- 100% offline HTML (no external CDNs).
- Auto-generated TOC (single file) or File Switcher + TOC (multi-file).
- Rendered / Raw Source toggle, Copy Raw button, Light/Dark theme switch.
"""
from __future__ import annotations

import argparse
import csv
import html
import io
import json
import re
import sys
from pathlib import Path


def _inline_md(text: str) -> str:
    """Convert inline markdown (code, bold, italic, strike, links) safely."""
    codes: list[str] = []

    def _save_code(m: re.Match[str]) -> str:
        idx = len(codes)
        codes.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00CODE{idx}\x00"

    s = re.sub(r"`([^`]+)`", _save_code, text)
    s = html.escape(s)
    # Links [label](url)
    s = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)\)",
        lambda m: f'<a href="{m.group(2)}" target="_blank" rel="noopener">{m.group(1)}</a>',
        s,
    )
    # Bold + italic / bold / italic / strike
    s = re.sub(r"\*\*\*([^*]+)\*\*\*", r"<strong><em>\1</em></strong>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)
    for idx, code_html in enumerate(codes):
        s = s.replace(f"\x00CODE{idx}\x00", code_html)
    return s


def _is_table_sep(line: str) -> bool:
    s = line.strip()
    if "|" not in s:
        return False
    cells = [c.strip() for c in s.strip("|").split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in cells)


def _split_table_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def render_markdown(md_text: str, id_prefix: str = "s") -> tuple[str, list[tuple[int, str, str]]]:
    """Render GFM-subset Markdown to HTML and return (html_body, toc_entries)."""
    lines = md_text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    toc: list[tuple[int, str, str]] = []
    i = 0
    n = len(lines)
    h_idx = 0

    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Blank line
        if not stripped:
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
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
            h_idx += 1
            hid = f"{id_prefix}-h{h_idx}"
            if lvl <= 3:
                toc.append((lvl, hid, re.sub(r"[`*_\[\]]", "", raw_title)))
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

        # Unordered / Ordered list (supports 1-level nesting & task checkboxes)
        if re.match(r"^\s*([-*+]|\d+\.)\s+", line):
            ordered = bool(re.match(r"^\s*\d+\.\s+", line))
            tag = "ol" if ordered else "ul"
            items: list[str] = []
            while i < n and re.match(r"^\s*([-*+]|\d+\.)\s+", lines[i]):
                item_raw = re.sub(r"^\s*([-*+]|\d+\.)\s+", "", lines[i])
                chk = re.match(r"^\[([ xX/])\]\s+(.+)$", item_raw)
                if chk:
                    state = chk.group(1)
                    cls = "chk-done" if state in ("x", "X") else ("chk-wip" if state == "/" else "chk-todo")
                    mark = "✓" if state in ("x", "X") else ("◐" if state == "/" else "○")
                    items.append(f'<li class="task-item"><span class="chk {cls}">{mark}</span><span>{_inline_md(chk.group(2))}</span></li>')
                else:
                    items.append(f"<li>{_inline_md(item_raw)}</li>")
                i += 1
            out.append(f"<{tag}>{''.join(items)}</{tag}>")
            continue

        # Paragraph
        para: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith(("```", "#", ">"))
            and not re.match(r"^\s*([-*+]|\d+\.)\s+", lines[i])
            and not ("|" in lines[i] and i + 1 < n and _is_table_sep(lines[i + 1]))
        ):
            para.append(lines[i].strip())
            i += 1
        out.append(f"<p>{_inline_md(' '.join(para))}</p>")

    return "\n".join(out), toc


def render_file_doc(path: Path, idx: int) -> dict:
    raw = path.read_text(encoding="utf-8", errors="replace")
    ext = path.suffix.lower()
    if ext in (".md", ".markdown"):
        body_html, toc = render_markdown(raw, id_prefix=f"f{idx}")
        kind = "Markdown"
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
        "kind": kind,
        "lines": raw.count("\n") + 1,
        "body_html": body_html,
        "raw": raw,
        "toc": toc,
    }


def build_html(docs: list[dict], title: str) -> str:
    tabs_html = ""
    if len(docs) > 1:
        tabs_html = '<div class="file-tabs">' + "".join(
            f'<button class="file-tab{" active" if i == 0 else ""}" data-idx="{i}">'
            f'<span class="ft-name">{html.escape(d["name"])}</span>'
            f'<span class="ft-badge">{html.escape(d["kind"])}</span></button>'
            for i, d in enumerate(docs)
        ) + "</div>"

    toc_panels = []
    doc_panels = []
    for i, d in enumerate(docs):
        active = " active" if i == 0 else ""
        if d["toc"]:
            toc_links = "".join(
                f'<a class="toc-l{lvl}" href="#{hid}">{html.escape(lbl)}</a>'
                for lvl, hid, lbl in d["toc"]
            )
        else:
            toc_links = '<div class="toc-empty">当前文件无标题大纲</div>'
        toc_panels.append(f'<div class="toc-panel{active}" data-idx="{i}">{toc_links}</div>')
        doc_panels.append(
            f'<section class="doc-panel{active}" data-idx="{i}">'
            f'<div class="doc-meta"><span>{html.escape(d["kind"])}</span>'
            f'<span>{d["lines"]} 行</span>'
            f'<span class="doc-path" title="{html.escape(d["path"])}">{html.escape(d["name"])}</span></div>'
            f'<article class="rendered-view">{d["body_html"]}</article>'
            f'<pre class="raw-view hidden"><code>{html.escape(d["raw"])}</code></pre>'
            f"</section>"
        )

    raw_json = json.dumps([d["raw"] for d in docs], ensure_ascii=False).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{html.escape(title)}</title>
<style>
:root {{
  --bg:#f8fafc; --panel:#ffffff; --sidebar:#f1f5f9; --border:#e2e8f0;
  --text:#0f172a; --muted:#64748b; --accent:#2563eb; --accent-soft:#eff6ff;
  --code-bg:#0f172a; --code-fg:#e2e8f0; --inline-bg:#eff6ff; --inline-fg:#1d4ed8;
}}
body.dark {{
  --bg:#0b1120; --panel:#111827; --sidebar:#0f172a; --border:#1e293b;
  --text:#e2e8f0; --muted:#94a3b8; --accent:#60a5fa; --accent-soft:#1e293b;
  --code-bg:#020617; --code-fg:#e2e8f0; --inline-bg:#1e293b; --inline-fg:#7dd3fc;
}}
* {{ box-sizing:border-box; }}
body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Segoe UI",sans-serif;
  background:var(--bg); color:var(--text); display:flex; flex-direction:column; height:100vh; overflow:hidden; }}
.topbar {{ display:flex; align-items:center; justify-content:space-between; gap:12px; padding:10px 18px;
  background:var(--panel); border-bottom:1px solid var(--border); flex-shrink:0; }}
.title-wrap {{ display:flex; align-items:center; gap:10px; min-width:0; }}
.title {{ font-size:15px; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.pill {{ font-size:11px; padding:2px 8px; border-radius:999px; background:var(--accent-soft); color:var(--accent); font-weight:600; }}
.actions {{ display:flex; gap:8px; flex-shrink:0; }}
.btn {{ border:1px solid var(--border); background:var(--panel); color:var(--text); padding:5px 11px;
  border-radius:7px; font-size:12px; cursor:pointer; font-weight:500; }}
.btn:hover {{ border-color:var(--accent); color:var(--accent); }}
.btn.active {{ background:var(--accent); color:#fff; border-color:var(--accent); }}
.file-tabs {{ display:flex; gap:6px; padding:8px 18px; background:var(--sidebar); border-bottom:1px solid var(--border); overflow-x:auto; flex-shrink:0; }}
.file-tab {{ display:flex; align-items:center; gap:6px; border:1px solid var(--border); background:var(--panel);
  color:var(--text); padding:5px 10px; border-radius:7px; font-size:12px; cursor:pointer; white-space:nowrap; }}
.file-tab.active {{ border-color:var(--accent); background:var(--accent-soft); color:var(--accent); font-weight:600; }}
.ft-badge {{ font-size:10px; opacity:.75; }}
.layout {{ display:flex; flex:1; min-height:0; }}
.sidebar {{ width:240px; flex-shrink:0; background:var(--sidebar); border-right:1px solid var(--border);
  padding:14px 12px; overflow-y:auto; }}
.toc-hdr {{ font-size:11px; font-weight:700; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); margin:0 0 10px 6px; }}
.toc-panel {{ display:none; flex-direction:column; gap:2px; }}
.toc-panel.active {{ display:flex; }}
.toc-panel a {{ display:block; text-decoration:none; color:var(--text); font-size:12.5px; padding:5px 8px;
  border-radius:6px; line-height:1.35; opacity:.85; }}
.toc-panel a:hover {{ background:var(--accent-soft); color:var(--accent); opacity:1; }}
.toc-l2 {{ padding-left:16px !important; font-size:12px !important; }}
.toc-l3 {{ padding-left:26px !important; font-size:11.5px !important; color:var(--muted) !important; }}
.toc-empty {{ font-size:12px; color:var(--muted); padding:6px; }}
.main {{ flex:1; overflow-y:auto; padding:24px 32px 48px; }}
.doc-panel {{ display:none; max-width:920px; margin:0 auto; }}
.doc-panel.active {{ display:block; }}
.doc-meta {{ display:flex; gap:10px; align-items:center; font-size:12px; color:var(--muted); margin-bottom:16px;
  padding-bottom:10px; border-bottom:1px solid var(--border); }}
.doc-path {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; background:var(--inline-bg); padding:2px 7px; border-radius:5px; }}
.rendered-view {{ line-height:1.72; font-size:14.5px; }}
.rendered-view h1 {{ font-size:24px; margin:0 0 14px; padding-bottom:8px; border-bottom:2px solid var(--border); }}
.rendered-view h2 {{ font-size:18px; margin:26px 0 10px; padding-left:10px; border-left:3px solid var(--accent); }}
.rendered-view h3 {{ font-size:15.5px; margin:18px 0 8px; }}
.rendered-view p {{ margin:0 0 12px; }}
.rendered-view ul, .rendered-view ol {{ margin:0 0 14px; padding-left:22px; }}
.rendered-view li {{ margin:4px 0; }}
.task-item {{ list-style:none; margin-left:-18px; display:flex; align-items:flex-start; gap:7px; }}
.chk {{ display:inline-flex; align-items:center; justify-content:center; width:16px; height:16px; border-radius:4px;
  font-size:11px; flex-shrink:0; margin-top:3px; font-weight:700; }}
.chk-done {{ background:#dcfce7; color:#15803d; }}
.chk-wip {{ background:#dbeafe; color:#1d4ed8; }}
.chk-todo {{ background:var(--inline-bg); color:var(--muted); }}
.rendered-view code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12.5px;
  background:var(--inline-bg); color:var(--inline-fg); padding:1px 5px; border-radius:4px; }}
.code-wrap {{ position:relative; margin:12px 0 16px; border-radius:9px; overflow:hidden; background:var(--code-bg); }}
.code-lang {{ position:absolute; top:6px; right:10px; font-size:10.5px; color:#94a3b8; text-transform:uppercase; }}
.code-wrap pre {{ margin:0; padding:14px 16px; overflow-x:auto; color:var(--code-fg); font-size:12.5px; line-height:1.55; }}
.code-wrap code {{ background:transparent; color:inherit; padding:0; }}
.table-wrap {{ overflow-x:auto; margin:12px 0 16px; border:1px solid var(--border); border-radius:8px; }}
table {{ width:100%; border-collapse:collapse; font-size:13px; }}
th, td {{ padding:8px 11px; border-bottom:1px solid var(--border); text-align:left; vertical-align:top; }}
th {{ background:var(--sidebar); font-weight:600; white-space:nowrap; }}
tr:last-child td {{ border-bottom:none; }}
blockquote {{ margin:12px 0; padding:10px 14px; border-left:3px solid var(--accent); background:var(--accent-soft); border-radius:0 8px 8px 0; }}
a {{ color:var(--accent); }}
.raw-view {{ margin:0; padding:16px; background:var(--code-bg); color:var(--code-fg); border-radius:9px;
  font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12.5px; line-height:1.55; white-space:pre-wrap; word-break:break-word; }}
.hidden {{ display:none !important; }}
@media (max-width:760px) {{ .sidebar {{ display:none; }} .main {{ padding:16px; }} }}
</style>
</head>
<body>
<header class="topbar">
  <div class="title-wrap">
    <span class="pill">Canvas Reader</span>
    <span class="title">{html.escape(title)}</span>
  </div>
  <div class="actions">
    <button class="btn active" id="btnMode">源码视图</button>
    <button class="btn" id="btnCopy">复制原文</button>
    <button class="btn" id="btnTheme">深色</button>
  </div>
</header>
{tabs_html}
<div class="layout">
  <aside class="sidebar">
    <div class="toc-hdr">文档大纲</div>
    {"".join(toc_panels)}
  </aside>
  <main class="main">
    {"".join(doc_panels)}
  </main>
</div>
<script>
const RAWS = {raw_json};
let curIdx = 0, rawMode = false;
const btnMode = document.getElementById('btnMode');
const btnCopy = document.getElementById('btnCopy');
const btnTheme = document.getElementById('btnTheme');
function syncMode() {{
  document.querySelectorAll('.doc-panel').forEach((p, idx) => {{
    p.classList.toggle('active', idx === curIdx);
    p.querySelector('.rendered-view').classList.toggle('hidden', rawMode);
    p.querySelector('.raw-view').classList.toggle('hidden', !rawMode);
  }});
  document.querySelectorAll('.toc-panel').forEach((t, idx) => t.classList.toggle('active', idx === curIdx));
  document.querySelectorAll('.file-tab').forEach((b, idx) => b.classList.toggle('active', idx === curIdx));
  btnMode.textContent = rawMode ? '渲染视图' : '源码视图';
  btnMode.classList.toggle('active', rawMode);
}}
btnMode.onclick = () => {{ rawMode = !rawMode; syncMode(); }};
btnCopy.onclick = async () => {{
  try {{ await navigator.clipboard.writeText(RAWS[curIdx] || ''); btnCopy.textContent = '已复制 ✓'; setTimeout(() => btnCopy.textContent = '复制原文', 1400); }}
  catch {{ btnCopy.textContent = '复制失败'; }}
}};
btnTheme.onclick = () => {{
  const dark = document.body.classList.toggle('dark');
  btnTheme.textContent = dark ? '浅色' : '深色';
}};
document.querySelectorAll('.file-tab').forEach(b => b.onclick = () => {{ curIdx = Number(b.dataset.idx); syncMode(); }});
syncMode();
</script>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="Convert Markdown/CSV/JSON/Text to single-file Canvas HTML reader.")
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
    title = args.title.strip() or (docs[0]["name"] if len(docs) == 1 else f"{docs[0]['name']} 等 {len(docs)} 份文档")
    out_path = Path(args.out).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    html_text = build_html(docs, title)
    out_path.write_text(html_text, encoding="utf-8")
    kb = out_path.stat().st_size / 1024
    print(f"OK: {out_path} ({len(docs)} file(s), {kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
