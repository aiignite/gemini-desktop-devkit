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


def test_v244_speed_and_capability_optimizations(tmp_path: pathlib.Path) -> None:
    """Verify batch git-diff sharding, rg glob, focus_symbols slicing, head+tail truncation, outline_only & skill docs."""
    import turbo_batch

    # 1. Single-pass _split_git_diff_by_file handles multiple files cleanly
    sample_diff = (
        "diff --git a/a.py b/a.py\nindex 1..2 100644\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x=1\n+x=2\n"
        "diff --git a/sub/b.ts b/sub/b.ts\nindex 3..4 100644\n--- a/sub/b.ts\n+++ b/sub/b.ts\n@@ -1 +1 @@\n-a\n+b\n"
    )
    split = pirs._split_git_diff_by_file(sample_diff)
    assert sorted(split.keys()) == ["a.py", "sub/b.ts"]
    assert "+x=2" in split["a.py"] and "+b" in split["sub/b.ts"]

    # 2. run_batch_search glob uses fast rg --files & finds target cleanly
    (tmp_path / "src").mkdir()
    (tmp_path / "src/alpha.tsx").write_text("export const A = 1;\n", encoding="utf-8")
    (tmp_path / "src/beta.py").write_text("def target_fn():\n    return 42\n", encoding="utf-8")
    out_glob = turbo_batch.run_batch_search(tmp_path, [{"type": "glob", "pattern": "*.tsx"}])
    assert "src/alpha.tsx" in out_glob and "src/beta.py" not in out_glob

    # 3. Wave-1 mode="worker" with focus_symbols slices an otherwise oversized (>18KB) Python file
    big_py = tmp_path / "src/big_service.py"
    chunks = [f"def helper_{i}(x: int) -> int:\n    return x + {i}  # {'padding_' * 18}\n\n" for i in range(180)]
    chunks.append("def target_fn(val: int) -> int:\n    return val * 2\n")
    big_py.write_text("".join(chunks), encoding="utf-8")
    assert big_py.stat().st_size > 20_000

    res_no_focus = pirs.pack_inline_review_shards(tmp_path, mode="worker", files=["src/big_service.py"], max_kb=16, shards=1)
    assert res_no_focus["ok"] is False and any(o["path"] == "src/big_service.py" for o in res_no_focus["oversized_files"])

    res_focus = pirs.pack_inline_review_shards(
        tmp_path, mode="worker", files=["src/big_service.py"], focus_symbols=["target_fn"], max_kb=16, shards=1
    )
    assert res_focus["ok"] is True
    assert "OWNED FILE (SLICED): src/big_service.py" in res_focus["shards"][0]["prompt_bundle"]
    assert "def target_fn" in res_focus["shards"][0]["prompt_bundle"]
    assert res_focus["shards"][0]["bytes"] <= 16 * 1024

    # 4. _smart_truncate_output preserves both first traceback (head) and summary (tail)
    long_fail = "FIRST_ERROR: Boom at line 12\n" + ("noise_line\n" * 500) + "SUMMARY: 1 failed, 99 passed"
    trunc = turbo_batch._smart_truncate_output(long_fail, 1200)
    assert "FIRST_ERROR: Boom at line 12" in trunc
    assert "SUMMARY: 1 failed, 99 passed" in trunc
    assert "TRUNCATED" in trunc

    # 5. dev_turbo.pack_slices(outline_only=True) returns outline and omits slices/grep
    outline_txt = dev_turbo.pack_slices(tmp_path, files=["src/beta.py"], slices=["src/beta.py:1-2"], outline_only=True)
    assert "beta.py" in outline_txt and "target_fn" in outline_txt
    assert "### src/beta.py:1-2" not in outline_txt

    # 6. Skill docs align two-tier MCP expansion, Lite Blueprint, ops probes & git grep
    ws_md = (DEVKIT_DIR / "skills/gemini-workspace/SKILL.md").read_text("utf-8")
    plan_md = (DEVKIT_DIR / "skills/gemini-plan/SKILL.md").read_text("utf-8")
    fe_md = (DEVKIT_DIR / "skills/gemini-frontend/SKILL.md").read_text("utf-8")
    mm_md = (DEVKIT_DIR / "skills/gemini-multimodal/SKILL.md").read_text("utf-8")
    assert "Tier 1 — Core 6" in ws_md and "outline_only=True" in ws_md and "ONLY when DB/HTTP/Docker/SSH/script" in ws_md
    assert "Lite (`3–5` files" in plan_md and "Full (`>= 6` files" in plan_md
    assert "ops_service_probe" in fe_md
    assert "ops_http_download" in mm_md and "git grep -n" in mm_md and "dev_turbo.py ctx" not in mm_md


def test_v244_reaudit_and_dual_plane_upgrades(tmp_path: pathlib.Path) -> None:
    """Verify all 12 re-audit & dual-plane fixes: main(argv), diff quotes, partial_ok, SHA guard, TS 3-hop, bootstrap, CRLF/delete."""
    import hashlib
    import inspect
    import tarfile
    import dev_turbo_v2
    import patch_engine
    import turbo_batch

    # A1. All 4 skill scripts accept explicit argv so turbo_batch runs them in-process
    for rel in (
        "skills/gemini-plan/scripts/design_preflight.py",
        "skills/gemini-plan/scripts/freeze_signatures.py",
        "skills/gemini-workflow/scripts/pack_repo_snapshot.py",
        "skills/gemini-workspace/scripts/verify_seams_and_gates.py",
    ):
        rc, _ = turbo_batch._run_skill_script(rel, ["--help"], DEVKIT_DIR)
        assert rc == 0
        mod = turbo_batch._SCRIPT_MOD_CACHE.get(rel)
        assert mod is not None and len(inspect.signature(mod.main).parameters) >= 1

    # A4. _split_git_diff_by_file handles quoted spaces and ` b/` paths cleanly
    tricky = (
        'diff --git "a/dir/my file.py" "b/dir/my file.py"\n'
        '--- "a/dir/my file.py"\n+++ "b/dir/my file.py"\n@@ -1 +1 @@\n-a\n+b\n'
        "diff --git a/dir b/foo.py b/dir b/foo.py\n"
        "--- a/dir b/foo.py\n+++ b/dir b/foo.py\n@@ -1 +1 @@\n-1\n+2\n"
    )
    split = pirs._split_git_diff_by_file(tricky)
    assert "dir/my file.py" in split and "dir b/foo.py" in split

    # B2 & B7. patch_engine: CRLF preservation, JSON validation, delete op, content-only expected_sha256
    repo = tmp_path / "dp_repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo, check=True, capture_output=True)

    (repo / "crlf.py").write_bytes(b"a = 1\r\nb = 2\r\n")
    (repo / "cfg.json").write_text('{"k": 1}\n', encoding="utf-8")
    (repo / "dead.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "base.py").write_text("v = 1\n", encoding="utf-8")
    base_sha = hashlib.sha256(b"v = 1\n").hexdigest()[:12]

    # CRLF hunk matches LF snippet and preserves CRLF
    r_crlf = patch_engine.apply_ast_or_hunk_specs(repo, [{"path": "crlf.py", "hunks": [{"old": "a = 1\nb = 2", "new": "a = 10\nb = 2"}]}])
    assert r_crlf["ok"] is True and (repo / "crlf.py").read_bytes() == b"a = 10\r\nb = 2\r\n"

    # Invalid JSON rejected before write
    r_bad_json = patch_engine.apply_ast_or_hunk_specs(repo, [{"path": "cfg.json", "content": "{bad json"}])
    assert r_bad_json["ok"] is False and (repo / "cfg.json").read_text("utf-8") == '{"k": 1}\n'

    # Stale base_sha256 blocks `content` overwrite, but NEVER blocks surgical `hunks`
    (repo / "base.py").write_text("v = 1\nlocal_edit = True\n", encoding="utf-8")
    r_stale = patch_engine.apply_ast_or_hunk_specs(
        repo, [{"path": "base.py", "content": "v = 2\n"}], expected_sha256={"base.py": base_sha}
    )
    assert r_stale["ok"] is False and "STALE_BASE_CONFLICT" in r_stale["errors"][0]["error"]
    r_hunk_ok = patch_engine.apply_ast_or_hunk_specs(
        repo, [{"path": "base.py", "hunks": [{"old": "v = 1", "new": "v = 2"}]}], expected_sha256={"base.py": base_sha}
    )
    assert r_hunk_ok["ok"] is True and "local_edit = True" in (repo / "base.py").read_text("utf-8")

    # Delete op respects allowed_files
    r_del_blk = patch_engine.apply_ast_or_hunk_specs(repo, [{"path": "dead.py", "delete": True}], allowed_files=["base.py"])
    assert r_del_blk["ok"] is False and (repo / "dead.py").is_file()
    r_del_ok = patch_engine.apply_ast_or_hunk_specs(repo, [{"path": "dead.py", "delete": True}], allowed_files=["./dead.py"])
    assert r_del_ok["ok"] is True and not (repo / "dead.py").exists()

    # B1 & B4. dev_apply_patch: `./` allowed_files normalization + partial_ok Partial Quorum
    (repo / "a.py").write_text("a = 1\n", encoding="utf-8")
    (repo / "b.py").write_text("b = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    assert dev_turbo_v2._path_in_allowed("a.py", ["./a.py"]) is True

    p_good = tmp_path / "good.patch"
    p_good.write_text("--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-a = 1\n+a = 99\n", encoding="utf-8")
    p_bad = tmp_path / "bad.patch"
    p_bad.write_text("--- a/b.py\n+++ b/b.py\n@@ -1 +1 @@\n-b = 999\n+b = 2\n", encoding="utf-8")
    r_partial = dev_turbo_v2.apply_unified_patch(
        repo, [str(p_good), str(p_bad)], allowed_files=["./a.py", "./b.py"], partial_ok=True
    )
    assert r_partial["ok"] is False and r_partial["partial_ok"] is True
    assert r_partial["applied_patches"] == [str(p_good)]
    assert len(r_partial["failed_patches"]) == 1
    assert (repo / "a.py").read_text("utf-8") == "a = 99\n"

    # B3 & B5. pack_repo_snapshot: TS/React 1-hop imports + tar.gz 2-hop callees + .snapshot_meta/bootstrap.sh
    (repo / "frontend/src/types").mkdir(parents=True)
    (repo / "frontend/src/pages").mkdir(parents=True)
    (repo / "frontend/src/types/user.ts").write_text("export interface User { id: string }\n", encoding="utf-8")
    (repo / "frontend/src/pages/Home.tsx").write_text("import { User } from '@/types/user';\nexport const H = 1;\n", encoding="utf-8")
    (repo / "helper.py").write_text("def compute():\n    return 7\n", encoding="utf-8")
    (repo / "caller.py").write_text("from helper import compute\nprint(compute())\n", encoding="utf-8")
    snap_out = tmp_path / "snap.tar.gz"
    r_snap = turbo_batch.run_snapshot_pack(repo, str(snap_out), auto_3hop=True, cloud_testable=True)
    assert r_snap["ok"] is True and r_snap["diff_truncated"] is False
    with tarfile.open(snap_out, "r:gz") as tf:
        names = set(tf.getnames())
    assert "frontend/src/types/user.ts" in names
    assert ".snapshot_meta/callee_bodies_2hop.md" in names
    assert ".snapshot_meta/bootstrap.sh" in names
