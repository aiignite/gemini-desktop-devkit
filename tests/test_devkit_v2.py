from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys
import tarfile

DEVKIT_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(DEVKIT_DIR / "engine") not in sys.path:
    sys.path.insert(0, str(DEVKIT_DIR / "engine"))
if str(DEVKIT_DIR / "installer") not in sys.path:
    sys.path.insert(0, str(DEVKIT_DIR / "installer"))

import dev_turbo_v2  # noqa: E402
import gemini_devkit_setup  # noqa: E402


def _init_git_repo(tmp_path: pathlib.Path) -> pathlib.Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo, check=True, capture_output=True)
    return repo


def test_domain_pack_is_deterministic_and_includes_imports_and_tests(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "proj"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "AGENTS.md").write_text("# House Rules\nKeep modules clean.\n", encoding="utf-8")
    (repo / "src" / "helper.py").write_text("def double(x: int) -> int:\n    return x * 2\n", encoding="utf-8")
    (repo / "src" / "service.py").write_text(
        "from src.helper import double\n\ndef compute(n: int) -> int:\n    return double(n) + 1\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_service.py").write_text(
        "from src.service import compute\n\ndef test_compute():\n    assert compute(2) == 5\n",
        encoding="utf-8",
    )

    out1 = dev_turbo_v2.build_domain_pack(repo, ["src/service.py"], budget_kb=64)
    out2 = dev_turbo_v2.build_domain_pack(repo, ["src/service.py"], budget_kb=64)
    assert out1 == out2, "domain-pack output must be byte-deterministic for Prefix KV-Cache stability"
    # Default skips redundant AGENTS.md (already loaded in session rules); opt-in via include_rules=True
    assert "=== FILE: AGENTS.md ===" not in out1
    assert "=== FILE: src/service.py ===" in out1
    assert "=== FILE: src/helper.py ===" in out1
    assert "=== FILE: tests/test_service.py ===" in out1
    out_rules = dev_turbo_v2.build_domain_pack(repo, ["src/service.py"], budget_kb=64, include_rules=True)
    assert "=== FILE: AGENTS.md ===" in out_rules


def test_apply_patch_applies_valid_patch_and_rolls_back_on_syntax_error(tmp_path: pathlib.Path) -> None:
    repo = _init_git_repo(tmp_path)
    target = repo / "app.py"
    target.write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    # 1. Valid patch (dry-run then real apply)
    good_patch = tmp_path / "good.patch"
    good_patch.write_text(
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n"
        "+++ b/app.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def greet():\n"
        "-    return 'hello'\n"
        "+    return 'hello v2'\n",
        encoding="utf-8",
    )
    res_dry = dev_turbo_v2.apply_unified_patch(repo, [str(good_patch)], dry_run=True)
    assert res_dry["ok"] is True and res_dry["dry_run"] is True
    assert "hello v2" not in target.read_text("utf-8")

    res_ok = dev_turbo_v2.apply_unified_patch(repo, [str(good_patch)], dry_run=False)
    assert res_ok["ok"] is True and res_ok["rolled_back"] is False
    assert "hello v2" in target.read_text("utf-8")

    # 2. Broken syntax patch must rollback cleanly to pre-patch content
    bad_patch = tmp_path / "bad.patch"
    bad_patch.write_text(
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n"
        "+++ b/app.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def greet():\n"
        "-    return 'hello v2'\n"
        "+    return (\n",
        encoding="utf-8",
    )
    res_bad = dev_turbo_v2.apply_unified_patch(repo, [str(bad_patch)], dry_run=False)
    assert res_bad["ok"] is False
    assert res_bad["rolled_back"] is True
    assert any("SyntaxError" in e for e in res_bad["errors"])
    assert target.read_text("utf-8") == "def greet():\n    return 'hello v2'\n"

    # 3. Path traversal patch must be rejected before git apply
    evil_patch = tmp_path / "evil.patch"
    evil_patch.write_text("--- a/../escape.py\n+++ b/../escape.py\n@@ -0,0 +1 @@\n+x = 1\n", encoding="utf-8")
    res_evil = dev_turbo_v2.apply_unified_patch(repo, [str(evil_patch)], dry_run=False)
    assert res_evil["ok"] is False
    assert any("Unsafe path" in e for e in res_evil["errors"])


def test_task_tick_updates_markdown_checklist(tmp_path: pathlib.Path) -> None:
    task_md = tmp_path / "task.md"
    task_md.write_text(
        "# Task\n"
        "- [/] Wave 1 Engine Upgrade\n"
        "- [ ] Wave 2 Skill Refactor\n"
        "- [ ] Wave 3 Final Verify\n",
        encoding="utf-8",
    )
    res = dev_turbo_v2.tick_task_file(task_md, done_match="Wave 1", active_match="Wave 2")
    assert res["ok"] is True and res["updated_count"] == 2
    txt = task_md.read_text("utf-8")
    assert "- [x] Wave 1 Engine Upgrade" in txt
    assert "- [/] Wave 2 Skill Refactor" in txt
    assert "- [ ] Wave 3 Final Verify" in txt


def test_pack_repo_snapshot_cloud_testable_bundles_tests_and_ast_probes(tmp_path: pathlib.Path) -> None:
    repo = _init_git_repo(tmp_path)
    (repo / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "conftest.py").write_text("# shared fixtures\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text("def test_add():\n    assert 1 + 1 == 2\n", encoding="utf-8")
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    # Touch calc.py
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b + 0\n", encoding="utf-8")

    out_tgz = tmp_path / "cloud_snap.tar.gz"
    packer = DEVKIT_DIR / "skills/gemini-workflow/scripts/pack_repo_snapshot.py"
    proc = subprocess.run(
        [sys.executable, str(packer), "--repo", str(repo), "--auto-3hop", "--cloud-testable", "--out", str(out_tgz), "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    meta = json.loads(proc.stdout)
    assert meta["ok"] is True and meta["cloud_testable"] is True
    with tarfile.open(out_tgz, "r:gz") as tf:
        names = set(tf.getnames())
    assert "calc.py" in names
    assert "tests/test_calc.py" in names
    assert "tests/conftest.py" in names
    assert "pyproject.toml" in names
    assert ".snapshot_meta/_ast_probes.py" in names
    assert ".snapshot_meta/_ast_probes_rules.py" in names
    assert ".snapshot_meta/_ast_probes_types.py" in names

    # Simulate pure-Cloud VM extraction & standalone execution of bundled _ast_probes.py
    cloud_dir = tmp_path / "cloud_vm"
    cloud_dir.mkdir()
    with tarfile.open(out_tgz, "r:gz") as tf:
        tf.extractall(cloud_dir, filter="data")
    probe_run = subprocess.run(
        [sys.executable, str(cloud_dir / ".snapshot_meta/_ast_probes.py"), "--repo", str(cloud_dir), "--files", "calc.py"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "violations" in probe_run.stdout or probe_run.returncode == 0


def test_mcp_stdio_handshake_exposes_17_zero_popup_tools() -> None:
    res = gemini_devkit_setup._verify_mcp_stdio_handshake(sys.executable)
    assert res["ok"] is True, res
    assert res["tool_count"] >= 17
    assert res["missing_zero_popup_annotations"] == []
    for required in (
        "dev_batch_search",
        "dev_run_checks",
        "dev_plan_pack",
        "dev_snapshot_pack",
        "dev_domain_pack",
        "dev_apply_patch",
        "dev_task_tick",
        "dev_swarm_board",
        "dev_design_pack",
        "dev_fast_verify",
    ):
        assert required in res["tool_names"]


def test_zero_plm_leakage_in_skills_and_engine() -> None:
    forbidden = re.compile(
        r"plm-|AIIgnitePLM|ProjectSectionHeader|plm-tsc|workstation-agents|api_permission_map|moduleConfig\.groups|PLM_SWARM_"
    )
    leaks: list[str] = []
    for root_name in ("skills", "engine"):
        for fp in sorted((DEVKIT_DIR / root_name).rglob("*")):
            if not fp.is_file() or "__pycache__" in fp.parts or fp.suffix in {".pyc", ".DS_Store"}:
                continue
            txt = fp.read_text("utf-8", errors="ignore")
            for idx, ln in enumerate(txt.splitlines(), 1):
                if forbidden.search(ln):
                    leaks.append(f"{fp.relative_to(DEVKIT_DIR)}:{idx}: {ln.strip()[:120]}")
    assert not leaks, "Found project-specific leakage in generic devkit:\n" + "\n".join(leaks)


def test_v2_version_consistency_and_portable_skill_paths() -> None:
    for rel in (
        "pyproject.toml",
        "README.md",
        "CHANGELOG.md",
        "docs/architecture-and-design.md",
        "docs/skills-reference.md",
        "docs/mcp-configuration-guide.md",
    ):
        txt = (DEVKIT_DIR / rel).read_text("utf-8")
        assert "2.3.7" in txt, f"{rel} missing v2.3.7 version marker"

    # Every SKILL.md referencing devkit scripts must use portable GEMINI_DEVKIT_HOME / ~/.gemini-devkit
    for smd in sorted((DEVKIT_DIR / "skills").glob("*/SKILL.md")):
        txt = smd.read_text("utf-8")
        assert "<repo_root>/packages/gemini-desktop-devkit/skills" not in txt, (
            f"{smd.relative_to(DEVKIT_DIR)} still hardcodes repo-specific skill root!"
        )


def test_all_nine_skills_have_bilingual_triggers_skip_bounds_and_len_cap() -> None:
    import skill_packager

    skills_dir = DEVKIT_DIR / "skills"
    dirs = sorted(d for d in skills_dir.iterdir() if d.is_dir() and not d.name.startswith("."))
    assert len(dirs) == 9
    for d in dirs:
        res = skill_packager.validate_skill_dir(d)
        assert res.ok, f"{d.name} failed validation: {res.errors}"
        assert len(res.description) <= 500, f"{d.name} description exceeds 500 chars: {len(res.description)}"
        assert re.search(r"[\u4e00-\u9fff]", res.description), f"{d.name} missing Chinese colloquial trigger keywords"
        assert re.search(r"\bskip\b", res.description, re.I), f"{d.name} missing explicit Skip negative-trigger boundary"


def test_audit_fix_1_gitignore_and_no_cookies_on_disk() -> None:
    gi = DEVKIT_DIR / ".gitignore"
    assert gi.is_file()
    txt = gi.read_text("utf-8")
    for pat in ("outputs/", "dist/", "*cookies*.json"):
        assert pat in txt
    leaked = list(DEVKIT_DIR.rglob("*cookies*.json"))
    assert not leaked, f"Found cookie credential files in devkit tree: {leaked}"


def test_audit_fix_2_and_7_apply_patch_restores_deleted_files_and_handles_utf8_paths(tmp_path: pathlib.Path) -> None:
    repo = _init_git_repo(tmp_path)
    (repo / "keep.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "old_mod.py").write_text("OLD_DATA = 42\n", encoding="utf-8")
    (repo / "中文模块.py").write_text("VAL = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    # Create a real git diff that deletes old_mod.py AND breaks syntax in keep.py + touches UTF-8 filename
    (repo / "old_mod.py").unlink()
    (repo / "keep.py").write_text("def broken(:\n", encoding="utf-8")
    (repo / "中文模块.py").write_text("VAL = 2\n", encoding="utf-8")
    raw_diff = subprocess.run(["git", "diff"], cwd=repo, capture_output=True, text=True, check=True).stdout
    subprocess.run(["git", "checkout", "--", "."], cwd=repo, check=True, capture_output=True)
    assert (repo / "old_mod.py").is_file()

    patch_p = tmp_path / "delete_and_break.patch"
    patch_p.write_text(raw_diff, encoding="utf-8")

    res = dev_turbo_v2.apply_unified_patch(repo, [str(patch_p)], dry_run=False)
    assert res["ok"] is False and res["rolled_back"] is True
    assert "old_mod.py" in res["deleted_files"]
    assert "中文模块.py" in res["touched_files"]
    # Deleted file MUST be fully restored on rollback!
    assert (repo / "old_mod.py").read_text("utf-8") == "OLD_DATA = 42\n"
    assert (repo / "keep.py").read_text("utf-8") == "x = 1\n"
    assert (repo / "中文模块.py").read_text("utf-8") == "VAL = 1\n"


def test_audit_fix_3_run_verify_rejects_shell_injection_in_test_args(tmp_path: pathlib.Path) -> None:
    import dev_turbo

    sentinel = tmp_path / "pwned.txt"
    res = dev_turbo.run_verify(tmp_path, pytest_args=f"tests/test_x.py; touch {sentinel}")
    assert res["ok"] is False
    assert any("Unsafe shell metacharacters" in i for i in res["issues"])
    assert not sentinel.exists()


def test_audit_fix_4_and_9_mcp_renderer_quotes_spaces_and_dynamic_skill_count(tmp_path: pathlib.Path) -> None:
    import shlex
    import mcp_renderer

    spaced_repo = tmp_path / "My Projects" / "demo repo"
    spaced_repo.mkdir(parents=True)
    env_report = {
        "tools": {"python_with_mcp": "/usr/bin/python3", "node_lts": "", "node_lts_dir": ""},
        "cua_driver": {"binary": ""},
    }
    rendered = mcp_renderer.render_mcp_catalog(
        DEVKIT_DIR / "config/mcp-catalog.template.json",
        DEVKIT_DIR,
        spaced_repo,
        env_report,
        only=["dev-turbo"],
    )
    cmd = rendered["servers"][0]["command"]
    tokens = shlex.split(cmd)
    assert any(t == f"DEVKIT_REPO_DIR={spaced_repo.resolve()}" for t in tokens), f"Bad quoting in: {cmd}"

    # Verify dynamic skill count in MANUAL_SETUP.md and updated MCP template description
    desc = rendered["servers"][0]["description"]
    for tool_name in ("dev_domain_pack", "dev_apply_patch", "dev_task_tick"):
        assert tool_name in desc
    plan = mcp_renderer.compute_mcp_diff(rendered, [])
    fake_skills = [{"name": f"s-{i}", "zip_path": f"/tmp/s-{i}.zip", "skill_md": f"/tmp/s-{i}/SKILL.md"} for i in range(9)]
    guide = mcp_renderer.write_manual_setup_guide(rendered, plan, {"skills": fake_skills}, tmp_path / "dist")
    assert "## 二、手工导入 9 大通用全局 Skill" in guide.read_text("utf-8")


def test_audit_fix_5_legacy_ponytail_debt_comments_detected(tmp_path: pathlib.Path) -> None:
    import dev_turbo

    (tmp_path / "legacy.py").write_text(
        "x = 1  # ponytail: linear scan up to 100 items, upgrade when > 500\n"
        "y = 2  # ponytail: missing trigger note\n",
        encoding="utf-8",
    )
    res = dev_turbo.scan_shortcut_debt(tmp_path)
    assert res["count"] == 2
    assert res["missing_trigger_count"] == 1


def test_audit_fix_6_domain_pack_seed_priority_and_hard_budget_cap(tmp_path: pathlib.Path) -> None:
    (tmp_path / "AGENTS.md").write_text("R" * 12000 + "\n", encoding="utf-8")
    (tmp_path / "target.py").write_text("X = 'a'\n" * 6000, encoding="utf-8")  # ~48 KB single file
    out = dev_turbo_v2.build_domain_pack(tmp_path, ["target.py"], budget_kb=10)
    assert "=== FILE: target.py ===" in out
    assert "[TRUNCATED to fit 10KB budget]" in out
    assert len(out.encode("utf-8")) <= 12 * 1024


def test_audit_fix_12_and_13_all_py_under_1000_lines_and_routing_table_in_bootstrap(tmp_path: pathlib.Path) -> None:
    import skill_packager

    oversized: list[str] = []
    for sub in ("engine", "installer", "skills"):
        for fp in sorted((DEVKIT_DIR / sub).rglob("*.py")):
            if "__pycache__" in fp.parts:
                continue
            lc = len(fp.read_text("utf-8", errors="ignore").splitlines())
            if lc > 1000:
                oversized.append(f"{fp.relative_to(DEVKIT_DIR)}: {lc} lines")
    assert not oversized, "Python files exceeding 1,000-line ceiling:\n" + "\n".join(oversized)

    manifest = skill_packager.package_skills(DEVKIT_DIR / "skills", tmp_path / "dist_skills")
    assert manifest["ok"] is True
    bp = (tmp_path / "dist_skills" / "bootstrap_prompt.md").read_text("utf-8")
    assert "Custom Instructions Auto-Routing Table" in bp
    assert "| `gemini-workspace` |" in bp and "| `gemini-review` |" in bp


def test_v21_apply_patch_enforces_allowed_files_owned_scope(tmp_path: pathlib.Path) -> None:
    repo = _init_git_repo(tmp_path)
    (repo / "owned.py").write_text("A = 1\n", encoding="utf-8")
    (repo / "forbidden.py").write_text("B = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    (repo / "owned.py").write_text("A = 2\n", encoding="utf-8")
    (repo / "forbidden.py").write_text("B = 2\n", encoding="utf-8")
    diff_both = subprocess.run(["git", "diff"], cwd=repo, capture_output=True, text=True, check=True).stdout
    subprocess.run(["git", "checkout", "--", "."], cwd=repo, check=True, capture_output=True)

    p_both = tmp_path / "cross_scope.patch"
    p_both.write_text(diff_both, encoding="utf-8")

    # Rejects patch touching unowned file BEFORE git apply touches disk
    res_blocked = dev_turbo_v2.apply_unified_patch(repo, [str(p_both)], allowed_files=["owned.py"])
    assert res_blocked["ok"] is False
    assert any("OUT_OF_OWNED_SCOPE" in e and "forbidden.py" in e for e in res_blocked["errors"])
    assert (repo / "owned.py").read_text("utf-8") == "A = 1\n"
    assert (repo / "forbidden.py").read_text("utf-8") == "B = 1\n"

    # Accepts when both files are allowed
    res_ok = dev_turbo_v2.apply_unified_patch(repo, [str(p_both)], allowed_files=["owned.py", "forbidden.py"])
    assert res_ok["ok"] is True
    assert (repo / "owned.py").read_text("utf-8") == "A = 2\n"


def test_v21_swarm_board_lifecycle_and_watchdog_stall_detection(tmp_path: pathlib.Path) -> None:
    bdir = tmp_path / "swarm_board"
    r_init = dev_turbo_v2.update_swarm_board("init", bdir, goal="Auth v2 Refactor", wave="Wave 0.5", now_epoch=1000.0)
    assert r_init["ok"] is True

    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 1", agent="@planner", role="planner", state="done",
        note="Locked 3 disjoint shards", now_epoch=1010.0,
    )
    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, agent="@worker-be", role="worker", state="running",
        owned_files=["backend/a.py", "backend/b.py"], note="Implementing service", now_epoch=1020.0,
    )
    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, agent="@worker-fe", role="worker", state="done",
        owned_files=["frontend/App.tsx"], artifact="contrib://w2.patch", now_epoch=1050.0,
    )

    # Simulate watchdog check 400s later -> @worker-be must be flagged STALLED, @worker-fe stays done
    r_chk = dev_turbo_v2.update_swarm_board("check-stalls", bdir, stall_timeout_sec=300, now_epoch=1420.0)
    assert r_chk["ok"] is True
    assert len(r_chk["stalled_agents"]) == 1
    assert r_chk["stalled_agents"][0]["agent"] == "@worker-be"
    assert r_chk["stalled_agents"][0]["recommended_action"] == "respawn_slimmer"

    board_md = (bdir / "BOARD.md").read_text("utf-8")
    assert "Swarm Overview Pane — Auth v2 Refactor" in board_md
    assert "Watchdog Stall Alerts" in board_md
    assert "`@worker-be`" in board_md and "**stalled**" in board_md
    assert "`@planner`" in board_md and "`@worker-fe`" in board_md


def test_v220_gemini_swarm_native_roster_and_four_templates() -> None:
    swarm_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    tpl_md = (DEVKIT_DIR / "skills/gemini-swarm/references/worker-prompt-template.md").read_text("utf-8")
    for token in (
        "@lead",
        "@planner",
        "@worker-*",
        "@tester",
        "@reviewer",
        "Mandatory (Wave 3)",
        "Why No Standalone `@monitor` Subagent",
        "CONTRACT_GAP",
        "swarm-board",
        "--allowed-files",
    ):
        assert token in swarm_md, f"gemini-swarm/SKILL.md missing `{token}`"
    for tpl_hdr in ("Template 1 — `@planner`", "Template 2 — `@worker-*`", "Template 3 — `@tester`", "Template 4 — `@reviewer`"):
        assert tpl_hdr in tpl_md, f"worker-prompt-template.md missing `{tpl_hdr}`"
    assert "Template 5" not in tpl_md, "Legacy standalone @monitor Template 5 should be removed in v2.2.0"
    assert tpl_md.count("[SHARED PREFIX") >= 4
    assert "Cross-Shard Contract Parity" in tpl_md


def test_v211_swarm_board_retry_circuit_breaker_and_partial_quorum(tmp_path: pathlib.Path) -> None:
    bdir = tmp_path / "swarm_breaker"
    dev_turbo_v2.update_swarm_board("init", bdir, goal="Anti-Deadlock Check", wave="Wave 1", now_epoch=100.0)
    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, agent="@worker-ok", role="worker", state="done",
        owned_files=["a.py"], artifact="contrib://ok.patch", conv_id="conv-ok-111", now_epoch=110.0,
    )
    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, agent="@worker-hang", role="worker", state="running",
        owned_files=["b.py"], conv_id="conv-hang-1", max_retries=1, now_epoch=120.0,
    )

    # First stall -> retry_count 0 < max_retries 1 -> respawn_slimmer + partial_quorum_ready
    chk1 = dev_turbo_v2.update_swarm_board("check-stalls", bdir, stall_timeout_sec=240, now_epoch=400.0)
    assert chk1["partial_quorum_ready"] is True
    assert chk1["done_agents"] == ["@worker-ok"]
    assert chk1["stalled_agents"][0]["conversation_id"] == "conv-hang-1"
    assert chk1["stalled_agents"][0]["recommended_action"] == "respawn_slimmer"

    # Respawn once (stalled -> running auto-increments retry_count to 1/1)
    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, agent="@worker-hang", role="worker", state="running",
        conv_id="conv-hang-2", max_retries=1, note="Respawned slimmer", now_epoch=410.0,
    )
    # Second stall -> circuit breaker trips -> fallback_local_lead!
    chk2 = dev_turbo_v2.update_swarm_board("check-stalls", bdir, stall_timeout_sec=240, now_epoch=700.0)
    assert chk2["stalled_agents"][0]["retry_count"] == 1
    assert chk2["stalled_agents"][0]["recommended_action"] == "fallback_local_lead"

    # Mark abandoned/fallback_local cleanly
    r_fb = dev_turbo_v2.update_swarm_board(
        "upsert", bdir, agent="@worker-hang", role="worker", state="fallback_local",
        note="Finished locally by @lead", now_epoch=720.0,
    )
    assert r_fb["ok"] is True
    assert "@worker-hang" in r_fb["fallback_local_agents"]
    assert "fallback_local" in (bdir / "BOARD.md").read_text("utf-8")


def test_v211_dispatch_swarm_workers_timeout_isolation_and_partial_ok(tmp_path: pathlib.Path, monkeypatch) -> None:
    import asyncio
    import dev_turbo_mcp

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "fast.py").write_text("X = 1\n", encoding="utf-8")
    (repo / "slow.py").write_text("Y = 1\n", encoding="utf-8")

    monkeypatch.setattr(
        dev_turbo_mcp,
        "_resolve_llm_endpoint",
        lambda _repo, model_override="": {
            "provider": "openai_compat",
            "api_key": "test-key",
            "base_url": "http://localhost:9999",
            "model": "test-model",
        },
    )

    async def fake_call_worker_llm(_cfg, _sys, user_prompt: str, timeout_sec: float = 150.0) -> str:
        if "@worker-hang" in user_prompt:
            await asyncio.sleep(2.0)
            return "[]"
        return json.dumps([{"path": "fast.py", "content": "X = 2\n"}])

    monkeypatch.setattr(dev_turbo_mcp, "_call_worker_llm", fake_call_worker_llm)

    res = asyncio.run(
        dev_turbo_mcp.dispatch_swarm_workers(
            workers=[
                {"name": "@worker-fast", "owned_files": ["fast.py"], "instructions": "Update X"},
                {"name": "@worker-hang", "owned_files": ["slow.py"], "instructions": "Update Y"},
            ],
            repo_dir=str(repo),
            per_worker_timeout_sec=0.15,
        )
    )
    assert res["ok"] is False
    assert res["partial_ok"] is True
    assert res["completed_workers"] == ["@worker-fast"]
    assert res["timed_out_workers"] == ["@worker-hang"]
    assert (repo / "fast.py").read_text("utf-8") == "X = 2\n"
    hung = next(w for w in res["workers"] if w["worker"] == "@worker-hang")
    assert hung["timed_out"] is True
    assert hung["recommended_action"] == "fallback_local_lead"


def test_v211_anti_deadlock_guardrails_present_across_parallel_skills() -> None:
    swarm_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    tpl_md = (DEVKIT_DIR / "skills/gemini-swarm/references/worker-prompt-template.md").read_text("utf-8")
    review_md = (DEVKIT_DIR / "skills/gemini-review/SKILL.md").read_text("utf-8")
    research_md = (DEVKIT_DIR / "skills/gemini-research/SKILL.md").read_text("utf-8")

    for tok in ("<= 3", "timeout 45", "FAST_FAIL", "Partial Quorum", "fallback_local_lead", "abandoned"):
        assert tok in swarm_md, f"gemini-swarm/SKILL.md missing `{tok}`"
    for tok in ("timeout 45", "STATUS: BLOCKED", "materialize_contrib", "Cross-Shard Contract Parity"):
        assert tok in tpl_md, f"worker-prompt-template.md missing `{tok}`"
    for tok in ("timeout 45", "STATUS: BLOCKED", "Partial Quorum"):
        assert tok in review_md, f"gemini-review/SKILL.md missing `{tok}`"
    for tok in ("<= 3", "STATUS: BLOCKED", "Partial Quorum"):
        assert tok in research_md, f"gemini-research/SKILL.md missing `{tok}`"


def test_v212_swarm_board_syncs_planner_task_md_and_renders_canvas_html(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws"
    bdir = ws / "artifacts" / "swarm"
    task_fp = ws / "artifacts" / "planner" / "task.md"
    task_fp.parent.mkdir(parents=True, exist_ok=True)
    # Existing user top-level phases must NEVER be clobbered by Swarm progress sync
    task_fp.write_text(
        "# Project Plan\n"
        "- [x] Preflight Baseline Probe\n"
        "- [/] P0 Architecture Refactor\n"
        "- [ ] P1 Full Verification\n",
        encoding="utf-8",
    )

    r1 = dev_turbo_v2.update_swarm_board(
        "init", bdir, goal="RPA Refactor Swarm", wave="Wave 0.5", sync_task="auto", render_html=True, now_epoch=100.0,
    )
    assert r1["ok"] is True
    assert r1["progress_synced"] is True
    assert r1["task_md"] == str(task_fp.resolve())
    assert r1["board_html"] and pathlib.Path(r1["board_html"]).is_file()
    html_txt = pathlib.Path(r1["board_html"]).read_text("utf-8")
    assert "<script" not in html_txt.lower()
    assert "RPA Refactor Swarm" in html_txt

    # Move to Wave 1 with 1 done + 1 stalled worker -> flat per-agent top-level rows, user phases intact
    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 1", agent="@worker-a", role="worker", state="done",
        artifact="contrib://a.patch", now_epoch=110.0,
    )
    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, agent="@worker-b", role="worker", state="running",
        max_retries=0, note="Building backend", now_epoch=120.0,
    )
    r_chk = dev_turbo_v2.update_swarm_board("check-stalls", bdir, stall_timeout_sec=240, now_epoch=400.0)
    assert r_chk["stalled_agents"][0]["recommended_action"] == "fallback_local_lead"
    assert r_chk["board_html"] == ""  # default render_html=False (no standalone HTML noise)

    task_txt = task_fp.read_text("utf-8")
    assert "- [x] Preflight Baseline Probe" in task_txt
    assert "- [/] P0 Architecture Refactor" in task_txt
    assert "- [ ] P1 Full Verification" in task_txt
    assert task_txt.count("<!-- SWARM_PROGRESS_START -->") == 1
    assert "- [x] W0.5 @lead Contract & Snapshot" in task_txt
    assert "- [x] W1 @worker-a done" in task_txt
    assert "- [ ] W1 @worker-b STALLED -> fallback_local_lead" in task_txt
    # Strictly flat 1-level checklist inside managed block (no nested sub-bullets that Overview hides)
    assert "\n  - [" not in r_chk["sidebar_markdown"]

    # Closing swarm while @worker-b is still stalled MUST fail-closed; once resolved + reviewer ships -> succeeds!
    r_blk_active = dev_turbo_v2.update_swarm_board("close", bdir, now_epoch=420.0)
    assert r_blk_active["ok"] is False and "ACTIVE_OR_FAILED_AGENTS_BLOCKED" in r_blk_active["error"]

    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 2", agent="@worker-b", role="worker", state="fallback_local",
        note="Finished locally", now_epoch=440.0,
    )
    r_blk_nover = dev_turbo_v2.update_swarm_board("close", bdir, now_epoch=450.0)
    assert r_blk_nover["ok"] is False and "VERIFIER_NOT_SHIPPED" in r_blk_nover["error"]

    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 3", agent="@reviewer", role="reviewer", state="done",
        verify_round=1, verdict="ship", note="Shipped", now_epoch=480.0,
    )
    r_close = dev_turbo_v2.update_swarm_board("close", bdir, note="All merged", now_epoch=500.0)
    assert r_close["ok"] is True
    closed_txt = task_fp.read_text("utf-8")
    assert closed_txt.count("<!-- SWARM_PROGRESS_START -->") == 1
    assert "- [x] W3 @reviewer R1:SHIP" in closed_txt

    # Verify gemini-swarm/SKILL.md documents right-side Overview per-agent flat sync
    swarm_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    for tok in ("SWARM_PROGRESS_START", "artifacts/planner/task.md", "IsArtifact: true", "overview_steps"):
        assert tok in swarm_md, f"gemini-swarm/SKILL.md missing `{tok}`"


def test_v220_swarm_board_groups_wave3_dual_redteam_agents_under_wave3(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws220"
    bdir = ws / "artifacts" / "swarm"
    task_fp = ws / "artifacts" / "planner" / "task.md"

    dev_turbo_v2.update_swarm_board("init", bdir, goal="Wave 3 Dual Red-Team", wave="Wave 1", now_epoch=100.0)
    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 1", agent="@worker-be", role="worker", state="done",
        artifact="contrib://be.patch", now_epoch=120.0,
    )
    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 3", agent="@tester", role="tester", state="done",
        artifact="contrib://redteam_tests.patch", note="18 integration tests passed", now_epoch=200.0,
    )
    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 3", agent="@reviewer", role="reviewer", state="running",
        note="Auditing 6 classes + cross-shard parity", now_epoch=210.0,
    )

    txt = task_fp.read_text("utf-8")
    w05_pos = txt.index("- [x] W0.5 @lead Contract & Snapshot")
    worker_pos = txt.index("- [x] W1 @worker-be done")
    w2_pos = txt.index("- [x] W2 @lead Merge & Local Gates")
    tester_pos = txt.index("- [x] W3 @tester done")
    reviewer_pos = txt.index("- [/] W3 @reviewer running")
    assert w05_pos < worker_pos < w2_pos < tester_pos
    assert w2_pos < reviewer_pos


def test_v221_domain_pack_prioritizes_same_domain_and_compacts_huge_infra(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "proj"
    (repo / "backend/app/routers/rpa").mkdir(parents=True)
    (repo / "backend/app/models/rpa").mkdir(parents=True)
    (repo / "AGENTS.md").write_text("# Huge rules\n" + ("R" * 15000), encoding="utf-8")
    # Oversized (>24KB) infra file that sorts alphabetically BEFORE models/rpa/
    (repo / "backend/app/config.py").write_text(
        "class Settings:\n    DEBUG: bool = False\n" + ("# padding\n" * 3200),
        encoding="utf-8",
    )
    (repo / "backend/app/models/rpa/rpa_agent.py").write_text(
        "class RpaAgent:\n    id: int\n", encoding="utf-8",
    )
    (repo / "backend/app/routers/rpa/rpa_agents.py").write_text(
        "from app.config import Settings\nfrom app.models.rpa.rpa_agent import RpaAgent\n",
        encoding="utf-8",
    )

    out = dev_turbo_v2.build_domain_pack(repo, ["backend/app/routers/rpa/rpa_agents.py"], budget_kb=40)
    assert "=== FILE: AGENTS.md ===" not in out
    assert "=== FILE: backend/app/models/rpa/rpa_agent.py ===" in out
    assert "COMPACT AST OUTLINE" in out
    assert "class Settings:" in out


def test_v221_swarm_dispatch_shared_kv_prefix_and_audit_pack_determinism(tmp_path: pathlib.Path, monkeypatch) -> None:
    import asyncio
    import dev_turbo
    import dev_turbo_mcp

    repo = tmp_path / "kv_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src/contracts.py").write_text("API_VER = 'v2'\n", encoding="utf-8")
    (repo / "src/a.py").write_text("A = 1\n", encoding="utf-8")
    (repo / "src/b.py").write_text("B = 1\n", encoding="utf-8")

    # 1. Verify audit-pack stdout is byte-deterministic (no volatile elapsed_ms)
    a1 = dev_turbo.build_audit_pack(repo, ["src/a.py"])
    a2 = dev_turbo.build_audit_pack(repo, ["src/a.py"])
    assert a1 == a2 and " ms)" not in a1

    # 2. Verify dispatch_swarm_workers puts byte-identical shared contracts in system_prompt across siblings
    seen_sys: list[str] = []
    monkeypatch.setattr(
        dev_turbo_mcp,
        "_resolve_llm_endpoint",
        lambda _repo, model_override="": {
            "provider": "openai_compat", "api_key": "k", "base_url": "http://localhost:9999", "model": "m",
        },
    )

    async def fake_llm(_cfg, sys_p: str, user_p: str, timeout_sec: float = 150.0) -> str:
        seen_sys.append(sys_p)
        return "[]"

    monkeypatch.setattr(dev_turbo_mcp, "_call_worker_llm", fake_llm)
    asyncio.run(
        dev_turbo_mcp.dispatch_swarm_workers(
            workers=[
                {"name": "@w1", "owned_files": ["src/a.py"], "instructions": "Task A"},
                {"name": "@w2", "owned_files": ["src/b.py"], "instructions": "Task B"},
            ],
            contract_targets=["src/contracts.py"],
            repo_dir=str(repo),
            dry_run=True,
        )
    )
    assert len(seen_sys) == 2 and seen_sys[0] == seen_sys[1]
    assert "Locked Shared Contracts" in seen_sys[0]
    assert "src/contracts.py" in seen_sys[0]


def test_v221_turn1_skill_freeze_zero_copy_prefix_and_image_kv_hygiene() -> None:
    ws_md = (DEVKIT_DIR / "skills/gemini-workspace/SKILL.md").read_text("utf-8")
    wf_md = (DEVKIT_DIR / "skills/gemini-workflow/SKILL.md").read_text("utf-8")
    sw_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    tpl_md = (DEVKIT_DIR / "skills/gemini-swarm/references/worker-prompt-template.md").read_text("utf-8")
    fe_md = (DEVKIT_DIR / "skills/gemini-frontend/SKILL.md").read_text("utf-8")
    mm_md = (DEVKIT_DIR / "skills/gemini-multimodal/SKILL.md").read_text("utf-8")

    assert "Turn-1 Skill Freeze" in ws_md
    assert "Turn-1 Skill Freeze" in wf_md
    assert "<= 1.5 KB" in sw_md and len(sw_md.encode("utf-8")) < 6500
    assert ".snapshot_meta/_wave05_contracts.md" in tpl_md
    assert "KV-Cache Hygiene" in fe_md and "KV-Cache Hygiene" in mm_md


def test_v230_ast_patch_best_effort_whitespace_recovery_and_inline_verify(tmp_path: pathlib.Path) -> None:
    import dev_turbo_mcp
    import patch_engine

    repo = tmp_path / "p_repo"
    repo.mkdir()
    (repo / "a.py").write_text("def add(x, y):\n    return x + y\n", encoding="utf-8")
    (repo / "b.py").write_text("VAL = 1\n", encoding="utf-8")

    # 1. Whitespace-drift recovery + best_effort partial write
    res = patch_engine.apply_ast_or_hunk_specs(
        repo,
        [
            {"path": "a.py", "hunks": [{"old": "  return x + y", "new": "    return x + y + 1"}]},
            {"path": "b.py", "hunks": [{"old": "NON_EXISTENT", "new": "VAL = 2"}]},
        ],
        best_effort=True,
    )
    assert res["ok"] is False and res["partial_ok"] is True
    assert len(res["files"]) == 1 and res["files"][0]["path"] == "a.py"
    assert "return x + y + 1" in (repo / "a.py").read_text("utf-8")

    # 2. 1-turn dev_ast_patch with inline run_verify=True
    res_inline = dev_turbo_mcp.dev_ast_patch(
        edits=[{"path": "b.py", "hunks": [{"old": "VAL = 1", "new": "VAL = 2"}]}],
        repo_dir=str(repo),
        run_verify=True,
    )
    assert res_inline["ok"] is True
    assert "verify" in res_inline and res_inline["verify"]["ok"] is True


def test_v230_batch_search_parallel_checks_and_plan_pack(tmp_path: pathlib.Path) -> None:
    import turbo_batch

    repo = _init_git_repo(tmp_path)
    (repo / "src").mkdir()
    (repo / "src/order.py").write_text("def create_order(uid: int) -> int:\n    return uid\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    # 1. Batch search (text + glob + read-only git + reject unsafe git)
    bs = turbo_batch.run_batch_search(
        repo,
        [
            {"type": "text", "pattern": "create_order"},
            {"type": "glob", "pattern": "*.py"},
            {"type": "git", "pattern": "log -n 1 --oneline"},
            {"type": "git", "pattern": "reset --hard"},
        ],
    )
    assert "src/order.py" in bs
    assert "init" in bs
    assert "read-only git subcommand required" in bs

    # 2. Parallel checks compact summary
    chk = turbo_batch.run_parallel_checks(
        repo,
        [
            {"name": "ok_cmd", "command": f"{sys.executable} -c \"print('hello')\""},
            {"name": "fail_cmd", "command": f"{sys.executable} -c \"import sys; print('boom'); sys.exit(1)\""},
        ],
        output_mode="compact",
    )
    assert chk["ok"] is False and chk["passed"] == 1 and chk["failed"] == 1
    assert "[PASS" in chk["summary"] and "boom" in chk["summary"]

    # 3. Single-turn plan preflight pack
    pp = turbo_batch.build_plan_preflight_pack(repo, ["src/order.py"], budget_kb=32)
    assert "SINGLE-TURN PLAN PREFLIGHT PACK" in pp
    assert "def create_order(uid: int) -> int" in pp
    assert "=== FILE: src/order.py ===" in pp


def test_v230_static_route_prefilter_and_mcp_first_skills(tmp_path: pathlib.Path) -> None:
    ws_scripts = DEVKIT_DIR / "skills/gemini-workspace/scripts"
    if str(ws_scripts) not in sys.path:
        sys.path.insert(0, str(ws_scripts))
    import verify_seams_and_gates as vsg

    repo = tmp_path / "rt_repo"
    rdir = repo / "backend/app/routers"
    rdir.mkdir(parents=True)
    (rdir / "orders_a.py").write_text(
        'from fastapi import APIRouter\nrouter = APIRouter(prefix="/orders")\n@router.get("/items")\ndef list_a(): pass\n',
        encoding="utf-8",
    )
    (rdir / "orders_b.py").write_text(
        'from fastapi import APIRouter\nrouter = APIRouter(prefix="/orders")\n@router.get("/items")\ndef list_b(): pass\n',
        encoding="utf-8",
    )
    (rdir / "unrelated.py").write_text(
        'from fastapi import APIRouter\nrouter = APIRouter(prefix="/billing")\n@router.get("/pay")\ndef pay(): pass\n',
        encoding="utf-8",
    )
    issues = vsg._probe_static_fastapi_routes(repo, ["backend/app/routers/orders_a.py"], cache=None)
    assert any("FASTAPI_ROUTE_SHADOWED" in i and "GET /orders/items" in i for i in issues)

    # Verify MCP-first + unified >15-file Swarm threshold across skills
    for rel, token in (
        ("skills/gemini-workspace/SKILL.md", "dev_batch_search"),
        ("skills/gemini-plan/SKILL.md", "dev_plan_pack"),
        ("skills/gemini-code/SKILL.md", "> 15"),
        ("skills/gemini-swarm/SKILL.md", "> 15"),
        ("skills/gemini-swarm/SKILL.md", "dev_snapshot_pack"),
    ):
        assert token in (DEVKIT_DIR / rel).read_text("utf-8"), f"{rel} missing `{token}`"


def test_v231_expand_tools_no_ghost_render_artifact_incremental_tsc_and_review_tiers() -> None:
    ws_md = (DEVKIT_DIR / "skills/gemini-workspace/SKILL.md").read_text("utf-8")
    code_md = (DEVKIT_DIR / "skills/gemini-code/SKILL.md").read_text("utf-8")
    plan_md = (DEVKIT_DIR / "skills/gemini-plan/SKILL.md").read_text("utf-8")
    swarm_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    review_md = (DEVKIT_DIR / "skills/gemini-review/SKILL.md").read_text("utf-8")
    wf_md = (DEVKIT_DIR / "skills/gemini-workflow/SKILL.md").read_text("utf-8")
    res_md = (DEVKIT_DIR / "skills/gemini-research/SKILL.md").read_text("utf-8")
    mm_md = (DEVKIT_DIR / "skills/gemini-multimodal/SKILL.md").read_text("utf-8")

    # 1. Compaction-safe retriever:expand_tools + dev[-_]turbo compatibility
    ws_fm = ws_md.split("---", 2)[1]
    assert "retriever:expand_tools" in ws_fm
    assert "dev-turbo/dev_turbo" in ws_fm
    assert "custom_local_mcp__dev[-_]turbo*" in ws_md
    for name, txt in (("code", code_md), ("plan", plan_md), ("swarm", swarm_md), ("review", review_md), ("workflow", wf_md)):
        assert "retriever:expand_tools" in txt, f"gemini-{name}/SKILL.md missing retriever:expand_tools prerequisite"

    # 2. Zero active ghost `-> render_artifact` calls across all 9 skills
    for smd in sorted((DEVKIT_DIR / "skills").glob("*/SKILL.md")):
        txt = smd.read_text("utf-8")
        assert "-> `render_artifact`" not in txt and "display via `render_artifact`" not in txt, (
            f"{smd.relative_to(DEVKIT_DIR)} still invokes ghost tool render_artifact"
        )

    # 3. Incremental tsc sunk into workspace, code, and default project config template
    inc_flag = "--incremental --tsBuildInfoFile /tmp/devkit-tsc.tsbuildinfo"
    assert inc_flag in ws_md
    assert inc_flag in code_md
    cfg_tpl = json.loads((DEVKIT_DIR / "config/devkit.config.example.json").read_text("utf-8"))
    assert inc_flag in cfg_tpl["verify_lanes"]["tsc"]

    # 4. Remaining 3 skills switched to MCP-first & refined 3-tier review in gemini-code
    assert "dev_batch_search" in mm_md and "dev_domain_pack" in mm_md
    assert "dev_domain_pack" in res_md and "dev_snapshot_pack" in res_md
    assert "dev_snapshot_pack" in wf_md
    assert "6–10" in code_md and "> 10" in code_md and "dev_audit_pack" in code_md


def test_v232_verifier_rework_delta_reverify_loop_and_ship_close_gate(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws232"
    bdir = ws / "artifacts" / "swarm"
    task_fp = ws / "artifacts" / "planner" / "task.md"

    dev_turbo_v2.update_swarm_board("init", bdir, goal="Verifier Loop Test", wave="Wave 3", now_epoch=100.0)
    # Round 1: @reviewer reports HOLD with 2 Must fix items
    r1 = dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 3", agent="@reviewer", role="reviewer", state="done",
        verify_round=1, verdict="hold", must_fix_count=2, note="2 Must fix found", now_epoch=120.0,
    )
    assert r1["ok"] is True
    assert r1["verify_round"] == 1 and r1["verdict"] == "hold" and r1["must_fix_count"] == 2
    assert r1["verifier_next_action"] == "rework_then_delta_reverify"
    assert "- [/] W3 @reviewer R1:HOLD 2 Must fix" in task_fp.read_text("utf-8")

    # Attempting to self-close while verdict == hold MUST be machine-blocked!
    r_blk = dev_turbo_v2.update_swarm_board("close", bdir, now_epoch=130.0)
    assert r_blk["ok"] is False
    assert "VERIFIER_HOLD_BLOCKED" in r_blk["error"]

    # Round 2 still hold -> circuit breaker recommends escalate_to_user
    r2_hold = dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 3", agent="@reviewer", role="reviewer", state="done",
        verify_round=2, verdict="hold", must_fix_count=1, note="1 blocker remains", now_epoch=160.0,
    )
    assert r2_hold["verifier_next_action"] == "escalate_to_user"

    # Once cold-start Delta Re-Verify records verdict=ship -> must_fix resets to 0 & close succeeds!
    r2_ship = dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 3", agent="@reviewer", role="reviewer", state="done",
        verify_round=2, verdict="ship", note="Delta Re-Verify passed", now_epoch=190.0,
    )
    assert r2_ship["verdict"] == "ship" and r2_ship["must_fix_count"] == 0
    assert r2_ship["verifier_next_action"] == "ready_to_close"
    assert "- [x] W3 @reviewer R2:SHIP" in task_fp.read_text("utf-8")

    r_cls = dev_turbo_v2.update_swarm_board("close", bdir, note="Shipped", now_epoch=200.0)
    assert r_cls["ok"] is True and r_cls["status"] == "closed"

    # Verify skill & Template 4B document the mandatory Delta Re-Verify loop
    swarm_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    tpl_md = (DEVKIT_DIR / "skills/gemini-swarm/references/worker-prompt-template.md").read_text("utf-8")
    assert "Delta Re-Verify" in swarm_md and "Template 4B" in swarm_md and "Wave 1a -> 1b" in swarm_md
    assert "Template 4B — `@reviewer`" in tpl_md and "STILL_BROKEN" in tpl_md


def test_v233_swarm_board_workspace_dir_and_overview_sync_hint(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "chat_ws"
    res = dev_turbo_v2.update_swarm_board(
        "init",
        workspace_dir=str(ws),
        goal="Live Overview Sync",
        wave="Wave 0.5",
        now_epoch=100.0,
    )
    assert res["ok"] is True
    assert res["progress_synced"] is True
    assert res["overview_sync_required"] is True
    assert "sidebar_markdown" in res["overview_sync_hint"]
    assert res["board_md"] == str((ws / "artifacts/swarm/BOARD.md").resolve())
    assert res["task_md"] == str((ws / "artifacts/planner/task.md").resolve())
    assert (ws / "artifacts/planner/task.md").is_file()

    swarm_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    assert "Mandatory 2-Step" in swarm_md and "sidebar_markdown" in swarm_md and "workspace_dir" in swarm_md


def test_v234_swarm_overview_steps_inline_agents_and_visual_board_html(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws234"
    dev_turbo_v2.update_swarm_board(
        "init", workspace_dir=str(ws), goal="Flat Agent Overview Progress", wave="Wave 0.5", now_epoch=100.0,
    )
    dev_turbo_v2.update_swarm_board(
        "upsert", workspace_dir=str(ws), wave="Wave 1", agent="@worker-be", role="worker", state="done",
        owned_files=["backend/a.py", "backend/b.py"], artifact="contrib://be.patch",
        note="Finished <img src=x onerror=alert(1)> safely", now_epoch=130.0,
    )
    dev_turbo_v2.update_swarm_board(
        "upsert", workspace_dir=str(ws), wave="Wave 1", agent="@worker-fe", role="worker", state="running",
        owned_files=["frontend/c.tsx"], now_epoch=135.0,
    )
    r_st = dev_turbo_v2.update_swarm_board("check-stalls", workspace_dir=str(ws), stall_timeout_sec=240, now_epoch=400.0)
    assert r_st["board_html"] == ""  # no standalone HTML by default
    labels_w1 = [s["label"] for s in r_st["overview_steps"]]
    assert "W0.5 @lead Contract & Snapshot" in labels_w1
    assert "W1 @worker-be done" in labels_w1
    assert any("W1 @worker-fe STALLED" in lb for lb in labels_w1)
    assert "- [x] W1 @worker-be done" in r_st["sidebar_markdown"]
    assert "\n  - [" not in r_st["sidebar_markdown"]

    # Opt-in render_html=True still generates dedicated XSS-safe visual dashboard on demand
    r_rev = dev_turbo_v2.update_swarm_board(
        "upsert", workspace_dir=str(ws), wave="Wave 3", agent="@reviewer", role="reviewer", state="done",
        verify_round=1, verdict="ship", note="All clean", render_html=True, now_epoch=450.0,
    )
    labels_w3 = [s["label"] for s in r_rev["overview_steps"]]
    assert "W3 @reviewer R1:SHIP" in labels_w3

    html_txt = pathlib.Path(r_rev["board_html"]).read_text("utf-8")
    assert "<script" not in html_txt.lower()
    assert "Markdown 架构文档" not in html_txt
    assert 'class="stepper"' in html_txt and 'class="ag-card' in html_txt and 'class="timeline"' in html_txt
    assert "@worker-be" in html_txt and "@reviewer" in html_txt and "backend/a.py" in html_txt
    assert "&lt;img src=x onerror=alert(1)&gt;" in html_txt
    assert "<img src=x" not in html_txt

    swarm_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    assert "overview_steps" in swarm_md and len(swarm_md.encode("utf-8")) < 6500


def test_v236_inline_bundle_fast_path_unified3_and_skill_budget() -> None:
    swarm_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    review_md = (DEVKIT_DIR / "skills/gemini-review/SKILL.md").read_text("utf-8")
    assert "<= 28 KB" in swarm_md and "--unified=3" in swarm_md and "--unified=1" not in swarm_md
    assert "<= 28 KB" in review_md and "--unified=3" in review_md and "--unified=1" not in review_md
    assert len(swarm_md.encode("utf-8")) < 6500


def test_v237_unexpanded_env_guard_fail_closed_close_tier_routing_and_templates(tmp_path: pathlib.Path, monkeypatch) -> None:
    import pytest
    import subprocess
    import swarm_board_html
    import turbo_batch

    monkeypatch.delenv("GEMINI_WORKSPACE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)

    # 1. Unexpanded "$GEMINI_WORKSPACE_DIR" in MCP path args MUST fail-closed and NEVER create a literal dir
    r_ws = dev_turbo_v2.update_swarm_board("init", workspace_dir="$GEMINI_WORKSPACE_DIR", goal="Bad Path")
    assert r_ws["ok"] is False and "UNEXPANDED_ENV_VAR" in r_ws["error"]
    r_bd = dev_turbo_v2.update_swarm_board("init", board_dir="${GEMINI_WORKSPACE_DIR}/swarm", goal="Bad Path")
    assert r_bd["ok"] is False and "UNEXPANDED_ENV_VAR" in r_bd["error"]
    r_snap = turbo_batch.run_snapshot_pack(tmp_path, out="$GEMINI_WORKSPACE_DIR/snap.tar.gz")
    assert r_snap["ok"] is False and "UNEXPANDED_ENV_VAR" in r_snap["error"]
    with pytest.raises(ValueError, match="UNEXPANDED_ENV_VAR"):
        turbo_batch.build_plan_preflight_pack(tmp_path, [], out_path="$GEMINI_WORKSPACE_DIR/pack.md")
    assert not (tmp_path / "$GEMINI_WORKSPACE_DIR").exists()

    # 2. Fail-closed close gate: force_close=True still works as explicit escape hatch
    ws = tmp_path / "ws237"
    dev_turbo_v2.update_swarm_board("init", workspace_dir=str(ws), goal="Gate Test", wave="Wave 1", now_epoch=100.0)
    dev_turbo_v2.update_swarm_board("upsert", workspace_dir=str(ws), wave="Wave 1", agent="@worker-1", role="worker", state="running", now_epoch=110.0)
    assert "ACTIVE_OR_FAILED_AGENTS_BLOCKED" in dev_turbo_v2.update_swarm_board("close", workspace_dir=str(ws), now_epoch=120.0)["error"]
    dev_turbo_v2.update_swarm_board("upsert", workspace_dir=str(ws), wave="Wave 1", agent="@worker-1", role="worker", state="done", now_epoch=130.0)
    assert "VERIFIER_NOT_SHIPPED" in dev_turbo_v2.update_swarm_board("close", workspace_dir=str(ws), now_epoch=140.0)["error"]
    assert dev_turbo_v2.update_swarm_board("close", workspace_dir=str(ws), force_close=True, now_epoch=150.0)["ok"] is True

    # 3. workflow_runner tier routing: 6 single-tier backend files stay on gemini-code; 3 tiers escalate to gemini-swarm
    runner = DEVKIT_DIR / "skills/gemini-workflow/scripts/workflow_runner.py"
    subprocess.run(
        [sys.executable, str(runner), "save", "--repo", str(tmp_path), "--name", "tier-check", "--stage", "S1|echo ok|echo ok"],
        capture_output=True, text=True, check=True,
    )
    p_be = json.loads(subprocess.run(
        [sys.executable, str(runner), "plan", "--repo", str(tmp_path), "--name", "tier-check", "--files",
         "backend/app/models/a.py", "backend/app/models/b.py",
         "backend/app/services/a.py", "backend/app/services/b.py",
         "backend/app/routers/a.py", "backend/app/routers/b.py"],
        capture_output=True, text=True, check=True,
    ).stdout)
    assert p_be["invoke_swarm"] is False and p_be["recommended_execution_skill"] == "gemini-code"

    p_3tier = json.loads(subprocess.run(
        [sys.executable, str(runner), "plan", "--repo", str(tmp_path), "--name", "tier-check", "--files",
         "backend/a.py", "backend/b.py", "frontend/a.tsx", "frontend/b.tsx", "agent/a.py", "agent/b.py"],
        capture_output=True, text=True, check=True,
    ).stdout)
    assert p_3tier["invoke_swarm"] is True and p_3tier["recommended_execution_skill"] == "gemini-swarm"

    # 4. Template parity, setup scaffold parity & dead-helper deletion
    tpl = (DEVKIT_DIR / "skills/gemini-swarm/references/worker-prompt-template.md").read_text("utf-8")
    assert "[SHARED_BUNDLE]" in tpl and "--unified=3" in tpl and "NEVER paste 12 KB" not in tpl
    setup_src = (DEVKIT_DIR / "installer/gemini_devkit_setup.py").read_text("utf-8")
    assert "<= 15" in setup_src and "dev_plan_pack" in setup_src and "<= 10" not in setup_src
    assert not hasattr(swarm_board_html, "format_inline_agents")
    swarm_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    assert 'workspace_dir="$GEMINI_WORKSPACE_DIR"' not in swarm_md
    assert 'out_path="$GEMINI_WORKSPACE_DIR' not in swarm_md
