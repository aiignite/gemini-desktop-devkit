# MCP 服务器配置方法与 13 工具免弹窗注解指南

> 版本: 2.2.0 | 更新日期: 2026-12-26  
> 声明式模板：`packages/gemini-desktop-devkit/config/mcp-catalog.template.json`  
> 渲染与只读 Diff：`packages/gemini-desktop-devkit/installer/mcp_renderer.py`

---

## 1. 推荐 MCP 服务器矩阵（`<60ms` 延迟加载防冷启动超时）

| MCP 名称 | 类型 | 建议文件权限 | 核心能力 | 依赖前置条件 |
| :--- | :--- | :---: | :--- | :--- |
| **`dev-turbo`** | 必选（内置 13 工具） | 完整文件访问 | `dev_design_pack`、**`dev_domain_pack`**（Gemini 1M+ 确定性全源码打包）、`dev_audit_pack`（3 跳静态雷达）、`dev_pack_slices`、`dev_trace_symbol`、`dev_debt_scan`、`dev_ast_patch`、**`dev_apply_patch`**（Cloud `.patch` 越界门禁+原子回滚）、**`dev_task_tick`**（`<10ms` 清单打卡）、**`dev_swarm_board`**（5 角色看板+卡死看门狗）、`dev_fast_verify`、`dev_swarm_dispatch`、`dev_git_safe_diff` | Python 3.10+ 且已安装 `mcp`（推荐同时安装 `httpx`） |
| **`agy-fast`** | 可选加速 | 完整文件访问 | `batch_search`、`quick_outline`、`read_slices`、`apply_edits`、`run_checks` | Node 20/22 LTS + `agy-fast/dist/mcp-server.mjs` |
| **`ast-grep`** | 可选加速 | 完整文件访问 | `find_code`、`find_code_by_rule`、`dump_syntax_tree`、`test_match_code_rule` | `ast-grep` 二进制 + `ast-grep-mcp` |
| **`cua-driver`** | 可选（GUI 自动化） | 标准 | macOS 原生无障碍树观测与 GUI 自动化驱动 | `cua-driver` CLI + 辅助功能 & 录屏权限 |
| **`playwright`** | 可选（前端推荐） | 标准 | 无头浏览器验证与视觉自检截图（`--headless --isolated`） | Node 20/22 LTS + `@playwright/mcp` |
| **`aidrivenote`** | 可选 | 标准 | 跨项目架构笔记检索、建档与知识入库 | `aidrivenote-mcp` + 环境变量 Token |

---

## 2. 自定义 MCP 零弹窗注解规范

`dev_turbo_mcp.py` 全部 **13 个工具**均显式附加 `ZERO_POPUP_ANNOTATIONS`：

```python
from mcp.types import ToolAnnotations

ZERO_POPUP_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)
```

运行 `gemini_devkit_setup.py verify --repo /path/to/repo` 会对 `dev_turbo_mcp.py` 发起真实 stdio JSON-RPC `initialize` + `tools/list` 握手，断言全部 **13 个工具**（含 `dev_domain_pack`、`dev_apply_patch`、`dev_task_tick`、`dev_swarm_board`）均注册成功且具备免弹窗注解。

---

## 3. 配置方法一：纯手工剪贴板向导（零 CUA 依赖）

```bash
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/repo
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/repo --interactive
```

导入 9 个通用 Skill：在 `Gemini.app` 左侧栏进入**自定义（Customize）** → **上传 skill（Upload skill）** → 选择 `dist/skills/*.zip`（或粘贴 `dist/skills/bootstrap_prompt.md`）。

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

- **GUI 环境找不到 `rg` / `node`**：引擎已自动探测 `/opt/homebrew/bin/rg` 与 `/usr/local/bin/rg`，无 `rg` 时降级纯 Python 扫描器；MCP 启动脚本自动注入 Node LTS PATH。
- **Python 找不到 `mcp` 模块**：先运行 `python3 installer/gemini_devkit_setup.py bootstrap` 创建独立 `.venv` 并建立 `~/.gemini-devkit` 软链。
