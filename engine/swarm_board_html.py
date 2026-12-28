#!/usr/bin/env python3
"""swarm_board_html.py — Dedicated, zero-JS, offline-ready Mission-Control Dashboard for `BOARD.html`.

Pure Python stdlib (`html`, `re`, `time`). Zero `<script>`, zero external CDN/fonts,
100% HTML-escaped, auto light/dark mode, responsive for both wide browser tabs and
narrow Gemini.app right-side Canvas panes.
"""
from __future__ import annotations

import html
import re
import time
from typing import Any

_STATE_STYLE: dict[str, tuple[str, str, str]] = {
    "done": ("DONE", "st-done", "✓"),
    "running": ("RUNNING", "st-run", "●"),
    "rework": ("REWORK", "st-warn", "↻"),
    "fallback_local": ("FALLBACK LOCAL", "st-warn", "↯"),
    "stalled": ("STALLED", "st-err", "⚠"),
    "blocked": ("BLOCKED", "st-err", "⛔"),
    "failed": ("FAILED", "st-err", "✕"),
    "abandoned": ("ABANDONED", "st-muted", "—"),
    "queued": ("QUEUED", "st-muted", "○"),
}

_ROLE_STYLE: dict[str, str] = {
    "lead": "role-lead",
    "planner": "role-planner",
    "worker": "role-worker",
    "tester": "role-tester",
    "reviewer": "role-reviewer",
    "monitor": "role-lead",
}


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _fmt_dur(sec: float) -> str:
    s = max(0, int(round(sec)))
    if s < 60:
        return f"{s}s"
    m, rem = divmod(s, 60)
    if m < 60:
        return f"{m}m {rem:02d}s"
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m"


def _wave_num(wave: str) -> float:
    m = re.search(r"(\d+(?:\.\d+)?)", wave or "")
    return float(m.group(1)) if m else 0.5


def _style_timeline_msg(raw: str) -> str:
    """Highlight @agent names and key verdicts safely after HTML escaping."""
    escaped = _esc(raw)
    escaped = re.sub(r"(@[A-Za-z0-9_.-]+)", r'<span class="tl-agent">\1</span>', escaped)
    escaped = re.sub(r"\b(SHIP)\b", r'<span class="tl-pill tl-ok">\1</span>', escaped)
    escaped = re.sub(r"\b(HOLD|STALLED|FAILED|BLOCKED)\b", r'<span class="tl-pill tl-err">\1</span>', escaped)
    return escaped


def _timeline_dot_class(raw: str) -> str:
    up = raw.upper()
    if any(k in up for k in ("HOLD", "STALLED", "FAILED", "BLOCKED")):
        return "dot-err"
    if any(k in up for k in ("SHIP", "-> DONE", "SWARM CLOSED")):
        return "dot-ok"
    if any(k in up for k in ("REWORK", "FALLBACK", "RETRY")):
        return "dot-warn"
    return "dot-info"


def _render_agent_card(ag_name: str, ag: dict[str, Any], stalled_map: dict[str, dict[str, Any]], now_ts: float) -> str:
    role = str(ag.get("role", "worker")).lower()
    state = str(ag.get("state", "queued")).lower()
    st_label, st_cls, st_icon = _STATE_STYLE.get(state, (state.upper(), "st-muted", "•"))
    role_cls = _ROLE_STYLE.get(role, "role-worker")

    started = float(ag.get("started_epoch", now_ts))
    updated = float(ag.get("updated_epoch", now_ts))
    elapsed = _fmt_dur((now_ts - started) if state == "running" else (updated - started))
    retries = f"{int(ag.get('retry_count', 0))}/{int(ag.get('max_retries', 1))}"
    conv_id = str(ag.get("conversation_id", "")).strip()
    artifact = str(ag.get("artifact", "")).strip()
    note = str(ag.get("note", "")).strip()
    owned = [str(f) for f in (ag.get("owned_files") or []) if str(f).strip()]

    meta_bits = [
        f'<span class="meta-chip">Retries <strong>{_esc(retries)}</strong></span>',
        f'<span class="meta-chip">Duration <strong>{_esc(elapsed)}</strong></span>',
    ]
    if conv_id:
        meta_bits.append(f'<span class="meta-chip mono">conv:{_esc(conv_id[:12])}</span>')
    if artifact:
        meta_bits.append(f'<span class="meta-chip mono chip-art">{_esc(artifact)}</span>')

    owned_html = ""
    if owned:
        chips = "".join(f'<span class="file-chip">{_esc(f)}</span>' for f in owned[:8])
        if len(owned) > 8:
            chips += f'<span class="file-chip file-more">+{len(owned) - 8} more</span>'
        owned_html = f'<div class="owned-row"><span class="row-lbl">Owned</span><div class="file-chips">{chips}</div></div>'

    stall_html = ""
    if ag_name in stalled_map:
        st_info = stalled_map[ag_name]
        stall_html = (
            f'<div class="stall-inline">Idle <strong>{_esc(st_info.get("idle_sec", 0))}s</strong> · '
            f'Recommended: <code>{_esc(st_info.get("recommended_action", "fallback_local_lead"))}</code></div>'
        )

    note_html = f'<div class="ag-note">{_esc(note)}</div>' if note else ""
    return (
        f'<div class="ag-card {st_cls}-border">'
        f'  <div class="ag-head">'
        f'    <div class="ag-id"><span class="ag-name">{_esc(ag_name)}</span>'
        f'      <span class="role-badge {role_cls}">{_esc(role)}</span></div>'
        f'    <span class="state-pill {st_cls}">{st_icon} {_esc(st_label)}</span>'
        f'  </div>'
        f'  <div class="ag-meta">{"".join(meta_bits)}</div>'
        f'  {owned_html}{stall_html}{note_html}'
        f'</div>'
    )


def format_inline_agents(
    items: list[tuple[str, dict[str, Any]]],
    stalled_map: dict[str, dict[str, Any]],
    limit: int = 4,
) -> str:
    """Compact inline `@agent(state)` list for flat top-level Overview progress lines."""
    if not items:
        return ""
    parts: list[str] = []
    for ag_name, ag in items[:limit]:
        st = str(ag.get("state", "queued")).lower()
        tag = "STALLED!" if ag_name in stalled_map else ("FALLBACK" if st == "fallback_local" else st)
        parts.append(f"{ag_name}({tag})")
    if len(items) > limit:
        parts.append(f"+{len(items) - limit}")
    return ", ".join(parts)


def build_overview_steps(
    data: dict[str, Any],
    stalled_map: dict[str, dict[str, Any]],
) -> list[dict[str, str]]:
    """Return flat 1-level per-agent steps so every @agent shows directly in Gemini.app Overview -> Progress."""
    status = str(data.get("status", "active")).lower()
    w_num = _wave_num(str(data.get("wave", "Wave 0.5")))
    closed = status == "closed"
    agents: dict[str, dict[str, Any]] = data.get("agents", {}) or {}

    def _wave_st(target: float) -> str:
        if closed or w_num > target:
            return "done"
        return "in_progress" if abs(w_num - target) < 0.01 else "pending"

    def _agent_st(ag_name: str, st: str) -> tuple[str, str]:
        if ag_name in stalled_map:
            rec = stalled_map[ag_name].get("recommended_action", "fallback_local_lead")
            return "pending", f"STALLED -> {rec}"
        if st == "done":
            return "done", "done"
        if st == "fallback_local":
            return "in_progress", "FALLBACK_LOCAL"
        if st in ("running", "rework"):
            return "in_progress", st
        if st in ("abandoned", "blocked", "failed"):
            return "pending", st.upper()
        return "pending", st

    planners = [(k, v) for k, v in sorted(agents.items()) if v.get("role") == "planner"]
    workers = [(k, v) for k, v in sorted(agents.items()) if v.get("role") in ("worker", "monitor")]
    redteam = [(k, v) for k, v in sorted(agents.items()) if v.get("role") in ("tester", "reviewer")]

    v_round = int(data.get("verify_round", 0))
    v_verdict = str(data.get("verdict", "")).strip().lower()
    v_mf = int(data.get("must_fix_count", 0))
    v_badge = ""
    if v_round > 0 or v_verdict in ("hold", "ship"):
        vt = v_verdict.upper() if v_verdict else "RUNNING"
        mf_s = f" {v_mf} Must fix" if v_verdict == "hold" and v_mf > 0 else ""
        v_badge = f"R{max(1, v_round)}:{vt}{mf_s}"

    steps: list[dict[str, str]] = [
        {"wave": "Wave 0.5", "status": _wave_st(0.5), "label": "W0.5 @lead Contract & Snapshot"},
    ]
    for ag_name, ag in planners:
        st_k, st_lbl = _agent_st(ag_name, str(ag.get("state", "queued")).lower())
        steps.append({"wave": "Wave 0.5", "agent": ag_name, "status": st_k, "label": f"W0.5 {ag_name} {st_lbl}"})

    if workers:
        for ag_name, ag in workers:
            st_k, st_lbl = _agent_st(ag_name, str(ag.get("state", "queued")).lower())
            steps.append({"wave": "Wave 1", "agent": ag_name, "status": st_k, "label": f"W1 {ag_name} {st_lbl}"})
    else:
        steps.append({"wave": "Wave 1", "status": _wave_st(1.0), "label": "W1 @worker-* Pending"})

    steps.append({"wave": "Wave 2", "status": _wave_st(2.0), "label": "W2 @lead Merge & Local Gates"})

    if redteam:
        for ag_name, ag in redteam:
            st_k, st_lbl = _agent_st(ag_name, str(ag.get("state", "queued")).lower())
            if ag.get("role") == "reviewer" and v_badge:
                st_lbl = v_badge
                if v_verdict == "hold":
                    st_k = "in_progress"
                elif v_verdict == "ship":
                    st_k = "done"
            steps.append({"wave": "Wave 3", "agent": ag_name, "status": st_k, "label": f"W3 {ag_name} {st_lbl}"})
    else:
        tail = f" {v_badge}" if v_badge else " Pending"
        steps.append({"wave": "Wave 3", "status": _wave_st(3.0), "label": f"W3 @tester + @reviewer{tail}"})

    return steps


def render_swarm_board_html(
    data: dict[str, Any],
    stalled_agents: list[dict[str, Any]],
    title: str,
    now_epoch: float | None = None,
) -> str:
    """Build a crisp, self-contained, zero-JS HTML dashboard for `BOARD.html`."""
    now_ts = float(now_epoch) if now_epoch is not None else time.time()
    goal = str(data.get("goal", "Multi-Role Cloud VM Swarm"))
    status = str(data.get("status", "active")).lower()
    wave = str(data.get("wave", "Wave 0.5"))
    w_num = _wave_num(wave)
    closed = status == "closed"

    agents: dict[str, dict[str, Any]] = data.get("agents", {}) or {}
    stalled_map = {str(s.get("agent", "")): s for s in stalled_agents}
    total_cnt = len(agents)
    done_cnt = sum(1 for v in agents.values() if v.get("state") == "done")
    running_cnt = sum(1 for v in agents.values() if v.get("state") in ("running", "rework"))
    stalled_cnt = len(stalled_agents)
    pct = int(round((done_cnt / total_cnt) * 100)) if total_cnt else (100 if closed else 0)

    v_round = int(data.get("verify_round", 0))
    v_verdict = str(data.get("verdict", "")).strip().lower()
    v_mf = int(data.get("must_fix_count", 0))

    created = float(data.get("created_epoch", now_ts))
    last_ep = max([created] + [float(v.get("updated_epoch", created)) for v in agents.values()])
    elapsed_str = _fmt_dur((now_ts - created) if not closed else (last_ep - created))
    updated_clock = time.strftime("%H:%M:%S", time.localtime(now_ts))

    # Top-level status badge
    if stalled_cnt > 0:
        hdr_cls, hdr_lbl = "st-err", f"⚠ {stalled_cnt} STALLED"
    elif v_verdict == "hold" and not closed:
        hdr_cls, hdr_lbl = "st-err", f"⏸ HOLD · {v_mf} Must fix"
    elif closed:
        hdr_cls, hdr_lbl = "st-done", "✓ CLOSED"
    else:
        hdr_cls, hdr_lbl = "st-run", f"● ACTIVE · {wave}"

    # Verifier gate badge
    if v_verdict == "ship":
        ver_cls, ver_txt, ver_kpi = "st-done", f"✓ Round {max(1, v_round)} · SHIP", f"R{max(1, v_round)} · SHIP"
    elif v_verdict == "hold":
        ver_cls, ver_txt, ver_kpi = "st-err", f"✕ Round {max(1, v_round)} · HOLD ({v_mf} Must fix)", f"R{max(1, v_round)} · HOLD ({v_mf})"
    elif v_round > 0:
        ver_cls, ver_txt, ver_kpi = "st-run", f"● Round {v_round} · Verifying", f"R{v_round} · Running"
    else:
        ver_cls, ver_txt, ver_kpi = "st-muted", "○ Verifier Pending", "Pending"

    # 4-Wave pipeline stepper
    w1_agents = [(k, v) for k, v in sorted(agents.items()) if v.get("role") in ("worker", "planner", "monitor")]
    w3_agents = [(k, v) for k, v in sorted(agents.items()) if v.get("role") in ("tester", "reviewer")]

    def _step_state(target: float, alert: bool = False) -> tuple[str, str]:
        if alert and not closed:
            return "step-err", "!"
        if closed or w_num > target:
            return "step-done", "✓"
        if abs(w_num - target) < 0.01:
            return "step-active", "●"
        return "step-todo", "○"

    w1_done = sum(1 for _, v in w1_agents if v.get("state") == "done")
    w3_done = sum(1 for _, v in w3_agents if v.get("state") == "done")
    w1_sub = f"{w1_done}/{len(w1_agents)} done" if w1_agents else "@worker-*"
    w3_sub = f"{w3_done}/{len(w3_agents)} done · {ver_kpi}" if w3_agents else "@tester + @reviewer"

    steps_spec = [
        ("Wave 0.5", "Contract Freeze & Snapshot", "@lead / @planner", *_step_state(0.5)),
        ("Wave 1", "Parallel Cloud Workers", w1_sub, *_step_state(1.0, alert=stalled_cnt > 0)),
        ("Wave 2", "Owned-Files Merge & Wiring", "@lead Local Mac", *_step_state(2.0)),
        ("Wave 3", "Dual Red-Team & Delta Verify", w3_sub, *_step_state(3.0, alert=v_verdict == "hold")),
    ]
    stepper_html = "".join(
        f'<div class="step {cls}">'
        f'  <div class="step-top"><span class="step-ico">{ico}</span><span class="step-tag">{_esc(tag)}</span></div>'
        f'  <div class="step-name">{_esc(name)}</div>'
        f'  <div class="step-sub">{_esc(sub)}</div>'
        f'</div>'
        for tag, name, sub, cls, ico in steps_spec
    )

    # Watchdog stall banner
    stall_banner = ""
    if stalled_agents:
        rows = "".join(
            f'<li><code>{_esc(s.get("agent"))}</code> ({_esc(s.get("role"))}) — idle <strong>{_esc(s.get("idle_sec"))}s</strong>, '
            f'retries <code>{_esc(s.get("retry_count"))}/{_esc(s.get("max_retries"))}</code> → '
            f'recommended: <code>{_esc(s.get("recommended_action"))}</code></li>'
            for s in stalled_agents
        )
        stall_banner = (
            '<section class="alert-banner">'
            '  <div class="alert-title">⚠ Watchdog Stall Alerts (Anti-Deadlock Circuit Breaker)</div>'
            f'  <ul>{rows}</ul>'
            '</section>'
        )

    # Grouped Agent cards
    def _group_section(sec_title: str, badge: str, items: list[tuple[str, dict[str, Any]]], empty_msg: str) -> str:
        if not items:
            body = f'<div class="empty-box">{_esc(empty_msg)}</div>'
        else:
            body = '<div class="ag-grid">' + "".join(
                _render_agent_card(k, v, stalled_map, now_ts) for k, v in items
            ) + '</div>'
        return (
            '<section class="panel">'
            f'  <div class="panel-hdr"><h2>{_esc(sec_title)}</h2><span class="cnt-pill">{_esc(badge)}</span></div>'
            f'  {body}'
            '</section>'
        )

    other_agents = [
        (k, v) for k, v in sorted(agents.items())
        if v.get("role") not in ("worker", "planner", "monitor", "tester", "reviewer")
    ]
    exec_section = _group_section(
        "Wave 0.5 / Wave 1 — Execution & Planning Agents",
        f"{w1_done}/{len(w1_agents)} done",
        w1_agents + other_agents,
        "No workers dispatched yet — waiting for Wave 0.5 contract freeze & snapshot.",
    )
    verify_section = _group_section(
        "Wave 3 — Mandatory Dual Red-Team & Verifier Gate",
        f"{w3_done}/{len(w3_agents)} done · {ver_kpi}",
        w3_agents,
        "Wave 3 Red-Team (@tester + @reviewer) runs automatically after Wave 2 merge.",
    )

    # Chronological timeline
    tl_items: list[str] = []
    for ev in data.get("timeline") or []:
        m = re.match(r"^\[([0-9:]+)\]\s*(.*)$", str(ev))
        ts_str, body_str = (m.group(1), m.group(2)) if m else ("--:--:--", str(ev))
        dot_cls = _timeline_dot_class(body_str)
        tl_items.append(
            f'<li class="tl-item">'
            f'  <span class="tl-dot {dot_cls}"></span>'
            f'  <span class="tl-time">{_esc(ts_str)}</span>'
            f'  <span class="tl-msg">{_style_timeline_msg(body_str)}</span>'
            f'</li>'
        )
    timeline_html = (
        '<section class="panel">'
        f'  <div class="panel-hdr"><h2>Milestone Timeline</h2><span class="cnt-pill">{len(tl_items)} events</span></div>'
        f'  <ul class="timeline">{"".join(tl_items)}</ul>'
        '</section>'
    )

    watchdog_kpi_cls = "kpi-err" if stalled_cnt > 0 else "kpi-ok"
    ver_kpi_cls = "kpi-ok" if v_verdict == "ship" else ("kpi-err" if v_verdict == "hold" else "")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{_esc(title)}</title>
<style>
:root {{
  --bg:#f8fafc; --surface:#ffffff; --sub:#f1f5f9; --border:#e2e8f0;
  --ink:#0f172a; --ink2:#334155; --muted:#64748b;
  --blue:#2563eb; --blue-bg:#eff6ff; --blue-bd:#bfdbfe;
  --green:#15803d; --green-bg:#f0fdf4; --green-bd:#bbf7d0;
  --red:#b91c1c; --red-bg:#fef2f2; --red-bd:#fecaca;
  --amber:#b45309; --amber-bg:#fffbeb; --amber-bd:#fde68a;
  --purple:#6d28d9; --purple-bg:#f5f3ff;
  --teal:#0f766e; --teal-bg:#f0fdfa;
  --mono:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg:#0b1120; --surface:#111827; --sub:#1e293b; --border:#273449;
    --ink:#f8fafc; --ink2:#cbd5e1; --muted:#94a3b8;
    --blue:#60a5fa; --blue-bg:#172554; --blue-bd:#1d4ed8;
    --green:#4ade80; --green-bg:#052e16; --green-bd:#166534;
    --red:#f87171; --red-bg:#450a0a; --red-bd:#991b1b;
    --amber:#fbbf24; --amber-bg:#451a03; --amber-bd:#92400e;
    --purple:#c4b5fd; --purple-bg:#2e1065;
    --teal:#5eead4; --teal-bg:#042f2e;
  }}
}}
*,*::before,*::after{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei","Segoe UI",sans-serif;font-size:14px;line-height:1.55;-webkit-font-smoothing:antialiased}}
.wrap{{max-width:1120px;margin:0 auto;padding:20px clamp(14px,3vw,28px) 48px;display:flex;flex-direction:column;gap:16px}}
.hdr{{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:18px 22px;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:14px}}
.hdr-left{{min-width:0;flex:1 1 320px}}
.eyebrow{{display:flex;align-items:center;gap:8px;font-size:11px;font-weight:700;letter-spacing:.06em;color:var(--muted);text-transform:uppercase;margin-bottom:6px}}
h1{{margin:0;font-size:clamp(18px,2.4vw,23px);line-height:1.25;font-weight:700;word-break:break-word}}
.hdr-right{{display:flex;flex-wrap:wrap;align-items:center;gap:8px}}
.clock{{font-family:var(--mono);font-size:11.5px;color:var(--muted);padding:4px 9px;background:var(--sub);border-radius:6px}}
.state-pill,.ver-pill{{display:inline-flex;align-items:center;gap:5px;font-size:12px;font-weight:700;padding:4px 11px;border-radius:999px;border:1px solid transparent;white-space:nowrap}}
.st-done{{background:var(--green-bg);color:var(--green);border-color:var(--green-bd)}}
.st-run{{background:var(--blue-bg);color:var(--blue);border-color:var(--blue-bd)}}
.st-warn{{background:var(--amber-bg);color:var(--amber);border-color:var(--amber-bd)}}
.st-err{{background:var(--red-bg);color:var(--red);border-color:var(--red-bd)}}
.st-muted{{background:var(--sub);color:var(--muted);border-color:var(--border)}}
.stepper{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}}
.step{{background:var(--surface);border:1px solid var(--border);border-top:3px solid var(--border);border-radius:11px;padding:12px 14px}}
.step-done{{border-top-color:var(--green)}}
.step-active{{border-top-color:var(--blue);background:var(--blue-bg)}}
.step-err{{border-top-color:var(--red);background:var(--red-bg)}}
.step-top{{display:flex;align-items:center;gap:6px;margin-bottom:4px}}
.step-ico{{width:19px;height:19px;border-radius:999px;display:inline-flex;align-items:center;justify-content:center;font-size:11px;font-weight:700;background:var(--sub);color:var(--muted)}}
.step-done .step-ico{{background:var(--green-bg);color:var(--green)}}
.step-active .step-ico{{background:var(--blue);color:#fff}}
.step-err .step-ico{{background:var(--red);color:#fff}}
.step-tag{{font-size:11.5px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.03em}}
.step-name{{font-size:13.5px;font-weight:700;color:var(--ink)}}
.step-sub{{font-size:12px;color:var(--muted);margin-top:2px;font-family:var(--mono)}}
.kpis{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}}
.kpi{{background:var(--surface);border:1px solid var(--border);border-radius:11px;padding:12px 15px}}
.kpi-lbl{{font-size:11.5px;color:var(--muted);font-weight:600;margin-bottom:4px}}
.kpi-val{{font-size:20px;font-weight:800;letter-spacing:-.02em;font-family:var(--mono)}}
.kpi-sub{{font-size:11.5px;color:var(--muted);margin-top:3px}}
.kpi-ok .kpi-val{{color:var(--green)}}
.kpi-err .kpi-val{{color:var(--red)}}
.bar{{height:5px;background:var(--sub);border-radius:99px;overflow:hidden;margin-top:7px}}
.bar > span{{display:block;height:100%;background:var(--green);border-radius:99px}}
.alert-banner{{background:var(--red-bg);border:1px solid var(--red-bd);border-left:4px solid var(--red);border-radius:11px;padding:12px 16px;color:var(--red)}}
.alert-title{{font-weight:700;margin-bottom:6px}}
.alert-banner ul{{margin:0;padding-left:18px}}
.alert-banner code{{background:var(--surface);padding:1px 5px;border-radius:4px;font-family:var(--mono);font-size:12px}}
.panel{{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:16px 18px}}
.panel-hdr{{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid var(--border)}}
.panel-hdr h2{{margin:0;font-size:14.5px;font-weight:700}}
.cnt-pill{{font-family:var(--mono);font-size:11.5px;color:var(--muted);background:var(--sub);padding:2px 9px;border-radius:999px}}
.ag-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:12px}}
.ag-card{{background:var(--bg);border:1px solid var(--border);border-left:3.5px solid var(--border);border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:8px}}
.st-done-border{{border-left-color:var(--green)}}
.st-run-border{{border-left-color:var(--blue)}}
.st-warn-border{{border-left-color:var(--amber)}}
.st-err-border{{border-left-color:var(--red)}}
.ag-head{{display:flex;align-items:center;justify-content:space-between;gap:8px}}
.ag-id{{display:flex;align-items:center;gap:7px;min-width:0}}
.ag-name{{font-family:var(--mono);font-size:14.5px;font-weight:800;color:var(--ink);overflow:hidden;text-overflow:ellipsis}}
.role-badge{{font-size:10.5px;font-weight:700;text-transform:uppercase;padding:1.5px 7px;border-radius:5px;letter-spacing:.03em}}
.role-worker{{background:var(--blue-bg);color:var(--blue)}}
.role-tester{{background:var(--purple-bg);color:var(--purple)}}
.role-reviewer{{background:var(--teal-bg);color:var(--teal)}}
.role-planner,.role-lead{{background:var(--sub);color:var(--ink2)}}
.ag-meta{{display:flex;flex-wrap:wrap;gap:6px}}
.meta-chip{{font-size:11.5px;color:var(--muted);background:var(--surface);border:1px solid var(--border);padding:2px 7px;border-radius:5px}}
.mono{{font-family:var(--mono)}}
.chip-art{{color:var(--blue);border-color:var(--blue-bd);background:var(--blue-bg)}}
.owned-row{{display:flex;align-items:flex-start;gap:6px}}
.row-lbl{{font-size:11px;font-weight:700;color:var(--muted);text-transform:uppercase;padding-top:3px;flex-shrink:0}}
.file-chips{{display:flex;flex-wrap:wrap;gap:4px}}
.file-chip{{font-family:var(--mono);font-size:11px;background:var(--surface);border:1px solid var(--border);padding:1.5px 6px;border-radius:4px;color:var(--ink2)}}
.file-more{{color:var(--muted)}}
.stall-inline{{font-size:12px;color:var(--red);background:var(--red-bg);border:1px solid var(--red-bd);border-radius:6px;padding:5px 8px}}
.stall-inline code{{font-family:var(--mono);font-size:11.5px}}
.ag-note{{font-size:13px;color:var(--ink2);line-height:1.5}}
.empty-box{{font-size:13px;color:var(--muted);padding:14px;background:var(--sub);border-radius:8px;text-align:center}}
.timeline{{list-style:none;margin:0;padding:2px 0 0 8px;display:flex;flex-direction:column;gap:9px;border-left:2px solid var(--border)}}
.tl-item{{display:flex;align-items:baseline;gap:10px;position:relative;padding-left:10px}}
.tl-dot{{position:absolute;left:-14px;top:6px;width:9px;height:9px;border-radius:999px;border:2px solid var(--surface);background:var(--blue)}}
.dot-ok{{background:var(--green)}}
.dot-err{{background:var(--red)}}
.dot-warn{{background:var(--amber)}}
.tl-time{{font-family:var(--mono);font-size:11.5px;color:var(--muted);background:var(--sub);padding:1px 6px;border-radius:4px;flex-shrink:0}}
.tl-msg{{font-size:13px;color:var(--ink2);word-break:break-word}}
.tl-agent{{font-family:var(--mono);font-weight:700;color:var(--blue);background:var(--blue-bg);padding:0 5px;border-radius:4px}}
.tl-pill{{font-family:var(--mono);font-size:11px;font-weight:800;padding:1px 6px;border-radius:4px}}
.tl-ok{{background:var(--green-bg);color:var(--green)}}
.tl-err{{background:var(--red-bg);color:var(--red)}}
@media (max-width:780px){{.stepper,.kpis{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
@media (max-width:480px){{.stepper,.kpis{{grid-template-columns:1fr}}}}
</style>
</head>
<body>
<div class="wrap">
  <header class="hdr">
    <div class="hdr-left">
      <div class="eyebrow"><span>Swarm Overview Pane</span><span class="state-pill {hdr_cls}">{_esc(hdr_lbl)}</span></div>
      <h1>{_esc(goal)}</h1>
    </div>
    <div class="hdr-right">
      <span class="ver-pill {ver_cls}">{_esc(ver_txt)}</span>
      <span class="clock">Updated {_esc(updated_clock)}</span>
    </div>
  </header>

  <section class="stepper">{stepper_html}</section>

  <section class="kpis">
    <div class="kpi">
      <div class="kpi-lbl">Agents Completed</div>
      <div class="kpi-val">{done_cnt} / {total_cnt}</div>
      <div class="bar"><span style="width:{pct}%"></span></div>
    </div>
    <div class="kpi {watchdog_kpi_cls}">
      <div class="kpi-lbl">Watchdog &amp; Active</div>
      <div class="kpi-val">{stalled_cnt} Stalled</div>
      <div class="kpi-sub">{running_cnt} running now</div>
    </div>
    <div class="kpi {ver_kpi_cls}">
      <div class="kpi-lbl">Verifier Gate</div>
      <div class="kpi-val">{_esc(ver_kpi)}</div>
      <div class="kpi-sub">{'Ship Gate Passed' if v_verdict == 'ship' else ('Must fix > 0 (Close Blocked)' if v_verdict == 'hold' else 'Awaiting Wave 3')}</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">Elapsed Duration</div>
      <div class="kpi-val">{_esc(elapsed_str)}</div>
      <div class="kpi-sub">Current: {_esc(wave)}</div>
    </div>
  </section>

  {stall_banner}
  {exec_section}
  {verify_section}
  {timeline_html}
</div>
</body>
</html>
"""
