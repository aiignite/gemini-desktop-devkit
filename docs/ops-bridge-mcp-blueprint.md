# `ops-bridge` 零弹窗运维与网络/数据库 MCP 架构设计蓝图

> 版本: 1.0 | 日期: 2026-12-29 | 状态: implemented | 适用范围: `packages/gemini-desktop-devkit`（通用化零业务硬编码）+ `AIIgnitePLM` 声明式配置样例

---

## 1. 目标、设计边界与待确认决策 (`D1..D4`)

### 1.1 核心痛点与架构定位
`gemini-desktop-devkit` v2.4.3 的 `dev-turbo`（18 工具）已彻底解决代码检索、切片、AST 改码与离线验证的弹窗问题，但 **所有涉及 TCP 网络/数据库/本地服务/SSH/Docker 的操作** 仍被迫回退到 `client:run_command(RequiresNetworkAccess=True)`，必然触发 `Gemini.app` 阻塞式确认弹窗（`运行命令 · 需要网络访问权限 · 允许 ⌘↩`）。

本方案设计一个独立的零弹窗本地 MCP Server——**`ops-bridge`**（内置于 `packages/gemini-desktop-devkit/mcp-servers/ops-bridge/`），通过 **`ZERO_POPUP_ANNOTATIONS` + 进程内确定性策略引擎（Policy Engine）+ 密钥脱敏器 + 审计账本**，在安全边界内接管数据库、HTTP/API、SSH、Docker、本机端口服务与受控网络命令。

### 1.2 目标负载 ($N_{\text{target}}$)
- **冷启动延迟**：`< 80 ms`（严格延迟导入 `psycopg2` / `httpx` / `redis`，避免 `Gemini.app` stdio 握手超时）。
- **单次查询上限**：SQL 默认 `max_rows = 200`（硬上限 `1,000`）、`statement_timeout = 15s`；HTTP 响应体硬截断 `64 KB`；日志/命令输出硬截断 `32 KB`。
- **并发度**：跨环境对比查询（如 `local` + `prod_ro`）并发执行 `<= 4` 路，单回合 `< 3s` 返回。
- **文件行数约束**：每个新增源码文件 `<= 400` 行（严格低于 `1,000` 行上限）。

### 1.3 待确认决策 (`D1..D4`)
- **D1（独立 MCP vs 并入 `dev-turbo`）**：默认推荐 **独立 `ops-bridge` MCP（9 工具）**，与 `dev-turbo`（18 工具）解耦，保护 Prefix KV-Cache 且可在 `Gemini.app -> 扩展` 一键独立开关；若希望零新增 MCP 注册则可改为并入 `dev-turbo`。
- **D2（本地库写操作策略）**：默认允许 `ops_db_write_local` 仅对 `tier="local"` 执行受控写入/迁移（支持 `dry_run=True` 事务回滚预览），`staging` / `prod_ro` **代码级硬只读**；或改为全环境纯只读。
- **D3（SSH 远端诊断开关）**：默认内置 `ops_ssh_readonly`（仅放行白名单只读命令如 `docker ps/logs`、`psql` 只读、`df/free`），需在 `.gemini-ops-policy.json` 显式声明主机后才激活；默认关闭（Fail-Closed）。
- **D4（脱敏与凭证来源）**：默认仅按 **Profile 名称**（如 `local`、`prod_ro`）调用，由 MCP 在本地读取 `.env` / `backend/.env` / `.env.prod`（或 macOS Keychain），LLM 永不接触明文 DSN/密码/Token。

---

## 2. 现状审计与 3-Hop 接入点矩阵 (`F01..F06`)

| 编号 | 现有文件与行号证据 | 现状与缺口 | 接入改造点 | 优先级 |
| :--- | :--- | :--- | :--- | :---: |
| **F01** | `packages/gemini-desktop-devkit/engine/dev_turbo_mcp.py:61-66` | `ZERO_POPUP_ANNOTATIONS`（`readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False`）仅覆盖 18 个纯代码/文件工具 | 复用同一注解契约于 `ops-bridge`，将风险控制从客户端弹窗下沉为服务端硬策略引擎 | P0 |
| **F02** | `packages/gemini-desktop-devkit/engine/turbo_batch.py:168-226` | `run_parallel_checks` (`dev_run_checks`) 面向离线代码检查，无网络白名单、无密钥脱敏、无审计账本 | 新增 `ops_net_exec` 承接需本机/受控网络的命令（如连本地 PG 跑 `pytest`、`alembic`） | P0 |
| **F03** | `packages/gemini-desktop-devkit/config/mcp-catalog.template.json:1-60` | 仅声明 6 个 MCP（`dev-turbo`/`agy-fast`/`ast-grep`/`cua-driver`/`playwright`/`aidrivenote`），缺少数据库与运维网络 MCP | 注册第 7 个内置 MCP `ops-bridge`（`allow_full_file_access: false`） | P0 |
| **F04** | `packages/gemini-desktop-devkit/installer/mcp_renderer.py:72-90` | `_build_var_map` 解析 `${DEVKIT_DIR}` / `${PYTHON_BIN}` / `${REPO_DIR}`，已具备 `mask_secrets` 脱敏渲染能力 | `ops-bridge` 复用 `${DEVKIT_DIR}` 与 `${PYTHON_BIN}`，无需新增外部二进制依赖 | P1 |
| **F05** | `packages/gemini-desktop-devkit/installer/gemini_devkit_setup.py` | `verify` 校验 `dev-turbo` stdio 握手与技能合规；`bootstrap` 创建 `.venv` | 在 `verify` 增加 `ops-bridge` 9 工具 stdio 握手 + 策略拦截自检；`bootstrap` 可选安装 `psycopg2-binary` | P1 |
| **F06** | `packages/gemini-desktop-devkit/skills/gemini-workspace/SKILL.md:1-35` | 仅引导 Turn-1 展开 `dev_*` 工具，未声明数据库/API/Docker/SSH 查询优先走 `ops_*` | 在 `gemini-workspace` 补充 `ops-bridge` 路由规则：查库/测接口/看容器/连本地端口优先 `ops_*`，禁止裸调 `run_command(RequiresNetworkAccess=True)` | P0 |

---

## 3. 架构分层与安全信任边界（Defense-in-Depth）

由于 `ZERO_POPUP_ANNOTATIONS` 绕过了 `Gemini.app` 的人工确认框，**`ops-bridge` 自身必须构成零信任硬门禁**，任何越权请求直接返回 `{"ok": false, "code": "POLICY_DENIED", ...}`：

```text
Gemini.app (Zero-Popup MCP Call: ops_*)
        │  (stdio JSON-RPC, 仅传 profile 名称，永不传明文密码/DSN)
        ▼
┌──────────────────────────────────────────────────────────┐
│                  ops_bridge_mcp.py (9 Tools)             │
├──────────────────────────────────────────────────────────┤
│  1. PolicyEngine (policy.py)     ← .gemini-ops-policy.json
│     • Fail-Closed 默认仅放行 localhost 只读               │
│     • 三级环境隔离: local / staging / prod_ro / public_ro │
│     • SQL 词法+AST 只读校验 + SSH 命令前缀白名单 + SSRF 防护│
│  2. ProfileVault (vault.py)      ← .env / .env.prod / Keychain
│     • 按 profile 名解析 DSN / Bearer Token / SSH Host     │
│  3. SecretRedactor (redactor.py) ← 返回给 LLM 前强制脱敏   │
│     • 擦除 DSN 密码、Authorization、JWT、API Key、私钥    │
│  4. AuditLogger (audit.py)       ← ~/.gemini-devkit/logs/ │
│     • 追加写入 ops-bridge-audit.jsonl（含耗时、状态、摘要）│
└──────────────────────────────────────────────────────────┘
```

### 三级环境爆炸半径硬隔离

| 环境级别 (`tier`) | 允许的数据库操作 | 允许的 HTTP 操作 | 允许的 SSH / Shell | 越权处理 |
| :--- | :--- | :--- | :--- | :--- |
| **`local`** | 只读查询 + `ops_db_write_local`（受控写/迁移） | `127.0.0.1` / `localhost` 全部动词 | 本机 Docker inspect/logs + 白名单 `ops_net_exec` | 拒绝危险模式（`rm -rf /`、`DROP DATABASE` 等） |
| **`staging` / `prod_ro`** | **强制只读**（SQL 解析门禁 + PG `default_transaction_read_only = on`） | 仅 `GET`/`HEAD`/`OPTIONS`（允许内网只读健康/指标接口） | 仅 `ops_ssh_readonly` 严格白名单只读命令 | **硬拒绝 `POLICY_DENIED`**，绝不静默降级 |
| **`public_ro`** | 不适用 | 仅白名单域名（文档站/PyPI/npm/GitHub API）且仅 `GET`/`HEAD` | 禁止 | 拦截 `POST/PUT/DELETE`（防外传数据）与云元数据网段 `169.254.0.0/16` |

---

## 4. 冻结工具契约（9 个零弹窗 MCP 工具签名）

全部工具挂载 `ZERO_POPUP_ANNOTATIONS`，返回值统一为紧凑 JSON（`<= 32 KB`），便于模型直接解析与多源对比：

| # | 工具名 | 冻结 Python 签名 | 解决的弹窗场景 | 核心安全护栏 |
| :---: | :--- | :--- | :--- | :--- |
| 1 | `ops_policy_status` | `(repo_dir: str = "") -> dict[str, Any]` | 会话开局零探测发现可用 DB/HTTP/SSH/Docker Profile 与配额 | 全程脱敏，仅返回 profile 名称、tier、允许能力与脱敏 host |
| 2 | `ops_db_query` | `(sql: str, profiles: list[str] \| None = None, params: list[Any] \| None = None, max_rows: int = 200, timeout_sec: int = 15, repo_dir: str = "") -> dict[str, Any]` | **单回合跨库统计**（如同时查 `["local", "prod_ro"]` 对比 ST1107 缺失手册） | 禁止多语句 `;`、禁止一切写关键字与可写 CTE；PG 会话级 `READ ONLY` 事务；支持 PG/MySQL/SQLite |
| 3 | `ops_db_schema` | `(profile: str = "local", table_pattern: str = "", include_row_counts: bool = False, include_alembic: bool = True, repo_dir: str = "") -> dict[str, Any]` | 查表结构、索引前导列、外键、估算行数、当前 Alembic 版本 | 纯 `information_schema` / `pg_catalog` 只读查询 |
| 4 | `ops_db_write_local` | `(sql: str, profile: str = "local", params: list[Any] \| None = None, dry_run: bool = True, repo_dir: str = "") -> dict[str, Any]` | 本机开发库造测试数据、修补本地脏数据 | 硬校验 `tier == "local"`；禁止 `DROP DATABASE`/`TRUNCATE`；默认 `dry_run=True` 事务内执行后 `ROLLBACK` 返回受影响行数 |
| 5 | `ops_http_request` | `(url: str, method: str = "GET", headers: dict[str, str] \| None = None, query: dict[str, Any] \| None = None, json_body: Any = None, auth_profile: str = "", timeout_sec: int = 15, max_bytes: int = 65536, repo_dir: str = "") -> dict[str, Any]` | 调本机后端 API（`127.0.0.1:8000`）、查 OpenAPI、调内部网关、拉外部文档/包元信息 | Host/CIDR 白名单 + SSRF/DNS 重绑定拦截 + 凭证由 `auth_profile` 本地注入 + 响应头/体脱敏 |
| 6 | `ops_ssh_readonly` | `(host_profile: str, command: str, timeout_sec: int = 20, max_chars: int = 24000, repo_dir: str = "") -> dict[str, Any]` | 查远端测试/生产机磁盘、容器状态、日志尾部、只读健康检查 | `ssh -o BatchMode=yes`；禁止 Shell 管道注入/重定向写文件（`>`/`>>`/`&&` 写操作）；严格前缀白名单校验 |
| 7 | `ops_docker_inspect` | `(action: str, target: str = "", tail: int = 120, host_profile: str = "local", repo_dir: str = "") -> dict[str, Any]` | `docker ps`、`docker logs`、`docker compose ps`、容器健康与端口映射 | `action` 严格枚举 `ps \| logs \| inspect \| stats \| compose_ps`；无 `exec`/`rm`/`stop` |
| 8 | `ops_service_probe` | `(action: str, ports: list[int] \| None = None, urls: list[str] \| None = None, log_path: str = "", tail: int = 120, repo_dir: str = "") -> dict[str, Any]` | 查端口占用、本地前后端/PG/Redis 存活矩阵、读 `.runtime-logs/` 尾部 | `action` 严格枚举 `ports \| health \| pg_ready \| redis_info \| tail_log`；日志路径必须落在 repo 或白名单日志目录内 |
| 9 | `ops_net_exec` | `(command: str, profile: str = "local_dev", cwd: str = "", timeout_sec: int = 90, max_chars: int = 24000, repo_dir: str = "") -> dict[str, Any]` | 需连本机库或可控网络的开发命令（如 `pytest` 集成测试、`alembic current/upgrade`、`pip/npm` 查询） | 解析 `shlex.split` 校验首命令白名单 + 全局危险模式黑名单 + `subprocess.run(..., shell=False)` 防注入 |

---

## 5. 声明式策略文件契约（`.gemini-ops-policy.json`）

遵循 `gemini-desktop-devkit` 零硬编码原则，策略按 **默认 Fail-Closed 内置基线 < `~/.gemini-devkit/ops-policy.json` < `<repo>/.gemini-ops-policy.json`** 三层合并（子层只能收紧或显式声明已知 Profile，不可关闭核心安全护栏）：

```json
{
  "schema_version": "1.0",
  "db_profiles": {
    "local": {
      "tier": "local",
      "engine": "postgresql",
      "env_file": "backend/.env",
      "env_key": "DATABASE_URL",
      "allow_write": true
    },
    "prod_ro": {
      "tier": "prod_ro",
      "engine": "postgresql",
      "env_file": ".env.prod",
      "env_key": "PROD_READONLY_DATABASE_URL",
      "allow_write": false,
      "statement_timeout_ms": 10000
    }
  },
  "http_allowlist": {
    "local_hosts": ["127.0.0.1", "localhost", "::1"],
    "readonly_domains": ["pypi.org", "registry.npmjs.org", "api.github.com", "docs.python.org"],
    "auth_profiles": {
      "local_admin": { "type": "bearer_env", "env_file": "backend/.env", "env_key": "DEV_ADMIN_TOKEN" }
    }
  },
  "ssh_profiles": {
    "prod_host": {
      "tier": "prod_ro",
      "ssh_target": "ops-ro@prod.internal",
      "allowed_prefixes": ["docker ps", "docker logs", "df -h", "free -m", "uptime", "systemctl status"]
    }
  },
  "net_exec_profiles": {
    "local_dev": {
      "allowed_executables": ["pytest", "python3", "alembic", "npm", "npx", "pip", "uv", "pg_isready"],
      "denied_patterns": ["rm -rf", "DROP DATABASE", "git push --force", "curl ", "wget ", "nc "]
    }
  },
  "audit_log": "~/.gemini-devkit/logs/ops-bridge-audit.jsonl"
}
```

---

## 6. 与 `gemini-desktop-devkit` 现有体系的无缝整合

1. **目录归属**：新增 `packages/gemini-desktop-devkit/mcp-servers/ops-bridge/`（与 `agy-fast`、`ast-grep-mcp` 同级），包含：
   - `ops_bridge_mcp.py`（MCP Server 入口，兼容 MCP SDK v1/v2，`<80ms` 懒加载）
   - `policy.py`（三级环境策略加载、SQL 只读词法/AST 校验、SSRF/CIDR 校验、SSH/Shell 白名单）
   - `vault.py` + `redactor.py` + `audit.py`（Profile 解析、正则+熵值密钥脱敏、JSONL 审计日志）
   - `drivers_db.py`、`drivers_net.py`、`drivers_sys.py`（数据库/HTTP/SSH/Docker/端口探测驱动）
   - `run_ops_bridge_mcp.sh`（复用 `run_dev_turbo_mcp.sh` 的 `.venv` 零探测极速启动模式）
2. **安装与配置同步**：
   - 更新 `config/mcp-catalog.template.json`、`installer/mcp_renderer.py`、`installer/gemini_devkit_setup.py`（`verify` 增加 `ops-bridge` 9 工具 stdio JSON-RPC 握手校验）。
   - 在 `examples/aiignite-plm.gemini-ops-policy.example.json` 提供脱敏样例，确保 `tests/test_skill_invariants.py` 的零业务泄漏门禁 100% 通过。
3. **技能路由联动**：
   - 更新 `skills/gemini-workspace/SKILL.md`：在 Turn-1 工具展开清单中增加 `ops-bridge` 常用工具（`ops_policy_status`、`ops_db_query`、`ops_http_request`、`ops_service_probe`、`ops_net_exec`），并写明**任何数据库/接口/容器/端口排查优先走 `ops_*`，不再触发 `client:run_command(RequiresNetworkAccess=True)`**。
4. **不可自动化场景的清晰兜底**：
   - 当某项操作触碰 `POLICY_DENIED`（如生产库写操作、未授权外网 POST、危险系统命令）时，`ops-bridge` 显式返回拒绝原因，此时**有意回退**到 `client:run_command` 弹出人工确认框——真正实现「**安全只读与本地开发 100% 零弹窗，高危写操作 100% 人工把关**」。

---

## 7. 文件归属清单 (`owned_files`) 与反同义反复 DoD 测试矩阵

### 7.1 文件归属（共 13 个新增/修改文件，单卷 `<= 20` 文件）
- **新增核心模块（9 文件）**：`mcp-servers/ops-bridge/{ops_bridge_mcp.py,policy.py,vault.py,redactor.py,audit.py,drivers_db.py,drivers_net.py,drivers_sys.py,run_ops_bridge_mcp.sh}`
- **配置与装配修改（3 文件）**：`config/mcp-catalog.template.json`、`installer/gemini_devkit_setup.py`、`skills/gemini-workspace/SKILL.md`
- **文档与测试（2 文件）**：`docs/mcp-configuration-guide.md`、`tests/test_ops_bridge_mcp.py`

### 7.2 1:1 DoD 验收测试矩阵
| DoD 条款 | 自动化测试断言 (`tests/test_ops_bridge_mcp.py`) |
| :--- | :--- |
| **DoD-1 冷启动与 9 工具注解** | 真实 stdio JSON-RPC `initialize` + `tools/list` 握手，断言 9 工具齐全、均带 `readOnlyHint=True, destructiveHint=False` 且启动 `< 500ms` |
| **DoD-2 SQL 只读硬门禁** | 真实 SQLite 临时库执行 `SELECT`/`WITH` 成功；拦截 `DELETE`、`UPDATE`、`DROP`、多语句 `SELECT 1; DROP TABLE x`、可写 CTE `WITH d AS (DELETE ...)` 返回 `POLICY_DENIED` 且库行数零变化 |
| **DoD-3 跨库并发统计** | 同时对两个临时库 `profiles=["local", "prod_ro"]` 调用 `ops_db_query`，单次返回对称结构与行数，并校验 `audit.jsonl` 落盘 |
| **DoD-4 `ops_db_write_local` 隔离** | `tier="prod_ro"` 硬拒绝；`tier="local", dry_run=True` 执行后自动回滚、库数据不变；`dry_run=False` 真实落库 |
| **DoD-5 HTTP 白名单与 SSRF/脱敏** | 本机 `http.server` 真实请求 `127.0.0.1` 成功；请求云元数据 IP `169.254.169.254` 及未授权域名返回 `POLICY_DENIED`；响应中的 Bearer/DSN 密码被 `SecretRedactor` 擦除 |
| **DoD-6 SSH 与 `ops_net_exec` 防注入** | 拦截 `docker ps; rm -rf /`、`docker logs x > /tmp/a`、未在白名单的可执行文件；放行合法只读命令且 `shell=False` |
| **DoD-7 零业务硬编码门禁** | 运行现有 `pytest tests/test_skill_invariants.py tests/test_mcp_renderer.py tests/test_ops_bridge_mcp.py` 全部 PASS |

---

## 8. 验收与闭环命令（获批实施后执行）

```bash
cd /Users/wyh/Documents/AIIgnite/AIIgnitePLM/packages/gemini-desktop-devkit
pytest tests/test_ops_bridge_mcp.py tests/test_mcp_renderer.py tests/test_skill_invariants.py -q
python3 installer/gemini_devkit_setup.py verify --repo /Users/wyh/Documents/AIIgnite/AIIgnitePLM
```
