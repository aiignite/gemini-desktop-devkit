# 内置 MCP 服务器套件 (`mcp-servers/`)

本目录将 `gemini-desktop-devkit` 配套使用的本地零弹窗 MCP 服务器统一收口在包内，新用户克隆仓库并运行一次 `bootstrap` 后，即可开箱即用全部 4 套核心本地 MCP，无需再到处单独克隆外部仓库。

---

## 1. 目录清单（已随包内置 vs 外部按需）

| MCP 名称 | 目录 / 来源 | 状态 | 运行依赖 | 核心能力 |
| :--- | :--- | :---: | :--- | :--- |
| **`dev-turbo`**（主引擎，18 工具） | `engine/dev_turbo_mcp.py` + `engine/run_dev_turbo_mcp.sh`（统一转发入口：`mcp-servers/dev-turbo/run_dev_turbo_mcp.sh`） | **已内置（必选）** | Python 3.10+ (`mcp`, `httpx`) | `dev_inline_shards`（Review/Audit/Wave-1 Worker 三模 `<= 26 KB` 内联分片）、`dev_batch_search`、`dev_run_checks`、`dev_plan_pack`、`dev_snapshot_pack`、`dev_domain_pack`、`dev_audit_pack`、`dev_ast_patch`、`dev_apply_patch`、`dev_task_tick`、`dev_swarm_board`、`dev_fast_verify` 等 18 个全免弹窗工具 |
| **`ops-bridge`**（运维/网络桥，11 工具） | `mcp-servers/ops-bridge/`（`ops_bridge_mcp.py` + `run_ops_bridge_mcp.sh`） | **已内置（必选）** | Python 3.10+ (`mcp`, `httpx`) + `.gemini-ops-policy.json` | `ops_policy_status`、`ops_db_query`、`ops_db_schema`、`ops_db_write_local`、`ops_http_request`、`ops_http_download`、`ops_ssh_readonly`、`ops_docker_inspect`、`ops_service_probe`、`ops_net_exec`、`ops_python_run` |
| **`agy-fast`**（MIT，v0.3.4） | `mcp-servers/agy-fast/`（单文件零依赖 ESM `dist/mcp-server.mjs` + `run_agy_fast_mcp.sh`） | **已内置（可选加速）** | Node.js `>= 20`（推荐 `brew install node@22`） | `batch_search`、`quick_outline`、`read_slices`、`apply_edits`、`run_checks` |
| **`ast-grep-mcp`**（MIT） | `mcp-servers/ast-grep-mcp/`（`main.py` + `run_ast_grep_mcp.sh`） | **已内置（可选加速）** | `ast-grep` 二进制（`brew install ast-grep`）+ Python (`mcp`, `pyyaml`) | `find_code`、`find_code_by_rule`、`dump_syntax_tree`、`test_match_code_rule` |
| **`cua-driver`** | 外部原生 macOS 二进制 | 按需安装 | `curl -fsSL https://cua.ai/install.sh \| sh` | macOS 无障碍树 GUI 自动化（用于外部一键装配 MCP / Skill） |
| **`playwright`** | 目标项目或 `npx @playwright/mcp` | 按需安装 | Node.js `>= 20` + `@playwright/mcp` | 无头浏览器 UI 校验与视觉自检截图 |
| **`aidrivenote`** | 外部私有知识库 MCP | 按需安装 | `aidrivenote-mcp` + `AIDRIVENOTE_API_TOKEN` | 跨项目架构笔记检索与归档 |

> **极简原则**：如果只装一个 MCP，**只装 `dev-turbo` 就已覆盖 95%+ 的高频开发、审查与蜂群能力**；`agy-fast` 和 `ast-grep-mcp` 按需启用即可。

---

## 2. 新用户 1 分钟部署到 `Gemini.app`

### 第 1 步：初始化独立虚拟环境与 `~/.gemini-devkit` 软链
```bash
cd /path/to/gemini-desktop-devkit
python3 installer/gemini_devkit_setup.py bootstrap --repo /path/to/your-repo
```
该命令会自动创建 `.venv`（安装 `mcp`、`httpx`、`pyyaml`、`pytest`），并建立跨仓库软链 `~/.gemini-devkit -> <本包路径>`。

### 第 2 步：注册到 `Gemini.app`（三选一）

#### 方式 A：直接复制粘贴（最简单，零权限依赖）
在 `Gemini.app` 中打开 **设置（Settings）→ 应用 / 扩展（Apps & Extensions）→ 添加自定义应用（Add Custom App）→ 本地 MCP（Local MCP）**，勾选 **允许完整文件访问（Allow full file access）**，分别填入：

1. **`dev-turbo`（必选，18 工具零弹窗主引擎）**：
   - 名称：`dev-turbo`
   - 命令（零环境变量自适应版，自动探测 `~/.gemini-devkit/.venv` 与目标仓库）：
     ```bash
     /Users/<你的用户名>/.gemini-devkit/engine/run_dev_turbo_mcp.sh
     ```
   - 或固定仓库与 Python 的极速版（`<5ms` 免探测）：
     ```bash
     /usr/bin/env DEVKIT_REPO_DIR=/path/to/your-repo DEVKIT_PYTHON=/Users/<你的用户名>/.gemini-devkit/.venv/bin/python PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 /Users/<你的用户名>/.gemini-devkit/engine/run_dev_turbo_mcp.sh
     ```

2. **`agy-fast`（可选，零 `node_modules` 依赖）**：
   - 名称：`agy-fast`
   - 命令：
     ```bash
     /Users/<你的用户名>/.gemini-devkit/mcp-servers/agy-fast/run_agy_fast_mcp.sh
     ```

3. **`ast-grep`（可选，需先 `brew install ast-grep`）**：
   - 名称：`ast-grep`
   - 命令：
     ```bash
     /Users/<你的用户名>/.gemini-devkit/mcp-servers/ast-grep-mcp/run_ast_grep_mcp.sh
     ```

#### 方式 B：交互式剪贴板向导（自动替换本机真实路径）
```bash
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/your-repo --interactive
```

#### 方式 C：CUA 自动化填表
```bash
python3 installer/gemini_devkit_setup.py install-mcp --repo /path/to/your-repo
```

### 第 3 步：端到端 stdio JSON-RPC 握手验收
```bash
python3 installer/gemini_devkit_setup.py verify --repo /path/to/your-repo
```
看到 `"ok": true` 且 `"tool_count": 18` 即说明 `dev-turbo` 全免弹窗注解与 18 工具注册全部就绪。
