#!/usr/bin/env python3
"""pack_repo_snapshot.py — Lightweight Auto-Sharded Source Snapshot Packer for Gemini App Cloud Subagents.

Bundled with `gemini-workflow`. Compatible with Python 3.9-3.13+ (including macOS /usr/bin/python3).
Supports:
  - `--auto-3hop`: auto-packs touched files + 1-hop Python imports + core auth/config contracts into 1 compact archive (<1.5 MB).
  - `--extra-file`: bundles external workspace artifacts (e.g. `review_3hop.md`) into `.snapshot_meta/` for single-shot `AsUri` upload.
  - Auto-sharding (`--max-part-mb`, default 8.0 MB) for full-repo snapshots.
"""
from __future__ import annotations

import argparse
import io
import json
import pathlib
import re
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


def _normalize_tarinfo(info: tarfile.TarInfo) -> tarfile.TarInfo:
    """Zero volatile metadata so identical source trees yield byte-identical .tar.gz archives."""
    info.mtime = 0
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    return info


_CLOUD_BOOTSTRAP_SH = """#!/usr/bin/env bash
set -euo pipefail
if [ ! -d .git ]; then
  git init -q && git config user.email "swarm@local" && git config user.name "Swarm"
  git add -A && git commit -q -m base
fi
PY_VER="$(python3 -V 2>&1 || true)"
HAS_PYTEST="$(python3 -c 'import pytest; print("yes")' 2>/dev/null || echo no)"
NODE_VER="$(node -v 2>/dev/null || echo none)"
echo "CLOUD_ENV: python=${PY_VER} pytest=${HAS_PYTEST} node=${NODE_VER}"
"""


def _add_bytes(tf: tarfile.TarFile, arcname: str, data: bytes, mode: int = 0o644) -> None:
    info = tarfile.TarInfo(name=arcname)
    info.size = len(data)
    info.mode = mode
    info.mtime = 0
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    tf.addfile(info, io.BytesIO(data))


def _shard_path(base_out: pathlib.Path, idx: int, total: int) -> pathlib.Path:
    if total == 1:
        return base_out
    name = base_out.name
    if name.endswith(".tar.gz"):
        stem = name[:-7]
        return base_out.with_name(f"{stem}.part{idx:02d}.tar.gz")
    return base_out.with_name(f"{base_out.stem}.part{idx:02d}{base_out.suffix}")



def _extract_2hop_callee_bodies(
    repo: pathlib.Path,
    selected: list[tuple[str, pathlib.Path, int]],
    max_fn_lines: int = 120,
    max_total_bytes: int = 150 * 1024,
) -> str:
    """Extract bounded 1-2 hop imported Python callee function bodies for Cloud subagent visibility."""
    import ast as _ast
    blocks: list[str] = []
    seen_keys: set[tuple[str, str]] = set()
    total_bytes = 0

    for rel, fp, _ in selected:
        if not rel.endswith(".py"):
            continue
        try:
            tree = _ast.parse(fp.read_text("utf-8", errors="replace"), filename=rel)
        except SyntaxError:
            continue
        for node in _ast.walk(tree):
            if not isinstance(node, _ast.ImportFrom) or not node.module:
                continue
            mod_rel = node.module.replace(".", "/")
            cand = next(
                (
                    c
                    for c in (
                        repo / f"{mod_rel}.py",
                        repo / f"backend/{mod_rel}.py",
                        repo / f"{mod_rel}/__init__.py",
                        repo / f"backend/{mod_rel}/__init__.py",
                    )
                    if c.is_file()
                ),
                None,
            )
            if cand is None:
                continue
            crel = str(cand.relative_to(repo))
            if crel == rel:
                continue
            try:
                clines = cand.read_text("utf-8", errors="replace").splitlines()
                ctree = _ast.parse("\n".join(clines), filename=crel)
            except SyntaxError:
                continue
            wanted = {a.name for a in node.names}
            for cn in ctree.body:
                if isinstance(cn, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)) and cn.name in wanted:
                    key = (crel, cn.name)
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    s_ln = max(1, getattr(cn, "lineno", 1))
                    e_ln = min(len(clines), getattr(cn, "end_lineno", s_ln + 40))
                    if e_ln - s_ln + 1 > max_fn_lines:
                        e_ln = s_ln + max_fn_lines - 1
                        trunc = "\n# ... (truncated to 120L cap)"
                    else:
                        trunc = ""
                    snippet = f"### `{crel}:{s_ln}-{e_ln}` (`{cn.name}`)\n```python\n" + "\n".join(clines[s_ln - 1 : e_ln]) + trunc + "\n```\n"
                    b_sz = len(snippet.encode("utf-8"))
                    if total_bytes + b_sz > max_total_bytes:
                        return "\n".join(blocks)
                    blocks.append(snippet)
                    total_bytes += b_sz
    return "\n".join(blocks)


def _load_cloud_core_files(repo: pathlib.Path) -> list[str]:
    """Read optional `cloud_core_files` from `.gemini-devkit.json` plus generic project metadata files."""
    core_refs: list[str] = []
    for meta_file in ("AGENTS.md", "CLAUDE.md", "pyproject.toml", "pytest.ini", "package.json"):
        p = repo / meta_file
        if p.is_file() and p.stat().st_size <= 128 * 1024:
            core_refs.append(meta_file)
    cfg_p = repo / ".gemini-devkit.json"
    if cfg_p.is_file():
        try:
            cfg = json.loads(cfg_p.read_text("utf-8"))
            for rel in cfg.get("cloud_core_files", []):
                if isinstance(rel, str) and (repo / rel).is_file() and rel not in core_refs:
                    core_refs.append(rel)
        except Exception:
            pass
    return core_refs


def _discover_auto_3hop_scope(
    repo: pathlib.Path,
    base_ref: str,
    max_files: int = 250,
    cloud_testable: bool = False,
) -> tuple[list[str], int]:
    """Resolve priority-ordered touched files + core contracts + 1-hop Python imports + domain tests."""
    touched: set[str] = set()
    st = subprocess.run(["git", "-c", "core.quotepath=false", "status", "-uall", "--porcelain"], cwd=repo, capture_output=True, text=True, check=False)
    for raw in st.stdout.splitlines():
        if len(raw) >= 4 and "D" not in raw[:2]:
            rel = raw[3:].strip().strip('"').split(" -> ")[-1].strip('"')
            if (repo / rel).is_file():
                touched.add(rel)
    if not touched:
        df = subprocess.run(["git", "-c", "core.quotepath=false", "diff", "--name-only", base_ref], cwd=repo, capture_output=True, text=True, check=False)
        for ln in df.stdout.splitlines():
            rel = ln.strip().strip('"')
            if rel and (repo / rel).is_file():
                touched.add(rel)

    core_refs = _load_cloud_core_files(repo)
    if cloud_testable:
        for cf in ("conftest.py", "tests/conftest.py", "backend/conftest.py", "backend/tests/conftest.py"):
            if (repo / cf).is_file() and cf not in core_refs:
                core_refs.append(cf)

    imports_1hop: set[str] = set()
    domain_tests: set[str] = set()
    # Pre-index test files ONCE in memory (O(M) instead of O(T*M) nested rglob per touched file!)
    indexed_tests: list[tuple[str, str]] = []
    if cloud_testable:
        for root_name in ("tests", "backend/tests"):
            troot = repo / root_name
            if troot.is_dir():
                for tf in sorted(troot.rglob("*.py")):
                    tname = tf.name.lower()
                    if "test" in tname:
                        indexed_tests.append((tname, str(tf.relative_to(repo))))

    import_re = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_][A-Za-z0-9_.]+)", re.M)
    ts_import_re = re.compile(r"""(?:from|import)\s*(?:\(\s*)?['"]((?:\.\.?/|@/)[^'"]+)['"]""")
    for rel in sorted(touched):
        fp = repo / rel
        if not fp.is_file():
            continue
        if fp.suffix in (".ts", ".tsx", ".js", ".jsx"):
            txt = fp.read_text("utf-8", errors="replace")
            for raw_spec in ts_import_re.findall(txt):
                if raw_spec.startswith("@/"):
                    sub = raw_spec[2:]
                    bases = [repo / "frontend" / "src" / sub, repo / "src" / sub]
                else:
                    bases = [(fp.parent / raw_spec).resolve()]
                for b in bases:
                    for cand in (
                        b,
                        b.with_suffix(".ts"),
                        b.with_suffix(".tsx"),
                        b.with_suffix(".js"),
                        b.with_suffix(".jsx"),
                        b / "index.ts",
                        b / "index.tsx",
                    ):
                        if cand.is_file() and cand.is_relative_to(repo):
                            imports_1hop.add(cand.relative_to(repo).as_posix())
                            break
            continue
        if fp.suffix != ".py":
            continue
        txt = fp.read_text("utf-8", errors="replace")
        for mod in import_re.findall(txt):
            mod_rel = mod.replace(".", "/")
            for prefix in ("", "backend/", "src/"):
                for cand in (f"{prefix}{mod_rel}.py", f"{prefix}{mod_rel}/__init__.py"):
                    if (repo / cand).is_file():
                        imports_1hop.add(cand)
                        break
        stem = fp.stem
        for tcand in (
            f"tests/test_{stem}.py",
            f"tests/{fp.parent.name}/test_{stem}.py",
            f"backend/tests/test_{stem}.py",
            f"backend/tests/{fp.parent.name}/test_{stem}.py",
        ):
            if (repo / tcand).is_file():
                domain_tests.add(tcand)
        if cloud_testable and indexed_tests:
            low_stem = stem.lower()
            matched_cnt = 0
            for tname, trel in indexed_tests:
                if low_stem in tname:
                    domain_tests.add(trel)
                    matched_cnt += 1
                    if matched_cnt >= 6:
                        break

    ordered: list[str] = []
    seen: set[str] = set()
    for bucket in (sorted(touched), core_refs, sorted(imports_1hop), sorted(domain_tests)):
        for rel in bucket:
            if rel not in seen:
                seen.add(rel)
                ordered.append(rel)

    if max_files > 0 and len(ordered) > max_files:
        return ordered[:max_files], len(ordered) - max_files
    return ordered, 0


def _compute_snapshot_input_hash(
    selected: list[tuple[str, pathlib.Path, int]],
    status_bytes: bytes,
    diff_bytes: bytes,
    extra_files: list[str],
    max_part_mb: float,
    out_format: str = "tar.gz",
    callee_bytes: bytes = b"",
) -> str:
    import hashlib
    h = hashlib.sha256()
    h.update(f"snap_v3|fmt={out_format}|part={max_part_mb}".encode("utf-8"))
    use_content_hash = len(selected) <= 300
    for rel, fp, sz in selected:
        try:
            if use_content_hash:
                fh = hashlib.sha256(fp.read_bytes()).hexdigest()[:16]
                h.update(f"|f:{rel}:{sz}:{fh}".encode("utf-8", "surrogateescape"))
            else:
                st = fp.stat()
                h.update(f"|f:{rel}:{st.st_mtime_ns}:{sz}".encode("utf-8", "surrogateescape"))
        except OSError:
            pass
    h.update(b"|st:")
    h.update(hashlib.sha256(status_bytes).digest())
    h.update(b"|df:")
    h.update(hashlib.sha256(diff_bytes).digest())
    if callee_bytes:
        h.update(b"|cal:")
        h.update(hashlib.sha256(callee_bytes).digest())
    for ef in sorted(extra_files):
        ep = pathlib.Path(ef).expanduser().resolve()
        if ep.is_file():
            h.update(b"|ef:")
            h.update(ep.name.encode("utf-8"))
            h.update(hashlib.sha256(ep.read_bytes()).digest())
    return h.hexdigest()[:24]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pack auto-sharded source snapshot (.tar.gz) for Cloud sandbox subagents.")
    ap.add_argument("--repo", default=".", help="Path to git repository root")
    ap.add_argument("--out", required=True, help="Output path (.md/.txt for zero-popup plain-text bundle, or .tar.gz)")
    ap.add_argument("--format", choices=("auto", "bundle-md", "tar.gz"), default="auto", help="Output format: auto detects .md/.txt as bundle-md (zero-popup plain text), else tar.gz")
    ap.add_argument("--scope", nargs="*", default=[], help="Optional repo-relative subdirectories/files to limit snapshot")
    ap.add_argument("--auto-3hop", action="store_true", help="Auto-pack touched files + 1-hop Python imports + core auth/config contracts")
    ap.add_argument("--cloud-testable", action="store_true", help="Bundle matching tests, conftest/pyproject, and _ast_probes.py for Cloud VM pytest + static checks")
    ap.add_argument("--max-files", type=int, default=0, help="Max files in --auto-3hop closure (default: 250 when --auto-3hop is set, 0 = unlimited)")
    ap.add_argument("--extra-file", action="append", default=[], help="Optional external file(s) (e.g. review_3hop.md) to bundle into .snapshot_meta/")
    ap.add_argument("--max-file-mb", type=float, default=1.0, help="Skip individual files larger than this MB (default: 1.0)")
    ap.add_argument("--max-part-mb", type=float, default=8.0, help="Target max compressed MB per .tar.gz shard (default: 8.0)")
    ap.add_argument("--base", default="HEAD", help="Git ref for .snapshot_meta/git_diff.patch (default: HEAD)")
    ap.add_argument("--include-binaries", action="store_true", help="Do not skip binary media/office extensions")
    ap.add_argument("--no-diff-meta", action="store_true", help="Omit .snapshot_meta/git_status.txt and git_diff.patch")
    ap.add_argument("--no-cache", action="store_true", help="Rebuild archive even if deterministic snapshot hash matches")
    ap.add_argument("--json", action="store_true", help="Print JSON summary of generated shard paths")
    ns = ap.parse_args(argv)

    t0 = time.monotonic()
    repo = pathlib.Path(ns.repo).resolve()
    out_p = pathlib.Path(ns.out).expanduser().resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    max_file_bytes = int(ns.max_file_mb * 1024 * 1024)
    target_raw_per_shard = max(4 * 1024 * 1024, int(ns.max_part_mb * 4.0 * 1024 * 1024))

    effective_scope = list(ns.scope)
    files_capped = 0
    if ns.auto_3hop or ns.cloud_testable:
        cap = ns.max_files if ns.max_files > 0 else 250
        auto_files, files_capped = _discover_auto_3hop_scope(
            repo, ns.base, max_files=cap, cloud_testable=bool(ns.cloud_testable)
        )
        effective_scope.extend(auto_files)
        effective_scope = sorted(dict.fromkeys(effective_scope))
    extra_files = list(ns.extra_file)
    if ns.cloud_testable:
        ws_dir = pathlib.Path(__file__).resolve().parents[2] / "gemini-workspace/scripts"
        for probe_name in ("_ast_probes.py", "_ast_probes_rules.py", "_ast_probes_types.py"):
            probe_p = ws_dir / probe_name
            if probe_p.is_file() and str(probe_p) not in extra_files:
                extra_files.append(str(probe_p))

    cmd = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    if effective_scope:
        cmd.extend(["--", *effective_scope])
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
    base_rev = str(ns.base).strip()
    if not ns.no_diff_meta and (
        not base_rev
        or base_rev.startswith("-")
        or "...." in base_rev
        or not re.fullmatch(
            r"^[A-Za-z0-9_./~^@][A-Za-z0-9_./~^@-]*(?:\.\.\.?[A-Za-z0-9_./~^@][A-Za-z0-9_./~^@-]*)?$",
            base_rev,
        )
    ):
        print(json.dumps({"ok": False, "error": f"INVALID_GIT_BASE: unsafe git revision `{ns.base}`"}))
        return 2
    diff_truncated = False
    if not ns.no_diff_meta:
        st = subprocess.run(["git", "status", "-uall", "--short"], cwd=repo, capture_output=True, check=False)
        if st.returncode == 0:
            status_bytes = st.stdout
        df = subprocess.run(["git", "diff", "--no-ext-diff", "-U5", base_rev, "--"], cwd=repo, capture_output=True, check=False)
        if df.returncode == 0:
            if len(df.stdout) > 512 * 1024:
                diff_truncated = True
                diff_bytes = df.stdout[: 512 * 1024] + b"\n# ... [DIFF TRUNCATED at 512 KB]\n"
            else:
                diff_bytes = df.stdout

    out_format = ns.format
    if out_format == "auto":
        out_format = "bundle-md" if out_p.suffix.lower() in {".md", ".txt"} else "tar.gz"
    callee_md = _extract_2hop_callee_bodies(repo, selected) if ns.auto_3hop else ""
    snap_hash = _compute_snapshot_input_hash(
        selected,
        status_bytes,
        diff_bytes,
        extra_files,
        ns.max_part_mb,
        out_format,
        callee_bytes=callee_md.encode("utf-8") if callee_md else b"",
    )
    cache_hit = False
    archive_records: list[dict[str, object]] = []
    total_shards = len(shards)

    cache = None
    if not ns.no_cache:
        try:
            ws_scripts = pathlib.Path(__file__).resolve().parents[2] / "gemini-workspace/scripts"
            if ws_scripts.is_dir() and str(ws_scripts) not in sys.path:
                sys.path.insert(0, str(ws_scripts))
            from _cache_store import DevkitCache
            cache = DevkitCache(repo, disabled=False)
            cached = cache.get_kv("repo_snapshot_v1", f"{out_p}:{snap_hash}")
            if isinstance(cached, list) and cached and all(pathlib.Path(str(a["path"])).is_file() for a in cached):
                archive_records = cached
                cache_hit = True
        except Exception:
            cache = None

    if not cache_hit:
        import gzip
        for idx, items in enumerate(shards, 1):
            sp = _shard_path(out_p, idx, total_shards)
            if out_format == "bundle-md":
                with sp.open("w", encoding="utf-8", newline="\n") as out_fh:
                    out_fh.write(f"# Repo Snapshot Bundle (Shard {idx}/{total_shards})\n\n")
                    if idx == 1:
                        if not ns.no_diff_meta:
                            if status_bytes:
                                out_fh.write("=== FILE: .snapshot_meta/git_status.txt ===\n")
                                out_fh.write(status_bytes.decode("utf-8", "replace").rstrip("\n") + "\n\n")
                            if diff_bytes:
                                out_fh.write("=== FILE: .snapshot_meta/git_diff.patch ===\n")
                                out_fh.write(diff_bytes.decode("utf-8", "replace").rstrip("\n") + "\n\n")
                        for ef in sorted(extra_files):
                            ep = pathlib.Path(ef).expanduser().resolve()
                            if ep.is_file():
                                out_fh.write(f"=== FILE: .snapshot_meta/{ep.name} ===\n")
                                out_fh.write(ep.read_text("utf-8", errors="replace").rstrip("\n") + "\n\n")
                        if callee_md.strip():
                            out_fh.write("=== FILE: .snapshot_meta/callee_bodies_2hop.md ===\n")
                            out_fh.write(callee_md.rstrip("\n") + "\n\n")
                    for rel, fp, _ in items:
                        out_fh.write(f"=== FILE: {rel} ===\n")
                        out_fh.write(fp.read_text("utf-8", errors="replace").rstrip("\n") + "\n\n")
            else:
                with sp.open("wb") as raw_fh, gzip.GzipFile(filename="", mode="wb", fileobj=raw_fh, compresslevel=6, mtime=0) as gz:
                    with tarfile.open(fileobj=gz, mode="w") as tf:
                        for rel, fp, _ in items:
                            tf.add(fp, arcname=rel, recursive=False, filter=_normalize_tarinfo)
                        if idx == 1:
                            if not ns.no_diff_meta:
                                if status_bytes:
                                    _add_bytes(tf, ".snapshot_meta/git_status.txt", status_bytes)
                                if diff_bytes:
                                    _add_bytes(tf, ".snapshot_meta/git_diff.patch", diff_bytes)
                            for ef in sorted(extra_files):
                                ep = pathlib.Path(ef).expanduser().resolve()
                                if ep.is_file():
                                    tf.add(ep, arcname=f".snapshot_meta/{ep.name}", recursive=False, filter=_normalize_tarinfo)
                            if callee_md.strip():
                                _add_bytes(tf, ".snapshot_meta/callee_bodies_2hop.md", callee_md.encode("utf-8"))
                            if ns.cloud_testable:
                                _add_bytes(tf, ".snapshot_meta/bootstrap.sh", _CLOUD_BOOTSTRAP_SH.encode("utf-8"), mode=0o755)
            archive_records.append({
                "path": str(sp),
                "files": len(items),
                "size_mb": round(sp.stat().st_size / (1024 * 1024), 2),
            })
        if cache is not None:
            cache.set_kv("repo_snapshot_v1", f"{out_p}:{snap_hash}", archive_records)
    if cache is not None:
        cache.close()

    elapsed = round(time.monotonic() - t0, 2)
    total_mb = round(sum(float(a["size_mb"]) for a in archive_records), 2)
    summary = {
        "ok": True,
        "repo": str(repo),
        "auto_3hop": bool(ns.auto_3hop),
        "cloud_testable": bool(ns.cloud_testable),
        "snapshot_sha256": snap_hash,
        "cache_hit": cache_hit,
        "shard_count": total_shards,
        "total_size_mb": total_mb,
        "files_included": len(selected),
        "files_capped": files_capped,
        "files_excluded": skipped_excluded,
        "files_skipped_large": skipped_large,
        "diff_truncated": diff_truncated,
        "elapsed_sec": elapsed,
        "archives": archive_records,
    }
    if ns.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        names = ", ".join(f"{pathlib.Path(str(a['path'])).name} ({a['size_mb']} MB)" for a in archive_records)
        hit_tag = " [cached]" if cache_hit else ""
        print(
            f"Packed repo snapshot ({total_shards} shard(s), {total_mb:.2f} MB total, "
            f"{len(selected)} files, {skipped_excluded} excluded, {skipped_large} >{ns.max_file_mb}MB skipped, {elapsed}s){hit_tag}: {names}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
