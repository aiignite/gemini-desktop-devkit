#!/usr/bin/env python3
"""workflow_runner.py — Antigravity-style executable & storable workflow engine for gemini-workflow.

Pure Python stdlib (3.9+). Zero network access, zero popups.
Supports storing reusable `.agent/workflows/<name>.md` specs + companion scripts under
`.agent/workflows/scripts/`, deterministic `auto_swarm` evaluation, and offline stage execution.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys
from typing import Any


WORKFLOWS_REL = pathlib.Path(".agent/workflows")
SCRIPTS_REL = WORKFLOWS_REL / "scripts"


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        return {}, text
    meta: dict[str, Any] = {}
    for raw in m.group(1).splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip().strip("'\"")
        if v.lower() in {"true", "false"}:
            meta[k] = v.lower() == "true"
        elif v.isdigit():
            meta[k] = int(v)
        elif v.startswith("[") and v.endswith("]"):
            meta[k] = [x.strip().strip("'\"") for x in v[1:-1].split(",") if x.strip()]
        else:
            meta[k] = v
    return meta, m.group(2)


def _parse_stages(body: str) -> list[dict[str, Any]]:
    stages: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in body.splitlines():
        sm = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\.\s+\*\*([^*]+)\*\*(.*)$", raw)
        if sm:
            if current is not None:
                stages.append(current)
            current = {
                "id": sm.group(1).strip(),
                "title": sm.group(2).strip(),
                "meta": sm.group(3).strip(),
                "run": [],
                "gates": [],
                "notes": [],
            }
            continue
        if current is None:
            continue
        stripped = raw.strip()
        if not stripped:
            continue
        rm = re.match(r"^[-*]\s+run:\s*`([^`]+)`", stripped, re.I)
        if rm:
            current["run"].append(rm.group(1).strip())
            continue
        gm = re.match(r"^[-*]\s+gate:\s*`([^`]+)`", stripped, re.I)
        if gm:
            current["gates"].append(gm.group(1).strip())
            continue
        if stripped.startswith(("-", "*")):
            current["notes"].append(stripped.lstrip("-* ").strip())
    if current is not None:
        stages.append(current)
    return stages


def evaluate_auto_swarm(
    files: list[str],
    volumes: int = 1,
    strict_high_risk: bool = False,
    multi_agent: bool = False,
    workflow_auto_swarm: bool = False,
) -> tuple[bool, list[str]]:
    """Evaluate quantitative auto-swarm trigger conditions with anti-bloat floor."""
    reasons: list[str] = []
    if multi_agent:
        reasons.append("explicit_multi_agent_requested")
    if workflow_auto_swarm:
        reasons.append("workflow_frontmatter_auto_swarm_true")
    if volumes >= 2:
        reasons.append(f"multi_volume_suite (volumes={volumes} >= 2)")
    if len(files) > 15:
        reasons.append(f"file_count_exceeds_single_agent_cap ({len(files)} > 15)")
    # Estimate disjoint top-level stack tiers (e.g. backend, frontend, agent, packages)
    # rather than subdirectory layers (backend/app/{models,services,routers}) to avoid false swarm escalation.
    tiers: set[str] = set()
    for f in files:
        parts = [p for p in f.replace("\\", "/").split("/") if p]
        if parts:
            tiers.add(parts[0])
    if len(tiers) >= 3 and len(files) >= 6:
        reasons.append(f"disjoint_tier_fanout (tiers={sorted(tiers)} >= 3)")
    if strict_high_risk:
        reasons.append("strict_high_risk_isolation")
    return bool(reasons), reasons


def cmd_list(repo: pathlib.Path) -> dict[str, Any]:
    wf_dir = repo / WORKFLOWS_REL
    sc_dir = repo / SCRIPTS_REL
    workflows: list[dict[str, Any]] = []
    if wf_dir.is_dir():
        for p in sorted(wf_dir.glob("*.md")):
            meta, body = _parse_frontmatter(p.read_text("utf-8", errors="replace"))
            stages = _parse_stages(body)
            workflows.append({
                "name": str(meta.get("name") or p.stem),
                "path": str(p.relative_to(repo)),
                "description": str(meta.get("description") or ""),
                "auto_swarm": bool(meta.get("auto_swarm", False)),
                "max_files_per_volume": int(meta.get("max_files_per_volume", 20)),
                "stage_count": len(stages),
                "scripts": meta.get("scripts") or [],
            })
    scripts = (
        [str(p.relative_to(repo)) for p in sorted(sc_dir.glob("*")) if p.is_file()]
        if sc_dir.is_dir()
        else []
    )
    return {"ok": True, "repo": str(repo), "workflows": workflows, "scripts": scripts}


def cmd_save(
    repo: pathlib.Path,
    name: str,
    description: str,
    auto_swarm: bool,
    max_files: int,
    stages_spec: list[str],
    script_files: list[str],
) -> dict[str, Any]:
    slug = re.sub(r"[^a-z0-9-]+", "-", name.strip().lower()).strip("-")
    if not slug:
        raise SystemExit("Workflow name must contain alphanumeric characters.")
    wf_dir = repo / WORKFLOWS_REL
    sc_dir = repo / SCRIPTS_REL
    wf_dir.mkdir(parents=True, exist_ok=True)
    saved_scripts: list[str] = []
    for sf in script_files:
        sp = pathlib.Path(sf).expanduser().resolve()
        if not sp.is_file():
            raise SystemExit(f"Script file not found: {sf}")
        sc_dir.mkdir(parents=True, exist_ok=True)
        dest = sc_dir / sp.name
        shutil.copyfile(sp, dest)
        saved_scripts.append(str(dest.relative_to(repo)))

    lines = [
        "---",
        f"name: {slug}",
        f"description: {description}",
        f"auto_swarm: {'true' if auto_swarm else 'false'}",
        f"max_files_per_volume: {max_files}",
    ]
    if saved_scripts:
        lines.append("scripts: [" + ", ".join(saved_scripts) + "]")
    lines.extend(["---", f"# {slug}", "", "## Stages"])
    if stages_spec:
        for idx, raw in enumerate(stages_spec, 1):
            # Format: "Title|run_cmd|gate_cmd"
            parts = [p.strip() for p in raw.split("|")]
            title = parts[0] or f"Stage {idx}"
            run_cmd = parts[1] if len(parts) > 1 else ""
            gate_cmd = parts[2] if len(parts) > 2 else ""
            lines.append(f"{idx}. **{title}**:")
            if run_cmd:
                lines.append(f"   - run: `{run_cmd}`")
            if gate_cmd:
                lines.append(f"   - gate: `{gate_cmd}`")
    else:
        lines.extend([
            "1. **Plan & Preflight** (`gemini-plan`, `gemini-workspace`):",
            "   - Run `design_preflight.py` and `freeze_signatures.py`.",
            "2. **Implement & Verify** (`gemini-code` / `gemini-swarm`):",
            "   - gate: `python3 ${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}/skills/gemini-workspace/scripts/verify_seams_and_gates.py --repo .`",
        ])

    out_p = wf_dir / f"{slug}.md"
    out_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {
        "ok": True,
        "workflow": str(out_p.relative_to(repo)),
        "scripts": saved_scripts,
    }


def cmd_plan(
    repo: pathlib.Path,
    name: str,
    files: list[str],
    volumes: int,
    strict_high_risk: bool,
    multi_agent: bool,
) -> dict[str, Any]:
    wf_p = repo / WORKFLOWS_REL / f"{name}.md"
    if not wf_p.is_file():
        raise SystemExit(f"Workflow not found: {wf_p}")
    meta, body = _parse_frontmatter(wf_p.read_text("utf-8", errors="replace"))
    stages = _parse_stages(body)
    invoke_swarm, reasons = evaluate_auto_swarm(
        files=files,
        volumes=volumes,
        strict_high_risk=strict_high_risk,
        multi_agent=multi_agent,
        workflow_auto_swarm=bool(meta.get("auto_swarm", False)),
    )
    return {
        "ok": True,
        "name": str(meta.get("name") or name),
        "path": str(wf_p.relative_to(repo)),
        "invoke_swarm": invoke_swarm,
        "swarm_reasons": reasons,
        "recommended_execution_skill": "gemini-swarm" if invoke_swarm else "gemini-code",
        "stages": stages,
        "scripts": meta.get("scripts") or [],
    }


def cmd_run_stage(
    repo: pathlib.Path,
    name: str,
    stage_id: str,
    dry_run: bool = False,
    timeout: int = 60,
) -> dict[str, Any]:
    wf_p = repo / WORKFLOWS_REL / f"{name}.md"
    if not wf_p.is_file():
        raise SystemExit(f"Workflow not found: {wf_p}")
    _meta, body = _parse_frontmatter(wf_p.read_text("utf-8", errors="replace"))
    stages = _parse_stages(body)
    target = next((s for s in stages if s["id"] == stage_id), None)
    if target is None:
        raise SystemExit(f"Stage '{stage_id}' not found in {wf_p.name}")

    results: list[dict[str, Any]] = []
    all_ok = True
    for kind, cmds in (("run", target["run"]), ("gate", target["gates"])):
        for cmd in cmds:
            if dry_run:
                results.append({"kind": kind, "cmd": cmd, "returncode": 0, "dry_run": True})
                continue
            r = subprocess.run(cmd, shell=True, cwd=repo, capture_output=True, text=True, check=False, timeout=timeout)
            results.append({
                "kind": kind,
                "cmd": cmd,
                "returncode": r.returncode,
                "stdout": (r.stdout or "").strip()[:2000],
                "stderr": (r.stderr or "").strip()[:2000],
            })
            if r.returncode != 0:
                all_ok = False
                break
        if not all_ok:
            break
    return {
        "ok": all_ok,
        "workflow": name,
        "stage": target["id"],
        "title": target["title"],
        "steps": results,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Antigravity-style executable workflow runner for gemini-workflow.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="List saved .agent/workflows/*.md and companion scripts")
    p_list.add_argument("--repo", default=".")

    p_save = sub.add_parser("save", help="Save a reusable workflow and optional companion scripts")
    p_save.add_argument("--repo", default=".")
    p_save.add_argument("--name", required=True)
    p_save.add_argument("--description", default="Reusable project workflow")
    p_save.add_argument("--auto-swarm", action="store_true")
    p_save.add_argument("--max-files", type=int, default=20)
    p_save.add_argument("--stage", action="append", default=[], help="Stage spec: 'Title|run_cmd|gate_cmd'")
    p_save.add_argument("--script-file", action="append", default=[], help="Companion script to store in .agent/workflows/scripts/")

    p_plan = sub.add_parser("plan", help="Parse workflow stages and evaluate auto_swarm triggers")
    p_plan.add_argument("--repo", default=".")
    p_plan.add_argument("--name", required=True)
    p_plan.add_argument("--files", nargs="*", default=[])
    p_plan.add_argument("--volumes", type=int, default=1)
    p_plan.add_argument("--strict", action="store_true")
    p_plan.add_argument("--multi-agent", action="store_true")

    p_run = sub.add_parser("run-stage", help="Execute a stage's declared run/gate commands offline")
    p_run.add_argument("--repo", default=".")
    p_run.add_argument("--name", required=True)
    p_run.add_argument("--stage", required=True)
    p_run.add_argument("--dry-run", action="store_true")
    p_run.add_argument("--timeout", type=int, default=60)

    ns = ap.parse_args(argv)
    repo = pathlib.Path(ns.repo).resolve()

    if ns.cmd == "list":
        res = cmd_list(repo)
    elif ns.cmd == "save":
        res = cmd_save(repo, ns.name, ns.description, ns.auto_swarm, ns.max_files, ns.stage, ns.script_file)
    elif ns.cmd == "plan":
        res = cmd_plan(repo, ns.name, ns.files, ns.volumes, ns.strict, ns.multi_agent)
    else:
        res = cmd_run_stage(repo, ns.name, ns.stage, dry_run=ns.dry_run, timeout=ns.timeout)

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
