#!/usr/bin/env python3
"""inline_shards.py — In-process inline shard packer loader & CLI subcommand (zero sys.path mutation)."""
from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import types
from typing import Any

_CACHED_MOD: types.ModuleType | None = None


def _load_packer_module() -> tuple[types.ModuleType | None, str]:
    global _CACHED_MOD
    if _CACHED_MOD is not None:
        return _CACHED_MOD, ""
    script_fp = pathlib.Path(__file__).resolve().parents[1] / "skills" / "gemini-review" / "scripts" / "pack_inline_review_shards.py"
    if not script_fp.is_file():
        return None, f"Shard packer script missing: {script_fp}"
    try:
        spec = importlib.util.spec_from_file_location("_devkit_inline_shards", script_fp)
        if spec is None or spec.loader is None:
            return None, f"Failed to load shard packer: unable to create module spec for {script_fp}"
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _CACHED_MOD = mod
        return mod, ""
    except Exception as exc:
        return None, f"Failed to load shard packer: {exc}"


def run_inline_shards(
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
) -> dict[str, Any]:
    """Pack 1..3 strictly <=max_kb UTF-8 inline shards (review/audit/worker) without sys.path mutation."""
    eng_dir = str(pathlib.Path(__file__).resolve().parent)
    import sys as _sys
    if eng_dir not in _sys.path:
        _sys.path.insert(0, eng_dir)
    import dev_turbo_v2

    if workspace_dir.strip():
        ws_p, ws_err = dev_turbo_v2.resolve_mcp_path(workspace_dir, "workspace_dir")
        if ws_err or ws_p is None:
            return {"ok": False, "error": ws_err}
        workspace_dir = str(ws_p)
    if contracts_file.strip():
        cf_p, cf_err = dev_turbo_v2.resolve_mcp_path(contracts_file, "contracts_file")
        if cf_err or cf_p is None:
            return {"ok": False, "error": cf_err}
        contracts_file = str(cf_p)

    mod, err = _load_packer_module()
    if mod is None:
        return {"ok": False, "error": err}
    return mod.pack_inline_review_shards(
        repo,
        base=base,
        files=files,
        contracts_file=contracts_file,
        max_kb=max_kb,
        shards=shards,
        workspace_dir=workspace_dir,
        mode=mode,
        task_summary=task_summary,
    )


def register_subcommand(sub: argparse._SubParsersAction) -> None:
    """Register the `inline-shards` CLI subcommand."""
    p = sub.add_parser("inline-shards", help="Pack <=max_kb inline review/audit/worker shards")
    p.add_argument("--repo", default="")
    p.add_argument("--base", default="HEAD")
    p.add_argument("--mode", choices=("auto", "diff", "audit", "worker"), default="auto")
    p.add_argument("--files", nargs="*", default=None)
    p.add_argument("--contracts", default="")
    p.add_argument("--task-summary", default="")
    p.add_argument("--max-kb", type=int, default=26)
    p.add_argument("--shards", type=int, default=3)
    p.add_argument("--workspace-dir", default="")
    p.add_argument("--json", action="store_true")


def dispatch_subcommand(args: argparse.Namespace, repo: pathlib.Path) -> int | None:
    """Handle the `inline-shards` CLI subcommand; return None when not matched."""
    if args.cmd != "inline-shards":
        return None
    target_repo = pathlib.Path(args.repo).expanduser().resolve() if args.repo else repo
    res = run_inline_shards(
        target_repo,
        base=args.base,
        files=args.files,
        contracts_file=args.contracts,
        max_kb=args.max_kb,
        shards=args.shards,
        workspace_dir=args.workspace_dir,
        mode=args.mode,
        task_summary=args.task_summary,
    )
    if args.json or not res.get("ok"):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        shard_list = res.get("shards", [])
        print(f"Packed {len(shard_list)} inline shard(s) (mode={res.get('effective_mode', args.mode)}, max_kb={args.max_kb}).")
        for i, sh in enumerate(shard_list, 1):
            size = sh.get("bytes", 0)
            label = sh.get("agent", f"shard-{i}")
            print(f"  - {label}: {size} B ({sh.get('file_count', 0)} files)")
    return 0 if res.get("ok") else 1
