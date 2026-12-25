from __future__ import annotations

import pathlib
import sys

DEVKIT_ROOT = pathlib.Path(__file__).resolve().parents[1]
FILE_OPS_SCRIPTS = DEVKIT_ROOT / "skills/gemini-workspace/scripts"
if str(FILE_OPS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(FILE_OPS_SCRIPTS))

from _ast_probes import scan_python_ast_and_security, sort_violations_by_severity  # noqa: E402


def _write(repo: pathlib.Path, rel: str, content: str) -> str:
    fp = repo / rel
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(content, encoding="utf-8")
    return rel


def test_router_missing_rbac_full_file_on_touched_router(tmp_path: pathlib.Path) -> None:
    rel = _write(
        tmp_path,
        "backend/app/routers/change/material_impact.py",
        """from fastapi import APIRouter, Depends
router = APIRouter(prefix="/changes")

@router.get("/items")
async def list_items(current_user=Depends(get_current_user)):
    return []

@router.post("/items", dependencies=[Depends(require_permission("change", "write"))])
async def create_item(current_user=Depends(get_current_user)):
    return {"ok": True}
""",
    )
    # Even when diff_added_lines only touches line 6 (body), line 5 route must still be flagged
    issues = scan_python_ast_and_security(
        tmp_path,
        [rel],
        diff_added_lines={rel: {6}},
        use_cache=False,
    )
    assert any("[MISSING_REQUIRE_PERMISSION]" in i and "list_items" in i for i in issues)
    assert not any("create_item" in i for i in issues)

    # Exempt auth.py router must not produce false positives
    auth_rel = _write(
        tmp_path,
        "backend/app/routers/system/auth.py",
        """from fastapi import APIRouter, Depends
router = APIRouter(prefix="/auth")

@router.get("/me")
async def get_me(current_user=Depends(get_current_user)):
    return current_user
""",
    )
    auth_issues = scan_python_ast_and_security(tmp_path, [auth_rel], use_cache=False)
    assert not any("[MISSING_REQUIRE_PERMISSION]" in i for i in auth_issues)


def test_unbounded_upload_read_p0_blocker(tmp_path: pathlib.Path) -> None:
    bad_rel = _write(
        tmp_path,
        "backend/app/routers/change/dossier.py",
        """from fastapi import APIRouter, Depends, File, UploadFile
router = APIRouter(prefix="/changes")

@router.post("/upload", dependencies=[Depends(require_permission("change", "write"))])
async def upload_doc(file: UploadFile = File(...), current_user=Depends(get_current_user)):
    raw = await file.read()
    return len(raw)
""",
    )
    good_rel = _write(
        tmp_path,
        "backend/app/routers/change/dcr_form.py",
        """from fastapi import APIRouter, Depends, File, UploadFile
router = APIRouter(prefix="/changes")

@router.post("/parse", dependencies=[Depends(require_permission("change", "write"))])
async def parse_doc(file: UploadFile = File(...), current_user=Depends(get_current_user)):
    chunk = await file.read(65536)
    return len(chunk)
""",
    )
    bad_issues = sort_violations_by_severity(scan_python_ast_and_security(tmp_path, [bad_rel], use_cache=False))
    assert any("[P0-BLOCKER] [UNBOUNDED_UPLOAD_READ]" in i for i in bad_issues)

    good_issues = scan_python_ast_and_security(tmp_path, [good_rel], use_cache=False)
    assert not any("[UNBOUNDED_UPLOAD_READ]" in i for i in good_issues)


def test_sync_io_in_async_ignores_to_thread_helper(tmp_path: pathlib.Path) -> None:
    bad_rel = _write(
        tmp_path,
        "backend/app/services/change/dossier_bad.py",
        """import io, zipfile
from pathlib import Path

async def export_zip(path: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a.bin", path.read_bytes())
    return buf.getvalue()
""",
    )
    good_rel = _write(
        tmp_path,
        "backend/app/services/change/dossier_good.py",
        """import asyncio, io, zipfile
from pathlib import Path

async def export_zip(path: Path) -> bytes:
    def _build() -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("a.bin", path.read_bytes())
        return buf.getvalue()
    return await asyncio.to_thread(_build)
""",
    )
    bad_issues = scan_python_ast_and_security(tmp_path, [bad_rel], use_cache=False)
    assert any("[SYNC_IO_IN_ASYNC]" in i and "zipfile.ZipFile" in i for i in bad_issues)
    assert any("[SYNC_IO_IN_ASYNC]" in i and "read_bytes" in i for i in bad_issues)

    good_issues = scan_python_ast_and_security(tmp_path, [good_rel], use_cache=False)
    assert not any("[SYNC_IO_IN_ASYNC]" in i for i in good_issues)


def test_unused_filter_param_catches_dict_echo_only_and_allows_real_where(tmp_path: pathlib.Path) -> None:
    bad_rel = _write(
        tmp_path,
        "backend/app/modules/srm/module_api.py",
        """class SrmModuleAPI:
    @staticmethod
    async def get_open_po_qty_by_material(db, material_no: str, *, plant: str | None = None) -> dict:
        result = {"materialNo": material_no, "plantFilter": (plant or "").strip() or None, "plantScoped": False}
        rows = await db.scalars(select_all(material_no))
        return result
""",
    )
    good_rel = _write(
        tmp_path,
        "backend/app/modules/warehouse/module_api.py",
        """class WarehouseModuleAPI:
    @staticmethod
    async def get_stock_snapshot(db, material_no: str, *, plant: str | None = None, warehouse_type: str | None = None) -> dict:
        p = (plant or "").strip()
        q = base_query(material_no)
        if p:
            q = q.where(p)
        if warehouse_type:
            q = q.where(warehouse_type)
        return await db.scalars(q)
""",
    )
    bad_issues = scan_python_ast_and_security(tmp_path, [bad_rel], use_cache=False)
    assert any("[UNUSED_FILTER_PARAM]" in i and "`plant`" in i for i in bad_issues)

    good_issues = scan_python_ast_and_security(tmp_path, [good_rel], use_cache=False)
    assert not any("[UNUSED_FILTER_PARAM]" in i for i in good_issues)


def test_bytes_regex_unicode_escape_p0_blocker(tmp_path: pathlib.Path) -> None:
    bad_rel = _write(
        tmp_path,
        "backend/app/services/change/change_dcr_bad.py",
        r'''import re
def parse_bin(data: bytes):
    return re.findall(rb"(?:[\x20-\x7e\u4e00-\u9fff]\x00){3,}", data)
''',
    )
    good_rel = _write(
        tmp_path,
        "backend/app/services/change/change_dcr_good.py",
        r'''import re
def parse_bin(data: bytes, text: str):
    a = re.findall(rb"[\x20-\x7e]{3,}", data)
    b = re.findall(r"[\u4e00-\u9fff]+", text)
    return a, b
''',
    )
    bad_issues = sort_violations_by_severity(scan_python_ast_and_security(tmp_path, [bad_rel], use_cache=False))
    assert any("[P0-BLOCKER] [BYTES_REGEX_UNICODE_ESCAPE]" in i for i in bad_issues)

    good_issues = scan_python_ast_and_security(tmp_path, [good_rel], use_cache=False)
    assert not any("[BYTES_REGEX_UNICODE_ESCAPE]" in i for i in good_issues)


def test_pg_is_not_literal_p0_blocker(tmp_path: pathlib.Path) -> None:
    bad_rel = _write(
        tmp_path,
        "backend/app/modules/srm/module_api.py",
        """def query_po(col):
    return col.is_not("rejected")
""",
    )
    good_rel = _write(
        tmp_path,
        "backend/app/modules/srm/module_api_ok.py",
        """def query_po(col):
    a = col.is_distinct_from("rejected")
    b = col.is_not(None)
    c = col.is_not(True)
    return a, b, c
""",
    )
    bad_issues = sort_violations_by_severity(scan_python_ast_and_security(tmp_path, [bad_rel], use_cache=False))
    assert any("[P0-BLOCKER] [PG_IS_NOT_LITERAL]" in i for i in bad_issues)

    good_issues = scan_python_ast_and_security(tmp_path, [good_rel], use_cache=False)
    assert not any("[PG_IS_NOT_LITERAL]" in i for i in good_issues)


def test_unsafe_model_file_read_p0_blocker(tmp_path: pathlib.Path) -> None:
    bad_rel = _write(
        tmp_path,
        "backend/app/services/ai_tools/change_assist_bad.py",
        """from pathlib import Path
def parse_doc(doc):
    return Path(doc.file_path).read_bytes()
""",
    )
    good_guarded = _write(
        tmp_path,
        "backend/app/services/ai_tools/change_assist_good.py",
        """from pathlib import Path
def parse_doc(doc, root: Path):
    p = Path(doc.file_path).resolve()
    if not p.is_relative_to(root.resolve()):
        raise ValueError("outside root")
    return p.read_bytes()
""",
    )
    good_doc_mod = _write(
        tmp_path,
        "backend/app/services/document/storage_service.py",
        """from pathlib import Path
def load_raw(doc):
    return Path(doc.file_path).read_bytes()
""",
    )
    bad_issues = sort_violations_by_severity(scan_python_ast_and_security(tmp_path, [bad_rel], use_cache=False))
    assert any("[P0-BLOCKER] [UNSAFE_MODEL_FILE_READ]" in i for i in bad_issues)

    good_issues = scan_python_ast_and_security(tmp_path, [good_guarded, good_doc_mod], use_cache=False)
    assert not any("[UNSAFE_MODEL_FILE_READ]" in i for i in good_issues)


def test_ai_tool_schema_param_drift_p0_blocker(tmp_path: pathlib.Path) -> None:
    bad_rel = _write(
        tmp_path,
        "backend/app/services/ai_tools/change_assist_tools.py",
        """def _parse_dcr_excel_draft(db, document_id: str, change_id: str | None = None):
    return {"doc": document_id, "chg": change_id}

ToolRegistry.register(
    "parse_dcr_excel_draft",
    {"type": "object", "properties": {"document_id": {"type": "string"}}},
    _parse_dcr_excel_draft,
)
""",
    )
    good_rel = _write(
        tmp_path,
        "backend/app/services/ai_tools/change_assist_ok.py",
        """def _parse_dcr_ok(db, document_id: str, change_id: str | None = None):
    return {"doc": document_id, "chg": change_id}

def _parse_dcr_kwargs(db, **kwargs):
    return kwargs

ToolRegistry.register(
    "parse_dcr_ok",
    {"type": "object", "properties": {"document_id": {"type": "string"}, "change_id": {"type": "string"}}},
    _parse_dcr_ok,
)
ToolRegistry.register(
    "parse_dcr_kwargs",
    {"type": "object", "properties": {"document_id": {"type": "string"}}},
    _parse_dcr_kwargs,
)
""",
    )
    bad_issues = sort_violations_by_severity(scan_python_ast_and_security(tmp_path, [bad_rel], use_cache=False))
    assert any("[P0-BLOCKER] [AI_TOOL_SCHEMA_PARAM_DRIFT]" in i and "change_id" in i for i in bad_issues)

    good_issues = scan_python_ast_and_security(tmp_path, [good_rel], use_cache=False)
    assert not any("[AI_TOOL_SCHEMA_PARAM_DRIFT]" in i for i in good_issues)


def test_evaluate_only_gate_p0_blocker(tmp_path: pathlib.Path) -> None:
    gates_rel = _write(
        tmp_path,
        "backend/app/services/change/change_gates.py",
        """def _check_supplier_dr_signoff(chg):
    return bool(chg)

def _check_advisory_tip(chg):
    \"\"\"只做提示 warn only\"\"\"
    return True

def _check_dossier_complete(chg):
    return assert_dossier_complete(chg)

def evaluate_gates(chg):
    return [_check_supplier_dr_signoff(chg), _check_advisory_tip(chg), _check_dossier_complete(chg)]
""",
    )
    _write(
        tmp_path,
        "backend/app/services/change/change_service.py",
        """def close_change(chg):
    assert_dossier_complete(chg)
""",
    )
    issues = sort_violations_by_severity(scan_python_ast_and_security(tmp_path, [gates_rel], use_cache=False))
    assert any("[P0-BLOCKER] [EVALUATE_ONLY_GATE]" in i and "_check_supplier_dr_signoff" in i for i in issues)
    assert not any("_check_advisory_tip" in i for i in issues)
    assert not any("_check_dossier_complete" in i for i in issues)


def test_alembic_untracked_parent_and_revision_too_long_p0_blocker(tmp_path: pathlib.Path) -> None:
    import subprocess

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True, capture_output=True)

    base_rel = _write(
        tmp_path,
        "backend/alembic/versions/001_base.py",
        'revision = "rev_001"\ndown_revision = None\n',
    )
    subprocess.run(["git", "add", base_rel], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "base"], cwd=tmp_path, check=True, capture_output=True)

    # Untracked migration
    _write(
        tmp_path,
        "backend/alembic/versions/002_untracked.py",
        'revision = "eqp_ms_ver_wf_01"\ndown_revision = "rev_001"\n',
    )
    bad_child = _write(
        tmp_path,
        "backend/alembic/versions/003_bad_child.py",
        'revision = "chg_v3_revision_identifier_exceeds_32_chars"\ndown_revision = "eqp_ms_ver_wf_01"\n',
    )
    bad_issues = sort_violations_by_severity(scan_python_ast_and_security(tmp_path, [bad_child], use_cache=False))
    assert any("[P0-BLOCKER] [ALEMBIC_REVISION_TOO_LONG]" in i for i in bad_issues)
    assert any("[P0-BLOCKER] [ALEMBIC_UNTRACKED_PARENT]" in i and "eqp_ms_ver_wf_01" in i for i in bad_issues)

    # Good migration pointing to tracked parent with <=32 char rev
    good_child = _write(
        tmp_path,
        "backend/alembic/versions/004_good_child.py",
        'revision = "chg_v3_01"\ndown_revision = "rev_001"\n',
    )
    good_issues = scan_python_ast_and_security(tmp_path, [good_child], use_cache=False)
    assert not any("[ALEMBIC_REVISION_TOO_LONG]" in i for i in good_issues)
    assert not any("[ALEMBIC_UNTRACKED_PARENT]" in i for i in good_issues)


def test_unregistered_template_scene(tmp_path: pathlib.Path) -> None:
    svc_rel = _write(
        tmp_path,
        "backend/app/services/change/change_dcr_service.py",
        """def render_dcr(svc, db):
    scene = "change.dcr"
    return svc.render_by_scene(db, scene)
""",
    )
    bad_issues = scan_python_ast_and_security(tmp_path, [svc_rel], use_cache=False)
    assert any("[UNREGISTERED_TEMPLATE_SCENE]" in i and "change.dcr" in i for i in bad_issues)

    _write(
        tmp_path,
        "backend/app/seeds/template_seeds.py",
        'SCENES = ["change.dcr", "change.ecn"]\n',
    )
    good_issues = scan_python_ast_and_security(tmp_path, [svc_rel], use_cache=False)
    assert not any("[UNREGISTERED_TEMPLATE_SCENE]" in i for i in good_issues)


def test_decimal_non_finite(tmp_path: pathlib.Path) -> None:
    bad_rel = _write(
        tmp_path,
        "backend/app/services/change/import_bad.py",
        """from decimal import Decimal
def import_material_rows(raw_qty):
    return Decimal(str(raw_qty))
""",
    )
    good_rel = _write(
        tmp_path,
        "backend/app/services/change/import_good.py",
        """from decimal import Decimal
def import_material_rows(raw_qty):
    val = Decimal(str(raw_qty))
    if not val.is_finite():
        raise ValueError("non-finite")
    return val
""",
    )
    bad_issues = scan_python_ast_and_security(tmp_path, [bad_rel], use_cache=False)
    assert any("[DECIMAL_NON_FINITE]" in i for i in bad_issues)

    good_issues = scan_python_ast_and_security(tmp_path, [good_rel], use_cache=False)
    assert not any("[DECIMAL_NON_FINITE]" in i for i in good_issues)


def test_fe_browser_dialog_forbidden(tmp_path: pathlib.Path) -> None:
    from verify_seams_and_gates import scan_shell_lines_and_frontend

    bad_rel = _write(
        tmp_path,
        "frontend/src/utils/deleteGuard.ts",
        'export function confirmDel() { return window.prompt("Type DELETE"); }\n',
    )
    good_rel = _write(
        tmp_path,
        "frontend/src/utils/deleteModal.ts",
        'export function confirmDel(openModal: () => void) { openModal(); }\n',
    )
    bad_issues = scan_shell_lines_and_frontend(tmp_path, [bad_rel], set())
    assert any("[FE_BROWSER_DIALOG_FORBIDDEN]" in i and "window.prompt" in i for i in bad_issues)

    good_issues = scan_shell_lines_and_frontend(tmp_path, [good_rel], set())
    assert not any("[FE_BROWSER_DIALOG_FORBIDDEN]" in i for i in good_issues)


def test_sqlite_partial_index_and_vitest_appcontext_probes(tmp_path: pathlib.Path) -> None:
    from verify_seams_and_gates import scan_shell_lines_and_frontend

    bad_model = _write(
        tmp_path,
        "backend/app/models/document/sample_doc.py",
        """from sqlalchemy import Index, text
class SampleFolder:
    __table_args__ = (
        Index("uq_sample_root", "module_id", unique=True, postgresql_where=text("is_deleted = false")),
        Index("uq_sample_ok", "code", unique=True, postgresql_where=text("is_deleted = false"), sqlite_where=text("is_deleted = 0")),
    )
""",
    )
    py_issues = scan_python_ast_and_security(tmp_path, [bad_model], use_cache=False)
    assert any("[SQLITE_PARTIAL_INDEX_MISSING_WHERE]" in i and "uq_sample_root" in i for i in py_issues)
    assert not any("uq_sample_ok" in i for i in py_issues)

    bad_fe_test = _write(
        tmp_path,
        "frontend/src/test/sample-charter.test.tsx",
        """import { vi } from 'vitest';
vi.mock('../contexts/AppContext', () => ({
  useApp: () => ({ theme: 'light' }),
}));
""",
    )
    good_fe_test = _write(
        tmp_path,
        "frontend/src/test/sample-charter-ok.test.tsx",
        """import { vi } from 'vitest';
vi.mock('../contexts/AppContext', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, useApp: () => ({ theme: 'light' }) };
});
""",
    )
    fe_issues = scan_shell_lines_and_frontend(tmp_path, [bad_fe_test, good_fe_test], {bad_fe_test, good_fe_test})
    assert any("[VITEST_APPCONTEXT_MISSING_IMPORT_ORIGINAL]" in i and "sample-charter.test.tsx" in i for i in fe_issues)
    assert not any("sample-charter-ok.test.tsx" in i for i in fe_issues)


def test_design_preflight_auto_discovers_local_skills_and_spec_index(tmp_path: pathlib.Path) -> None:
    import subprocess
    preflight_script = DEVKIT_ROOT / "skills/gemini-plan/scripts/design_preflight.py"
    _write(tmp_path, "backend/app/routers/project/sample_router.py", "router = None\n")
    _write(
        tmp_path,
        ".claude/skills/plm-document-integration/SKILL.md",
        "---\nname: plm-document-integration\ndescription: UFMS document archive integration rules.\n---\n# Body\n",
    )
    _write(
        tmp_path,
        "docs/spec-design-index.md",
        "# Index\n| [design/vmodel-release-archive-platform.md](./design/vmodel-release-archive-platform.md) | UFMS document release archive | ready |\n",
    )
    res = subprocess.run(
        [
            sys.executable,
            str(preflight_script),
            "--repo",
            str(tmp_path),
            "--files",
            "backend/app/routers/project/sample_router.py",
            "--keywords",
            "document",
            "archive",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Matched Repo-Local SSOT Skills" in res.stdout
    assert ".claude/skills/plm-document-integration/SKILL.md" in res.stdout
    assert "vmodel-release-archive-platform.md" in res.stdout


def test_verify_seams_alembic_untracked_parent_not_suppressed_by_touched_set(tmp_path: pathlib.Path) -> None:
    import subprocess
    from verify_seams_and_gates import check_orm_alembic_and_ssot

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True, capture_output=True)

    base_rel = _write(tmp_path, "backend/alembic/versions/001_base.py", 'revision = "rev_001"\ndown_revision = None\n')
    subprocess.run(["git", "add", base_rel], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "base"], cwd=tmp_path, check=True, capture_output=True)

    untracked_parent = _write(
        tmp_path,
        "backend/alembic/versions/002_untracked.py",
        'revision = "mat_ext_attr_v4_idx01"\ndown_revision = "rev_001"\n',
    )
    child_mig = _write(
        tmp_path,
        "backend/alembic/versions/003_child.py",
        'revision = "pdd_tessy_v3_01"\ndown_revision = "mat_ext_attr_v4_idx01"\n',
    )
    # In working-tree mode both untracked files appear in `touched`; must NOT suppress ALEMBIC_UNTRACKED_PARENT
    issues = check_orm_alembic_and_ssot(tmp_path, [untracked_parent, child_mig], {untracked_parent, child_mig}, "")
    assert any("[ALEMBIC_UNTRACKED_PARENT]" in i and "mat_ext_attr_v4_idx01" in i for i in issues), issues


def test_ai_tool_missing_metadata_catches_inconsistent_category_or_risk_tier(tmp_path: pathlib.Path) -> None:
    bad_rel = _write(
        tmp_path,
        "backend/app/services/ai_tools/tessy_tools_bad.py",
        """def _fn_a(db): return {}
def _fn_b(db): return {}

ToolRegistry.register(
    "tool_a",
    {"type": "object", "properties": {}},
    _fn_a,
    category="product_dev",
    risk_tier="L0_READ",
)
ToolRegistry.register(
    "tool_b",
    {"type": "object", "properties": {}},
    _fn_b,
)
""",
    )
    good_rel = _write(
        tmp_path,
        "backend/app/services/ai_tools/tessy_tools_ok.py",
        """def _fn_a(db): return {}
def _fn_b(db): return {}

ToolRegistry.register(
    "tool_a",
    {"type": "object", "properties": {}},
    _fn_a,
    category="product_dev",
    risk_tier="L0_READ",
)
ToolRegistry.register(
    "tool_b",
    {"type": "object", "properties": {}},
    _fn_b,
    category="product_dev",
    risk_tier="L2_WRITE",
)
""",
    )
    bad_issues = sort_violations_by_severity(scan_python_ast_and_security(tmp_path, [bad_rel], use_cache=False))
    assert any("[P0-BLOCKER] [AI_TOOL_MISSING_METADATA]" in i and "tool_b" in i and "category" in i and "risk_tier" in i for i in bad_issues), bad_issues

    good_issues = scan_python_ast_and_security(tmp_path, [good_rel], use_cache=False)
    assert not any("[AI_TOOL_MISSING_METADATA]" in i for i in good_issues), good_issues


def test_dead_agent_helper_no_caller_catches_unwired_edge_functions(tmp_path: pathlib.Path) -> None:
    edge_rel = _write(
        tmp_path,
        "tessy_agent/plm_tessy_agent/dialect_compiler.py",
        """def build_v6_flags(version: str) -> list[str]:
    return ["--v6"] if version.startswith("6") else []

def wired_helper(x: str) -> str:
    return x.strip()

def compile_tbs(name: str) -> str:
    return wired_helper(name)
""",
    )
    _write(
        tmp_path,
        "tessy_agent/plm_tessy_agent/cli.py",
        """from .dialect_compiler import compile_tbs
def main():
    return compile_tbs("demo")
""",
    )
    # Even if a unit test calls build_v6_flags, it must still be flagged as having 0 non-test runtime callers
    _write(
        tmp_path,
        "tessy_agent/tests/test_flags.py",
        """from plm_tessy_agent.dialect_compiler import build_v6_flags
assert build_v6_flags("6.0") == ["--v6"]
""",
    )
    issues = scan_python_ast_and_security(
        tmp_path,
        [edge_rel],
        diff_added_lines={edge_rel: {1, 4}},
        use_cache=False,
    )
    assert any("[DEAD_HELPER_NO_CALLER]" in i and "build_v6_flags" in i for i in issues), issues
    assert not any("wired_helper" in i for i in issues), issues


def test_fake_solver_backend_claim_catches_find_spec_only_z3(tmp_path: pathlib.Path) -> None:
    bad_rel = _write(
        tmp_path,
        "backend/app/services/product_dev/mcdc_bad.py",
        """import importlib.util

def derive():
    backend = "z3_smt" if importlib.util.find_spec("z3") else "heuristic"
    return {"solver_backend": backend}
""",
    )
    good_rel = _write(
        tmp_path,
        "backend/app/services/product_dev/mcdc_good.py",
        """import importlib.util

def derive():
    if importlib.util.find_spec("z3"):
        import z3  # noqa: F401
        return {"solver_backend": "z3_smt"}
    return {"solver_backend": "heuristic"}
""",
    )
    bad_issues = sort_violations_by_severity(scan_python_ast_and_security(tmp_path, [bad_rel], use_cache=False))
    assert any("[P0-BLOCKER] [FAKE_SOLVER_BACKEND_CLAIM]" in i and "z3_smt" in i for i in bad_issues), bad_issues

    good_issues = scan_python_ast_and_security(tmp_path, [good_rel], use_cache=False)
    assert not any("[FAKE_SOLVER_BACKEND_CLAIM]" in i for i in good_issues), good_issues
