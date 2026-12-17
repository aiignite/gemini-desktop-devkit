#!/usr/bin/env python3
"""pack_repo_snapshot.py — Lightweight Auto-Sharded Full-Repo Source Snapshot Packer for Cloud Sandbox Subagents.

Bundled with `run-workflow`. Compatible with Python 3.9-3.13+ (including macOS /usr/bin/python3).
Creates compact `.tar.gz` archive(s) containing tracked + untracked non-ignored source/config/doc files
(reflecting staged, unstaged, and untracked changes while excluding deleted files, `.git`, `.venv`,
`node_modules`, `.env*`, build caches, `uploads/`, `static/`, `public/`, `outputs/`, binary media/office
assets, and oversized files), plus `.snapshot_meta/git_status.txt` and `.snapshot_meta/git_diff.patch`.

Auto-sharding (`--max-part-mb`, default 8.0 MB compressed / ~32 MB uncompressed per shard) guarantees
every archive stays fast and timeout-free over `client:view_file(AsUri=true)` -> `materialize_contrib`,
even on 15,000+ file enterprise monorepos. Small/medium repos produce a single `<out>.tar.gz`.
"""
from __future__ import annotations

import argparse
import io
import json
import pathlib
import subprocess
import sys
import tarfile
import time

if sys.version_info < (3, 9):
    raise SystemExit("pack_repo_snapshot.py requires Python 3.9+.")

EXCLUDE_DIRS = frozenset({
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    "target",
    "coverage",
    "outputs",
    "uploads",
    ".next",
    ".nuxt",
    ".tmp_agent",
    "backups",
})

EXCLUDE_PREFIXES = (
    "backend/.venv/",
    "backend/static/",
    "backend/uploads/",
    "frontend/dist/",
    "frontend/public/",
    "docs/presentations/",
    "packages/gemini-desktop-devkit/dist/",
    ".hcm_",
    "_tmp",
    "tmp_",
)

BINARY_AND_CACHE_SUFFIXES = (
    ".pyc", ".pyo", ".pyd", ".so", ".dll", ".dylib", ".exe", ".bin", ".o", ".a",
    ".whl", ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar",
    ".glb", ".gltf", ".stl", ".step", ".stp", ".obj", ".fbx", ".blend",
    ".db", ".sqlite", ".sqlite3", ".parquet", ".arrow",
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico", ".tiff", ".psd",
    ".mp4", ".mov", ".avi", ".mkv", ".webm", ".mp3", ".wav", ".m4a", ".flac", ".ogg",
    ".pdf", ".xlsx", ".xls", ".xlsm", ".pptx", ".ppt", ".docx", ".doc",
    ".ttf", ".otf", ".woff", ".woff2", ".eot",
    ".log", ".DS_Store",
)


def _should_exclude(rel: str, include_binaries: bool = False) -> bool:
    if not rel or rel.startswith(EXCLUDE_PREFIXES):
        return True
    parts = rel.split("/")
    if any(p in EXCLUDE_DIRS for p in parts[:-1]):
        return True
    name = parts[-1]
    lower_name = name.lower()
    if name == ".env" or name.startswith(".env."):
        if not lower_name.endswith((".example", ".template", ".sample")):
            return True
    if not include_binaries and lower_name.endswith(BINARY_AND_CACHE_SUFFIXES):
        return True
    return False


def _add_bytes(tf: tarfile.TarFile, arcname: str, data: bytes) -> None:
    info = tarfile.TarInfo(name=arcname)
    info.size = len(data)
    info.mtime = int(time.time())
    tf.addfile(info, io.BytesIO(data))


def _shard_path(base_out: pathlib.Path, idx: int, total: int) -> pathlib.Path:
    if total == 1:
        return base_out
    name = base_out.name
    if name.endswith(".tar.gz"):
        stem = name[:-7]
        return base_out.with_name(f"{stem}.part{idx:02d}.tar.gz")
    return base_out.with_name(f"{base_out.stem}.part{idx:02d}{base_out.suffix}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Pack auto-sharded full-repo source snapshot (.tar.gz) for Cloud sandbox subagents.")
    ap.add_argument("--repo", default=".", help="Path to git repository root")
    ap.add_argument("--out", required=True, help="Output .tar.gz path (sharded as .part01.tar.gz if needed)")
    ap.add_argument("--scope", nargs="*", default=[], help="Optional repo-relative subdirectories/files to limit snapshot")
    ap.add_argument("--max-file-mb", type=float, default=1.0, help="Skip individual files larger than this MB (default: 1.0)")
    ap.add_argument("--max-part-mb", type=float, default=8.0, help="Target max compressed MB per .tar.gz shard (default: 8.0)")
    ap.add_argument("--base", default="HEAD", help="Git ref for .snapshot_meta/git_diff.patch (default: HEAD)")
    ap.add_argument("--include-binaries", action="store_true", help="Do not skip binary media/office extensions")
    ap.add_argument("--no-diff-meta", action="store_true", help="Omit .snapshot_meta/git_status.txt and git_diff.patch")
    ap.add_argument("--json", action="store_true", help="Print JSON summary of generated shard paths")
    ns = ap.parse_args()

    t0 = time.monotonic()
    repo = pathlib.Path(ns.repo).resolve()
    out_p = pathlib.Path(ns.out).expanduser().resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    max_file_bytes = int(ns.max_file_mb * 1024 * 1024)
    # Typical source text compresses ~4x with gzip level 6
    target_raw_per_shard = max(4 * 1024 * 1024, int(ns.max_part_mb * 4.0 * 1024 * 1024))

    cmd = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    if ns.scope:
        cmd.extend(["--", *ns.scope])
    proc = subprocess.run(cmd, cwd=repo, capture_output=True, check=False)
    if proc.returncode != 0:
        raise SystemExit(f"git ls-files failed in {repo}: {proc.stderr.decode('utf-8', 'replace')}")

    raw_paths = [p.decode("utf-8", "surrogateescape") for p in proc.stdout.split(b"\x00") if p]
    selected: list[tuple[str, pathlib.Path, int]] = []
    skipped_large = 0
    skipped_excluded = 0

    for rel in sorted(dict.fromkeys(raw_paths)):
        if _should_exclude(rel, include_binaries=ns.include_binaries):
            skipped_excluded += 1
            continue
        fp = repo / rel
        if not fp.is_file() or fp.is_symlink():
            continue
        try:
            sz = fp.stat().st_size
        except OSError:
            continue
        if sz > max_file_bytes:
            skipped_large += 1
            continue
        selected.append((rel, fp, sz))

    # Partition into raw-byte-balanced shards
    shards: list[list[tuple[str, pathlib.Path, int]]] = []
    cur_shard: list[tuple[str, pathlib.Path, int]] = []
    cur_raw = 0
    for item in selected:
        if cur_shard and cur_raw + item[2] > target_raw_per_shard:
            shards.append(cur_shard)
            cur_shard = []
            cur_raw = 0
        cur_shard.append(item)
        cur_raw += item[2]
    if cur_shard or not shards:
        shards.append(cur_shard)

    status_bytes = b""
    diff_bytes = b""
    if not ns.no_diff_meta:
        st = subprocess.run(["git", "status", "-uall", "--short"], cwd=repo, capture_output=True, check=False)
        if st.returncode == 0:
            status_bytes = st.stdout
        df = subprocess.run(["git", "diff", "--no-ext-diff", "-U5", ns.base], cwd=repo, capture_output=True, check=False)
        if df.returncode == 0:
            diff_bytes = df.stdout[: 512 * 1024]

    archive_records: list[dict[str, object]] = []
    total_shards = len(shards)
    for idx, items in enumerate(shards, 1):
        sp = _shard_path(out_p, idx, total_shards)
        with tarfile.open(sp, "w:gz", compresslevel=6) as tf:
            for rel, fp, _ in items:
                tf.add(fp, arcname=rel, recursive=False)
            if idx == 1 and not ns.no_diff_meta:
                if status_bytes:
                    _add_bytes(tf, ".snapshot_meta/git_status.txt", status_bytes)
                if diff_bytes:
                    _add_bytes(tf, ".snapshot_meta/git_diff.patch", diff_bytes)
        archive_records.append({
            "path": str(sp),
            "files": len(items),
            "size_mb": round(sp.stat().st_size / (1024 * 1024), 2),
        })

    elapsed = round(time.monotonic() - t0, 2)
    total_mb = round(sum(float(a["size_mb"]) for a in archive_records), 2)
    summary = {
        "ok": True,
        "repo": str(repo),
        "shard_count": total_shards,
        "total_size_mb": total_mb,
        "files_included": len(selected),
        "files_excluded": skipped_excluded,
        "files_skipped_large": skipped_large,
        "elapsed_sec": elapsed,
        "archives": archive_records,
    }
    if ns.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        names = ", ".join(f"{pathlib.Path(str(a['path'])).name} ({a['size_mb']} MB)" for a in archive_records)
        print(
            f"Packed repo snapshot ({total_shards} shard(s), {total_mb:.2f} MB total, "
            f"{len(selected)} files, {skipped_excluded} excluded, {skipped_large} >{ns.max_file_mb}MB skipped, {elapsed}s): {names}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
