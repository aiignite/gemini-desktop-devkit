# MCP 服务器配置方法与 18 工具免弹窗注解指南

> 版本: 2.4.5 | 更新日期: 2027-01-02  
> 内置 MCP 套件目录：`mcp-servers/`（含 `dev-turbo`、`ops-bridge`、`agy-fast`、`ast-grep-mcp`，详见 [`mcp-servers/README.md`](../mcp-servers/README.md)）  
> 声明式模板：`config/mcp-catalog.template.json`  
> 渲染与只读 Diff：`installer/mcp_renderer.py`

---

## 1. 配套 MCP 服务器矩阵（内置开箱即用 vs 按需外部）

`gemini-desktop-devkit` 已将最核心的 **4 套本地 MCP 源码/单文件包与自适应启动脚本**直接随仓打包，新用户只需克隆本仓库并运行一次 `bootstrap`，即可在任意 macOS 机器上配套使用：

| MCP 名称 | 来源 / 包内路径 | 角色 | 建议文件权限 | 核心能力 | 运行前置依赖 |
| :--- | :--- | :---: | :---: | :--- | :--- |
| **`dev-turbo`** | **已内置**：`engine/dev_turbo_mcp.py` + `engine/run_dev_turbo_mcp.sh`（镜像入口：`mcp-servers/dev-turbo/run_dev_turbo_mcp.sh`） | **必选主引擎（18 工具）** | **完整文件访问** | 覆盖检索、符号切片、改码、并发验证、快照、审查分片、蜂群/GeminiShell 看板全链路（完整 18 工具见第 2 节） | Python 3.10+（`bootstrap` 自动安装 `mcp`、`httpx`、`pyyaml`） |
| **`ops-bridge`** | **已内置**：`mcp-servers/ops-bridge/ops_bridge_mcp.py` + `run_ops_bridge_mcp.sh` | **推荐运维/网络桥（11 工具）** | 标准 | 零弹窗数据库只读/跨库对比、Schema 探测与缓存自动失效、本地受控写入、白名单 HTTP/API 及 `save_to` 落盘、只读 SSH/Docker、端口探活、受控网络命令与 `.venv` Python 执行，内置 Fail-Closed 策略引擎与脱敏审计 | Python 3.10+（PostgreSQL 需 `psycopg2-binary` 或指向项目 `backend/.venv`） |
| **`agy-fast`** | **已内置**：`mcp-servers/agy-fast/`（零依赖单文件 `dist/mcp-server.mjs` + `run_agy_fast_mcp.sh`，MIT） | 可选加速（5 工具） | 完整文件访问 | `batch_search`、`quick_outline`、`read_slices`、`apply_edits`、`run_checks` | Node.js `>= 20`（`brew install node@22`） |
| **`ast-grep`** | **已内置**：`mcp-servers/ast-grep-mcp/`（`main.py` + `run_ast_grep_mcp.sh`，MIT） | 可选加速（4 工具） | 完整文件访问 | `find_code`、`find_code_by_rule`、`dump_syntax_tree`、`test_match_code_rule` | `ast-grep` CLI（`brew install ast-grep`）+ `bootstrap` `.venv` |
| **`cua-driver`** | 外部原生二进制（`~/.local/bin/cua-driver`） | 可选（GUI 自动化） | 标准 | macOS 无障碍树观测与 GUI 自动化装配 | `curl -fsSL https://cua.ai/install.sh \| sh` + 辅助功能/录屏权限 |
| **`playwright`** | 目标项目 `node_modules` 或 `npx @playwright/mcp` | 可选（前端推荐） | 标准 | 无头浏览器 UI 校验与多模态自检截图（`--headless --isolated`） | Node.js `>= 20` + `@playwright/mcp` |
| **`aidrivenote`** | 外部私有知识库服务 | 可选 | 标准 | 跨项目架构笔记检索、建档与知识入库 | `aidrivenote-mcp` + `AIDRIVENOTE_BASE_URL` / `AIDRIVENOTE_API_TOKEN` |

> **选型建议**：如果追求最简配置，**仅注册 `dev-turbo` 一个 MCP** 即已内置并行检索（`dev_batch_search`）、并发校验（`dev_run_checks`）、原子补丁（`dev_ast_patch`）与三模内联分片（`dev_inline_shards`），完全满足日常编码、Review 与 Swarm 需求；`agy-fast` 与 `ast-grep` 作为可选补充已内置随取随用。

---

## 2. `dev-turbo` 全部 18 个免弹窗工具与注解规范

`engine/dev_turbo_mcp.py` 全部 **18 个工具**均显式声明 `ZERO_POPUP_ANNOTATIONS`，并采用 `<60ms` 延迟加载架构防止 `Gemini.app` 冷启动超时：

```python
from mcp.types import ToolAnnotations

ZERO_POPUP_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)
```

| 分类 | 工具名 | 核心用途 |
| :--- | :--- | :--- |
| **批量检索与上下文摄取** | `dev_batch_search`、`dev_domain_pack`、`dev_design_pack`、`dev_pack_slices`、`dev_trace_symbol` | 单回合最多 20 路并行检索；Gemini 1M+ 确定性全源码域打包；`<= 32 KB` 精准切片；调用链去噪追踪 |
| **规划、快照与三模内联分片** | `dev_plan_pack`、`dev_snapshot_pack`、`dev_inline_shards` | `/plan` 单回合预检包；Cloud VM `.tar.gz` 3 跳快照；**`<= 26 KB` Review/Audit（干净提交自动兜底 `HEAD~1..HEAD` + 空包硬阻断）与 Wave-1 Worker 并行编码微片（零 `materialize_contrib`）** |
| **原子改码与补丁回合** | `dev_ast_patch`、`dev_apply_patch`、`dev_git_safe_diff` | 单回合原子多文件写入/补丁+内联验证；Cloud `.patch` `Owned Files` 越界门禁与回滚；免疫全局 difftool 的安全 diff |
| **校验、审计与技术债** | `dev_fast_verify`、`dev_run_checks`、`dev_audit_pack`、`dev_debt_scan` | 并发语法/ruff/单测/缝隙门禁；紧凑并发命令执行器；3 跳静态雷达；`shortcut:` 技术债账本 |
| **蜂群看板与本地并发** | `dev_swarm_board`、`dev_task_tick`、`dev_swarm_dispatch` | Swarm Overview 进度实时同步 + 看门狗 + 红队 `Ship` 门禁；`<10ms` `task.md` 勾选；本地 API 并行 Worker 派发 |

---

## 3. 新用户完整部署步骤（3 种方式任选）

### 第 0 步：初始化独立虚拟环境与 `~/.gemini-devkit` 可移植软链（必做一次）
```bash
git clone https://github.com/aiignite/gemini-desktop-devkit.git
cd gemini-desktop-devkit
python3 installer/gemini_devkit_setup.py bootstrap --repo /path/to/your-repo
```
该命令会自动完成两件事：
1. 在包内创建独立 `.venv` 并安装 `mcp`、`httpx`、`pyyaml`、`pytest`（同时服务 `dev-turbo` 与内置 `ast-grep-mcp`）。
2. 建立跨仓库软链 `~/.gemini-devkit -> <本包绝对路径>`（确保所有技能和 MCP 路径在切换不同项目时稳定不变）。

> 若需使用内置 `agy-fast` 或 `ast-grep`，确保本机已有：`brew install node@22 ripgrep ast-grep`。

### 方式一：直接复制粘贴到 `Gemini.app`（最快捷、零 CUA 权限）
打开 `Gemini.app` → **设置（Settings）** → **应用 / 扩展（Apps & Extensions）** → **添加自定义应用（Add Custom App）** → **本地 MCP（Local MCP）**，勾选 **允许完整文件访问（Allow full file access）**，填入：

1. **`dev-turbo`（必选，18 工具主引擎）**
   - 名称：`dev-turbo`
   - 极简零环境变量命令（推荐，自动探测 `~/.gemini-devkit/.venv` 与当前仓库）：
     ```bash
     /Users/<你的用户名>/.gemini-devkit/engine/run_dev_turbo_mcp.sh
     ```
   - 或固定仓库 + Python 零探测极速版（`<5ms` 启动）：
     ```bash
     /usr/bin/env DEVKIT_REPO_DIR=/path/to/your-repo DEVKIT_PYTHON=/Users/<你的用户名>/.gemini-devkit/.venv/bin/python PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 /Users/<你的用户名>/.gemini-devkit/engine/run_dev_turbo_mcp.sh
     ```

2. **`agy-fast`（可选，已内置单文件零依赖包）**
   - 名称：`agy-fast`
   - 命令：
     ```bash
     /Users/<你的用户名>/.gemini-devkit/mcp-servers/agy-fast/run_agy_fast_mcp.sh
     ```

3. **`ast-grep`（可选，已内置 `main.py`）**
   - 名称：`ast-grep`
   - 命令：
     ```bash
     /Users/<你的用户名>/.gemini-devkit/mcp-servers/ast-grep-mcp/run_ast_grep_mcp.sh
     ```

### 方式二：纯手工交互式剪贴板向导（自动解析本机真实路径并复制到剪贴板）
```bash
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/your-repo --interactive
```
> 导出的 `dist/MANUAL_SETUP.md` 会自动将 `DEVKIT_DIR`、`PYTHON_BIN`、`NODE_LTS_BIN`、`AGY_FAST_ENTRY`、`AST_GREP_MCP_ENTRY` 解析为本机已验证的绝对路径（优先指向本包内置 `mcp-servers/`）。

### 方式三：CUA 自动化装配（需安装 `cua-driver`）
```bash
python3 installer/gemini_devkit_setup.py doctor --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py install-mcp --repo /path/to/your-repo --dry-run
python3 installer/gemini_devkit_setup.py install-mcp --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py install-skills --skill-mode ui
```

---

## 4. 端到端握手验收与常见故障排查

### 端到端验证命令
```bash
python3 installer/gemini_devkit_setup.py verify --repo /path/to/your-repo
```
`verify` 会对 `engine/dev_turbo_mcp.py` 发起真实 stdio JSON-RPC `initialize` + `tools/list` 握手，断言 **18 个工具全部注册成功且零缺失免弹窗注解**。

### 常见问题排查
- **会话里看不到 `dev_*` 工具**：
  1. 在 `Gemini.app` 新开 Task 会话中确认自定义应用里 `dev-turbo` 开关已启用；
  2. `Gemini.app` 将自定义 MCP 放入延迟工具表（`custom_local_mcp__dev[-_]turbo*:dev_*`），最新版 `gemini-workspace` 技能会在 Turn 1 自动调用 `retriever:expand_tools` 批量展开。
- **GUI 环境找不到 `rg` / `node` / `ast-grep`**：三个启动脚本（`run_dev_turbo_mcp.sh`、`run_agy_fast_mcp.sh`、`run_ast_grep_mcp.sh`）均已自动注入 `/opt/homebrew/opt/node@22/bin`、`/opt/homebrew/bin`、`~/.local/bin`，且内置 `NODE_OPTIONS=--max-old-space-size=8192`。
- **Python 找不到 `mcp` 或 `yaml` 模块**：重新运行 `python3 installer/gemini_devkit_setup.py bootstrap --repo /path/to/your-repo` 即可补齐 `.venv` 依赖并修复 `~/.gemini-devkit` 软链。
