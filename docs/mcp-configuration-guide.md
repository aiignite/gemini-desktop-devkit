# MCP 服务器配置方法与 9 工具免弹窗注解指南

> 版本: 1.3.0 | 更新日期: 2026-12-11  
> 声明式模板：`config/mcp-catalog.template.json`  
> 渲染与只读 Diff：`installer/mcp_renderer.py`

---

## 1. 推荐 MCP 服务器矩阵（`<60ms` 延迟加载防冷启动超时）

| MCP 名称 | 类型 | 建议文件权限 | 核心能力 | 依赖前置条件 |
| :--- | :--- | :---: | :--- | :--- |
| **`dev-turbo`** | 必选（内置 9 工具） | 完整文件访问 | `dev_design_pack`、`dev_audit_pack`（3 跳 + Python AST/大位集 + 3D WebGL 静态雷达）、`dev_pack_slices`、`dev_trace_symbol`（`[DEF]`/`[CALL]` + `callers_only`）、`dev_debt_scan`（`shortcut:` 账本与缺失触发器检测）、`dev_ast_patch`、`dev_fast_verify`（联动 `gate_cmds` 与文档路径校验）、`dev_swarm_dispatch`、`dev_git_safe_diff` | Python 3.10+ 且已安装 `mcp`（推荐同时安装 `httpx`） |
| **`agy-fast`** | 可选加速 | 完整文件访问 | `batch_search`、`quick_outline`、`read_slices`、`apply_edits`、`run_checks` | Node 20/22 LTS + `agy-fast/dist/mcp-server.mjs` |
| **`ast-grep`** | 可选加速 | 完整文件访问 | `find_code`、`find_code_by_rule`、`dump_syntax_tree`、`test_match_code_rule` | `ast-grep` 二进制 + `ast-grep-mcp` |
| **`cua-driver`** | 可选（GUI 自动化） | 标准 | macOS 原生无障碍树观测与 GUI 自动化驱动 | `cua-driver` CLI + 辅助功能 & 录屏权限 |
| **`playwright`** | 可选（前端项目推荐） | 标准 | 无头浏览器验证（`--headless --isolated`）：Accessibility 快照与 Console/Network 异常捕获 | Node 20/22 LTS + `@playwright/mcp` |
| **`aidrivenote`** | 可选 | 标准 | 跨项目架构笔记检索、建档与知识入库 | `aidrivenote-mcp` + `AIDRIVENOTE_BASE_URL` & `AIDRIVENOTE_API_TOKEN` |

---

## 2. 自定义 MCP 零弹窗注解规范

在 `Gemini.app` 中，日常开发流水线默认优先采用**内置免确认工具 + `RequiresNetworkAccess: false` 离线脚本**；当注册并使用本地 `dev-turbo` MCP 时，全部 9 个工具均显式附加 `ZERO_POPUP_ANNOTATIONS`：

```python
from mcp.types import ToolAnnotations

ZERO_POPUP_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)
```

运行 `gemini_devkit_setup.py verify --repo /path/to/repo` 会自动对 `dev_turbo_mcp.py` 发起真实 stdio JSON-RPC `initialize` + `tools/list` 握手，断言全部 **9 个工具**（含 `dev_audit_pack`、`dev_trace_symbol`、`dev_debt_scan`）均注册成功且具备 `readOnlyHint=True` 与 `destructiveHint=False`。

---

## 3. 配置方法一：纯手工剪贴板向导（零 CUA 依赖，最稳妥）

```bash
# 生成按 Gemini.app 表单顺序排版的速查卡片 dist/MANUAL_SETUP.md
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/repo

# 开启交互式剪贴板辅助（依次自动 pbcopy 名称 / 命令 / 说明，直接 Cmd+V 粘贴）
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/repo --interactive
```

导入 13 个通用 Skill：
- 在 `Gemini.app` 左侧栏进入**自定义（Customize）** → 点击**上传 skill（Upload skill）** → 选择 `dist/skills/*.zip`；
- 或直接复制 `dist/skills/bootstrap_prompt.md` 到对话中一键批量注册。

---

## 4. 配置方法二：CUA 自动化装配

```bash
python3 installer/gemini_devkit_setup.py doctor --repo /path/to/repo
python3 installer/gemini_devkit_setup.py install-mcp --repo /path/to/repo --dry-run
python3 installer/gemini_devkit_setup.py install-mcp --repo /path/to/repo
python3 installer/gemini_devkit_setup.py install-skills --skill-mode ui
```

---

## 5. 常见故障排查

- **GUI 环境找不到 `rg` / `node`**：`dev_turbo.py` 与 `audit_engine.py` 已内置自动探测 `/opt/homebrew/bin/rg` 与 `/usr/local/bin/rg`，无 `rg` 时自动无缝降级到纯 Python 扫描器；MCP 启动脚本显式注入 Node LTS PATH。
- **Python 找不到 `mcp` 模块**：先运行 `python3 installer/gemini_devkit_setup.py bootstrap` 创建独立 `.venv`。
