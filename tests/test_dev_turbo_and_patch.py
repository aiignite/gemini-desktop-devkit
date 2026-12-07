from __future__ import annotations

import pathlib
import sys

DEVKIT_DIR = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DEVKIT_DIR / "engine"))

import dev_turbo  # noqa: E402
import patch_engine  # noqa: E402
import swarm_ctl  # noqa: E402


def _seed_sample_repo(repo: pathlib.Path) -> None:
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "math_ops.py").write_text(
        "class Calculator:\n    def add(self, a: int, b: int) -> int:\n        return a + b\n",
        "utf-8",
    )
    (repo / "src" / "types.ts").write_text(
        "export interface OrderItem {\n  id: string;\n  qty: number;\n}\n",
        "utf-8",
    )
    sk = repo / ".claude" / "skills" / "demo-skill"
    sk.mkdir(parents=True)
    (sk / "SKILL.md").write_text("---\nname: demo-skill\ndescription: Demo local skill for math\n---\n\nSteps.\n", "utf-8")


def test_dev_turbo_map_ctx_pack_trace_and_verify(tmp_path: pathlib.Path) -> None:
    _seed_sample_repo(tmp_path)
    cfg = dev_turbo.load_devkit_config(tmp_path)

    repo_map = dev_turbo.build_repo_map(tmp_path, cfg)
    assert "src/" in repo_map
    assert "demo-skill" in repo_map

    ctx = dev_turbo.build_context_pack(tmp_path, keywords=["math"], target_files=["src/types.ts"])
    assert "class Calculator" in ctx
    assert "export interface OrderItem" in ctx
    assert "demo-skill" in ctx

    sliced = dev_turbo.pack_slices(tmp_path, slices=["src/math_ops.py:1-3"])
    assert "1: class Calculator:" in sliced

    traced = dev_turbo.trace_symbol(tmp_path, "OrderItem")
    assert "src/types.ts:1:" in traced

    ok_verify = dev_turbo.run_verify(tmp_path, files=["src/math_ops.py", "src/types.ts"])
    assert ok_verify["ok"] is True

    # Introduce forbidden TS `any` and broken relative import and confirm <5ms static guardrails catch both
    (tmp_path / "src" / "bad.ts").write_text(
        "import { Missing } from '../../nonexistent/mod';\nexport const x: any = 1;\n",
        "utf-8",
    )
    bad_verify = dev_turbo.run_verify(tmp_path, files=["src/bad.ts"])
    assert bad_verify["ok"] is False
    assert any("any" in msg for msg in bad_verify["issues"])
    assert any("BROKEN_RELATIVE_IMPORT" in msg for msg in bad_verify["issues"])


def test_patch_engine_ast_hunks_and_atomic_rollback(tmp_path: pathlib.Path) -> None:
    _seed_sample_repo(tmp_path)

    res = patch_engine.apply_ast_or_hunk_specs(
        tmp_path,
        [
            {
                "path": "src/math_ops.py",
                "ast_ops": [
                    {"op": "add_import", "new": "from __future__ import annotations"},
                    {
                        "op": "append_py_class_member",
                        "symbol": "Calculator",
                        "new": "    def mul(self, a: int, b: int) -> int:\n        return a * b",
                    },
                ],
            },
            {
                "path": "src/types.ts",
                "hunks": [{"old": "  qty: number;", "new": "  qty: number;\n  unitPrice: number;"}],
            },
        ],
    )
    assert res["ok"] is True
    assert "def mul(" in (tmp_path / "src" / "math_ops.py").read_text("utf-8")
    assert "unitPrice: number;" in (tmp_path / "src" / "types.ts").read_text("utf-8")

    # Syntax-breaking Python edit must fail atomically without modifying either file
    before_ts = (tmp_path / "src" / "types.ts").read_text("utf-8")
    bad = patch_engine.apply_ast_or_hunk_specs(
        tmp_path,
        [
            {"path": "src/types.ts", "hunks": [{"old": "unitPrice", "new": "price"}]},
            {"path": "src/math_ops.py", "content": "def broken(:\n"},
        ],
    )
    assert bad["ok"] is False
    assert (tmp_path / "src" / "types.ts").read_text("utf-8") == before_ts


def test_project_hooks_override_design_pack_and_verify(tmp_path: pathlib.Path) -> None:
    _seed_sample_repo(tmp_path)
    (tmp_path / ".gemini-devkit.json").write_text(
        '{"hooks": {"design_pack_cmd": "echo HOOK_DESIGN_PACK:{keywords}", "verify_cmd": "echo HOOK_VERIFY_OK:{files}"}}',
        "utf-8",
    )
    pack = dev_turbo.build_context_pack(tmp_path, keywords=["orders"])
    assert "HOOK_DESIGN_PACK:orders" in pack

    ver = dev_turbo.run_verify(tmp_path, files=["src/math_ops.py"])
    assert ver["ok"] is True
    assert ver["mode"] == "project_hook"
    assert "HOOK_VERIFY_OK:src/math_ops.py" in ver["output"]


def test_swarm_ctl_lifecycle_and_board_rendering(tmp_path: pathlib.Path, monkeypatch) -> None:
    _seed_sample_repo(tmp_path)
    ws = tmp_path / "gemini_ws"
    monkeypatch.setenv("GEMINI_WORKSPACE_DIR", str(ws))
    board = tmp_path / "swarm_board"

    assert swarm_ctl.main(["init", "--board", str(board), "--repo", str(tmp_path), "--title", "UnitTest Swarm"]) == 0
    assert swarm_ctl.main(["register", "--board", str(board), "--name", "@be", "--owned", "src/math_ops.py", "--ac", "add sub"]) == 0
    assert swarm_ctl.main(["inspect-contracts", "--board", str(board), "--files", "src/math_ops.py"]) == 0
    assert (board / "CONTRACTS.md").is_file()
    assert (ws / "artifacts" / "swarm" / "BOARD.md").is_file()
    assert swarm_ctl.main(["close", "--board", str(board), "--summary", "done"]) == 0

    # Offline `swarm_ctl.py dispatch` parity check (stages worker bundle cleanly when no API key set)
    spec_file = tmp_path / "workers.json"
    spec_file.write_text(
        '[{"name": "@be", "owned_files": ["src/math_ops.py"], "slices": ["src/math_ops.py:1-3"], "instructions": "noop"}]',
        "utf-8",
    )
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("DEVKIT_SWARM_API_KEY", raising=False)
    monkeypatch.delenv("PLM_SWARM_API_KEY", raising=False)
    assert swarm_ctl.main(["dispatch", "--repo", str(tmp_path), "--spec-json", str(spec_file)]) == 0
    assert (tmp_path / ".tmp_agent" / "swarm_bundles" / "_be.md").is_file()
