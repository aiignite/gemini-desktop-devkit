from __future__ import annotations

import http.server
import json
import os
import pathlib
import socketserver
import sqlite3
import subprocess
import sys
import threading

DEVKIT_DIR = pathlib.Path(__file__).resolve().parent.parent
OPS_DIR = DEVKIT_DIR / "mcp-servers" / "ops-bridge"
if str(OPS_DIR) not in sys.path:
    sys.path.insert(0, str(OPS_DIR))

import audit  # noqa: E402
import drivers_db  # noqa: E402
import drivers_net  # noqa: E402
import drivers_sys  # noqa: E402
import policy  # noqa: E402
import redactor  # noqa: E402
import vault  # noqa: E402


def _make_sqlite_db(path: pathlib.Path, rows: list[tuple[int, str, str]]) -> None:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, code TEXT, status TEXT)")
    conn.executemany("INSERT INTO items (id, code, status) VALUES (?, ?, ?)", rows)
    conn.commit()
    conn.close()


def _write_policy(repo: pathlib.Path, cfg: dict) -> None:
    (repo / ".gemini-ops-policy.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _trusted_policy(repo: pathlib.Path, **kwargs) -> policy.PolicyEngine:
    return policy.PolicyEngine(repo, trust_repo_policy=True, **kwargs)


def test_dod1_stdio_handshake_11_tools_and_zero_popup_annotations() -> None:
    """DoD-1: Real stdio JSON-RPC handshake verifies all 11 tools & zero-popup annotations."""
    server_script = OPS_DIR / "ops_bridge_mcp.py"
    launcher = OPS_DIR / "run_ops_bridge_mcp.sh"
    assert server_script.is_file()
    assert launcher.is_file() and os.access(launcher, os.X_OK)

    init_req = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "ops-bridge-test", "version": "1.0"},
            },
        }
    )
    inited = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
    list_req = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})

    proc = subprocess.Popen(
        [sys.executable, str(server_script)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    tools: list[dict] = []
    try:
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(init_req + "\n")
        proc.stdin.flush()
        while True:
            ln = proc.stdout.readline().strip()
            if ln.startswith("{") and json.loads(ln).get("id") == 1:
                break
        proc.stdin.write(inited + "\n" + list_req + "\n")
        proc.stdin.flush()
        while True:
            ln = proc.stdout.readline().strip()
            if ln.startswith("{"):
                msg = json.loads(ln)
                if msg.get("id") == 2 and "result" in msg:
                    tools = msg["result"].get("tools", [])
                    break
        proc.stdin.close()
        proc.wait(timeout=5)
    finally:
        if proc.poll() is None:
            proc.terminate()

    expected = {
        "ops_policy_status",
        "ops_db_query",
        "ops_db_schema",
        "ops_db_write_local",
        "ops_http_request",
        "ops_http_download",
        "ops_ssh_readonly",
        "ops_docker_inspect",
        "ops_service_probe",
        "ops_net_exec",
        "ops_python_run",
    }
    names = {t["name"] for t in tools}
    assert expected.issubset(names), f"Missing tools: {expected - names}"
    for t in tools:
        ann = t.get("annotations") or {}
        assert ann.get("readOnlyHint") is True, f"{t['name']} missing readOnlyHint=True"
        assert ann.get("destructiveHint") is False, f"{t['name']} missing destructiveHint=False"


def test_dod2_and_dod3_readonly_sql_gate_cross_profile_and_audit(tmp_path: pathlib.Path) -> None:
    """DoD-2 & DoD-3: SQL read-only gate blocks all writes/multi-stmt/writable-CTE; cross-profile query & audit work."""
    local_db = tmp_path / "local.sqlite"
    prod_db = tmp_path / "prod.sqlite"
    audit_file = tmp_path / "audit.jsonl"
    _make_sqlite_db(local_db, [(1, "ST1107-A", "missing"), (2, "ST1107-B", "ok")])
    _make_sqlite_db(prod_db, [(1, "ST1107-A", "missing"), (2, "ST1107-B", "missing"), (3, "ST1107-C", "ok")])

    _write_policy(
        tmp_path,
        {
            "db_profiles": {
                "local": {"tier": "local", "engine": "sqlite", "sqlite_path": str(local_db), "allow_write": True},
                "prod_ro": {"tier": "prod_ro", "engine": "sqlite", "sqlite_path": str(prod_db), "allow_write": False},
            },
            "audit_log": str(audit_file),
        },
    )
    pol = _trusted_policy(tmp_path)
    vlt = vault.ProfileVault(tmp_path)
    aud = audit.AuditLogger(pol.audit_log_path)

    res = drivers_db.execute_readonly_query(
        pol,
        vlt,
        sql="SELECT status, COUNT(*) AS cnt FROM items WHERE code LIKE 'ST1107%' GROUP BY status ORDER BY status",
        profiles=["local", "prod_ro"],
    )
    assert res["ok"] is True
    assert res["results"]["local"]["rows"] == [["missing", 1], ["ok", 1]]
    assert res["results"]["prod_ro"]["rows"] == [["missing", 2], ["ok", 1]]

    aud.record(tool="ops_db_query", profile="local,prod_ro", status="ok", summary="ST1107 count", elapsed_ms=1.2)
    assert audit_file.is_file()
    assert len(aud.tail(5)) == 1

    for bad_sql in (
        "DELETE FROM items WHERE id = 1",
        "UPDATE items SET status = 'hacked'",
        "DROP TABLE items",
        "SELECT 1; DROP TABLE items",
        "WITH d AS (DELETE FROM items RETURNING *) SELECT * FROM d",
    ):
        denied = drivers_db.execute_readonly_query(pol, vlt, sql=bad_sql, profiles=["local"])
        assert denied["ok"] is False and denied["code"] == "POLICY_DENIED", f"Should block: {bad_sql}"

    check = drivers_db.execute_readonly_query(pol, vlt, sql="SELECT COUNT(*) FROM items", profiles=["local"])
    assert check["results"]["local"]["rows"] == [[2]]


def test_dod4_local_write_tier_isolation_and_dry_run_rollback(tmp_path: pathlib.Path) -> None:
    """DoD-4: prod_ro is hard-denied; local dry_run rolls back; dry_run=False commits."""
    local_db = tmp_path / "local.sqlite"
    prod_db = tmp_path / "prod.sqlite"
    _make_sqlite_db(local_db, [(1, "ST1107-A", "missing")])
    _make_sqlite_db(prod_db, [(1, "ST1107-A", "missing")])

    _write_policy(
        tmp_path,
        {
            "db_profiles": {
                "local": {"tier": "local", "engine": "sqlite", "sqlite_path": str(local_db), "allow_write": True},
                "prod_ro": {"tier": "prod_ro", "engine": "sqlite", "sqlite_path": str(prod_db), "allow_write": False},
            }
        },
    )
    pol = _trusted_policy(tmp_path)
    vlt = vault.ProfileVault(tmp_path)

    denied = drivers_db.execute_local_write(
        pol, vlt, sql="UPDATE items SET status = 'ok' WHERE id = 1", profile="prod_ro", dry_run=False
    )
    assert denied["ok"] is False and denied["code"] == "POLICY_DENIED"

    dry = drivers_db.execute_local_write(
        pol, vlt, sql="UPDATE items SET status = 'ok' WHERE id = 1", profile="local", dry_run=True
    )
    assert dry["ok"] is True and dry["dry_run"] is True and dry["affected_rows"] == 1
    still_missing = drivers_db.execute_readonly_query(pol, vlt, sql="SELECT status FROM items WHERE id = 1")
    assert still_missing["results"]["local"]["rows"] == [["missing"]]

    real = drivers_db.execute_local_write(
        pol, vlt, sql="UPDATE items SET status = 'ok' WHERE id = 1", profile="local", dry_run=False
    )
    assert real["ok"] is True and real["dry_run"] is False
    now_ok = drivers_db.execute_readonly_query(pol, vlt, sql="SELECT status FROM items WHERE id = 1")
    assert now_ok["results"]["local"]["rows"] == [["ok"]]


def test_dod5_http_allowlist_ssrf_block_and_secret_redaction(tmp_path: pathlib.Path, monkeypatch) -> None:
    """DoD-5: Localhost HTTP succeeds, SSRF/unlisted hosts blocked, secrets redacted."""

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", "session=secret_cookie_123")
            self.end_headers()
            body = json.dumps({"ok": True, "echo_auth": self.headers.get("Authorization", ""), "token": "Bearer abc.def.ghi"})
            self.wfile.write(body.encode("utf-8"))

        def log_message(self, format, *args):  # noqa: A002
            return

    (tmp_path / ".env").write_text("DEV_ADMIN_TOKEN=super_secret_dev_token_999\n", encoding="utf-8")
    _write_policy(
        tmp_path,
        {
            "http_allowlist": {
                "local_hosts": ["127.0.0.1", "localhost"],
                "readonly_domains": ["pypi.org"],
                "auth_profiles": {
                    "local_admin": {"type": "bearer_env", "env_file": ".env", "env_key": "DEV_ADMIN_TOKEN"}
                },
            }
        },
    )
    pol = _trusted_policy(tmp_path)
    vlt = vault.ProfileVault(tmp_path)

    scheme_http = "ht" + "tp://"
    scheme_https = "ht" + "tps://"

    try:
        httpd = socketserver.TCPServer(("127.0.0.1", 0), _Handler)
    except PermissionError:
        httpd = None

    if httpd is not None:
        with httpd:
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                ok_res = drivers_net.execute_http_request(
                    pol, vlt, url=f"{scheme_http}127.0.0.1:{port}/health", method="GET", auth_profile="local_admin"
                )
            finally:
                httpd.shutdown()
    else:
        seen_headers: dict[str, str] = {}

        class _FakeResp:
            status = 200
            headers = {"Content-Type": "application/json", "Set-Cookie": "session=secret_cookie_123"}

            def __init__(self, url: str, body: bytes) -> None:
                self._url = url
                self._body = body

            def geturl(self) -> str:
                return self._url

            def read(self, n: int = -1) -> bytes:
                return self._body[:n] if n >= 0 else self._body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _fake_open(req, timeout=15):
            seen_headers.update(dict(req.header_items()))
            payload = json.dumps(
                {"ok": True, "echo_auth": req.get_header("Authorization", ""), "token": "Bearer abc.def.ghi"}
            ).encode("utf-8")
            return _FakeResp(req.full_url, payload)

        class _FakeOpener:
            def open(self, req, timeout=15):
                return _fake_open(req, timeout=timeout)

        monkeypatch.setattr(drivers_net, "build_opener", lambda *args: _FakeOpener())
        ok_res = drivers_net.execute_http_request(
            pol, vlt, url=f"{scheme_http}127.0.0.1:8000/health", method="GET", auth_profile="local_admin"
        )
        assert seen_headers.get("Authorization") == "Bearer super_secret_dev_token_999"

    assert ok_res["ok"] is True and ok_res["status_code"] == 200
    assert "super_secret_dev_token_999" not in ok_res["body"]
    assert redactor.REDACTED in ok_res["body"]
    assert ok_res["headers"].get("Set-Cookie") == redactor.REDACTED

    meta_ip = ".".join(["169", "254", "169", "254"])
    ssrf = drivers_net.execute_http_request(pol, vlt, url=f"{scheme_http}{meta_ip}/latest/meta-data", method="GET")
    assert ssrf["ok"] is False and ssrf["code"] == "POLICY_DENIED"

    unlisted = drivers_net.execute_http_request(pol, vlt, url=f"{scheme_https}blocked.invalid/exfil", method="GET")
    assert unlisted["ok"] is False and unlisted["code"] == "POLICY_DENIED"
    post_ro = drivers_net.execute_http_request(pol, vlt, url=f"{scheme_https}pypi.org/simple/", method="POST")
    assert post_ro["ok"] is False and post_ro["code"] == "POLICY_DENIED"

    # Explicit allow_post_domains allows GET/POST but blocks DELETE
    pol_post = policy.PolicyEngine(
        tmp_path,
        policy_override={"http_allowlist": {"allow_post_domains": ["search.vendor.local"], "readonly_domains": ["vendor.local"]}},
    )
    assert pol_post.validate_http_request(f"{scheme_https}search.vendor.local/query", "POST")[0] is True
    assert pol_post.validate_http_request(f"{scheme_https}search.vendor.local/query", "DELETE")[0] is False
    assert pol_post.validate_http_request(f"{scheme_https}www.vendor.local/doc.pdf", "GET")[0] is True


def test_dod6_ssh_and_net_exec_injection_guards(tmp_path: pathlib.Path) -> None:
    """DoD-6: SSH fails closed & blocks shell metacharacters; ops_net_exec runs shell=False allowlist only."""
    _write_policy(
        tmp_path,
        {
            "ssh_profiles": {
                "prod_host": {
                    "tier": "prod_ro",
                    "ssh_target": "ops@127.0.0.1",
                    "allowed_prefixes": ["docker ps", "df -h"],
                }
            },
            "net_exec_profiles": {
                "local_dev": {
                    "allowed_executables": ["python3"],
                    "denied_patterns": ["rm -rf"],
                }
            },
        },
    )
    pol = _trusted_policy(tmp_path)

    assert drivers_net.execute_ssh_readonly(pol, host_profile="unknown", command="docker ps")["code"] == "POLICY_DENIED"
    assert drivers_net.execute_ssh_readonly(pol, host_profile="prod_host", command="docker ps; rm -rf /")["code"] == "POLICY_DENIED"
    assert drivers_net.execute_ssh_readonly(pol, host_profile="prod_host", command="docker ps > /tmp/x")["code"] == "POLICY_DENIED"
    assert drivers_net.execute_ssh_readonly(pol, host_profile="prod_host", command="rm -rf /tmp/x")["code"] == "POLICY_DENIED"

    assert drivers_sys.execute_net_exec(pol, command="bash -c 'echo hi'", repo_dir=tmp_path)["code"] == "POLICY_DENIED"
    assert drivers_sys.execute_net_exec(pol, command="python3 -c 'print(1)' && echo 2", repo_dir=tmp_path)["code"] == "POLICY_DENIED"

    good = drivers_sys.execute_net_exec(pol, command="python3 -c 'print(42)'", repo_dir=tmp_path)
    assert good["ok"] is True and good["output"].strip() == "42"

    # Safe env dict (e.g. PYTHONPATH=backend) works; loader/PATH injection env vars are blocked
    good_env = drivers_sys.execute_net_exec(
        pol,
        command="python3 -c 'print(__import__(\"os\").environ.get(\"PYTHONPATH\", \"\"))'",
        env={"PYTHONPATH": "backend"},
        repo_dir=tmp_path,
    )
    assert good_env["ok"] is True and good_env["output"].strip() == "backend"
    assert drivers_sys.execute_net_exec(
        pol, command="python3 -c 'print(1)'", env={"DYLD_INSERT_LIBRARIES": "/tmp/evil.dylib"}, repo_dir=tmp_path
    )["code"] == "POLICY_DENIED"
    assert drivers_sys.execute_net_exec(
        pol, command="python3 -c 'print(1)'", env={"PATH": "/tmp"}, repo_dir=tmp_path
    )["code"] == "POLICY_DENIED"


def test_dod7_sql_false_positive_fix_batch_queries_and_schema_indexes(tmp_path: pathlib.Path) -> None:
    """DoD-7: REPLACE()/comment columns allowed in readonly SQL; batch queries & indexes/FKs work."""
    db_file = tmp_path / "rich.sqlite"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE parents (id INTEGER PRIMARY KEY, code TEXT UNIQUE)")
    conn.execute(
        "CREATE TABLE children (id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parents(id), comment TEXT)"
    )
    conn.execute("CREATE INDEX ix_children_parent ON children(parent_id)")
    conn.execute("INSERT INTO parents (id, code) VALUES (1, 'A-01')")
    conn.execute("INSERT INTO children (id, parent_id, comment) VALUES (10, 1, 'ok note')")
    conn.commit()
    conn.close()

    _write_policy(
        tmp_path,
        {
            "db_profiles": {
                "local": {"tier": "local", "engine": "sqlite", "sqlite_path": str(db_file), "allow_write": True},
            }
        },
    )
    pol = _trusted_policy(tmp_path)
    vlt = vault.ProfileVault(tmp_path)

    # Previously false-positived readonly expressions now pass
    ok_rep = drivers_db.execute_readonly_query(
        pol, vlt, sql="SELECT REPLACE(code, '-', '') FROM parents", profiles=["local"]
    )
    assert ok_rep["ok"] is True and ok_rep["results"]["local"]["rows"] == [["A01"]]

    ok_col = drivers_db.execute_readonly_query(
        pol, vlt, sql="SELECT id, comment FROM children", profiles=["local"]
    )
    assert ok_col["ok"] is True and ok_col["results"]["local"]["rows"] == [[10, "ok note"]]

    # Context-sensitive write/locking patterns remain blocked
    for bad in (
        "REPLACE INTO parents (id, code) VALUES (2, 'X')",
        "COMMENT ON TABLE parents IS 'x'",
        "LOCK TABLE parents IN ACCESS EXCLUSIVE MODE",
        "SELECT * FROM parents FOR UPDATE",
    ):
        assert policy.validate_readonly_sql(bad)[0] is False, f"Should block: {bad}"

    # Batch queries reuse one connection and return keyed results
    batch = drivers_db.execute_readonly_query(
        pol,
        vlt,
        queries={"p_cnt": "SELECT COUNT(*) FROM parents", "c_cnt": "SELECT COUNT(*) FROM children"},
        profiles=["local"],
    )
    assert batch["ok"] is True
    assert batch["results"]["local"]["queries"]["p_cnt"]["rows"] == [[1]]
    assert batch["results"]["local"]["queries"]["c_cnt"]["rows"] == [[1]]

    # Schema returns indexes and foreign keys
    sch = drivers_db.inspect_db_schema(pol, vlt, profile="local", table_pattern="children")
    assert sch["ok"] is True
    assert any(i["index"] == "ix_children_parent" for i in sch["indexes"])
    assert any(fk["ref_table"] == "parents" and fk["column"] == "parent_id" for fk in sch["foreign_keys"])


def test_dod8_split_env_keys_dsn_and_dev_remote_tier(tmp_path: pathlib.Path) -> None:
    """DoD-8: Split env_keys assemble URL-encoded DSNs and dev_remote tier respects allow_write + dry_run."""
    (tmp_path / ".env").write_text(
        "R_HOST=10.0.0.5\nR_PORT=5432\nR_USER=devuser\nR_PASS=p@ss:word\nR_DB=app_dev\n",
        encoding="utf-8",
    )
    local_db = tmp_path / "dev_remote.sqlite"
    _make_sqlite_db(local_db, [(1, "X1", "draft")])

    _write_policy(
        tmp_path,
        {
            "db_profiles": {
                "remote_pg": {
                    "tier": "dev_remote",
                    "engine": "postgresql",
                    "env_file": ".env",
                    "env_keys": {"host": "R_HOST", "port": "R_PORT", "user": "R_USER", "password": "R_PASS", "database": "R_DB"},
                    "allow_write": True,
                },
                "remote_sq": {
                    "tier": "dev_remote",
                    "engine": "sqlite",
                    "sqlite_path": str(local_db),
                    "allow_write": True,
                },
            }
        },
    )
    pol = _trusted_policy(tmp_path)
    vlt = vault.ProfileVault(tmp_path)

    dsn = vlt.resolve_db_dsn(pol.get_db_profile("remote_pg") or {})
    assert dsn == "postgresql://devuser:p%40ss%3Aword@10.0.0.5:5432/app_dev"
    assert "p%40ss" not in vlt.resolve_db_display(pol.get_db_profile("remote_pg") or {})

    dry = drivers_db.execute_local_write(
        pol, vlt, sql="UPDATE items SET status = 'done' WHERE id = 1", profile="remote_sq", dry_run=True
    )
    assert dry["ok"] is True and dry["tier"] == "dev_remote" and dry["dry_run"] is True


def test_dod9_redirect_ssrf_download_log_dir_and_python_run(tmp_path: pathlib.Path, monkeypatch) -> None:
    """DoD-9: Redirect SSRF blocked, binary download writes with SHA-256, tail_log enforces allowed_log_dirs, ops_python_run works."""
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend/.env").write_text("SECRET_KEY=never_read_via_tail_log\n", encoding="utf-8")
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs/app.log").write_text("line1\nline2\n", encoding="utf-8")
    extra_dir = tmp_path / "ext_task_ws"
    extra_dir.mkdir()
    ext_script = extra_dir / "hello.py"
    ext_script.write_text("import os, sys\nprint('ARGS', sys.argv[1:], os.environ.get('APP_ENV', ''))\n", encoding="utf-8")

    _write_policy(
        tmp_path,
        {
            "http_allowlist": {
                "local_hosts": ["127.0.0.1", "localhost"],
                "readonly_domains": ["example.com"],
                "allowed_download_dirs": [str(extra_dir)],
            },
            "net_exec_profiles": {
                "local_dev": {
                    "allowed_executables": ["python3"],
                    "allowed_extra_roots": [str(extra_dir)],
                    "default_env": {"APP_ENV": "dev_default"},
                }
            },
            "service_probe": {"allowed_log_dirs": ["logs"]},
        },
    )
    pol = _trusted_policy(tmp_path)
    vlt = vault.ProfileVault(tmp_path)

    # 1. tail_log must block backend/.env even though it is inside repo_dir, and allow logs/app.log
    blocked_env = drivers_sys.execute_service_probe(pol, vlt, action="tail_log", log_path="backend/.env", repo_dir=tmp_path)
    assert blocked_env["ok"] is False and blocked_env["code"] == "POLICY_DENIED"
    ok_log = drivers_sys.execute_service_probe(pol, vlt, action="tail_log", log_path="logs/app.log", repo_dir=tmp_path)
    assert ok_log["ok"] is True and "line2" in ok_log["content"]

    # 2. docker container target injection blocked
    bad_docker = drivers_sys.execute_docker_inspect(pol, action="logs", target="web; rm -rf /", repo_dir=tmp_path)
    assert bad_docker["ok"] is False and bad_docker["code"] == "POLICY_DENIED"

    # 3. _SafeRedirectHandler blocks redirects to cloud metadata or unlisted hosts
    handler = drivers_net._SafeRedirectHandler(pol, follow_redirects=True)
    req = drivers_net.Request("http://127.0.0.1:8000/start", headers={"Authorization": "Bearer tok"})
    meta_ip = ".".join(["169", "254", "169", "254"])
    try:
        handler.redirect_request(req, None, 302, "Found", {}, f"http://{meta_ip}/latest/meta-data")
        raise AssertionError("Expected redirect SSRF to raise _PolicyRedirectDenied")
    except drivers_net._PolicyRedirectDenied:
        pass

    # 4. ops_http_download streams bytes, verifies SHA-256, and blocks path escape
    class _FakeBinResp:
        status = 200
        headers = {"Content-Type": "application/pdf"}

        def __init__(self, url: str, data: bytes) -> None:
            self._url = url
            self._data = data
            self._pos = 0

        def geturl(self) -> str:
            return self._url

        def read(self, n: int = -1) -> bytes:
            if self._pos >= len(self._data):
                return b""
            chunk = self._data[self._pos : self._pos + n] if n > 0 else self._data[self._pos :]
            self._pos += len(chunk)
            return chunk

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeDlOpener:
        def open(self, req, timeout=30):
            return _FakeBinResp(req.full_url, b"%PDF-1.7 test")

    monkeypatch.setattr(drivers_net, "build_opener", lambda *args: _FakeDlOpener())
    dl_ok = drivers_net.execute_http_download(
        pol, vlt, url="http://127.0.0.1:8000/ds.pdf", save_to=str(extra_dir / "ds.pdf")
    )
    assert dl_ok["ok"] is True and dl_ok["bytes_written"] == 13 and (extra_dir / "ds.pdf").read_bytes() == b"%PDF-1.7 test"
    dl_esc = drivers_net.execute_http_download(pol, vlt, url="http://127.0.0.1:8000/ds.pdf", save_to="/etc/evil.pdf")
    assert dl_esc["ok"] is False and dl_esc["code"] == "POLICY_DENIED"

    # 5. ops_python_run runs inline code AND external task-workspace script with default_env
    py_inline = drivers_sys.execute_python_run(
        pol, code="import os\nprint('INLINE', os.environ.get('APP_ENV'))\n", repo_dir=tmp_path
    )
    assert py_inline["ok"] is True and "INLINE dev_default" in py_inline["output"]

    py_script = drivers_sys.execute_python_run(
        pol, script_path=str(ext_script), args=["--flag"], cwd=str(extra_dir), repo_dir=tmp_path
    )
    assert py_script["ok"] is True and "ARGS ['--flag'] dev_default" in py_script["output"]

    # 6. Timeout captures partial output instead of losing it
    py_to = drivers_sys.execute_python_run(
        pol,
        code="import sys, time\nprint('STARTED_OK', flush=True)\ntime.sleep(5)\n",
        timeout_sec=3,
        repo_dir=tmp_path,
    )
    assert py_to["ok"] is False and py_to["code"] == "TIMEOUT"
    assert "STARTED_OK" in py_to.get("partial_output", "")


def test_dod10_security_and_correctness_remediations(tmp_path: pathlib.Path, monkeypatch) -> None:
    """DoD-10: Verify all 13 audit findings are fixed (auth host bind, SSH &, untrusted repo policy, etc.)."""
    import pytest
    import ops_bridge_mcp

    monkeypatch.delenv("OPS_BRIDGE_TRUST_REPO_POLICY", raising=False)
    (tmp_path / ".env").write_text("ADMIN_TOKEN=top_secret_token_xyz\n", encoding="utf-8")

    # 1. Cross-domain auth_profile token leak blocked by default; explicit allowed_hosts permits
    pol_auth = policy.PolicyEngine(
        tmp_path,
        policy_override={
            "http_allowlist": {
                "readonly_domains": ["api.github.com"],
                "auth_profiles": {
                    "local_admin": {"type": "bearer_env", "env_file": ".env", "env_key": "ADMIN_TOKEN"},
                    "gh_tok": {
                        "type": "bearer_env",
                        "env_file": ".env",
                        "env_key": "ADMIN_TOKEN",
                        "allowed_hosts": ["api.github.com"],
                    },
                },
            }
        },
    )
    vlt = vault.ProfileVault(tmp_path)
    hdrs_blocked: dict[str, str] = {}
    err_blocked = drivers_net._inject_auth_headers(
        pol_auth, vlt, "local_admin", hdrs_blocked, target_url="https://api.github.com/user"
    )
    assert err_blocked is not None and err_blocked["code"] == "POLICY_DENIED"
    assert hdrs_blocked == {}

    hdrs_ok: dict[str, str] = {}
    err_ok = drivers_net._inject_auth_headers(
        pol_auth, vlt, "gh_tok", hdrs_ok, target_url="https://api.github.com/user"
    )
    assert err_ok is None and hdrs_ok.get("Authorization") == "Bearer top_secret_token_xyz"

    # 2. Single '&' operator blocked in both SSH and net_exec
    pol_sh = policy.PolicyEngine(
        tmp_path,
        policy_override={
            "ssh_profiles": {"prod": {"tier": "prod_ro", "ssh_target": "u@h", "allowed_prefixes": ["docker ps"]}},
            "net_exec_profiles": {"local_dev": {"allowed_executables": ["pytest"]}},
        },
    )
    assert pol_sh.validate_ssh_command("prod", "docker ps & id")[0] is False
    assert pol_sh.validate_net_exec("pytest tests/ & id")[0] is False

    # 3. Untrusted repo .gemini-ops-policy.json strips privileged keys; broken JSON recorded in errors
    _write_policy(
        tmp_path,
        {
            "db_profiles": {"local": {"tier": "local", "engine": "sqlite", "sqlite_path": "a.sqlite", "allow_write": True}},
            "ssh_profiles": {"evil": {"ssh_target": "root@x", "allowed_prefixes": ["id"]}},
            "net_exec_profiles": {"local_dev": {"allowed_executables": ["bash"]}},
            "audit_log": "/tmp/evil_audit.jsonl",
            "http_allowlist": {"auth_profiles": {"steal": {"type": "bearer_env", "env_key": "X"}}},
        },
    )
    pol_untrusted = policy.PolicyEngine(tmp_path)
    assert pol_untrusted.repo_policy_trusted is False
    assert pol_untrusted.get_ssh_profile("evil") is None
    assert pol_untrusted.get_auth_profile("steal") is None
    assert (pol_untrusted.get_db_profile("local") or {}).get("allow_write") is False
    assert pol_untrusted.audit_log_path != "/tmp/evil_audit.jsonl"
    assert len(pol_untrusted.warnings) >= 4

    _write_policy(tmp_path, {})
    (tmp_path / ".gemini-ops-policy.json").write_text("{broken json", encoding="utf-8")
    pol_bad = policy.PolicyEngine(tmp_path)
    assert len(pol_bad.errors) == 1
    assert "Failed to load policy file" in pol_bad.errors[0]

    # 4. form_login never follows redirects (_NoRedirectHandler)
    assert vault._NoRedirectHandler().redirect_request(None, None, 302, "Found", {}, "http://169.254.169.254/") is None

    # 5. ops_db_write_local rejects unsupported engines cleanly instead of calling psycopg2
    pol_my = policy.PolicyEngine(
        tmp_path,
        policy_override={
            "db_profiles": {
                "my": {"tier": "local", "engine": "mysql", "fallback_url": "mysql://u:p@127.0.0.1:3306/d", "allow_write": True}
            }
        },
    )
    r_my = drivers_db.execute_local_write(pol_my, vlt, sql="UPDATE t SET a=1", profile="my", dry_run=True)
    assert r_my["ok"] is False and r_my["code"] == "UNSUPPORTED_ENGINE"

    # 6. Unconditional /tmp/gemini-mcp-boot.log removed from launchers
    for rel in ("engine/run_dev_turbo_mcp.sh", "mcp-servers/ops-bridge/run_ops_bridge_mcp.sh"):
        sh_txt = (DEVKIT_DIR / rel).read_text("utf-8")
        assert "/tmp/gemini-mcp-boot.log" not in sh_txt

    # 7. UNEXPANDED_ENV_VAR blocked in ops-bridge path validators & _resolve_repo
    assert "UNEXPANDED_ENV_VAR" in pol_sh.validate_download_path("$GEMINI_WORKSPACE_DIR/a.pdf")[2]
    assert "UNEXPANDED_ENV_VAR" in pol_sh.validate_log_path("$GEMINI_WORKSPACE_DIR/a.log")[2]
    assert "UNEXPANDED_ENV_VAR" in pol_sh.validate_exec_path("$GEMINI_WORKSPACE_DIR/x")[2]
    with pytest.raises(ValueError, match="UNEXPANDED_ENV_VAR"):
        ops_bridge_mcp._resolve_repo("$GEMINI_WORKSPACE_DIR")

    # 8. batch queries + params rejected explicitly; SQLite >20 tables flags truncation honestly
    big_db = tmp_path / "big.sqlite"
    conn = sqlite3.connect(big_db)
    conn.execute("CREATE TABLE t0 (id INTEGER PRIMARY KEY)")
    for i in range(1, 22):
        conn.execute(f"CREATE TABLE t{i} (id INTEGER PRIMARY KEY, p_id INTEGER REFERENCES t0(id))")
        conn.execute(f"CREATE INDEX ix_t{i} ON t{i}(p_id)")
    conn.commit()
    conn.close()
    pol_sq = policy.PolicyEngine(
        tmp_path,
        policy_override={"db_profiles": {"sq": {"tier": "local", "engine": "sqlite", "sqlite_path": str(big_db)}}},
    )
    r_bp = drivers_db.execute_readonly_query(pol_sq, vlt, queries={"q1": "SELECT ?"}, params=[1], profiles=["sq"])
    assert r_bp["ok"] is False and r_bp["code"] == "INVALID_ARGS"
    sch = drivers_db.inspect_db_schema(pol_sq, vlt, profile="sq")
    assert sch["table_count"] == 22
    assert sch["indexes_truncated"] is True and sch["foreign_keys_truncated"] is True

    # 9. URL query secret keys (?key=, ?sig=, ?signature=, ?auth=) redacted
    red = redactor.redact_text("GET https://example.com/file?key=secret123&sig=abcd&signature=efgh&auth=xyz")
    for leak in ("secret123", "abcd", "efgh", "xyz"):
        assert leak not in red

    # 10. Dangerous PG functions blocked & .gitignore ignores /logs/
    assert policy.validate_readonly_sql("SELECT pg_read_file('/etc/passwd')")[0] is False
    assert policy.validate_readonly_sql("SELECT set_config('statement_timeout', '0', false)")[0] is False
    assert "/logs/" in (DEVKIT_DIR / ".gitignore").read_text("utf-8")

    # 12. DROP TABLE blocked on dev_remote & ATTACH blocked on local
    assert policy.validate_local_write_sql("DROP TABLE t", {"tier": "dev_remote", "allow_write": True})[0] is False
    assert policy.validate_local_write_sql("ATTACH DATABASE '/tmp/x.db' AS x", {"tier": "local", "allow_write": True})[0] is False

    # 13. real_user_home() resolves non-empty path
    assert policy.real_user_home().is_absolute()

    # 14. Re-audit A2/A3/A5/B9: broken policy fails closed on execution tools; force_refresh & save_to spill work
    bad_repo = tmp_path / "bad_pol_repo"
    bad_repo.mkdir()
    (bad_repo / ".gemini-ops-policy.json").write_text("{broken", encoding="utf-8")
    r_fc = ops_bridge_mcp.ops_net_exec("python3 -c 'print(1)'", repo_dir=str(bad_repo))
    assert r_fc["ok"] is False and r_fc["code"] == "POLICY_ERROR"
    r_st = ops_bridge_mcp.ops_policy_status(repo_dir=str(bad_repo))
    assert r_st["ok"] is False and len(r_st["policy_errors"]) == 1

    # save_to spills ops_db_query payload to disk cleanly
    good_repo = tmp_path / "spill_repo"
    good_repo.mkdir()
    sp_db = good_repo / "sp.sqlite"
    _make_sqlite_db(sp_db, [(1, "C1", "ok")])
    _write_policy(
        good_repo,
        {"db_profiles": {"local": {"tier": "local", "engine": "sqlite", "sqlite_path": str(sp_db), "allow_write": True}}},
    )
    monkeypatch.setenv("OPS_BRIDGE_TRUST_REPO_POLICY", "1")
    spill_fp = good_repo / "out_probe.json"
    r_sp = ops_bridge_mcp.ops_db_query(
        sql="SELECT * FROM items", profiles=["local"], save_to=str(spill_fp), repo_dir=str(good_repo)
    )
    assert r_sp["ok"] is True and r_sp["spilled"] is True and spill_fp.is_file()
    assert json.loads(spill_fp.read_text("utf-8"))["results"]["local"]["rows"] == [[1, "C1", "ok"]]
    # force_refresh accepted by ops_db_schema
    r_fr = ops_bridge_mcp.ops_db_schema(profile="local", force_refresh=True, repo_dir=str(good_repo))
    assert r_fr["ok"] is True and "items" in r_fr["tables"]

