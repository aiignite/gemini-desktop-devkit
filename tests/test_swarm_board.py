from __future__ import annotations

import json
import pathlib
import sys

import pytest

DEVKIT_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(DEVKIT_DIR / "engine") not in sys.path:
    sys.path.insert(0, str(DEVKIT_DIR / "engine"))
if str(DEVKIT_DIR / "installer") not in sys.path:
    sys.path.insert(0, str(DEVKIT_DIR / "installer"))

import dev_turbo_mcp  # noqa: E402
import dev_turbo_v2  # noqa: E402
import gemini_devkit_setup  # noqa: E402
import turbo_batch  # noqa: E402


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
    assert "Template 5" not in tpl_md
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

    chk1 = dev_turbo_v2.update_swarm_board("check-stalls", bdir, stall_timeout_sec=240, now_epoch=400.0)
    assert chk1["partial_quorum_ready"] is True
    assert chk1["done_agents"] == ["@worker-ok"]
    assert chk1["stalled_agents"][0]["conversation_id"] == "conv-hang-1"
    assert chk1["stalled_agents"][0]["recommended_action"] == "respawn_slimmer"

    dev_turbo_v2.update_swarm_board(
        "upsert", bdir, agent="@worker-hang", role="worker", state="running",
        conv_id="conv-hang-2", max_retries=1, note="Respawned slimmer", now_epoch=410.0,
    )
    chk2 = dev_turbo_v2.update_swarm_board("check-stalls", bdir, stall_timeout_sec=240, now_epoch=700.0)
    assert chk2["stalled_agents"][0]["retry_count"] == 1
    assert chk2["stalled_agents"][0]["recommended_action"] == "fallback_local_lead"

    r_fb = dev_turbo_v2.update_swarm_board(
        "upsert", bdir, agent="@worker-hang", role="worker", state="fallback_local",
        note="Finished locally by @lead", now_epoch=720.0,
    )
    assert r_fb["ok"] is True
    assert "@worker-hang" in r_fb["fallback_local_agents"]
    assert "fallback_local" in (bdir / "BOARD.md").read_text("utf-8")


def test_v212_swarm_board_syncs_planner_task_md_and_renders_canvas_html(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "gemini_ws"
    bdir = ws / "artifacts" / "swarm"
    task_fp = ws / "artifacts" / "planner" / "task.md"
    task_fp.parent.mkdir(parents=True, exist_ok=True)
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
    assert r_chk["board_html"] == ""

    task_txt = task_fp.read_text("utf-8")
    assert "- [x] Preflight Baseline Probe" in task_txt
    assert "- [/] P0 Architecture Refactor" in task_txt
    assert "- [ ] P1 Full Verification" in task_txt
    assert task_txt.count("<!-- SWARM_PROGRESS_START -->") == 1
    assert "- [x] W0.5 @lead Contract & Snapshot" in task_txt
    assert "- [x] W1 @worker-a done" in task_txt
    assert "- [ ] W1 @worker-b STALLED -> fallback_local_lead" in task_txt
    assert "\n  - [" not in r_chk["sidebar_markdown"]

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


def test_v232_verifier_rework_delta_reverify_loop_and_ship_close_gate(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "ws232"
    bdir = ws / "artifacts" / "swarm"
    task_fp = ws / "artifacts" / "planner" / "task.md"

    dev_turbo_v2.update_swarm_board("init", bdir, goal="Verifier Loop Test", wave="Wave 3", now_epoch=100.0)
    r1 = dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 3", agent="@reviewer", role="reviewer", state="done",
        verify_round=1, verdict="hold", must_fix_count=2, note="2 Must fix found", now_epoch=120.0,
    )
    assert r1["ok"] is True
    assert r1["verify_round"] == 1 and r1["verdict"] == "hold" and r1["must_fix_count"] == 2
    assert r1["verifier_next_action"] == "rework_then_delta_reverify"
    assert "- [/] W3 @reviewer R1:HOLD 2 Must fix" in task_fp.read_text("utf-8")

    r_blk = dev_turbo_v2.update_swarm_board("close", bdir, now_epoch=130.0)
    assert r_blk["ok"] is False and "VERIFIER_HOLD_BLOCKED" in r_blk["error"]

    r2_hold = dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 3", agent="@reviewer", role="reviewer", state="done",
        verify_round=2, verdict="hold", must_fix_count=1, note="1 blocker remains", now_epoch=160.0,
    )
    assert r2_hold["verifier_next_action"] == "escalate_to_user"

    r2_ship = dev_turbo_v2.update_swarm_board(
        "upsert", bdir, wave="Wave 3", agent="@reviewer", role="reviewer", state="done",
        verify_round=2, verdict="ship", note="Delta Re-Verify passed", now_epoch=190.0,
    )
    assert r2_ship["verdict"] == "ship" and r2_ship["must_fix_count"] == 0
    assert r2_ship["verifier_next_action"] == "ready_to_close"
    assert "- [x] W3 @reviewer R2:SHIP" in task_fp.read_text("utf-8")

    r_cls = dev_turbo_v2.update_swarm_board("close", bdir, note="Shipped", now_epoch=200.0)
    assert r_cls["ok"] is True and r_cls["status"] == "closed"

    swarm_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    tpl_md = (DEVKIT_DIR / "skills/gemini-swarm/references/worker-prompt-template.md").read_text("utf-8")
    assert "Delta Re-Verify" in swarm_md and "Template 4B" in swarm_md and "Wave 1a -> 1b" in swarm_md
    assert "Template 4B — `@reviewer`" in tpl_md and "STILL_BROKEN" in tpl_md


def test_v233_swarm_board_workspace_dir_and_overview_sync_hint(tmp_path: pathlib.Path) -> None:
    ws = tmp_path / "chat_ws"
    res = dev_turbo_v2.update_swarm_board(
        "init", workspace_dir=str(ws), goal="Live Overview Sync", wave="Wave 0.5", now_epoch=100.0,
    )
    assert res["ok"] is True and res["progress_synced"] is True and res["overview_sync_required"] is True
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
    assert r_st["board_html"] == ""
    labels_w1 = [s["label"] for s in r_st["overview_steps"]]
    assert "W0.5 @lead Contract & Snapshot" in labels_w1
    assert "W1 @worker-be done" in labels_w1
    assert any("W1 @worker-fe STALLED" in lb for lb in labels_w1)
    assert "- [x] W1 @worker-be done" in r_st["sidebar_markdown"]
    assert "\n  - [" not in r_st["sidebar_markdown"]

    r_rev = dev_turbo_v2.update_swarm_board(
        "upsert", workspace_dir=str(ws), wave="Wave 3", agent="@reviewer", role="reviewer", state="done",
        verify_round=1, verdict="ship", note="All clean", render_html=True, now_epoch=450.0,
    )
    assert "W3 @reviewer R1:SHIP" in [s["label"] for s in r_rev["overview_steps"]]

    html_txt = pathlib.Path(r_rev["board_html"]).read_text("utf-8")
    assert "<script" not in html_txt.lower()
    assert "Markdown 架构文档" not in html_txt
    assert 'class="stepper"' in html_txt and 'class="ag-card' in html_txt and 'class="timeline"' in html_txt
    assert "@worker-be" in html_txt and "@reviewer" in html_txt and "backend/a.py" in html_txt
    assert "&lt;img src=x onerror=alert(1)&gt;" in html_txt
    assert "<img src=x" not in html_txt

    swarm_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    assert "overview_steps" in swarm_md and len(swarm_md.encode("utf-8")) < 6500


def test_v238_all_mcp_path_guards_role_verdict_queued_close_and_installer_gates(tmp_path: pathlib.Path, monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_WORKSPACE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)

    # 1. All 5 previously missed MCP path inputs reject unexpanded $VAR without creating literal dirs
    r_sync = dev_turbo_v2.update_swarm_board(
        "init", workspace_dir=str(tmp_path / "ws_ok"),
        sync_task="$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md", goal="Sync Guard",
    )
    assert r_sync["ok"] is False and "UNEXPANDED_ENV_VAR" in r_sync["error"]
    assert not (tmp_path / "$GEMINI_WORKSPACE_DIR").exists()

    r_pat = dev_turbo_v2.apply_unified_patch(tmp_path, patch_paths=["$GEMINI_WORKSPACE_DIR/a.patch"])
    assert r_pat["ok"] is False and any("UNEXPANDED_ENV_VAR" in e for e in r_pat["errors"])

    r_tick = dev_turbo_mcp.dev_task_tick("$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md", done_match="W1")
    assert r_tick["ok"] is False and "UNEXPANDED_ENV_VAR" in r_tick["error"]

    with pytest.raises(ValueError, match="UNEXPANDED_ENV_VAR"):
        dev_turbo_mcp._resolve_repo("$GEMINI_WORKSPACE_DIR")

    r_chk = turbo_batch.run_parallel_checks(
        tmp_path, commands=[{"name": "bad_cwd", "command": "echo ok", "cwd": "$GEMINI_WORKSPACE_DIR"}],
    )
    assert r_chk["ok"] is False and "UNEXPANDED_ENV_VAR" in r_chk["results"][0]["output"]

    # 2. Swarm board state machine: non-reviewer cannot self-sign verdict & queued agents block close
    ws = tmp_path / "ws238"
    dev_turbo_v2.update_swarm_board("init", workspace_dir=str(ws), goal="Role & Queued Guard", wave="Wave 1", now_epoch=100.0)
    r_forbid = dev_turbo_v2.update_swarm_board(
        "upsert", workspace_dir=str(ws), wave="Wave 1", agent="@worker-1", role="worker", state="done",
        verdict="ship", now_epoch=110.0,
    )
    assert r_forbid["ok"] is False and "VERDICT_ROLE_FORBIDDEN" in r_forbid["error"]

    r_lead_forbid = dev_turbo_v2.update_swarm_board(
        "upsert", workspace_dir=str(ws), wave="Wave 3", agent="@lead", role="lead", state="done",
        verify_round=1, must_fix_count=0, now_epoch=115.0,
    )
    assert r_lead_forbid["ok"] is False and "VERDICT_ROLE_FORBIDDEN" in r_lead_forbid["error"]

    dev_turbo_v2.update_swarm_board(
        "upsert", workspace_dir=str(ws), wave="Wave 1", agent="@worker-q", role="worker", state="queued", now_epoch=120.0,
    )
    dev_turbo_v2.update_swarm_board(
        "upsert", workspace_dir=str(ws), wave="Wave 3", agent="@reviewer", role="reviewer", state="done",
        verify_round=1, verdict="ship", now_epoch=130.0,
    )
    r_q_blk = dev_turbo_v2.update_swarm_board("close", workspace_dir=str(ws), now_epoch=140.0)
    assert r_q_blk["ok"] is False and "ACTIVE_OR_FAILED_AGENTS_BLOCKED" in r_q_blk["error"]
    assert "@worker-q(queued)" in r_q_blk["error"]

    # 3. Dead helper removed + installer verify requires >= 17 tools + init-config writes incremental tsc
    assert not hasattr(dev_turbo_v2, "_wave_order_index")
    setup_src = (DEVKIT_DIR / "installer/gemini_devkit_setup.py").read_text("utf-8")
    assert (
        ("len(tools) >= 18" in setup_src or ("len(tools) >= min_tools" in setup_src and ",\n        18," in setup_src))
        and "dev_inline_shards" in setup_src
        and "13-tool" not in setup_src
    )

    fe_repo = tmp_path / "fe_repo"
    (fe_repo / "frontend").mkdir(parents=True)
    (fe_repo / "frontend" / "package.json").write_text('{"name":"fe"}\n', encoding="utf-8")
    (fe_repo / "frontend" / "tsconfig.json").write_text("{}\n", encoding="utf-8")
    assert gemini_devkit_setup.main(["init-config", "--repo", str(fe_repo), "--force"]) == 0
    cfg = json.loads((fe_repo / ".gemini-devkit.json").read_text("utf-8"))
    assert "--incremental --tsBuildInfoFile /tmp/devkit-tsc.tsbuildinfo" in cfg["verify_lanes"]["tsc"]


def test_v240_inline_review_shards_hard_byte_cap_overlap_and_client_write_guard(tmp_path: pathlib.Path, monkeypatch) -> None:
    import subprocess

    monkeypatch.delenv("GEMINI_WORKSPACE_DIR", raising=False)
    repo = tmp_path / "r240"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo, check=True, capture_output=True)

    (repo / "backend/routers").mkdir(parents=True)
    (repo / "backend/auth").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "backend/routers/orders.py").write_text("def list_orders(): return []\n", encoding="utf-8")
    (repo / "backend/auth/rbac.py").write_text("def check_perm(u): return True\n", encoding="utf-8")
    (repo / "tests/test_orders.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    # 1. Small diff -> shared_all_mode=True, byte-identical prefix across all 3 tracks, strictly <= 26 KB
    (repo / "backend/routers/orders.py").write_text("def list_orders(limit: int = 20): return []\n", encoding="utf-8")
    (repo / "backend/auth/rbac.py").write_text("def check_perm(u): return bool(u and u.is_active)\n", encoding="utf-8")
    ws = tmp_path / "ws240"
    r_small = turbo_batch.run_inline_review_shards(repo, max_kb=26, shards=3, workspace_dir=str(ws))
    assert r_small["ok"] is True and r_small["shared_all_mode"] is True
    assert len(r_small["shards"]) == 3
    assert [s["agent"] for s in r_small["shards"]] == ["@rev-seams", "@rev-security", "@rev-tests"]
    for s in r_small["shards"]:
        assert s["bytes"] <= 26 * 1024
        assert pathlib.Path(s["path"]).is_file()
    assert r_small["shards"][0]["prompt_bundle"].split("[TRACK_ASSIGNMENT]")[0] == r_small["shards"][1]["prompt_bundle"].split("[TRACK_ASSIGNMENT]")[0]

    # 2. Oversized 90 KB diff -> sharded mode, EVERY shard strictly <= 26 KB hard cap
    big_line = "x = 'payload_data_0123456789_abcdef'\n"
    (repo / "backend/routers/orders.py").write_text(big_line * 900, encoding="utf-8")
    (repo / "backend/auth/rbac.py").write_text(big_line * 900, encoding="utf-8")
    (repo / "tests/test_orders.py").write_text(big_line * 900, encoding="utf-8")
    r_big = turbo_batch.run_inline_review_shards(repo, max_kb=26, shards=3, workspace_dir=str(ws))
    assert r_big["ok"] is True and r_big["shared_all_mode"] is False
    for s in r_big["shards"]:
        assert s["bytes"] <= 26 * 1024
        assert len(s["prompt_bundle"].encode("utf-8")) <= 26 * 1024

    # 3. Unexpanded $VAR guard on dev_inline_shards
    r_bad = turbo_batch.run_inline_review_shards(repo, workspace_dir="$GEMINI_WORKSPACE_DIR")
    assert r_bad["ok"] is False and "UNEXPANDED_ENV_VAR" in r_bad["error"]

    # 4. All 4 core skills enforce client:write_to_file, overlapped execution, scope gate & <6500B cap
    ws_md = (DEVKIT_DIR / "skills/gemini-workspace/SKILL.md").read_text("utf-8")
    code_md = (DEVKIT_DIR / "skills/gemini-code/SKILL.md").read_text("utf-8")
    rev_md = (DEVKIT_DIR / "skills/gemini-review/SKILL.md").read_text("utf-8")
    sw_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    assert "client:write_to_file" in ws_md and "git grep" in ws_md and "dev_inline_shards" in ws_md
    assert "client:write_to_file" in code_md and "Turn-1 Scope Escalation Gate" in code_md
    assert "dev_inline_shards" in rev_md and "pack_inline_review_shards.py" in rev_md and "client:write_to_file" in rev_md
    assert "dev_inline_shards" in sw_md and "client:write_to_file" in sw_md and "dev_turbo.py swarm-board" in sw_md
    assert len(sw_md.encode("utf-8")) < 6500


def test_v241_clean_commit_fallback_audit_dir_empty_guard_and_worker_micro_shards(tmp_path: pathlib.Path) -> None:
    import subprocess

    repo = tmp_path / "r241"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo, check=True, capture_output=True)

    # 1. Fail-closed EMPTY_REVIEW_BUNDLE on brand-new repo with 0 commits & 0 diffs
    r_empty = turbo_batch.run_inline_review_shards(repo, max_kb=26, shards=3)
    assert r_empty["ok"] is False and "EMPTY_REVIEW_BUNDLE" in r_empty["error"]
    assert r_empty["shards"] == []

    # Create 2 commits so HEAD working tree is CLEAN after commit #2
    (repo / "backend/api").mkdir(parents=True)
    (repo / "frontend/pages").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "backend/api/users.py").write_text("def get_user(uid: int):\n    return {'id': uid}\n", encoding="utf-8")
    (repo / "frontend/pages/Users.tsx").write_text("export function Users() { return <div>Users</div>; }\n", encoding="utf-8")
    (repo / "tests/test_users.py").write_text("def test_users():\n    assert 1 == 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "c1"], cwd=repo, check=True, capture_output=True)

    (repo / "backend/api/users.py").write_text(
        "def get_user(uid: int, active_only: bool = True):\n    return {'id': uid, 'active': active_only}\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "c2"], cwd=repo, check=True, capture_output=True)

    # 2. Clean post-commit worktree auto-falls back to HEAD~1..HEAD (zero empty-shard waste!)
    r_clean = turbo_batch.run_inline_review_shards(repo, max_kb=26, shards=3)
    assert r_clean["ok"] is True
    assert r_clean["effective_base"] == "HEAD~1..HEAD"
    assert r_clean["fallback_reason"] == "clean_worktree_used_last_commit"
    assert r_clean["total_changed_files"] == 1
    assert "active_only" in r_clean["shards"][0]["prompt_bundle"]

    # 3. Directory target (--audit <dir>) auto-switches to audit source mode with numbered lines & <= 26 KB
    r_dir = turbo_batch.run_inline_review_shards(repo, files=["backend", "frontend"], max_kb=26, shards=3)
    assert r_dir["ok"] is True
    assert r_dir["effective_mode"] == "audit"
    assert r_dir["total_changed_files"] == 2
    assert "L1: def get_user" in r_dir["shards"][0]["prompt_bundle"]
    for s in r_dir["shards"]:
        assert s["bytes"] <= 26 * 1024

    # 4. Wave-1 Worker mode: strictly disjoint Owned Files, JSON dev_ast_patch protocol, overflow & oversized reporting
    (repo / "backend/api/huge.py").write_text("x = '0123456789abcdef'\n" * 1600, encoding="utf-8")
    (repo / "backend/api/mod_a.py").write_text("a = '1234567890'\n" * 120, encoding="utf-8")
    (repo / "backend/api/mod_b.py").write_text("b = '1234567890'\n" * 120, encoding="utf-8")
    (repo / "frontend/pages/PageA.tsx").write_text("export const A = '1234567890';\n" * 120, encoding="utf-8")
    ws = tmp_path / "ws241"
    r_wk = turbo_batch.run_inline_review_shards(
        repo,
        mode="worker",
        files=["backend", "frontend", "tests"],
        task_summary="Implement active_only filter across BE/FE/Tests",
        max_kb=10,
        shards=3,
        workspace_dir=str(ws),
    )
    assert r_wk["ok"] is True and r_wk["mode"] == "worker"
    assert len(r_wk["shards"]) >= 2
    seen_owned: set[str] = set()
    for s in r_wk["shards"]:
        assert s["bytes"] <= 10 * 1024
        assert "dev_ast_patch" in s["prompt_bundle"]
        assert "ZERO materialize_contrib" in s["prompt_bundle"]
        assert pathlib.Path(s["path"]).is_file()
        for f in s["owned_files"]:
            assert f not in seen_owned, f"Duplicate ownership for {f}"
            seen_owned.add(f)
    assert any(o["path"] == "backend/api/huge.py" for o in r_wk["oversized_files"])
    assert "backend/api/huge.py" not in seen_owned

    # 5. Skill docs reflect Mode B worker inline micro-shards and clean-commit/audit guard
    sw_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    tpl_md = (DEVKIT_DIR / "skills/gemini-swarm/references/worker-prompt-template.md").read_text("utf-8")
    rev_md = (DEVKIT_DIR / "skills/gemini-review/SKILL.md").read_text("utf-8")
    assert 'mode="worker"' in sw_md and len(sw_md.encode("utf-8")) < 6500
    assert 'mode="worker"' in tpl_md and "dev_ast_patch" in tpl_md
    assert "EMPTY_REVIEW_BUNDLE" in rev_md and "HEAD~1..HEAD" in rev_md


def test_v244_geminishell_board_json_and_task_tick_sync(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".agent" / "swarm").mkdir(parents=True)
    ws = tmp_path / "ws244"

    # 1. update_swarm_board emits GeminiShell-compliant board.json + ## Wave X — ... heading
    dev_turbo_v2.update_swarm_board(
        "init", workspace_dir=str(ws), repo_dir=str(repo),
        goal="GeminiShell Board Contract", wave="Wave 3 · Delta Code Review", now_epoch=100.0,
    )
    dev_turbo_v2.update_swarm_board(
        "upsert", workspace_dir=str(ws), repo_dir=str(repo),
        wave="Wave 3 · Delta Code Review", agent="@worker-preview", role="worker", state="done",
        note="bridge/server.py 补丁已合入，18/18 单测通过", now_epoch=110.0,
    )
    r_rev = dev_turbo_v2.update_swarm_board(
        "upsert", workspace_dir=str(ws), repo_dir=str(repo),
        wave="Wave 3 · Delta Code Review", agent="@reviewer", role="reviewer", state="running",
        note="Delta Code Reviewer 复核中", now_epoch=120.0,
    )
    assert r_rev["ok"] is True
    assert "## Wave 3 · Delta Code Review — GeminiShell Board Contract" in r_rev["sidebar_markdown"]
    repo_board_fp = repo / ".agent" / "swarm" / "board.json"
    assert repo_board_fp.is_file()
    payload = json.loads(repo_board_fp.read_text("utf-8"))
    assert payload["wave"] == "Wave 3 · Delta Code Review"
    assert all(c["state"] in ("todo", "doing", "done") for c in payload["checklist"])
    assert all(a["status"] in ("running", "done", "blocked", "queued") for a in payload["agents"])
    roles = {a["role"]: a for a in payload["agents"]}
    assert roles["@lead"]["status"] == "done"
    assert roles["@worker-preview"]["status"] == "done"
    assert roles["@reviewer"]["status"] == "running"
    assert "Delta Code Reviewer" in roles["@reviewer"]["detail"]

    # 2. Single-agent tick_task_file auto-syncs .agent/swarm/board.json
    single_repo = tmp_path / "single_repo"
    (single_repo / ".agent").mkdir(parents=True)
    task_md = single_repo / "artifacts" / "planner" / "task.md"
    task_md.parent.mkdir(parents=True)
    task_md.write_text(
        "## Phase 1 — Single-Agent Fix\n"
        "- [/] Step 1 Patch parser\n"
        "- [ ] Step 2 Run pytest\n",
        encoding="utf-8",
    )
    r_tick = dev_turbo_v2.tick_task_file(task_md, done_match="Step 1", active_match="Step 2")
    assert r_tick["ok"] is True and r_tick["updated_count"] == 2
    s_board_fp = single_repo / ".agent" / "swarm" / "board.json"
    assert s_board_fp.is_file()
    s_payload = json.loads(s_board_fp.read_text("utf-8"))
    assert s_payload["wave"] == "Phase 1 — Single-Agent Fix"
    assert [c["state"] for c in s_payload["checklist"]] == ["done", "doing"]
    assert s_payload["agents"][0]["role"] == "@lead" and s_payload["agents"][0]["status"] == "running"

    # 3. Both workspace & swarm skills carry the GeminiShell board contract
    ws_md = (DEVKIT_DIR / "skills/gemini-workspace/SKILL.md").read_text("utf-8")
    sw_md = (DEVKIT_DIR / "skills/gemini-swarm/SKILL.md").read_text("utf-8")
    assert ".agent/swarm/board.json" in ws_md and "Delta Code Reviewer" in ws_md
    assert ".agent/swarm/board.json" in sw_md and len(sw_md.encode("utf-8")) < 6500

