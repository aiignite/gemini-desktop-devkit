from __future__ import annotations

import pathlib
import sqlite3
import sys

DEVKIT_DIR = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DEVKIT_DIR / "installer"))

import mcp_renderer  # noqa: E402


def _make_mock_store(path: pathlib.Path, rows: list[tuple[int, int, str, str, str]]) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE ZPERSISTENTCUSTOMLOCALMCPSERVER "
        "(Z_PK INTEGER PRIMARY KEY, ZISBUNDLED INTEGER, ZID TEXT, ZNAME TEXT, ZCOMMAND TEXT)"
    )
    conn.executemany(
        "INSERT INTO ZPERSISTENTCUSTOMLOCALMCPSERVER (Z_PK, ZISBUNDLED, ZID, ZNAME, ZCOMMAND) VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()


def _mock_env_report() -> dict:
    return {
        "cua_driver": {"binary": "/usr/local/bin/cua-driver"},
        "tools": {
            "python_with_mcp": "/usr/bin/python3",
            "node_lts": "/opt/homebrew/opt/node@22/bin/node",
            "node_lts_dir": "/opt/homebrew/opt/node@22/bin",
            "agy_fast_entry": "/Users/demo/.gemini/mcp/agy-fast/dist/mcp-server.mjs",
            "ast_grep_bin": "/Users/demo/.local/bin/ast-grep",
            "ast_grep_mcp_py": "/Users/demo/ast-grep-mcp/.venv/bin/python",
            "ast_grep_mcp_entry": "/Users/demo/ast-grep-mcp/main.py",
            "aidrivenote_bin": "/Users/demo/.local/bin/aidrivenote-mcp",
            "playwright_mcp_entry": "/Users/demo/repo/frontend/node_modules/playwright-core/lib/entry/mcp.js",
        },
    }


def test_render_masks_secrets_and_computes_idempotent_diff(tmp_path: pathlib.Path) -> None:
    repo = tmp_path / "sample-repo"
    repo.mkdir()
    rendered = mcp_renderer.render_mcp_catalog(
        DEVKIT_DIR / "config" / "mcp-catalog.template.json",
        DEVKIT_DIR,
        repo,
        _mock_env_report(),
        include_optional=["aidrivenote"],
        environ={
            "AIDRIVENOTE_BASE_URL": "https://notes.example.com/api/v1",
            "AIDRIVENOTE_API_TOKEN": "adn_super_secret_token_999",
        },
    )
    names = [s["name"] for s in rendered["servers"]]
    assert names == ["dev-turbo", "ops-bridge", "agy-fast", "ast-grep", "cua-driver", "aidrivenote"]
    dt_srv = next(s for s in rendered["servers"] if s["name"] == "dev-turbo")
    assert "DEVKIT_PYTHON=/usr/bin/python3" in dt_srv["command"]
    ob_srv = next(s for s in rendered["servers"] if s["name"] == "ops-bridge")
    assert "run_ops_bridge_mcp.sh" in ob_srv["command"]

    rendered_pw = mcp_renderer.render_mcp_catalog(
        DEVKIT_DIR / "config" / "mcp-catalog.template.json",
        DEVKIT_DIR,
        repo,
        _mock_env_report(),
        include_optional=["playwright"],
    )
    pw_srv = next(s for s in rendered_pw["servers"] if s["name"] == "playwright")
    assert "--headless --isolated" in pw_srv["command"]
    adn = next(s for s in rendered["servers"] if s["name"] == "aidrivenote")
    assert "adn_super_secret_token_999" in adn["command"]
    assert "adn_super_secret_token_999" not in adn["command_masked"]
    assert "***REDACTED***" in adn["command_masked"]

    # Create mock Gemini.app SQLite store with bundled + existing entries
    store = tmp_path / "custom-local-mcp-servers.store"
    dev_turbo_cmd = next(s["command"] for s in rendered["servers"] if s["name"] == "dev-turbo")
    _make_mock_store(
        store,
        [
            (1, 1, "git", "Git", "git_mcp_server"),
            (2, 0, "dev-turbo-1", "dev-turbo", dev_turbo_cmd),
            (3, 0, "cua-drive-1", "cua-drive", "/old/path/cua-driver mcp"),
        ],
    )
    existing = mcp_renderer.read_existing_gemini_mcps(store)
    assert len(existing) == 2  # bundled 'Git' excluded

    plan = {p["name"]: p for p in mcp_renderer.compute_mcp_diff(rendered, existing)}
    assert plan["dev-turbo"]["action"] == "SKIP_EXISTS"
    assert plan["cua-driver"]["action"] == "UPDATE_NEEDED"
    assert plan["agy-fast"]["action"] == "ADD"
    assert plan["ast-grep"]["action"] == "ADD"
    assert plan["aidrivenote"]["action"] == "ADD"

    # Artifact writer must never persist plaintext token
    mcp_renderer.write_mcp_artifacts(rendered, list(plan.values()), tmp_path / "dist")
    preview = (tmp_path / "dist" / "mcp-preview.md").read_text("utf-8")
    resolved_json = (tmp_path / "dist" / "mcp-resolved.json").read_text("utf-8")
    assert "adn_super_secret_token_999" not in preview
    assert "adn_super_secret_token_999" not in resolved_json

    # Manual setup guide must render copy-paste blocks without leaking plaintext secrets
    guide = mcp_renderer.write_manual_setup_guide(
        rendered,
        list(plan.values()),
        {"skills": [{"name": "gemini-workspace", "zip_path": "/tmp/gemini-workspace.zip", "skill_md": "/tmp/SKILL.md"}]},
        tmp_path / "dist",
    )
    guide_text = guide.read_text("utf-8")
    assert "添加自定义应用" in guide_text
    assert "本地 MCP" in guide_text
    assert "上传 skill" in guide_text
    assert "adn_super_secret_token_999" not in guide_text
    assert "***REDACTED***" in guide_text


def test_v242_bundled_mcp_servers_layout_detection_and_docs(monkeypatch) -> None:
    import os
    import env_detector

    monkeypatch.delenv("AGY_FAST_ENTRY", raising=False)
    monkeypatch.delenv("AST_GREP_MCP_ENTRY", raising=False)

    # All 3 bundled MCP launchers and payloads must exist inside devkit
    required_files = [
        DEVKIT_DIR / "engine" / "dev_turbo_mcp.py",
        DEVKIT_DIR / "engine" / "run_dev_turbo_mcp.sh",
        DEVKIT_DIR / "mcp-servers" / "README.md",
        DEVKIT_DIR / "mcp-servers" / "dev-turbo" / "run_dev_turbo_mcp.sh",
        DEVKIT_DIR / "mcp-servers" / "agy-fast" / "dist" / "mcp-server.mjs",
        DEVKIT_DIR / "mcp-servers" / "agy-fast" / "LICENSE",
        DEVKIT_DIR / "mcp-servers" / "agy-fast" / "run_agy_fast_mcp.sh",
        DEVKIT_DIR / "mcp-servers" / "ast-grep-mcp" / "main.py",
        DEVKIT_DIR / "mcp-servers" / "ast-grep-mcp" / "LICENSE",
        DEVKIT_DIR / "mcp-servers" / "ast-grep-mcp" / "run_ast_grep_mcp.sh",
    ]
    for fp in required_files:
        assert fp.is_file(), f"Missing bundled MCP asset: {fp}"
    for sh in (
        DEVKIT_DIR / "engine" / "run_dev_turbo_mcp.sh",
        DEVKIT_DIR / "mcp-servers" / "dev-turbo" / "run_dev_turbo_mcp.sh",
        DEVKIT_DIR / "mcp-servers" / "agy-fast" / "run_agy_fast_mcp.sh",
        DEVKIT_DIR / "mcp-servers" / "ast-grep-mcp" / "run_ast_grep_mcp.sh",
    ):
        assert os.access(sh, os.X_OK), f"Bundled MCP launcher not executable: {sh}"

    # env_detector automatically prefers bundled mcp-servers/ entries
    agy_entry = env_detector._find_agy_fast_entry(DEVKIT_DIR)
    assert agy_entry == str((DEVKIT_DIR / "mcp-servers/agy-fast/dist/mcp-server.mjs").resolve())
    _, sg_entry = env_detector._find_ast_grep_mcp(DEVKIT_DIR)
    assert sg_entry == str((DEVKIT_DIR / "mcp-servers/ast-grep-mcp/main.py").resolve())

    # Docs document 18-tool dev-turbo + bundled agy-fast & ast-grep-mcp without stale 13/17 counts
    guide_md = (DEVKIT_DIR / "docs/mcp-configuration-guide.md").read_text("utf-8")
    readme_md = (DEVKIT_DIR / "README.md").read_text("utf-8")
    assert "18 工具" in guide_md and "内置 13 工具" not in guide_md
    assert "mcp-servers/agy-fast" in guide_md and "mcp-servers/ast-grep-mcp" in guide_md
    assert "mcp-servers/" in readme_md and "17 工具" not in readme_md

