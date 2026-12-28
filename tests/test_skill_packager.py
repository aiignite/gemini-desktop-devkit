from __future__ import annotations

import json
import pathlib
import sys
import zipfile

DEVKIT_DIR = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DEVKIT_DIR / "installer"))

import gemini_devkit_setup  # noqa: E402
import mcp_renderer  # noqa: E402
import skill_packager  # noqa: E402


def test_all_nine_universal_skills_validate_and_package(tmp_path: pathlib.Path) -> None:
    manifest = skill_packager.package_skills(DEVKIT_DIR / "skills", tmp_path / "dist_skills")
    assert manifest["ok"] is True, manifest["errors"]
    assert manifest["count"] == 9
    expected = {
        "gemini-workspace",
        "gemini-plan",
        "gemini-code",
        "gemini-swarm",
        "gemini-workflow",
        "gemini-review",
        "gemini-frontend",
        "gemini-multimodal",
        "gemini-research",
    }
    assert {s["name"] for s in manifest["skills"]} == expected

    expected_multifile = {
        "gemini-workspace": [
            "gemini-workspace/scripts/verify_seams_and_gates.py",
            "gemini-workspace/scripts/_ast_probes.py",
            "gemini-workspace/scripts/_cache_store.py",
            "gemini-workspace/scripts/md_to_canvas_html.py",
        ],
        "gemini-plan": [
            "gemini-plan/scripts/design_preflight.py",
            "gemini-plan/scripts/freeze_signatures.py",
            "gemini-plan/references/blueprint-9section-spec.md",
            "gemini-plan/references/host-agent-and-3d-rules.md",
        ],
        "gemini-code": ["gemini-code/references/trust-boundary-and-host-io.md"],
        "gemini-swarm": ["gemini-swarm/references/worker-prompt-template.md"],
        "gemini-review": [
            "gemini-review/scripts/build_3hop_review_pack.py",
            "gemini-review/scripts/pack_inline_review_shards.py",
            "gemini-review/references/redteam-6classes-and-format.md",
        ],
        "gemini-workflow": [
            "gemini-workflow/scripts/pack_repo_snapshot.py",
            "gemini-workflow/scripts/workflow_runner.py",
            "gemini-workflow/references/workflow-file-schema.md",
        ],
    }

    for ent in manifest["skills"]:
        zpath = pathlib.Path(ent["zip_path"])
        assert zpath.is_file()
        with zipfile.ZipFile(zpath) as zf:
            names = zf.namelist()
            assert f"{ent['name']}/SKILL.md" in names
            assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)
            for req in expected_multifile.get(ent["name"], []):
                assert req in names, f"Missing {req} in {ent['name']}.zip"

    assert (tmp_path / "dist_skills" / "manifest.json").is_file()
    assert (tmp_path / "dist_skills" / "bootstrap_prompt.md").is_file()


def test_frontmatter_parser_accepts_multiline_scalars_and_lists(tmp_path: pathlib.Path) -> None:
    d = tmp_path / "multiline-skill"
    d.mkdir()
    (d / "SKILL.md").write_text(
        "---\n"
        "name: multiline-skill\n"
        "description: >\n"
        "  First folded sentence\n"
        "  second folded sentence.\n"
        "allowed-tools:\n"
        "  - client\n"
        "  - default_api\n"
        "---\n\n"
        "# Instructions\nRun step 1.\n",
        "utf-8",
    )
    res = skill_packager.validate_skill_dir(d)
    assert res.ok, res.errors
    assert res.description == "First folded sentence second folded sentence."


def test_init_config_and_sync_local_skills_cli(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "sample_monorepo"
    (repo / "backend").mkdir(parents=True)
    (repo / "frontend").mkdir(parents=True)
    (repo / "backend" / "requirements.txt").write_text("fastapi==0.115.0\n", "utf-8")
    (repo / "frontend" / "package.json").write_text('{"name": "fe"}', "utf-8")
    (repo / "frontend" / "tsconfig.json").write_text("{}", "utf-8")

    rc_init = gemini_devkit_setup.main(["init-config", "--repo", str(repo)])
    assert rc_init == 0
    cfg_file = repo / ".gemini-devkit.json"
    wf_file = repo / ".agent" / "workflows" / "devkit-delivery-loop.md"
    assert cfg_file.is_file()
    assert wf_file.is_file()
    cfg_data = json.loads(cfg_file.read_text("utf-8"))
    assert cfg_data["guardrails"]["check_doc_code_paths"] is True
    assert "cd frontend && npx tsc --noEmit" in cfg_data["verify_lanes"]["tsc"]

    # Sync subset of skills, then verify idempotent skip without --force
    rc_sync = gemini_devkit_setup.main(
        ["sync-local-skills", "--repo", str(repo), "--only", "gemini-plan,gemini-review"]
    )
    assert rc_sync == 0
    assert (repo / ".claude" / "skills" / "gemini-plan" / "SKILL.md").is_file()
    assert (repo / ".claude" / "skills" / "gemini-review" / "SKILL.md").is_file()


def test_skill_validator_rejects_invalid_skills(tmp_path: pathlib.Path) -> None:
    # 1. Missing SKILL.md
    d1 = tmp_path / "missing-md"
    d1.mkdir()
    r1 = skill_packager.validate_skill_dir(d1)
    assert not r1.ok
    assert any("not found" in e for e in r1.errors)

    # 2. Folder mismatch + non-kebab name
    d2 = tmp_path / "bad-folder"
    d2.mkdir()
    (d2 / "SKILL.md").write_text("---\nname: Bad_Name\ndescription: ok\n---\n\nBody text\n", "utf-8")
    r2 = skill_packager.validate_skill_dir(d2)
    assert not r2.ok
    assert any("kebab-case" in e for e in r2.errors)
    assert any("does not match" in e for e in r2.errors)

    # 3. Missing closing frontmatter delimiter
    d3 = tmp_path / "unclosed-fm"
    d3.mkdir()
    (d3 / "SKILL.md").write_text("---\nname: unclosed-fm\ndescription: hi\n", "utf-8")
    r3 = skill_packager.validate_skill_dir(d3)
    assert not r3.ok
    assert any("closing delimiter" in e for e in r3.errors)

    # 4. Empty body + overly long description
    d4 = tmp_path / "empty-body"
    d4.mkdir()
    (d4 / "SKILL.md").write_text(f"---\nname: empty-body\ndescription: {'x' * 520}\n---\n   \n", "utf-8")
    r4 = skill_packager.validate_skill_dir(d4)
    assert not r4.ok
    assert any("too long" in e for e in r4.errors)
    assert any("no instruction content" in e for e in r4.errors)


def test_bootstrap_prompt_and_manual_guide_document_dual_plane_in_place_skill_storage(tmp_path: pathlib.Path) -> None:
    manifest = skill_packager.package_skills(DEVKIT_DIR / "skills", tmp_path / "dist_skills")
    assert manifest["ok"] is True
    bp = (tmp_path / "dist_skills" / "bootstrap_prompt.md").read_text("utf-8")

    for required_clause in (
        "skill-creator",
        "skill-updater",
        "Never Pass Mac Paths",
        "skills/<name>/",
        "write_to_file",
        "materialize_contrib",
        "skills:save_skill",
        "skills:update_skill",
        "get_skill_resources",
        "`references/worker-prompt-template.md`",
        "`scripts/build_3hop_review_pack.py`",
    ):
        assert required_clause in bp, f"bootstrap_prompt.md missing `{required_clause}`"
    assert "register directory `" not in bp

    guide = mcp_renderer.write_manual_setup_guide(
        {"repo_dir": str(tmp_path)},
        [],
        manifest,
        tmp_path / "dist",
    )
    guide_txt = guide.read_text("utf-8")
    for guide_clause in (
        "skills:update_skill",
        "skills:save_skill",
        "SECURITY_BLOCKED",
        "已存在",
        "上传 skill",
    ):
        assert guide_clause in guide_txt, f"MANUAL_SETUP.md missing `{guide_clause}`"
