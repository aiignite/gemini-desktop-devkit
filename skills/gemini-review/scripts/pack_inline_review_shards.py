#!/usr/bin/env python3
"""pack_inline_review_shards.py — 1-Second Deterministic <=26KB Inline Shard Packer for Cloud Review & Swarm.

Pure Python 3.9+ stdlib. Eliminates ad-hoc Python trial-and-error against the 28 KB inline
prompt cap when `generalist` Cloud subagents lack `materialize_contrib`.

Features:
  1. Hard mathematical byte cap: every shard `prompt_bundle` is strictly `<= max_kb * 1024` UTF-8 bytes
     (default 26 KB, max 28 KB) using `git diff --no-ext-diff --unified=3` + bounded new untracked files.
  2. Prefix KV-Cache optimal: places a byte-identical `[SHARED_REVIEW_PREFIX]` (file index + compact
     contracts) at the top of all 1..3 shards; when the entire diff fits in `<= max_kb`, shares the
     exact byte-identical diff across tracks with only the 3-line track mission differing at the bottom.
  3. 3 orthogonal red-team tracks (`@rev-seams`, `@rev-security`, `@rev-tests`) with smart file routing
     and balanced overflow distribution.
  4. Optional `--workspace-dir <abs_path>`: writes `artifacts/review/shard_{1..k}.md` and returns ready
     `client:write_to_file` flat per-reviewer rows for Mac-local `artifacts/planner/task.md`.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
from typing import Any

_UNEXPANDED_VAR_RE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*|\$\{[^}]+\}")
_SKIP_EXTS = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".pdf", ".zip", ".tar", ".gz",
    ".glb", ".gltf", ".stl", ".step", ".stp", ".woff", ".woff2", ".ttf", ".pyc", ".pyo",
    ".sqlite", ".sqlite3", ".db", ".lock", ".tsbuildinfo",
})
_SKIP_DIRS = frozenset({
    "__pycache__", "node_modules", ".git", ".venv", "venv", "dist", "build", ".pytest_cache",
})

_TRACKS: tuple[dict[str, str], ...] = (
    {
        "track": "seams",
        "agent": "@rev-seams",
        "mission": (
            "Hunt Broken Seams, Undefined Names (F821), Cross-Layer DTO/API/Enum Parity, "
            "Route Shadowing, and Unwired Entrypoints. Return <= 4 KB ranked findings (file:line + "
            "What/Problem/Fix/If skipped) + Verdict: Ship|Hold."
        ),
    },
    {
        "track": "security",
        "agent": "@rev-security",
        "mission": (
            "Hunt Security Holes, RBAC/IDOR Gaps, Fail-Open Gates, Path/Shell Injection, "
            "DB Migration/Savepoint/Multi-Worker State Races, and Production Fakery/Stubs. "
            "Return <= 4 KB ranked findings (file:line + 4-part) + Verdict: Ship|Hold."
        ),
    },
    {
        "track": "tests",
        "agent": "@rev-tests",
        "mission": (
            "Hunt Tautological/Fake-Green Tests, Missing Negative/Boundary Cases, "
            "N+1/Event-Loop Scale Stalls, Doc-vs-Code Drift, and Dead/Lean Waste. "
            "Return <= 4 KB ranked findings (file:line + 4-part) + Verdict: Ship|Hold."
        ),
    },
)


def _utf8_truncate(text: str, max_bytes: int, marker: str = "\n... [TRUNCATED]\n") -> tuple[str, bool]:
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text, False
    m_bytes = marker.encode("utf-8")
    keep = max(0, max_bytes - len(m_bytes))
    clipped = raw[:keep].decode("utf-8", errors="ignore").rstrip()
    return clipped + marker, True


def _check_abs_path(raw: str, label: str) -> tuple[pathlib.Path | None, str]:
    s = (raw or "").strip()
    if not s:
        return None, ""
    exp = os.path.expandvars(s)
    if _UNEXPANDED_VAR_RE.search(exp):
        return None, (
            f"UNEXPANDED_ENV_VAR: `{label}` contains unset shell variable `{s}`. "
            "Pass a resolved absolute path."
        )
    return pathlib.Path(exp).expanduser().resolve(), ""


def _should_skip_rel(rel: str) -> bool:
    norm = rel.replace("\\", "/").lstrip("./")
    parts = norm.split("/")
    if any(p in _SKIP_DIRS for p in parts):
        return True
    suffix = pathlib.PurePosixPath(norm).suffix.lower()
    if suffix in _SKIP_EXTS:
        return True
    base = parts[-1].lower()
    if base in {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "uv.lock"}:
        return True
    return False


def _git_out(repo: pathlib.Path, args: list[str]) -> str:
    r = subprocess.run(
        ["git", "--no-pager", "-c", "core.quotepath=false", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    return r.stdout or ""


def _discover_changed_files(repo: pathlib.Path, base: str, explicit_files: list[str] | None) -> list[str]:
    if explicit_files:
        out = [f.strip().replace("\\", "/").lstrip("./") for f in explicit_files if f.strip()]
        return sorted(dict.fromkeys(f for f in out if not _should_skip_rel(f)))
    changed: set[str] = set()
    if ".." in base:
        diff_names = _git_out(repo, ["diff", "--no-ext-diff", "--name-only", base])
    else:
        diff_names = _git_out(repo, ["diff", "--no-ext-diff", "--name-only", base])
        if not diff_names.strip():
            diff_names = _git_out(repo, ["diff", "--no-ext-diff", "--name-only"])
    for ln in diff_names.splitlines():
        rel = ln.strip()
        if rel and not _should_skip_rel(rel):
            changed.add(rel)
    if ".." not in base:
        untracked = _git_out(repo, ["ls-files", "--others", "--exclude-standard"])
        for ln in untracked.splitlines():
            rel = ln.strip()
            if rel and not _should_skip_rel(rel):
                changed.add(rel)
    return sorted(changed)


def _get_file_diff(repo: pathlib.Path, rel: str, base: str) -> str:
    args = ["diff", "--no-ext-diff", "--unified=3", base, "--", rel]
    diff_txt = _git_out(repo, args).strip()
    if not diff_txt and ".." not in base:
        diff_txt = _git_out(repo, ["diff", "--no-ext-diff", "--unified=3", "--", rel]).strip()
    if diff_txt:
        return diff_txt
    fp = repo / rel
    if fp.is_file():
        try:
            body = fp.read_text("utf-8", errors="replace")
        except OSError:
            return ""
        head_lines = body.splitlines()[:220]
        added = "\n".join(f"+{ln}" for ln in head_lines)
        return f"--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1,{len(head_lines)} @@\n{added}"
    return ""


def _classify_track(rel: str, num_shards: int) -> int:
    if num_shards <= 1:
        return 0
    low = rel.lower()
    if num_shards >= 3 and (
        "test" in low or low.endswith((".md", ".rst")) or "/scripts/" in low or low.startswith("scripts/")
    ):
        return 2
    if any(
        k in low
        for k in ("auth", "perm", "rbac", "sec", "token", "migrat", "alembic", "model", "db", "lock", "gateway", "agent", "cache", "board")
    ):
        return 1
    return 0


def pack_inline_review_shards(
    repo: pathlib.Path,
    *,
    base: str = "HEAD",
    files: list[str] | None = None,
    contracts_file: str = "",
    max_kb: int = 26,
    shards: int = 3,
    workspace_dir: str = "",
) -> dict[str, Any]:
    """Build 1..3 strictly bounded `<= max_kb` UTF-8 inline review bundles for zero-retry Cloud fan-out."""
    repo_root = repo.resolve()
    ws_path, ws_err = _check_abs_path(workspace_dir, "workspace_dir")
    if ws_err:
        return {"ok": False, "error": ws_err}
    cf_path, cf_err = _check_abs_path(contracts_file, "contracts_file")
    if cf_err:
        return {"ok": False, "error": cf_err}

    eff_kb = max(4, min(int(max_kb), 28))
    max_bytes = eff_kb * 1024
    num_shards = max(1, min(int(shards), len(_TRACKS)))
    active_tracks = list(_TRACKS[:num_shards])

    changed = _discover_changed_files(repo_root, base, files)
    diffs: list[tuple[str, str]] = []
    for rel in changed:
        dtxt = _get_file_diff(repo_root, rel, base)
        if dtxt:
            diffs.append((rel, dtxt))

    contracts_txt = ""
    if cf_path is not None and cf_path.is_file():
        raw_c = cf_path.read_text("utf-8", errors="replace")
        contracts_txt, _ = _utf8_truncate(raw_c, max(1024, max_bytes // 4), "\n... [CONTRACTS TRUNCATED]\n")

    file_idx = "\n".join(f"- {rel}" for rel, _ in diffs[:60])
    if len(diffs) > 60:
        file_idx += f"\n- ... (+{len(diffs) - 60} more)"
    prefix_parts = [
        "[SHARED_REVIEW_BUNDLE — BYTE-IDENTICAL PREFIX | HARD STEP CAP <= 8 | READ-ONLY | NO client:* / NO NETWORK]",
        f"Base: {base} | Changed Files ({len(diffs)}):",
        file_idx or "(no diff detected)",
    ]
    if contracts_txt:
        prefix_parts.extend(["", "## Locked Contracts Excerpt", contracts_txt])
    shared_prefix = "\n".join(prefix_parts).rstrip() + "\n"
    shared_prefix, _ = _utf8_truncate(shared_prefix, max(1024, max_bytes // 3))

    full_diff_blob = "\n\n".join(f"### DIFF: {rel}\n```diff\n{dtxt}\n```" for rel, dtxt in diffs)
    max_mission_bytes = max(len(t["mission"].encode("utf-8")) for t in active_tracks) + 180

    # Fast mode: if entire diff fits inside 1 shard budget, share 100% byte-identical bundle across tracks!
    full_candidate = f"{shared_prefix}\n{full_diff_blob}\n"
    shared_all_mode = len(full_candidate.encode("utf-8")) + max_mission_bytes <= max_bytes

    buckets: list[list[tuple[str, str]]] = [[] for _ in range(num_shards)]
    if not shared_all_mode:
        bucket_sizes = [0] * num_shards
        for rel, dtxt in diffs:
            idx = _classify_track(rel, num_shards)
            # Balance overflow if target bucket already exceeds 2x smallest bucket
            min_idx = min(range(num_shards), key=lambda i: bucket_sizes[i])
            if bucket_sizes[idx] > max_bytes and bucket_sizes[min_idx] < bucket_sizes[idx]:
                idx = min_idx
            buckets[idx].append((rel, dtxt))
            bucket_sizes[idx] += len(dtxt.encode("utf-8"))

    out_dir = (ws_path / "artifacts" / "review") if ws_path is not None else None
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)

    shard_results: list[dict[str, Any]] = []
    for i, trk in enumerate(active_tracks):
        tail = (
            f"\n[TRACK_ASSIGNMENT]\n"
            f"Agent: {trk['agent']} ({trk['track']})\n"
            f"Mission: {trk['mission']}\n"
        )
        tail_bytes = len(tail.encode("utf-8"))
        prefix_bytes = len(shared_prefix.encode("utf-8"))
        diff_budget = max(512, max_bytes - prefix_bytes - tail_bytes - 32)

        if shared_all_mode:
            trk_files = [rel for rel, _ in diffs]
            diff_section = full_diff_blob
            truncated = False
        else:
            items = buckets[i]
            trk_files = [rel for rel, _ in items]
            parts: list[str] = []
            used = 0
            truncated = False
            per_file_cap = max(1024, diff_budget // max(1, len(items)))
            for rel, dtxt in items:
                rem = diff_budget - used
                if rem < 256:
                    truncated = True
                    break
                block_hdr = f"### DIFF: {rel}\n```diff\n"
                block_ftr = "\n```\n"
                avail = max(128, min(rem, max(per_file_cap, rem // 2)) - len(block_hdr.encode("utf-8")) - len(block_ftr.encode("utf-8")))
                clipped_d, was_cut = _utf8_truncate(dtxt, avail, "\n... [FILE DIFF TRUNCATED]\n")
                if was_cut:
                    truncated = True
                block = f"{block_hdr}{clipped_d}{block_ftr}"
                b_len = len(block.encode("utf-8"))
                if used + b_len > diff_budget:
                    block, _ = _utf8_truncate(block, max(128, diff_budget - used))
                    truncated = True
                parts.append(block)
                used += len(block.encode("utf-8"))
            diff_section = "\n".join(parts) if parts else "(No assigned file diffs in this shard; audit shared contracts & global invariants.)"

        bundle_body = f"{shared_prefix}\n{diff_section}\n"
        bundle_body, body_cut = _utf8_truncate(bundle_body, max_bytes - tail_bytes)
        prompt_bundle = bundle_body + tail
        if len(prompt_bundle.encode("utf-8")) > max_bytes:
            prompt_bundle, _ = _utf8_truncate(prompt_bundle, max_bytes)
            body_cut = True

        shard_path = ""
        if out_dir is not None:
            sp = out_dir / f"shard_{i + 1}_{trk['track']}.md"
            sp.write_text(prompt_bundle, encoding="utf-8")
            shard_path = str(sp.resolve())

        shard_results.append({
            "index": i + 1,
            "track": trk["track"],
            "agent": trk["agent"],
            "bytes": len(prompt_bundle.encode("utf-8")),
            "file_count": len(trk_files),
            "files": trk_files,
            "truncated": bool(truncated or body_cut),
            "shared_all_mode": shared_all_mode,
            "path": shard_path,
            "prompt_bundle": prompt_bundle,
        })

    task_rows = "\n".join(f"- [/] W3 {s['agent']} running ({s['file_count']} files, {s['bytes']} B)" for s in shard_results)
    return {
        "ok": True,
        "repo": str(repo_root),
        "base": base,
        "max_kb": eff_kb,
        "max_bytes": max_bytes,
        "total_changed_files": len(diffs),
        "shared_all_mode": shared_all_mode,
        "shards": shard_results,
        "overview_task_rows": task_rows,
        "overview_sync_hint": (
            "Dispatch all shards via `invoke_subagent` FIRST, update Mac-local `artifacts/planner/task.md` via "
            "`client:write_to_file` (NEVER unprefixed Cloud `write_to_file`), and run local `dev_fast_verify` "
            "during the ~20s Cloud review window."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pack 1..3 deterministic <=26KB inline review shards for Cloud subagents.")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--files", nargs="*", default=None)
    ap.add_argument("--contracts", default="")
    ap.add_argument("--max-kb", type=int, default=26)
    ap.add_argument("--shards", type=int, default=3)
    ap.add_argument("--workspace-dir", default="")
    ap.add_argument("--json", action="store_true")
    ns = ap.parse_args(argv)

    res = pack_inline_review_shards(
        pathlib.Path(ns.repo),
        base=ns.base,
        files=ns.files,
        contracts_file=ns.contracts,
        max_kb=ns.max_kb,
        shards=ns.shards,
        workspace_dir=ns.workspace_dir,
    )
    if ns.json or not res.get("ok"):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for s in res["shards"]:
            print(f"=== Shard {s['index']}: {s['agent']} ({s['bytes']} B, {s['file_count']} files) ===")
            if s["path"]:
                print(f"Saved: {s['path']}")
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
