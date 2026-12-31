#!/usr/bin/env python3
"""
turbo_batch.py — Antigravity-Parity Batch Search, Parallel Checks & Persistent MCP Probe Wrappers.

Pure Python 3.9+ stdlib module powering `dev-turbo-mcp` v2.4.3 so Gemini.app runs
multi-query searches, compact parallel checks, single-turn plan preflight packs,
snapshots, and seam verification in-process without cold Python forks or `Checking command status` polls.
"""
from __future__ import annotations

import concurrent.futures
import contextlib
import fnmatch
import importlib.util
import io
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import types
from typing import Any

_SCRIPT_MOD_CACHE: dict[str, types.ModuleType] = {}
_INPROC_IO_LOCK = threading.Lock()


def _smart_truncate_output(text: str, cap: int = 3200) -> str:
    """Keep 35% head (first failure/traceback) + 65% tail (summary) on long failed outputs."""
    if len(text) <= cap:
        return text
    head_len = max(256, int(cap * 0.35))
    tail_len = max(256, cap - head_len - 48)
    omitted = len(text) - head_len - tail_len
    return f"{text[:head_len]}\n... [TRUNCATED {omitted} chars] ...\n{text[-tail_len:]}"

READONLY_GIT_SUBCMDS = frozenset({
    "status", "diff", "log", "show", "branch", "rev-parse", "ls-files", "grep", "tag", "describe",
})
DEFAULT_SKIP_DIRS = frozenset({
    ".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build",
    ".next", ".nuxt", "target", "coverage", ".pytest_cache", ".mypy_cache", ".ruff_cache",
})


def _find_rg_bin() -> str | None:
    found = shutil.which("rg")
    if found:
        return found
    for cand in ("/opt/homebrew/bin/rg", "/usr/local/bin/rg"):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def _run_one_query(repo: pathlib.Path, idx: int, q: dict[str, Any], rg_bin: str | None) -> tuple[int, str]:
    qtype = str(q.get("type", "text")).strip().lower()
    pattern = str(q.get("pattern", "")).strip()
    if not pattern:
        return idx, f"## Query {idx} [{qtype}] (error: empty pattern)"

    sub_path = str(q.get("path", "")).strip().lstrip("/")
    search_root = (repo / sub_path).resolve() if sub_path else repo.resolve()
    try:
        search_root.relative_to(repo.resolve())
    except ValueError:
        return idx, f"## Query {idx} [{qtype}] {pattern}\n(error: path escapes repo)"

    out_mode = str(q.get("output_mode", q.get("outputMode", "content"))).strip().lower()
    case_sensitive = bool(q.get("case_sensitive", q.get("caseSensitive", True)))
    glob_filter = str(q.get("glob", "")).strip()
    max_results = max(1, min(int(q.get("max_results", q.get("maxResults", 40))), 200))

    if qtype == "git":
        try:
            tokens = shlex.split(pattern)
        except ValueError as exc:
            return idx, f"## Query {idx} [git] {pattern}\n(error: {exc})"
        if not tokens or tokens[0] not in READONLY_GIT_SUBCMDS:
            return idx, f"## Query {idx} [git] {pattern}\n(error: read-only git subcommand required)"
        r = subprocess.run(
            ["git", "--no-pager", "-c", "core.quotepath=false", *tokens],
            cwd=str(search_root if search_root.is_dir() else repo),
            capture_output=True,
            text=True,
            timeout=15,
        )
        lines = (r.stdout or r.stderr or "(empty)").strip().splitlines()[:max_results]
        return idx, f"## Query {idx} [git] {pattern}\n" + "\n".join(lines)

    if qtype == "glob":
        matched: list[str] = []
        base_dir = search_root if search_root.is_dir() else repo
        if rg_bin:
            cmd = [rg_bin, "--files", "--color=never", "--glob", pattern]
            for ig in sorted(DEFAULT_SKIP_DIRS):
                cmd.extend(["--glob", f"!{ig}/**"])
            r = subprocess.run(cmd, cwd=str(base_dir), capture_output=True, text=True, timeout=15)
            repo_res = repo.resolve()
            for raw_ln in sorted(r.stdout.splitlines()):
                rel_s = raw_ln.strip()
                if not rel_s:
                    continue
                fp = (base_dir / rel_s).resolve()
                try:
                    matched.append(str(fp.relative_to(repo_res)).replace("\\", "/"))
                except ValueError:
                    continue
                if len(matched) >= max_results:
                    break
            body = "\n".join(matched) if matched else "(no matches)"
            return idx, f"## Query {idx} [glob] {pattern}\n{body}"
        for root, dirs, files in os.walk(base_dir):
            dirs[:] = sorted(d for d in dirs if d not in DEFAULT_SKIP_DIRS)
            for fname in sorted(files):
                fp = pathlib.Path(root) / fname
                rel = str(fp.relative_to(repo)).replace("\\", "/")
                rel_local = str(fp.relative_to(base_dir)).replace("\\", "/")
                if fnmatch.fnmatch(rel_local, pattern) or fnmatch.fnmatch(fname, pattern):
                    matched.append(rel)
                    if len(matched) >= max_results:
                        break
            if len(matched) >= max_results:
                break
        body = "\n".join(matched) if matched else "(no matches)"
        return idx, f"## Query {idx} [glob] {pattern}\n{body}"

    if qtype not in ("text", "regex"):
        return idx, f"## Query {idx} [{qtype}] {pattern}\n(error: unsupported type; use text|regex|glob|git)"

    if rg_bin:
        cmd = [rg_bin, "--no-heading", "--color=never"]
        if qtype == "text":
            cmd.append("--fixed-strings")
        if not case_sensitive:
            cmd.append("-i")
        if out_mode == "files_with_matches":
            cmd.append("-l")
        elif out_mode == "count":
            cmd.append("-c")
        else:
            cmd.extend(["-n", "--max-count", "20"])
        if glob_filter:
            cmd.extend(["--glob", glob_filter])
        for ig in sorted(DEFAULT_SKIP_DIRS):
            cmd.extend(["--glob", f"!{ig}/**"])
        cmd.extend(["--", pattern, str(search_root)])
        r = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True, timeout=15)
        raw_lines = [ln for ln in r.stdout.splitlines() if ln.strip()][:max_results]
        repo_prefix = str(repo.resolve()) + os.sep
        cleaned = [ln.removeprefix(repo_prefix).removeprefix("./")[:180] for ln in raw_lines]
        return idx, f"## Query {idx} [{qtype}] {pattern}\n" + ("\n".join(cleaned) if cleaned else "(no matches)")

    # Pure-Python fallback when ripgrep is absent
    flags = 0 if case_sensitive else re.IGNORECASE
    rx = re.compile(re.escape(pattern) if qtype == "text" else pattern, flags)
    hits: list[str] = []
    targets = [search_root] if search_root.is_file() else []
    if not targets:
        for root, dirs, files in os.walk(search_root):
            dirs[:] = sorted(d for d in dirs if d not in DEFAULT_SKIP_DIRS)
            for fname in sorted(files):
                if glob_filter and not fnmatch.fnmatch(fname, glob_filter):
                    continue
                targets.append(pathlib.Path(root) / fname)
    for fp in targets:
        try:
            if fp.stat().st_size > 1_500_000:
                continue
            txt = fp.read_text("utf-8", errors="ignore")
        except OSError:
            continue
        rel = str(fp.relative_to(repo)).replace("\\", "/")
        cnt = 0
        for lno, ln in enumerate(txt.splitlines(), 1):
            if rx.search(ln):
                cnt += 1
                if out_mode == "content":
                    hits.append(f"{rel}:{lno}: {ln.strip()[:140]}")
                    if len(hits) >= max_results:
                        break
        if cnt and out_mode == "files_with_matches":
            hits.append(rel)
        elif cnt and out_mode == "count":
            hits.append(f"{rel}:{cnt}")
        if len(hits) >= max_results:
            break
    return idx, f"## Query {idx} [{qtype}] {pattern}\n" + ("\n".join(hits) if hits else "(no matches)")


def run_batch_search(
    repo: pathlib.Path,
    queries: list[dict[str, Any]],
    max_chars: int = 24000,
) -> str:
    """Execute up to 20 independent text/regex/glob/read-only-git queries concurrently."""
    if not queries:
        return "(no queries provided)"
    capped = queries[:20]
    rg_bin = _find_rg_bin()
    max_w = min(6, len(capped))
    if max_w == 1:
        ordered = [_run_one_query(repo, 1, capped[0], rg_bin)]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_w) as ex:
            futs = [ex.submit(_run_one_query, repo, i, q, rg_bin) for i, q in enumerate(capped, 1)]
            ordered = sorted((f.result() for f in futs), key=lambda x: x[0])
    out = "\n\n".join(block for _, block in ordered)
    if len(out) > max_chars:
        return out[:max_chars] + f"\n\n... [TRUNCATED at {max_chars}/{len(out)} chars]"
    return out


def run_parallel_checks(
    repo: pathlib.Path,
    commands: list[dict[str, Any]],
    *,
    output_mode: str = "compact",
    concurrency: int = 4,
    timeout_sec: int = 60,
    max_chars: int = 16000,
) -> dict[str, Any]:
    """Run 1-12 independent non-interactive shell commands concurrently with compact PASS summaries."""
    if not commands:
        return {"ok": True, "passed": 0, "failed": 0, "summary": "No commands provided", "results": []}
    capped = commands[:12]
    t0 = time.monotonic()

    def _exec(idx: int, spec: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        import dev_turbo_v2

        cmd = str(spec.get("command", "")).strip()
        name = str(spec.get("name", "")).strip() or f"cmd_{idx}"
        sub_cwd = str(spec.get("cwd", "")).strip()
        if sub_cwd:
            work_dir, cwd_err = dev_turbo_v2.resolve_mcp_path(sub_cwd, "cwd")
            if cwd_err or work_dir is None:
                return idx, {"name": name, "ok": False, "returncode": 2, "elapsed_ms": 0, "output": cwd_err}
        else:
            work_dir = repo.resolve()
        per_to = max(5, min(int(spec.get("timeout_sec", spec.get("timeoutSec", timeout_sec))), 150))
        st = time.monotonic()
        if not cmd:
            return idx, {"name": name, "ok": False, "returncode": 2, "elapsed_ms": 0, "output": "empty command"}
        try:
            r = subprocess.run(cmd, shell=True, cwd=str(work_dir), capture_output=True, text=True, timeout=per_to)
            raw_out = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()
            ok = r.returncode == 0
            if ok and output_mode == "compact":
                last_ln = raw_out.splitlines()[-1][:140] if raw_out else "OK"
                shown = last_ln
            else:
                shown = _smart_truncate_output(raw_out, 3200)
            return idx, {
                "name": name,
                "ok": ok,
                "returncode": r.returncode,
                "elapsed_ms": round((time.monotonic() - st) * 1000, 1),
                "output": shown,
            }
        except subprocess.TimeoutExpired:
            return idx, {
                "name": name,
                "ok": False,
                "returncode": 124,
                "elapsed_ms": round((time.monotonic() - st) * 1000, 1),
                "output": f"TIMEOUT after {per_to}s",
            }

    workers = max(1, min(int(concurrency), len(capped), 8))
    if workers == 1:
        ordered = [_exec(1, capped[0])]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_exec, i, c) for i, c in enumerate(capped, 1)]
            ordered = sorted((f.result() for f in futs), key=lambda x: x[0])

    results = [rec for _, rec in ordered]
    passed = sum(1 for r in results if r["ok"])
    failed = len(results) - passed
    lines = [f"Checks: {passed}/{len(results)} passed ({round((time.monotonic() - t0) * 1000)}ms)"]
    for r in results:
        tag = "PASS" if r["ok"] else f"FAIL(rc={r['returncode']})"
        lines.append(f"- [{tag} {r['elapsed_ms']}ms] {r['name']}: {r['output']}")
    summary = "\n".join(lines)
    if len(summary) > max_chars:
        summary = summary[:max_chars] + f"\n... [TRUNCATED at {max_chars}/{len(summary)} chars]"
    return {"ok": failed == 0, "passed": passed, "failed": failed, "summary": summary, "results": results}


def _run_skill_script(script_rel: str, argv: list[str], cwd: pathlib.Path, timeout_sec: int = 60) -> tuple[int, str]:
    """Run a devkit Python script in-process via cached importlib module (zero cold Python fork)."""
    devkit_root = pathlib.Path(__file__).resolve().parent.parent
    script_fp = devkit_root / script_rel
    if not script_fp.is_file():
        return 2, f"Script not found: {script_fp}"
    try:
        mod = _SCRIPT_MOD_CACHE.get(script_rel)
        if mod is None:
            with _INPROC_IO_LOCK:
                mod = _SCRIPT_MOD_CACHE.get(script_rel)
                if mod is None:
                    mod_name = "_devkit_script_" + re.sub(r"[^a-zA-Z0-9_]+", "_", script_rel)
                    spec = importlib.util.spec_from_file_location(mod_name, script_fp)
                    if spec is not None and spec.loader is not None:
                        loaded = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(loaded)
                        _SCRIPT_MOD_CACHE[script_rel] = loaded
                        mod = loaded
        main_fn = getattr(mod, "main", None) if mod is not None else None
        if callable(main_fn):
            buf_out = io.StringIO()
            buf_err = io.StringIO()
            with _INPROC_IO_LOCK, contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                rc_raw = main_fn(argv)
            rc = 0 if rc_raw is None else int(rc_raw)
            out = buf_out.getvalue().strip()
            err = buf_err.getvalue().strip()
            return rc, (out + ("\n" + err if err else "")).strip()
    except SystemExit as exc:
        return (exc.code if isinstance(exc.code, int) else 1), ""
    except Exception:
        pass
    r = subprocess.run([sys.executable, str(script_fp), *argv], cwd=str(cwd), capture_output=True, text=True, timeout=timeout_sec)
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    return r.returncode, (out + ("\n" + err if err else "")).strip()


def build_plan_preflight_pack(
    repo: pathlib.Path,
    targets: list[str],
    *,
    contract_files: list[str] | None = None,
    budget_kb: int = 120,
    include_tests: bool = True,
    max_hops: int = 2,
    out_path: str = "",
) -> str:
    """Single-turn persistent MCP pack combining domain-pack + design_preflight + freeze_signatures."""
    import dev_turbo_v2

    clean_targets = [t.strip().lstrip("/") for t in targets if t.strip()]
    clean_contracts = [c.strip().lstrip("/") for c in (contract_files or clean_targets) if c.strip()]
    file_targets = [t for t in clean_targets if (repo / t).is_file()]
    contract_file_targets = [c for c in clean_contracts if (repo / c).is_file()]

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        fut_dom = ex.submit(
            dev_turbo_v2.build_domain_pack,
            repo,
            clean_targets,
            budget_kb=budget_kb,
            include_tests=include_tests,
            max_hops=max_hops,
            include_rules=False,
        )
        fut_pre = (
            ex.submit(_run_skill_script, "skills/gemini-plan/scripts/design_preflight.py", ["--repo", str(repo), "--files", *file_targets], repo, 30)
            if file_targets
            else None
        )
        fut_frz = (
            ex.submit(_run_skill_script, "skills/gemini-plan/scripts/freeze_signatures.py", ["--repo", str(repo), "--files", *contract_file_targets], repo, 30)
            if contract_file_targets
            else None
        )
        dom_md = fut_dom.result()
        pre_out = fut_pre.result()[1] if fut_pre else "(no file targets for preflight)"
        frz_out = fut_frz.result()[1] if fut_frz else "(no contract files to freeze)"

    sections = [
        "# SINGLE-TURN PLAN PREFLIGHT PACK",
        "",
        "## Part 1 — Design Preflight Fact Table",
        pre_out,
        "",
        "## Part 2 — AST-Frozen Signatures & Contracts",
        frz_out,
        "",
        "## Part 3 — Deterministic Full-Source Domain Pack",
        dom_md,
    ]
    combined = "\n".join(sections).rstrip() + "\n"
    if out_path.strip():
        op, err = dev_turbo_v2.resolve_mcp_path(out_path, "out_path")
        if err or op is None:
            raise ValueError(err)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(combined, encoding="utf-8")
    return combined


def run_snapshot_pack(
    repo: pathlib.Path,
    out: str,
    *,
    scope: list[str] | None = None,
    auto_3hop: bool = True,
    cloud_testable: bool = False,
    extra_files: list[str] | None = None,
    base: str = "HEAD",
    fmt: str = "auto",
) -> dict[str, Any]:
    """Pack deterministic Cloud VM snapshot (.tar.gz or bundle-md) via persistent MCP."""
    import dev_turbo_v2

    out_p, out_err = dev_turbo_v2.resolve_mcp_path(out, "out")
    if out_err or out_p is None:
        return {"ok": False, "error": out_err or "out path is required"}
    clean_extra: list[str] = []
    for ef in extra_files or []:
        if not ef.strip():
            continue
        ef_p, ef_err = dev_turbo_v2.resolve_mcp_path(ef, "extra_files")
        if ef_err or ef_p is None:
            return {"ok": False, "error": ef_err}
        clean_extra.append(str(ef_p))

    argv = ["--repo", str(repo), "--out", str(out_p), "--base", base, "--format", fmt, "--json"]
    if auto_3hop:
        argv.append("--auto-3hop")
    if cloud_testable:
        argv.append("--cloud-testable")
    if scope:
        argv.extend(["--scope", *[s for s in scope if s.strip()]])
    for ef in clean_extra:
        argv.extend(["--extra-file", ef])
    rc, output = _run_skill_script("skills/gemini-workflow/scripts/pack_repo_snapshot.py", argv, repo, timeout_sec=60)
    try:
        parsed = json.loads(output)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    return {"ok": rc == 0, "returncode": rc, "output": output}


def run_inline_review_shards(
    repo: pathlib.Path,
    *,
    base: str = "HEAD",
    files: list[str] | None = None,
    contracts_file: str = "",
    max_kb: int = 26,
    shards: int = 3,
    workspace_dir: str = "",
    mode: str = "auto",
    task_summary: str = "",
    focus_symbols: list[str] | None = None,
) -> dict[str, Any]:
    """Pack 1..3 strictly <=max_kb UTF-8 inline shards (review/audit/worker) in-process via persistent MCP (<1s)."""
    import inline_shards

    return inline_shards.run_inline_shards(
        repo,
        base=base,
        files=files,
        contracts_file=contracts_file,
        max_kb=max_kb,
        shards=shards,
        workspace_dir=workspace_dir,
        mode=mode,
        task_summary=task_summary,
        focus_symbols=focus_symbols,
    )


def run_seam_verify(
    repo: pathlib.Path,
    *,
    files: list[str] | None = None,
    base: str = "",
    all_gates: bool = False,
    stable_output: bool = True,
) -> dict[str, Any]:
    """Run verify_seams_and_gates.py via persistent MCP with stable output."""
    argv = ["--repo", str(repo)]
    if files:
        argv.extend(["--files", *[f for f in files if f.strip()]])
    if base:
        argv.extend(["--base", base])
    if all_gates:
        argv.append("--all-gates")
    if stable_output:
        argv.append("--stable-output")
    rc, output = _run_skill_script("skills/gemini-workspace/scripts/verify_seams_and_gates.py", argv, repo, timeout_sec=60)
    return {"ok": rc == 0, "returncode": rc, "output": _smart_truncate_output(output, 3200)}
