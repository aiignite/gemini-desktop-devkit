from __future__ import annotations

import json
import pathlib
import subprocess
import sys

DEVKIT_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(DEVKIT_DIR / "engine") not in sys.path:
    sys.path.insert(0, str(DEVKIT_DIR / "engine"))
if str(DEVKIT_DIR / "skills/gemini-workspace/scripts") not in sys.path:
    sys.path.insert(0, str(DEVKIT_DIR / "skills/gemini-workspace/scripts"))

import _ast_probes
import dev_turbo
import verify_seams_and_gates


def test_redteam_reference_single_ssot_in_gemini_review() -> None:
    review_ref = DEVKIT_DIR / "skills/gemini-review/references/redteam-6classes-and-format.md"
    assert review_ref.is_file()
    matches = list((DEVKIT_DIR / "skills").rglob("redteam-6classes-and-format.md"))
    assert matches == [review_ref], f"Expected single SSOT redteam reference, found: {matches}"


def test_debt_scanner_skips_markdown_and_docstrings(tmp_path: pathlib.Path) -> None:
    (tmp_path / "README.md").write_text(
        "Documenting `# shortcut: prose mention` and `// shortcut: no trigger`.\n",
        encoding="utf-8",
    )
    (tmp_path / "sample.py").write_text(
        '"""Docstring mentioning `# shortcut: not real debt`."""\n'
        "def run():\n"
        "    x = 1  # shortcut: linear scan up to 200 items, upgrade when count > 500\n"
        "    y = 2  # shortcut: temporary cache without eviction\n"
        "    return x + y\n",
        encoding="utf-8",
    )
    result = dev_turbo.scan_shortcut_debt(tmp_path)
    paths = [item["path"] for item in result["items"]]
    assert "README.md" not in paths
    assert result["count"] == 2
    assert result["missing_trigger_count"] == 1
    assert all(item["path"] == "sample.py" for item in result["items"])


def test_pack_repo_snapshot_bundle_md_mode(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    (repo / "app.py").write_text("print('hello')\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

    extra = tmp_path / "ast_probes.txt"
    extra.write_text("AST PROBES: PASS\n", encoding="utf-8")
    out_md = tmp_path / "audit_bundle.md"

    script = DEVKIT_DIR / "skills/gemini-workflow/scripts/pack_repo_snapshot.py"
    proc = subprocess.run(
        [
            sys.executable,
            str(script),
            "--repo",
            str(repo),
            "--extra-file",
            str(extra),
            "--out",
            str(out_md),
            "--no-cache",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    meta = json.loads(proc.stdout)
    assert meta["ok"] is True
    assert out_md.is_file()
    content = out_md.read_text("utf-8")
    assert "=== FILE: .snapshot_meta/ast_probes.txt ===" in content
    assert "AST PROBES: PASS" in content
    assert "=== FILE: app.py ===" in content
    assert "print('hello')" in content


def test_design_preflight_config_contracts_and_companions(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    (repo / "frontend/src/pages/demo").mkdir(parents=True)
    (repo / "backend/app/services").mkdir(parents=True)
    (repo / "frontend/src/pages/demo/DemoPage.tsx").write_text("export const DemoPage = () => null;\n", encoding="utf-8")
    (repo / "backend/app/services/workflow_helper.py").write_text("def step():\n    return True\n", encoding="utf-8")
    (repo / ".gemini-devkit.json").write_text(
        json.dumps(
            {
                "host_contract_cards": [
                    {
                        "id": "wf",
                        "title": "Workflow Host Rules",
                        "when_any_path_glob": ["*workflow*"],
                        "rules": ["SoD: distinct approvers required"],
                    }
                ],
                "companion_rules": [
                    {
                        "id": "page_manual",
                        "when_path_glob": "frontend/src/pages/**/*.tsx",
                        "required_companions": ["manuals/data/<key>.json"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    script = DEVKIT_DIR / "skills/gemini-plan/scripts/design_preflight.py"
    proc = subprocess.run(
        [
            sys.executable,
            str(script),
            "--repo",
            str(repo),
            "--files",
            "frontend/src/pages/demo/DemoPage.tsx",
            "backend/app/services/workflow_helper.py",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "## 5. Host Contract Cards" in proc.stdout
    assert "SoD: distinct approvers required" in proc.stdout
    assert "## 6. Mandatory Companion Checklists" in proc.stdout
    assert "manuals/data/<key>.json" in proc.stdout


def test_verify_seams_summary_gate_not_swallowed_and_config_gate(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "frontend/src/pages").mkdir(parents=True)
    (repo / "frontend/src/pages/NewPage.tsx").write_text("export const x = 1;\n", encoding="utf-8")
    (repo / "scripts/check_count_only.py").write_text(
        "import sys\nprint('Expected 12 items, found 11')\nsys.exit(1)\n",
        encoding="utf-8",
    )
    (repo / ".gemini-devkit.json").write_text(
        json.dumps(
            {
                "hooks": {
                    "gate_cmds": [
                        {
                            "name": "manuals_check",
                            "cmd": f"{sys.executable} -c \"import sys; print('missing manual json'); sys.exit(1)\"",
                            "when_prefix": ["frontend/src/pages/"],
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    violations, _pre, summary = verify_seams_and_gates.run_delta_repo_gates_and_routes(
        repo,
        ["frontend/src/pages/NewPage.tsx"],
        all_gates=True,
        cache=None,
    )
    assert any("[P0-BLOCKER][REPO_GATE:check_count_only.py]" in v for v in violations), violations
    assert any("[P0-BLOCKER][CONFIG_GATE:manuals_check]" in v for v in violations), violations
    assert summary["cfg:manuals_check"].startswith("FAIL")


def test_ast_probes_readonly_tool_1hop_db_write_and_seed_orphan(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    (repo / "backend/app/services/ai_tools").mkdir(parents=True)
    (repo / "backend/app/seeds").mkdir(parents=True)
    (repo / "backend/app/services/mutating_service.py").write_text(
        "async def do_hidden_write(db):\n    await db.commit()\n",
        encoding="utf-8",
    )
    (repo / "backend/app/services/ai_tools/sample_tool.py").write_text(
        "from app.services.mutating_service import do_hidden_write\n"
        "@register_tool(name='demo', writes_db=False)\n"
        "async def run_demo(db):\n"
        "    return await do_hidden_write(db)\n",
        encoding="utf-8",
    )
    (repo / "backend/app/seeds/seed_orphan_demo.py").write_text(
        "def seed_orphan_demo(db):\n    return 1\n",
        encoding="utf-8",
    )
    touched = [
        "backend/app/services/ai_tools/sample_tool.py",
        "backend/app/seeds/seed_orphan_demo.py",
    ]
    issues = _ast_probes.scan_python_ast_and_security(
        repo,
        touched,
        added=set(touched),
        use_cache=False,
    )
    assert any("[TOOL_READONLY_1HOP_DB_WRITE]" in i for i in issues), issues
    assert any("[SEED_ORPHAN_NO_CALLER]" in i for i in issues), issues


def test_pack_repo_snapshot_auto_3hop_includes_agents_and_2hop_callees(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    (repo / "AGENTS.md").write_text("# Repo Invariants\nNever bypass auth.\n", encoding="utf-8")
    (repo / "pkg/helper.py").write_text("def host_guard(x):\n    return x > 0\n", encoding="utf-8")
    (repo / "pkg/feature.py").write_text("from pkg.helper import host_guard\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)
    # Modify feature.py so --auto-3hop picks it up
    (repo / "pkg/feature.py").write_text(
        "from pkg.helper import host_guard\ndef entry(v):\n    return host_guard(v)\n",
        encoding="utf-8",
    )
    out_md = tmp_path / "review_pkg.md"
    script = DEVKIT_DIR / "skills/gemini-workflow/scripts/pack_repo_snapshot.py"
    subprocess.run(
        [
            sys.executable,
            str(script),
            "--repo",
            str(repo),
            "--auto-3hop",
            "--out",
            str(out_md),
            "--no-cache",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    content = out_md.read_text("utf-8")
    assert "=== FILE: AGENTS.md ===" in content
    assert "Never bypass auth." in content
    assert "=== FILE: .snapshot_meta/callee_bodies_2hop.md ===" in content
    assert "def host_guard(x):" in content


def test_gemini_plan_renamed_and_no_stale_gemini_design_in_skills() -> None:
    assert (DEVKIT_DIR / "skills/gemini-plan/SKILL.md").is_file()
    assert not (DEVKIT_DIR / "skills/gemini-design").exists()
    for skill_md in (DEVKIT_DIR / "skills").glob("*/SKILL.md"):
        content = skill_md.read_text("utf-8")
        assert "gemini-design" not in content, f"Stale gemini-design ref in {skill_md}"


def test_md_to_canvas_html_inlines_local_images_as_base64(tmp_path: pathlib.Path) -> None:
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir()
    # Minimal 1x1 transparent PNG bytes
    tiny_png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
        b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    (assets_dir / "arch.png").write_bytes(tiny_png)
    md_file = tmp_path / "blueprint.md"
    md_file.write_text("# Blueprint\n\n![系统架构全景图](assets/arch.png)\n", encoding="utf-8")
    out_html = tmp_path / "preview.html"

    script = DEVKIT_DIR / "skills/gemini-workspace/scripts/md_to_canvas_html.py"
    subprocess.run([sys.executable, str(script), str(md_file), "--out", str(out_html)], check=True)
    html_out = out_html.read_text("utf-8")
    assert '<img src="data:image/png;base64,' in html_out
    assert "<figcaption>系统架构全景图</figcaption>" in html_out


def test_workflow_runner_save_list_plan_auto_swarm_and_run_stage(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    helper_src = tmp_path / "check_custom.py"
    helper_src.write_text("print('CUSTOM_HELPER_OK')\n", encoding="utf-8")

    runner = DEVKIT_DIR / "skills/gemini-workflow/scripts/workflow_runner.py"
    # 1. Save workflow + reusable companion script
    save_proc = subprocess.run(
        [
            sys.executable,
            str(runner),
            "save",
            "--repo",
            str(repo),
            "--name",
            "demo-flow",
            "--description",
            "Reusable demo flow",
            "--script-file",
            str(helper_src),
            "--stage",
            f"Verify|{sys.executable} .agent/workflows/scripts/check_custom.py|{sys.executable} -c \"print('GATE_OK')\"",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    save_res = json.loads(save_proc.stdout)
    assert save_res["ok"] is True
    assert (repo / ".agent/workflows/demo-flow.md").is_file()
    assert (repo / ".agent/workflows/scripts/check_custom.py").is_file()

    # 2. List workflows & stored scripts
    list_proc = subprocess.run([sys.executable, str(runner), "list", "--repo", str(repo)], capture_output=True, text=True, check=True)
    list_res = json.loads(list_proc.stdout)
    assert any(w["name"] == "demo-flow" for w in list_res["workflows"])
    assert ".agent/workflows/scripts/check_custom.py" in list_res["scripts"]

    # 3. Plan auto_swarm: small single-module stays on gemini-code; multi-volume escalates to gemini-swarm
    plan_small = json.loads(
        subprocess.run(
            [sys.executable, str(runner), "plan", "--repo", str(repo), "--name", "demo-flow", "--files", "backend/app/a.py", "backend/app/b.py"],
            capture_output=True, text=True, check=True,
        ).stdout
    )
    assert plan_small["invoke_swarm"] is False
    assert plan_small["recommended_execution_skill"] == "gemini-code"

    plan_big = json.loads(
        subprocess.run(
            [sys.executable, str(runner), "plan", "--repo", str(repo), "--name", "demo-flow", "--volumes", "2"],
            capture_output=True, text=True, check=True,
        ).stdout
    )
    assert plan_big["invoke_swarm"] is True
    assert plan_big["recommended_execution_skill"] == "gemini-swarm"

    # 4. Run stage executes stored script & gate offline
    run_res = json.loads(
        subprocess.run(
            [sys.executable, str(runner), "run-stage", "--repo", str(repo), "--name", "demo-flow", "--stage", "1"],
            capture_output=True, text=True, check=True,
        ).stdout
    )
    assert run_res["ok"] is True
    assert "CUSTOM_HELPER_OK" in run_res["steps"][0]["stdout"]
    assert "GATE_OK" in run_res["steps"][1]["stdout"]


def test_pack_slices_resolves_python_and_ts_symbols_in_one_turn(tmp_path: pathlib.Path) -> None:
    (tmp_path / "svc.py").write_text(
        "class SyncEngine:\n"
        "    async def sync_turn(self, turn_id: str) -> bool:\n"
        "        val = turn_id.strip()\n"
        "        return bool(val)\n\n"
        "def standalone_helper(x: int) -> int:\n"
        "    return x + 1\n",
        encoding="utf-8",
    )
    (tmp_path / "ui.ts").write_text(
        "export function applySettings(flag: boolean): string {\n"
        "  const label = flag ? 'on' : 'off';\n"
        "  return label;\n"
        "}\n",
        encoding="utf-8",
    )
    packed = dev_turbo.pack_slices(
        tmp_path,
        slices=["svc.py:sync_turn,standalone_helper", "ui.ts:applySettings"],
    )
    assert "symbol `sync_turn`" in packed
    assert "async def sync_turn(self, turn_id: str) -> bool:" in packed
    assert "symbol `standalone_helper`" in packed
    assert "return x + 1" in packed
    assert "symbol `applySettings`" in packed
    assert "const label = flag ? 'on' : 'off';" in packed


def test_mcp_tool_descriptions_never_contain_mid_sentence_period_truncation() -> None:
    import re as _re

    for rel in ("engine/dev_turbo_mcp.py", "mcp-servers/ops-bridge/ops_bridge_mcp.py"):
        txt = (DEVKIT_DIR / rel).read_text("utf-8")
        descs = _re.findall(r"@mcp\.tool\(\s*description=([\s\S]*?),\s*annotations=", txt)
        assert descs, f"No @mcp.tool descriptions found in {rel}"
        for raw in descs:
            merged = "".join(_re.findall(r'"([^"]*)"', raw))
            assert "." not in merged[:-1], (
                f"Mid-sentence period in {rel} tool description causes Gemini.app deferred-tool truncation: {merged!r}"
            )

