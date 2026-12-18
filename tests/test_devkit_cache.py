from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time

DEVKIT_ROOT = pathlib.Path(__file__).resolve().parents[1]
FILE_OPS_SCRIPTS = DEVKIT_ROOT / "skills/gemini-file-ops/scripts"
WORKFLOW_SCRIPTS = DEVKIT_ROOT / "skills/gemini-workflow/scripts"
REVIEW_SCRIPTS = DEVKIT_ROOT / "skills/gemini-ponytail-review/scripts"
DESIGN_SCRIPTS = DEVKIT_ROOT / "skills/gemini-design/scripts"

if str(FILE_OPS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(FILE_OPS_SCRIPTS))

from _cache_store import DevkitCache, compute_worktree_fingerprint, resolve_cache_db_path  # noqa: E402
from _ast_probes import scan_python_ast_and_security  # noqa: E402
import verify_seams_and_gates as vsg  # noqa: E402


def _init_git_repo(tmp_path: pathlib.Path) -> pathlib.Path:
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo, check=True, capture_output=True)
    return repo


def test_cache_stored_strictly_out_of_repo(tmp_path: pathlib.Path, monkeypatch) -> None:
    repo = _init_git_repo(tmp_path)
    cache_root = tmp_path / "ext_cache"
    monkeypatch.setenv("DEVKIT_CACHE_DIR", str(cache_root))

    db_path = resolve_cache_db_path(repo)
    assert cache_root in db_path.parents
    assert repo not in db_path.parents

    with DevkitCache(repo) as cache:
        cache.set_kv("ns", "k1", {"ok": True})
        assert cache.get_kv("ns", "k1") == {"ok": True}

    # Verify target repo working tree has zero untracked cache files
    st = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, check=True)
    assert st.stdout.strip() == ""


def test_l1_file_cache_hit_touch_and_invalidation(tmp_path: pathlib.Path, monkeypatch) -> None:
    repo = _init_git_repo(tmp_path)
    monkeypatch.setenv("DEVKIT_CACHE_DIR", str(tmp_path / "cache"))

    py_file = repo / "backend/app/services/demo.py"
    py_file.parent.mkdir(parents=True)
    py_file.write_text("def ok():\n    return 1\n", encoding="utf-8")

    with DevkitCache(repo) as cache:
        cache.set_file("ast_probe_file", py_file, "backend/app/services/demo.py", "ver_a", {"issues": []})
        assert cache.get_file("ast_probe_file", py_file, "backend/app/services/demo.py", "ver_a") == {"issues": []}

        # Changing script_ver invalidates immediately
        assert cache.get_file("ast_probe_file", py_file, "backend/app/services/demo.py", "ver_b") is None

        # Touching mtime without changing content still hits via sha256 fallback
        st = py_file.stat()
        os.utime(py_file, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        assert cache.get_file("ast_probe_file", py_file, "backend/app/services/demo.py", "ver_a") == {"issues": []}

        # Changing 1 byte invalidates immediately
        py_file.write_text("def ok():\n    return 2\n", encoding="utf-8")
        assert cache.get_file("ast_probe_file", py_file, "backend/app/services/demo.py", "ver_a") is None


def test_l1_ast_probes_detects_fix_after_edit(tmp_path: pathlib.Path, monkeypatch) -> None:
    repo = _init_git_repo(tmp_path)
    monkeypatch.setenv("DEVKIT_CACHE_DIR", str(tmp_path / "cache"))

    svc = repo / "backend/app/services/bad_svc.py"
    svc.parent.mkdir(parents=True)
    svc.write_text("def run():\n    return undefined_var + 1\n", encoding="utf-8")

    issues1 = scan_python_ast_and_security(repo, ["backend/app/services/bad_svc.py"], use_cache=True)
    assert any("[UNDEFINED_NAME]" in i for i in issues1)

    # Second run hits cache and returns identical finding
    issues2 = scan_python_ast_and_security(repo, ["backend/app/services/bad_svc.py"], use_cache=True)
    assert issues2 == issues1

    # Fix file -> cache invalidates immediately and reports 0 findings
    svc.write_text("def run():\n    defined_var = 1\n    return defined_var + 1\n", encoding="utf-8")
    issues3 = scan_python_ast_and_security(repo, ["backend/app/services/bad_svc.py"], use_cache=True)
    assert issues3 == []


def test_l2_static_route_shadowing_probe(tmp_path: pathlib.Path, monkeypatch) -> None:
    repo = _init_git_repo(tmp_path)
    monkeypatch.setenv("DEVKIT_CACHE_DIR", str(tmp_path / "cache"))

    r1 = repo / "backend/app/routers/a.py"
    r2 = repo / "backend/app/routers/b.py"
    r1.parent.mkdir(parents=True)
    r1.write_text(
        'from fastapi import APIRouter\nrouter = APIRouter(prefix="/items")\n@router.get("/list")\ndef list_a(): return []\n',
        encoding="utf-8",
    )
    r2.write_text(
        'from fastapi import APIRouter\nrouter = APIRouter(prefix="/items")\n@router.get("/list")\ndef list_b(): return []\n',
        encoding="utf-8",
    )

    with DevkitCache(repo) as cache:
        issues = vsg._probe_static_fastapi_routes(repo, ["backend/app/routers/b.py"], cache=cache)
        assert len(issues) == 1
        assert "[FASTAPI_ROUTE_SHADOWED]" in issues[0]
        assert "GET /items/list" in issues[0]


def test_l3_verify_seams_cache_hit_invalidation_and_bypass(tmp_path: pathlib.Path, monkeypatch) -> None:
    repo = _init_git_repo(tmp_path)
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("DEVKIT_CACHE_DIR", str(cache_dir))

    f1 = repo / "backend/app/services/clean.py"
    f1.parent.mkdir(parents=True)
    f1.write_text("def ping() -> str:\n    return 'pong'\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    env = dict(os.environ)
    env["DEVKIT_CACHE_DIR"] = str(cache_dir)

    cmd = [sys.executable, str(FILE_OPS_SCRIPTS / "verify_seams_and_gates.py"), "--repo", str(repo), "--files", "backend/app/services/clean.py", "--json"]
    r1 = subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)
    d1 = json.loads(r1.stdout)
    assert d1["passed"] is True
    assert d1["cache_hit"] is False

    # Second run on unchanged file hits L3 cache
    r2 = subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)
    d2 = json.loads(r2.stdout)
    assert d2["passed"] is True
    assert d2["cache_hit"] is True

    # --no-cache forces cold bypass
    r3 = subprocess.run([*cmd, "--no-cache"], env=env, capture_output=True, text=True, check=True)
    d3 = json.loads(r3.stdout)
    assert d3["cache_hit"] is False

    # --stable-output omits volatile elapsed_sec for KV-cache stability
    s1 = subprocess.run(
        [sys.executable, str(FILE_OPS_SCRIPTS / "verify_seams_and_gates.py"), "--repo", str(repo), "--files", "backend/app/services/clean.py", "--stable-output"],
        env=env, capture_output=True, text=True, check=True,
    ).stdout
    s2 = subprocess.run(
        [sys.executable, str(FILE_OPS_SCRIPTS / "verify_seams_and_gates.py"), "--repo", str(repo), "--files", "backend/app/services/clean.py", "--stable-output"],
        env=env, capture_output=True, text=True, check=True,
    ).stdout
    assert s1 == s2
    assert "[cached]" not in s1

    # Single-byte break invalidates L3 immediately and fails gate
    f1.write_text("def ping() -> str:\n    return unknown_sym\n", encoding="utf-8")
    r4 = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    assert r4.returncode == 1
    d4 = json.loads(r4.stdout)
    assert d4["cache_hit"] is False
    assert any("[UNDEFINED_NAME]" in v for v in d4["violations"])


def test_pack_repo_snapshot_deterministic_bytes_and_cache_hit(tmp_path: pathlib.Path, monkeypatch) -> None:
    repo = _init_git_repo(tmp_path)
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("DEVKIT_CACHE_DIR", str(cache_dir))

    f1 = repo / "backend/app/hello.py"
    f1.parent.mkdir(parents=True)
    f1.write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    env = dict(os.environ)
    env["DEVKIT_CACHE_DIR"] = str(cache_dir)
    out1 = tmp_path / "snap1.tar.gz"
    out2 = tmp_path / "snap2.tar.gz"

    c1 = subprocess.run(
        [sys.executable, str(WORKFLOW_SCRIPTS / "pack_repo_snapshot.py"), "--repo", str(repo), "--out", str(out1), "--json"],
        env=env, capture_output=True, text=True, check=True,
    )
    time.sleep(1.05)  # cross second boundary to prove mtime=0 determinism
    c2 = subprocess.run(
        [sys.executable, str(WORKFLOW_SCRIPTS / "pack_repo_snapshot.py"), "--repo", str(repo), "--out", str(out2), "--no-cache", "--json"],
        env=env, capture_output=True, text=True, check=True,
    )
    assert hashlib.sha256(out1.read_bytes()).hexdigest() == hashlib.sha256(out2.read_bytes()).hexdigest()
    assert json.loads(c1.stdout)["cache_hit"] is False

    # Re-running to same output path hits L3 snapshot cache
    c3 = subprocess.run(
        [sys.executable, str(WORKFLOW_SCRIPTS / "pack_repo_snapshot.py"), "--repo", str(repo), "--out", str(out1), "--json"],
        env=env, capture_output=True, text=True, check=True,
    )
    assert json.loads(c3.stdout)["cache_hit"] is True


def test_sqlite_wal_concurrent_writes(tmp_path: pathlib.Path, monkeypatch) -> None:
    repo = _init_git_repo(tmp_path)
    monkeypatch.setenv("DEVKIT_CACHE_DIR", str(tmp_path / "cache"))

    def _worker(idx: int) -> bool:
        with DevkitCache(repo) as cache:
            for j in range(15):
                cache.set_kv("conc", f"w{idx}_{j}", {"idx": idx, "j": j})
                assert cache.get_kv("conc", f"w{idx}_{j}") == {"idx": idx, "j": j}
        return True

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_worker, range(8)))
    assert all(results)
