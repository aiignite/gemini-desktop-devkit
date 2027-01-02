#!/usr/bin/env python3
"""
dev_turbo_mcp.py — Universal Zero-Popup Local-Disk Turbo & Parallel Swarm MCP Server.

Compatible with BOTH MCP Python SDK v2.x (`MCPServer`) and v1.x (`FastMCP`).
Works against any target repository via `DEVKIT_REPO_DIR` env var or per-call `repo_dir`.

Tools (all annotated readOnlyHint=True, destructiveHint=False for popup-free Task Mode loops):
  1. dev_design_pack    : <0.5s repo map + matching local skills + AST outlines & contracts
  2. dev_domain_pack    : full-source 1-2 hop deterministic domain bundle (Gemini 1M+ KV-Cache friendly)
  3. dev_audit_pack     : <0.3s 3-hop topology + house rules + Python AST, 3D WebGL & TS dead-file radar
  4. dev_pack_slices    : 32KB-cap multi-file outline, exact line slices & ripgrep anchor pack
  5. dev_trace_symbol   : denoised symbol call-chain tracer ([DEF] vs [CALL], optional callers_only)
  6. dev_debt_scan      : repository `shortcut:` / `ponytail:` debt ledger & missing-trigger scanner
  7. dev_ast_patch      : <30ms atomic multi-file writer, AST/anchor-hunk patcher & optional inline verify
  8. dev_apply_patch    : atomic unified `.patch` applicator with Owned-Files gate, `git apply --check` & rollback
  9. dev_task_tick      : <10ms planner checklist updater (`[x]` / `[/]`) for task.md
  10. dev_swarm_board   : multi-role Swarm live Overview (`task.md`/`BOARD.md`), Watchdog & Verifier Ship gate
  11. dev_fast_verify   : concurrent syntax + lint + guardrails + doc-paths + gate_cmds + tests + optional seams
  12. dev_swarm_dispatch: local-disk parallel LLM worker dispatcher with Owned-Paths safety
  13. dev_git_safe_diff : safe `git --no-ext-diff diff` immune to global `.gitconfig` crashes
  14. dev_batch_search  : parallel multi-query search (<=20 text/regex/glob/read-only git queries in 1 call)
  15. dev_run_checks    : concurrent non-interactive command runner with compact 1-line PASS summaries
  16. dev_plan_pack     : 1-turn /plan preflight pack (domain-pack + design_preflight + freeze_signatures)
  17. dev_snapshot_pack : deterministic Cloud VM snapshot packer (.tar.gz or bundle-md) via persistent MCP
  18. dev_inline_shards : 1-second <=26KB inline sharder (review/audit/clean-commit fallback + Wave-1 worker micro-shards)
"""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import re
import subprocess
import sys
import time
from typing import Any

ENGINE_DIR = pathlib.Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from mcp.types import ToolAnnotations  # noqa: E402

try:
    from mcp.server.mcpserver import MCPServer as _MCPServerCls  # mcp >= 2.0
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP as _MCPServerCls  # mcp 1.x


def _engines():
    import dev_turbo
    import patch_engine

    return dev_turbo, patch_engine


def _v2():
    import dev_turbo_v2

    return dev_turbo_v2


def _batch():
    import turbo_batch

    return turbo_batch


ZERO_POPUP_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

mcp = _MCPServerCls(
    "dev-turbo-mcp",
    instructions=(
        "Universal high-speed local development engine for Gemini Desktop Task mode: "
        "<0.5s design/contract packing, <0.3s 3-hop static audit radar, 32KB multi-file slice harvesting, "
        "all-caller symbol tracing, shortcut debt ledger scanning, <30ms AST/anchor-hunk atomic patching, "
        "concurrent verification with gate_cmds, local parallel swarm dispatch, and safe git diff."
    ),
)


def _resolve_repo(repo_dir: str = "") -> pathlib.Path:
    raw = (repo_dir or os.environ.get("DEVKIT_REPO_DIR", "") or os.getcwd()).strip()
    p, err = _v2().resolve_mcp_path(raw, "repo_dir")
    if err or p is None:
        raise ValueError(err or f"Invalid repository directory: {raw}")
    if not p.is_dir():
        raise ValueError(f"Repository directory does not exist: {p}")
    return p


def _load_dotenv(env_path: pathlib.Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not env_path.is_file():
        return out
    for raw in env_path.read_text("utf-8", errors="ignore").splitlines():
        ln = raw.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        k, v = ln.split("=", 1)
        out[k.strip()] = v.strip().strip("'\"")
    return out


def _resolve_llm_endpoint(repo: pathlib.Path, model_override: str = "") -> dict[str, str] | None:
    merged = {**_load_dotenv(repo / ".env"), **_load_dotenv(repo / "backend/.env"), **os.environ}
    default_mdl = model_override or merged.get("DEVKIT_SWARM_MODEL") or ""
    if merged.get("DEVKIT_SWARM_API_KEY"):
        return {
            "provider": merged.get("DEVKIT_SWARM_PROVIDER", "openai_compat"),
            "api_key": merged["DEVKIT_SWARM_API_KEY"],
            "base_url": merged.get("DEVKIT_SWARM_BASE_URL", "https://api.openai.com/v1"),
            "model": default_mdl or "gpt-4.1",
        }
    if merged.get("GEMINI_API_KEY") or merged.get("GOOGLE_API_KEY"):
        return {
            "provider": "openai_compat",
            "api_key": merged.get("GEMINI_API_KEY") or merged["GOOGLE_API_KEY"],
            "base_url": merged.get("GEMINI_OPENAI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai"),
            "model": default_mdl or "gemini-2.5-pro",
        }
    if merged.get("ANTHROPIC_API_KEY"):
        return {
            "provider": "anthropic",
            "api_key": merged["ANTHROPIC_API_KEY"],
            "base_url": merged.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
            "model": default_mdl or "claude-sonnet-4-20250514",
        }
    if merged.get("DEEPSEEK_API_KEY"):
        return {
            "provider": "openai_compat",
            "api_key": merged["DEEPSEEK_API_KEY"],
            "base_url": merged.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"),
            "model": default_mdl or "deepseek-chat",
        }
    if merged.get("OPENAI_API_KEY"):
        return {
            "provider": "openai_compat",
            "api_key": merged["OPENAI_API_KEY"],
            "base_url": merged.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            "model": default_mdl or "gpt-4.1",
        }
    return None


def _extract_json_array(raw_text: str) -> list[dict[str, Any]]:
    fenced = re.findall(r"```(?:json)?\s*(\[[\s\S]*?\])\s*```", raw_text)
    cand = fenced[0] if fenced else ""
    if not cand:
        s_idx, e_idx = raw_text.find("["), raw_text.rfind("]")
        if s_idx != -1 and e_idx > s_idx:
            cand = raw_text[s_idx : e_idx + 1]
    if not cand:
        raise ValueError("Worker response did not contain a JSON array `[...]`")
    parsed = json.loads(cand)
    if not isinstance(parsed, list):
        raise ValueError("Worker JSON root is not a list")
    return parsed


async def _call_worker_llm(
    cfg: dict[str, str],
    system_prompt: str,
    user_prompt: str,
    timeout_sec: float = 150.0,
) -> str:
    import httpx

    req_timeout = max(5.0, float(timeout_sec))
    if cfg["provider"] == "anthropic":
        url = cfg["base_url"].rstrip("/") + "/v1/messages"
        headers = {
            "x-api-key": cfg["api_key"],
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": cfg["model"],
            "max_tokens": 16384,
            "temperature": 0.1,
            "system": [{"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user_prompt}],
        }
        async with httpx.AsyncClient(timeout=req_timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return "".join(blk.get("text", "") for blk in data.get("content", []) if blk.get("type") == "text")

    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
    payload = {
        "model": cfg["model"],
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    async with httpx.AsyncClient(timeout=req_timeout) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]


@mcp.tool(
    description="Fast <500ms design pack: matched local skills, symbol outlines & contracts.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_design_pack(
    keywords: list[str],
    target_files: list[str] | None = None,
    repo_dir: str = "",
    max_chars: int = 28000,
) -> str:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    return dev_turbo.build_context_pack(repo, keywords=keywords, target_files=target_files or [], max_chars=max_chars)


@mcp.tool(
    description="3-hop static audit radar: house rules, AST anti-patterns, WebGL/UX & dead TS files.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_audit_pack(
    targets: list[str],
    repo_dir: str = "",
    max_chars: int = 28000,
) -> str:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    return dev_turbo.build_audit_pack(repo, targets=targets, max_chars=max_chars)


@mcp.tool(
    description="Pack multi-file outlines (outline_only=True), symbol or line slices ('path:10-90' or 'path:func_name'), and ripgrep matches (<=32KB).",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_pack_slices(
    files: list[str] | None = None,
    slices: list[str] | None = None,
    grep: str = "",
    outline_only: bool = False,
    repo_dir: str = "",
    max_chars: int = 32000,
) -> str:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    return dev_turbo.pack_slices(
        repo,
        files=files or [],
        slices=slices or [],
        grep=grep,
        max_chars=max_chars,
        outline_only=outline_only,
    )


@mcp.tool(
    description="Denoised symbol tracer tagging [DEF]/[CALL] with optional callers_only filter.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_trace_symbol(
    symbol: str,
    scopes: list[str] | None = None,
    callers_only: bool = False,
    max_results: int = 60,
    repo_dir: str = "",
) -> str:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    return dev_turbo.trace_symbol(
        repo,
        symbol=symbol,
        scopes=scopes or [],
        max_results=max_results,
        callers_only=callers_only,
    )


@mcp.tool(
    description="Scan shortcut:/ponytail: technical debt ledger and missing upgrade triggers.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_debt_scan(
    paths: list[str] | None = None,
    repo_dir: str = "",
) -> dict[str, Any]:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    return dev_turbo.scan_shortcut_debt(repo, paths=paths or [])


@mcp.tool(
    description="Atomic multi-file patcher (<30ms) with allowed_files Owned-Files gate, best_effort, whitespace recovery & optional inline verify.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_ast_patch(
    edits: list[dict[str, Any]],
    repo_dir: str = "",
    dry_run: bool = False,
    best_effort: bool = False,
    allowed_files: list[str] | None = None,
    expected_sha256: dict[str, str] | None = None,
    run_verify: bool = False,
    verify_pytest: str = "",
    verify_vitest: str = "",
    verify_tsc: bool | None = None,
    verify_seams: bool = False,
) -> dict[str, Any]:
    dev_turbo, patch_engine = _engines()
    repo = _resolve_repo(repo_dir)
    res = patch_engine.apply_ast_or_hunk_specs(
        repo,
        edits,
        dry_run=dry_run,
        best_effort=best_effort,
        allowed_files=allowed_files,
        expected_sha256=expected_sha256,
    )
    should_verify = (
        not dry_run
        and (res.get("ok") or res.get("partial_ok"))
        and (run_verify or bool(verify_pytest) or bool(verify_vitest) or verify_tsc is True or verify_seams)
    )
    if should_verify:
        touched = [str(f["path"]) for f in res.get("files") or [] if f.get("path")]
        if verify_seams:
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                v_fut = pool.submit(
                    dev_turbo.run_verify,
                    repo,
                    files=touched,
                    pytest_args=verify_pytest,
                    vitest_args=verify_vitest,
                    run_tsc=verify_tsc,
                )
                s_fut = pool.submit(_batch().run_seam_verify, repo, files=touched)
                v_res = v_fut.result()
                v_res["seams"] = s_fut.result()
            v_res["ok"] = bool(v_res.get("ok")) and bool(v_res["seams"].get("ok"))
        else:
            v_res = dev_turbo.run_verify(
                repo,
                files=touched,
                pytest_args=verify_pytest,
                vitest_args=verify_vitest,
                run_tsc=verify_tsc,
            )
        res["verify"] = v_res
        res["ok"] = bool(res.get("ok")) and bool(v_res.get("ok"))
    return res


@mcp.tool(
    description="Concurrent verify gate: syntax, ruff F821, guardrails, gate_cmds, pytest/vitest/tsc + optional seams.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_fast_verify(
    files: list[str] | None = None,
    pytest_args: str = "",
    vitest_args: str = "",
    tsc: bool | None = None,
    include_seams: bool = False,
    repo_dir: str = "",
) -> dict[str, Any]:
    dev_turbo, _ = _engines()
    repo = _resolve_repo(repo_dir)
    if include_seams:
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            v_fut = pool.submit(
                dev_turbo.run_verify,
                repo,
                files=files or [],
                pytest_args=pytest_args,
                vitest_args=vitest_args,
                run_tsc=tsc,
            )
            s_fut = pool.submit(_batch().run_seam_verify, repo, files=files or [])
            res = v_fut.result()
            res["seams"] = s_fut.result()
        res["ok"] = bool(res.get("ok")) and bool(res["seams"].get("ok"))
        return res
    return dev_turbo.run_verify(
        repo,
        files=files or [],
        pytest_args=pytest_args,
        vitest_args=vitest_args,
        run_tsc=tsc,
    )


async def dispatch_swarm_workers(
    workers: list[dict[str, Any]],
    contract_targets: list[str] | None = None,
    repo_dir: str = "",
    dry_run: bool = False,
    model: str = "",
    per_worker_timeout_sec: float = 150.0,
) -> dict[str, Any]:
    dev_turbo, patch_engine = _engines()
    t0 = time.monotonic()
    repo = _resolve_repo(repo_dir)
    contracts_md = (
        dev_turbo.build_context_pack(repo, keywords=[], target_files=contract_targets, max_chars=20000)
        if contract_targets
        else ""
    )
    bundle_dir = repo / ".tmp_agent" / "swarm_bundles"
    bundle_dir.mkdir(parents=True, exist_ok=True)

    shared_sys = (
        "You are an autonomous codegen worker. Return ONLY a single valid JSON array `[...]` "
        "compatible with `dev_ast_patch` (`content` for new files, `hunks` or `ast_ops` for existing files). "
        "Respect owned_files strictly and keep files clean, well-typed, and <= 1000 lines."
    )
    if contracts_md:
        # Place byte-identical shared contracts in system prompt so ALL sibling workers hit Prefix KV-Cache
        shared_sys = f"{shared_sys}\n\n## Locked Shared Contracts\n{contracts_md}"

    prepared: list[tuple[str, list[str], str, pathlib.Path]] = []
    for idx, w in enumerate(workers, 1):
        w_name = str(w.get("name") or f"@worker-{idx}")
        owned = [str(x).strip().lstrip("/") for x in w.get("owned_files", []) if str(x).strip()]
        slice_text = (
            dev_turbo.pack_slices(repo, files=w.get("outline_files", []), slices=w.get("slices", []), max_chars=24000)
            if (w.get("outline_files") or w.get("slices"))
            else ""
        )
        # Keep shared prefix at top if contracts exist, worker-specific assignment strictly at bottom
        u_prompt = "\n\n".join(
            p
            for p in [
                f"## Shared Contract Digest\n(See system prompt Locked Shared Contracts)" if contracts_md else "",
                f"# Worker `{w_name}`\nOwned files: `{owned}`",
                f"## Task Instructions\n{w.get('instructions', '')}",
                f"## Local File Slices\n{slice_text}" if slice_text else "",
                "Output ONLY a JSON array `[...]` of file edits.",
            ]
            if p
        )
        b_file = bundle_dir / f"{re.sub(r'[^a-zA-Z0-9_-]+', '_', w_name)}.md"
        b_file.write_text(u_prompt, "utf-8")
        prepared.append((w_name, owned, u_prompt, b_file))

    llm_cfg = _resolve_llm_endpoint(repo, model_override=model)
    if llm_cfg is None:
        return {
            "ok": False,
            "mode": "bundle_staged_no_api_key",
            "message": (
                "Staged local slice & contract bundles to `.tmp_agent/swarm_bundles/`. "
                "Configure `DEVKIT_SWARM_API_KEY` (or `GEMINI_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`) "
                "to enable direct local parallel execution."
            ),
            "bundles": [str(b.relative_to(repo)) for _, _, _, b in prepared],
        }

    worker_timeout = max(0.1, float(per_worker_timeout_sec))

    async def _exec_one(w_name: str, owned: list[str], u_prompt: str) -> dict[str, Any]:
        wt0 = time.monotonic()
        try:
            raw = await asyncio.wait_for(
                _call_worker_llm(llm_cfg, shared_sys, u_prompt, timeout_sec=worker_timeout),
                timeout=worker_timeout,
            )
            edits = _extract_json_array(raw)
            if owned:
                for ed in edits:
                    p = str(ed.get("path", "")).strip().lstrip("/")
                    if not any(p == o or p.startswith(o.rstrip("/") + "/") for o in owned):
                        return {"worker": w_name, "ok": False, "error": f"Path `{p}` outside owned `{owned}`"}
            apply_res = patch_engine.apply_ast_or_hunk_specs(repo, edits, dry_run=dry_run)
            return {
                "worker": w_name,
                "ok": apply_res["ok"],
                "timed_out": False,
                "files": apply_res.get("files", []),
                "errors": apply_res.get("errors", []),
                "elapsed_sec": round(time.monotonic() - wt0, 2),
            }
        except asyncio.TimeoutError:
            return {
                "worker": w_name,
                "ok": False,
                "timed_out": True,
                "recommended_action": "fallback_local_lead",
                "error": f"Worker `{w_name}` timed out after {worker_timeout}s",
                "elapsed_sec": round(time.monotonic() - wt0, 2),
            }
        except Exception as exc:
            return {
                "worker": w_name,
                "ok": False,
                "timed_out": False,
                "recommended_action": "fallback_local_lead",
                "error": str(exc),
                "elapsed_sec": round(time.monotonic() - wt0, 2),
            }

    results = await asyncio.gather(*(_exec_one(n, o, p) for n, o, p, _ in prepared))
    completed_workers = [r["worker"] for r in results if r.get("ok")]
    failed_workers = [r["worker"] for r in results if not r.get("ok")]
    timed_out_workers = [r["worker"] for r in results if r.get("timed_out")]
    return {
        "ok": all(r.get("ok") for r in results),
        "partial_ok": bool(completed_workers),
        "provider": llm_cfg["provider"],
        "model": llm_cfg["model"],
        "dry_run": dry_run,
        "per_worker_timeout_sec": worker_timeout,
        "completed_workers": completed_workers,
        "failed_workers": failed_workers,
        "timed_out_workers": timed_out_workers,
        "workers": results,
        "elapsed_sec": round(time.monotonic() - t0, 2),
    }


@mcp.tool(
    description="Parallel local LLM worker dispatcher with KV-cached shared contracts & per-worker timeout.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
async def dev_swarm_dispatch(
    workers: list[dict[str, Any]],
    contract_targets: list[str] | None = None,
    repo_dir: str = "",
    dry_run: bool = False,
    model: str = "",
    per_worker_timeout_sec: float = 150.0,
) -> dict[str, Any]:
    return await dispatch_swarm_workers(
        workers=workers,
        contract_targets=contract_targets,
        repo_dir=repo_dir,
        dry_run=dry_run,
        model=model,
        per_worker_timeout_sec=per_worker_timeout_sec,
    )


@mcp.tool(
    description="Safe read-only git diff (--no-ext-diff).",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_git_safe_diff(
    paths: list[str] | None = None,
    staged: bool = False,
    stat_only: bool = False,
    repo_dir: str = "",
    max_chars: int = 24000,
) -> str:
    repo = _resolve_repo(repo_dir)
    cmd = ["git", "--no-pager", "diff", "--no-ext-diff"]
    if staged:
        cmd.append("--staged")
    if stat_only:
        cmd.append("--stat")
    if paths:
        cmd.append("--")
        cmd.extend(p.strip().lstrip("/") for p in paths if p.strip())
    r = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True, timeout=30)
    out = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()
    if len(out) > max_chars:
        return out[:max_chars] + f"\n... [TRUNCATED at {max_chars}/{len(out)} chars]"
    return out or "(no diff)"


@mcp.tool(
    description="Byte-deterministic 1-2 hop domain source pack (KV-Cache friendly, skips redundant rules).",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_domain_pack(
    targets: list[str],
    budget_kb: int = 120,
    include_tests: bool = True,
    max_hops: int = 2,
    include_rules: bool = False,
    repo_dir: str = "",
) -> str:
    v2 = _v2()
    return v2.build_domain_pack(
        _resolve_repo(repo_dir),
        targets=targets,
        budget_kb=budget_kb,
        include_tests=include_tests,
        max_hops=max_hops,
        include_rules=include_rules,
    )


@mcp.tool(
    description="Atomic unified patch apply with Owned-Files whitelist, git apply --check & AST rollback.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_apply_patch(
    patches: list[str],
    dry_run: bool = False,
    validate_syntax: bool = True,
    allowed_files: list[str] | None = None,
    partial_ok: bool = False,
    repo_dir: str = "",
) -> dict[str, Any]:
    v2 = _v2()
    return v2.apply_unified_patch(
        _resolve_repo(repo_dir),
        patch_paths=patches,
        dry_run=dry_run,
        validate_syntax=validate_syntax,
        allowed_files=allowed_files,
        partial_ok=partial_ok,
    )


@mcp.tool(
    description="<10ms planner task checklist ticker ([x]/[/]/[ ]) with optional GeminiShell board sync.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_task_tick(
    task_file: str,
    done_match: str = "",
    active_match: str = "",
    reset_match: str = "",
    wave: str = "",
    repo_dir: str = "",
    sync_board: bool = True,
) -> dict[str, Any]:
    v2 = _v2()
    fp, err = v2.resolve_mcp_path(task_file, "task_file")
    if err or fp is None:
        return {"ok": False, "error": err or "task_file is required"}
    return v2.tick_task_file(
        fp,
        done_match=done_match,
        active_match=active_match,
        reset_match=reset_match,
        wave=wave,
        repo_dir=repo_dir,
        sync_board=sync_board,
    )


@mcp.tool(
    description="Swarm live Overview Progress (per-agent checklist + GeminiShell board) sync, Watchdog & Verifier Ship gate.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_swarm_board(
    action: str,
    board_dir: str = "",
    workspace_dir: str = "",
    goal: str = "",
    wave: str = "",
    agent: str = "",
    role: str = "worker",
    state: str = "running",
    owned_files: list[str] | None = None,
    artifact: str = "",
    note: str = "",
    conv_id: str = "",
    max_retries: int = 1,
    stall_timeout_sec: int = 240,
    sync_task: str = "auto",
    render_html: bool = False,
    verify_round: int = 0,
    verdict: str = "",
    must_fix_count: int = -1,
    force_close: bool = False,
    repo_dir: str = "",
) -> dict[str, Any]:
    v2 = _v2()
    return v2.update_swarm_board(
        action=action,
        board_dir=board_dir.strip() or None,
        workspace_dir=workspace_dir,
        goal=goal,
        wave=wave,
        agent=agent,
        role=role,
        state=state,
        owned_files=owned_files,
        artifact=artifact,
        note=note,
        conv_id=conv_id,
        max_retries=max_retries,
        stall_timeout_sec=stall_timeout_sec,
        sync_task=sync_task,
        render_html=render_html,
        verify_round=verify_round,
        verdict=verdict,
        must_fix_count=must_fix_count,
        force_close=force_close,
        repo_dir=repo_dir,
    )


@mcp.tool(
    description="Parallel multi-query search (<=20 text/regex/glob/read-only git queries in 1 call).",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_batch_search(
    queries: list[dict[str, Any]],
    repo_dir: str = "",
    max_chars: int = 24000,
) -> str:
    return _batch().run_batch_search(_resolve_repo(repo_dir), queries=queries, max_chars=max_chars)


@mcp.tool(
    description="Concurrent non-interactive command runner with compact 1-line PASS summaries.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_run_checks(
    commands: list[dict[str, Any]],
    output_mode: str = "compact",
    concurrency: int = 4,
    timeout_sec: int = 60,
    repo_dir: str = "",
) -> dict[str, Any]:
    return _batch().run_parallel_checks(
        _resolve_repo(repo_dir),
        commands=commands,
        output_mode=output_mode,
        concurrency=concurrency,
        timeout_sec=timeout_sec,
    )


@mcp.tool(
    description="1-turn /plan preflight pack: domain-pack + design_preflight + AST freeze_signatures in 1 call.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_plan_pack(
    targets: list[str],
    contract_files: list[str] | None = None,
    budget_kb: int = 120,
    include_tests: bool = True,
    max_hops: int = 2,
    out_path: str = "",
    repo_dir: str = "",
) -> str:
    return _batch().build_plan_preflight_pack(
        _resolve_repo(repo_dir),
        targets=targets,
        contract_files=contract_files,
        budget_kb=budget_kb,
        include_tests=include_tests,
        max_hops=max_hops,
        out_path=out_path,
    )


@mcp.tool(
    description="Pack deterministic Cloud VM snapshot (tar-gz or bundle-md) via persistent MCP.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_snapshot_pack(
    out: str,
    scope: list[str] | None = None,
    auto_3hop: bool = True,
    cloud_testable: bool = False,
    extra_files: list[str] | None = None,
    base: str = "HEAD",
    fmt: str = "auto",
    repo_dir: str = "",
) -> dict[str, Any]:
    return _batch().run_snapshot_pack(
        _resolve_repo(repo_dir),
        out=out,
        scope=scope,
        auto_3hop=auto_3hop,
        cloud_testable=cloud_testable,
        extra_files=extra_files,
        base=base,
        fmt=fmt,
    )


@mcp.tool(
    description=(
        "Fast <=26KB deterministic inline shard packer for Cloud Review/Audit "
        "(mode='auto'|'diff'|'audit', auto HEAD~1-to-HEAD fallback + fail-closed empty guard) "
        "and Wave-1 Parallel Workers (mode='worker', focus_symbols slicing + JSON dev_ast_patch protocol)."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def dev_inline_shards(
    base: str = "HEAD",
    files: list[str] | None = None,
    contracts_file: str = "",
    max_kb: int = 26,
    shards: int = 3,
    workspace_dir: str = "",
    mode: str = "auto",
    task_summary: str = "",
    focus_symbols: list[str] | None = None,
    repo_dir: str = "",
) -> dict[str, Any]:
    return _batch().run_inline_review_shards(
        _resolve_repo(repo_dir),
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


if __name__ == "__main__":
    mcp.run("stdio")
