# Gemini App Desktop 通用极速开发与架构防漏工具方案

> 版本: 1.3.0 | 日期: 2026-12-11 | 状态: active  
> 适用范围: macOS `Gemini.app`（`com.google.GeminiMacOS`）Task 模式 + 任意代码仓库（Python / TypeScript / Go / Rust / Monorepo）

---

## 1. 背景与核心工程痛点

在云端驱动的 `Gemini.app` Desktop Task 模式中执行大型全栈架构设计、算法优化与多波次编码时，传统工作流面临四大痛点：

1. **云端—本机高频往返延迟**：串行单文件探查动辄消耗 10+ 轮往返与数分钟等待。
2. **外置 MCP 确认弹窗打断**：未声明只读免确认注解或通过外置 MCP 泛搜会触发人工确认框，打断自动化流水线。
3. **大型跨波次改造的 6 类结构性漏检**：
   - 未追踪全量生产调用方默认参数（如 `plant=None`）与兄弟事件入口（单选 vs 多选、`pointerup` vs `pointermove`）；
   - `verify_cmd` 自定义钩子短路导致跨模块架构门禁（如 `ModuleAPI` 边界、依赖清单最低版本下限）漏跑；
   - SQL 改写未核对既有迁移索引**前导列**，或主键重映射违反 PostgreSQL 非延迟外键写序；
   - Python 大整数位剥离循环（`while m: m & -m`）在目标规模 $N_{\text{target}}$ 下退化为 $O(W^2)$；
   - Three.js / WebGL 共享材质仅按 `material.uuid` 缓存导致跨零件串色，或滑块 `useEffect` cleanup 清空 `clippingPlanes` 引发每帧双倍 Shader 重编译；
   - 设计文档引用失效代码路径，或 `>= 15` 文件大波次缺少冷启动独立审查即自评 `implemented`。
4. **新项目接入与多工具同步繁琐**：缺少一键生成 `.gemini-devkit.json`、`.agent/workflows/` 及镜像本地 `.claude/skills/` 的自动化命令。

---

## 2. 四层通用架构设计

```mermaid
flowchart LR
    L1["L1 本地极速与防漏引擎<br/>dev_turbo / audit_engine / patch_engine / swarm_ctl"] --> L2["L2 9工具零弹窗 MCP 层<br/>dev-turbo + 可选 agy-fast / ast-grep / cua-driver"]
    L2 --> L3["L3 13大通用全局 Skill<br/>gemini-design / gemini-workflow / dev-engine / swarm / gemini-ponytail 全家桶"]
    L3 --> L4["L4 仓库本地 SSOT 适配层<br/>.gemini-devkit.json (gate_cmds) + .agent/workflows + .claude/skills"]
```

| 层级 | 核心资产 | 职责边界 |
| :--- | :--- | :--- |
| **L1 本地极速引擎** | `engine/dev_turbo.py`、`audit_engine.py`、`patch_engine.py`、`swarm_ctl.py` | `<0.5s` 上下文探针、`<0.3s` 3 跳静态审计雷达（含 Python 大位集与 Three.js 3D WebGL 陷阱）、`trace --callers-only`、`debt` 账本、`check-docs` 文档路径校验、`<30ms` AST 原子补丁、`verify_cmd + gate_cmds` 联动门禁 |
| **L2 零弹窗 MCP 层** | `dev-turbo`（9 个 `readOnlyHint=True, destructiveHint=False` 工具）及外置目录模板 | 日常默认优先内置免确认工具 + `RequiresNetworkAccess: false` 离线脚本；`dev-turbo` MCP 提供 9 个零弹窗本机加速原语 |
| **L3 通用全局 Skill 层** | `skills/*/SKILL.md`（13 项全覆盖） | 闭环覆盖架构设计（`gemini-design`）、工作流编排（`gemini-workflow`）、并行蜂群（`gemini-swarm`）、极简编码与审查审计（`gemini-ponytail` / `review` / `audit` / `debt`）、前端设计、深度调研与媒体归档 |
| **L4 仓库本地 SSOT 层** | `.gemini-devkit.json`、`.agent/workflows/`、`AGENTS.md`、`.claude/skills/` | 通过 `init-config` 与 `sync-local-skills` 一键初始化；项目独有规则与门禁命令通过 `hooks.gate_cmds` 声明式接入 |

---

## 3. 目标项目可插拔接入契约（`.gemini-devkit.json`）

可通过 `gemini_devkit_setup.py init-config --repo /path/to/repo` 自动探测生成：

- `skill_roots`：默认扫描 `.claude/skills`、`.cursor/skills`、`.agents/skills`；
- `verify_lanes`：可插拔配置 `python_syntax`、`ruff_undefined`、`tsc`、`pytest`、`vitest`；
- `guardrails`：
  - `max_new_file_lines`（默认 `1000`）与 `monolith_baseline`；
  - `forbid_ts_any`（默认 `true`）与 `check_ts_relative_imports`（默认 `true`，`<5ms` 拦截断链相对导入）；
  - `check_doc_code_paths`（默认 `true`，自动拦截 Markdown 文档中不存在的本地代码路径 `MISSING_DOC_CODE_PATH`）；
- `hooks`：
  - `design_pack_cmd` / `audit_pack_cmd` / `verify_cmd`：桥接项目级专属极速守护进程；
  - **`gate_cmds`**：无论是否配置 `verify_cmd` 均强制联动的架构/边界/清单门禁列表（支持 `when_prefix` 按改动路径前缀按需触发）。

---

## 4. CUA 自动化与纯手工双通道安全原则

1. **绝不篡改 `Gemini.app` 内部 SQLite/CoreData 数据库**：仅以 `mode=ro` 只读计算幂等 Diff。
2. **双通道自由切换**：既支持 `cua-driver` 无障碍树自动化录入，也支持零系统权限要求的 `manual-guide --interactive` 剪贴板向导。
3. **密钥零落盘**：所有 Token / API Key 仅通过环境变量注入，预览产物自动掩码脱敏。
