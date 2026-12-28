"""Wave-3 red-team regression tests for gemini-desktop-devkit v2.4.3."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

DEVKIT_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(DEVKIT_DIR / "engine") not in sys.path:
    sys.path.insert(0, str(DEVKIT_DIR / "engine"))
if str(DEVKIT_DIR / "skills/gemini-review/scripts") not in sys.path:
    sys.path.insert(0, str(DEVKIT_DIR / "skills/gemini-review/scripts"))

import dev_turbo  # noqa: E402
import dev_turbo_mcp  # noqa: E402
import inline_shards  # noqa: E402
import pack_inline_review_shards as pirs  # noqa: E402
import patch_engine  # noqa: E402


def _init_repo(tmp_path: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    outside = tmp_path / "outside_secret.txt"
    outside.write_text("SECRET_TOKEN_XYZ\n", encoding="utf-8")
    repo = tmp_path / "repo"
    (repo / "sub").mkdir(parents=True)
    (repo / "other").mkdir(parents=True)
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / "sub" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "other" / "secret_cfg.py").write_text("CFG = 1\n", encoding="utf-8")
    (repo / ".env").write_text("DB_PASS=secret\n", encoding="utf-8")
    (repo / ".env.example").write_text("DB_PASS=placeholder\n", encoding="utf-8")
    (repo / "id_ed25519").write_text("SSH_PRIV_KEY\n", encoding="utf-8")
    (repo / ".github" / "workflows" / "ci.yml").write_text("name: ci\n", encoding="utf-8")
    (repo / "sub" / "leak.py").symlink_to(outside)
    (repo / "sub" / "cross_scope_link.py").symlink_to(repo / "other" / "secret_cfg.py")
    env_git = ["git", "-C", str(repo)]
    subprocess.run(env_git + ["init", "-q"], check=True)
    subprocess.run(env_git + ["config", "user.email", "t@example.com"], check=True)
    subprocess.run(env_git + ["config", "user.name", "Tester"], check=True)
    subprocess.run(env_git + ["add", "sub/ok.py", "other/secret_cfg.py", ".env.example", ".github/workflows/ci.yml"], check=True)
    subprocess.run(env_git + ["commit", "-q", "-m", "init"], check=True)
    return repo, outside


def _shard_blob(res: dict) -> str:
    parts = [json.dumps(res)]
    for sh in res.get("shards", []):
        if isinstance(sh, dict):
            parts.append(str(sh.get("prompt_bundle", "")))
            p = sh.get("path")
            if p and pathlib.Path(p).is_file():
                parts.append(pathlib.Path(p).read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts)


def test_item01_path_traversal_symlink_dotfile_and_secrets(tmp_path: pathlib.Path) -> None:
    repo, _ = _init_repo(tmp_path)
    res_trav = pirs.pack_inline_review_shards(repo, mode="diff", files=["sub/../../outside_secret.txt"])
    assert res_trav["ok"] is False
    assert "EMPTY_REVIEW_BUNDLE" in str(res_trav.get("error", ""))
    assert "SECRET_TOKEN_XYZ" not in _shard_blob(res_trav)

    for mode in ("worker", "audit"):
        res = pirs.pack_inline_review_shards(
            repo, mode=mode, files=["sub", ".env", "id_ed25519", ".env.example"], shards=1
        )
        blob = _shard_blob(res)
        assert "SECRET_TOKEN_XYZ" not in blob
        assert "DB_PASS=secret" not in blob
        assert "SSH_PRIV_KEY" not in blob

    assert pirs._walk_source_files(repo, [".github/workflows/ci.yml"]) == [".github/workflows/ci.yml"]

    slices_text = dev_turbo.pack_slices(
        repo,
        files=["../../outside_secret.txt"],
        slices=["../../outside_secret.txt:1-5"],
    )
    assert "(outside repo or not found)" in slices_text
    assert "SECRET_TOKEN_XYZ" not in slices_text


def test_item02_git_flag_injection_on_base(tmp_path: pathlib.Path) -> None:
    repo, _ = _init_repo(tmp_path)
    pwn = tmp_path / "pwn.txt"
    res = pirs.pack_inline_review_shards(repo, mode="diff", base=f"--output={pwn}")
    assert res["ok"] is False
    assert "INVALID_GIT_BASE" in str(res.get("error", ""))
    assert not pwn.exists()

    script = DEVKIT_DIR / "skills/gemini-workflow/scripts/pack_repo_snapshot.py"
    pwn2 = tmp_path / "pwn2.txt"
    proc = subprocess.run(
        [sys.executable, str(script), "--repo", str(repo), "--out", str(tmp_path / "s.tar.gz"), f"--base=--output={pwn2}", "--json"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "INVALID_GIT_BASE" in proc.stdout
    assert not pwn2.exists()


def test_item03_ast_patch_allowed_files_fail_closed_and_symlink_scope(tmp_path: pathlib.Path) -> None:
    repo, _ = _init_repo(tmp_path)

    # 1. Unowned target rejected
    denied = dev_turbo_mcp.dev_ast_patch(
        edits=[{"path": "sub/ok.py", "content": "x = 9\n"}],
        repo_dir=str(repo),
        allowed_files=["other/secret_cfg.py"],
    )
    assert denied["ok"] is False
    assert "OUT_OF_OWNED_SCOPE" in str(denied.get("errors", []))
    assert (repo / "sub" / "ok.py").read_text(encoding="utf-8") == "x = 1\n"

    # 2. Explicit empty allowed_files=[] MUST fail-closed (never fail-open!)
    empty_allow = dev_turbo_mcp.dev_ast_patch(
        edits=[{"path": "sub/ok.py", "content": "x = 9\n"}],
        repo_dir=str(repo),
        allowed_files=[],
    )
    assert empty_allow["ok"] is False
    assert "OUT_OF_OWNED_SCOPE" in str(empty_allow.get("errors", []))

    # 3. In-repo symlink inside `sub/` pointing to unowned `other/secret_cfg.py` MUST be blocked!
    sym_bypass = dev_turbo_mcp.dev_ast_patch(
        edits=[{"path": "sub/cross_scope_link.py", "content": "CFG = 999\n"}],
        repo_dir=str(repo),
        allowed_files=["sub"],
    )
    assert sym_bypass["ok"] is False
    assert "OUT_OF_OWNED_SCOPE" in str(sym_bypass.get("errors", []))
    assert (repo / "other" / "secret_cfg.py").read_text(encoding="utf-8") == "CFG = 1\n"

    # 4. Canonical ././sub/ok.py succeeds when `sub` is allowed
    allowed = dev_turbo_mcp.dev_ast_patch(
        edits=[{"path": "././sub/ok.py", "content": "x = 9\n"}],
        repo_dir=str(repo),
        allowed_files=["sub"],
    )
    assert allowed["ok"] is True
    assert (repo / "sub" / "ok.py").read_text(encoding="utf-8") == "x = 9\n"

    # 5. Absolute path rejected immediately
    unsafe = patch_engine.apply_ast_or_hunk_specs(repo, [{"path": "/etc/passwd", "content": "bad\n"}])
    assert unsafe["ok"] is False
    assert "Unsafe relative path" in str(unsafe.get("errors", []))


def test_item04_06_audit_contract_and_dir_diff_routing(tmp_path: pathlib.Path) -> None:
    skill_text = (DEVKIT_DIR / "skills/gemini-review/SKILL.md").read_text(encoding="utf-8")
    assert 'mode="audit"' in skill_text
    assert 'mode="diff"' in skill_text

    repo, _ = _init_repo(tmp_path)
    (repo / "sub" / "ok.py").write_text("x = 2\n", encoding="utf-8")
    res = pirs.pack_inline_review_shards(repo, mode="auto", files=["sub"], shards=1)
    assert res["ok"] is True
    assert res.get("effective_mode") == "auto"
    assert "### DIFF: sub/ok.py" in _shard_blob(res)


def test_item05_12_worker_guard_new_file_fence_and_stale_cleanup(tmp_path: pathlib.Path) -> None:
    repo, _ = _init_repo(tmp_path)
    empty = pirs.pack_inline_review_shards(repo, mode="worker", files=None)
    assert empty["ok"] is False
    assert "WORKER_FILES_REQUIRED" in str(empty.get("error", ""))

    (repo / "sub" / "doc.md").write_text("```json\n[1]\n```\n", encoding="utf-8")
    ws = tmp_path / "ws"
    res2 = pirs.pack_inline_review_shards(
        repo,
        mode="worker",
        files=["sub/doc.md", "frontend/BrandNew.tsx"],
        workspace_dir=str(ws),
        shards=2,
    )
    assert res2["ok"] is True
    blob2 = _shard_blob(res2)
    assert "NEW OWNED FILE (CREATE FROM SCRATCH): frontend/BrandNew.tsx" in blob2
    assert "````" in blob2
    assert (ws / "artifacts/swarm/worker_shards/worker_2.md").is_file()

    res1 = pirs.pack_inline_review_shards(
        repo,
        mode="worker",
        files=["sub/doc.md", "frontend/BrandNew.tsx"],
        workspace_dir=str(ws),
        shards=1,
    )
    assert res1["ok"] is True
    assert not (ws / "artifacts/swarm/worker_shards/worker_2.md").exists()


def test_item07_to_11_truncation_isolated_cli_debt_and_skill_sizes(tmp_path: pathlib.Path) -> None:
    repo, _ = _init_repo(tmp_path)
    long_src = "\n".join(f"v{i} = {i}" for i in range(300)) + "\n"
    (repo / "sub" / "long.py").write_text(long_src, encoding="utf-8")
    rl = pirs.pack_inline_review_shards(repo, mode="audit", files=["sub/long.py"], max_kb=26, shards=1)
    assert rl["ok"] is True and rl["shared_all_mode"] is True
    assert rl["shards"][0]["truncated"] is True

    review_scripts = str(DEVKIT_DIR / "skills/gemini-review/scripts")
    saved_path = list(sys.path)
    try:
        sys.path[:] = [p for p in sys.path if p != review_scripts]
        iso = inline_shards.run_inline_shards(repo, mode="audit", files=["sub/ok.py"], shards=1)
        assert iso["ok"] is True
        assert review_scripts not in sys.path
    finally:
        sys.path[:] = saved_path

    proc = subprocess.run(
        [sys.executable, str(DEVKIT_DIR / "engine/dev_turbo.py"), "inline-shards", "--repo", str(repo), "--mode", "audit", "--files", "sub/ok.py", "--shards", "1", "--json"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["ok"] is True

    debt = dev_turbo.scan_shortcut_debt(DEVKIT_DIR)
    assert debt["ok"] is True
    assert debt["missing_trigger_count"] == 0

    skill_files = sorted((DEVKIT_DIR / "skills").glob("*/SKILL.md"))
    assert len(skill_files) == 9
    for sk in skill_files:
        assert len(sk.read_bytes()) < 6500, f"{sk.parent.name}/SKILL.md exceeds 6500 bytes"
