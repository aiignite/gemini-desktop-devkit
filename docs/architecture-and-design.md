# Gemini App Desktop 通用极速开发与文件操作设计工具方案

> 版本: 1.0 | 日期: 2026-12-07 | 状态: active  
> 适用范围: macOS `Gemini.app`（`com.google.GeminiMacOS`）Task 模式 + 任意代码仓库（Python / TypeScript / Go / Rust / Monorepo）

---

## 1. 背景与核心性能瓶颈

在云端驱动的 `Gemini.app` Desktop Task 模式中执行复杂软件分析、架构设计与多文件编码时，常规串行工作流面临三大瓶颈：

1. **云端—本机高频往返延迟**：每次单文件读取或目录枚举都触发一次完整的「云端推理 → 下发本机 → 回传重算上下文」（5–15 秒/轮），串行探索 10 轮即可消耗数分钟。
2. **自定义 MCP 审批弹窗打断**：未显式声明只读/非破坏性注解（`ToolAnnotations`）的 MCP 工具会被客户端默认按高风险弹窗拦截，导致自动化流水线频繁卡顿。
3. **跨机器/跨项目配置成本高**：在每台新电脑或新团队成员的 `Gemini.app` 上手工逐个填写 5 个本地 MCP 启动命令与环境变量、逐个导入 6 套全局 Skill 既繁琐又极易出错。

---

## 2. 四层通用架构设计

```mermaid
flowchart LR
    L1["L1 本地极速引擎<br/>dev_turbo / patch_engine / swarm_ctl"] --> L2["L2 零弹窗 MCP 执行层<br/>dev-turbo / agy-fast / ast-grep / cua-driver"]
    L2 --> L3["L3 6大通用全局 Skill<br/>dev-engine / file-ops / skill-router / swarm / ui / research"]
    L3 --> L4["L4 仓库本地 SSOT 适配层<br/>.gemini-devkit.json + .claude/.cursor/.agents/skills"]
```

| 层级 | 核心资产 | 职责边界 |
| :--- | :--- | :--- |
| **L1 本地极速引擎** | `engine/dev_turbo.py`、`patch_engine.py`、`swarm_ctl.py` | 单轮 `<0.5s` 聚合项目地图与符号大纲、32KB 预算精确切片、`<30ms` 零行号锚点/AST 补丁、多路并发验证与蜂群看板镜像 |
| **L2 零弹窗 MCP 层** | `dev-turbo`、`agy-fast`、`ast-grep`、`cua-driver`（可选 `aidrivenote`） | 统一只读免弹窗注解，将高频检索、语法树查询、批量原子改码与 GUI 驱动下沉为确定性本机工具 |
| **L3 通用全局 Skill 层** | `skills/*/SKILL.md`（6 项） | 编排 `/plan → /fast → /swarm` 生命周期、右侧栏 `task.md` 分层实时打勾协议、大文件防 OOM 纪律与多轨深度调研 |
| **L4 仓库本地 SSOT 层** | 目标仓库 `.gemini-devkit.json`、`AGENTS.md`、`.claude/skills/` 等 | 各项目独有的架构规范、测试命令与领域技能仍留在目标仓库内，由 `repo-skill-router` 按需实时直读，实现零上下文膨胀 |

---

## 3. 目标项目可插拔接入契约（`.gemini-devkit.json`）

工具包默认**零配置即可工作**（自动识别常见目录、忽略构建产物、提取 Python/TS/Go/Rust/MD 符号大纲）。如需定制项目级验证命令或技能根目录，在目标仓库根目录放置 `.gemini-devkit.json`（参考 `config/devkit.config.example.json`）：

- `skill_roots`：默认扫描 `.claude/skills`、`.cursor/skills`、`.agents/skills`；
- `verify_lanes`：可插拔配置 `python_syntax`、`ruff_undefined`、`tsc`、`pytest`、`vitest` 命令模板；
- `guardrails`：配置 `max_new_file_lines`（默认 `1000`）与 `forbid_ts_any`（默认 `true`）。

---

## 4. CUA 自动化配置安全原则

1. **绝不直接篡改 `Gemini.app` 内部数据库**：`~/Library/Application Support/com.google.GeminiMacOS/Data/custom-local-mcp-servers.store` 属于应用内部 CoreData/SwiftData 存储。安装器仅以 SQLite `mode=ro` 只读探测当前列表用于幂等 Diff，所有写操作均由 `cua-driver` 通过 `Gemini.app` 原生 UI 完成。
2. **默认半自动安全闸门**：当 `Gemini.app` 弹出「完整文件访问权限」或「连接确认」对话框时，默认暂停交由用户目视确认；仅在受信任本机显式指定 `--auto-approve` 时自动勾选通过。
3. **密钥零落盘、零硬编码**：所有 API Token / Key 仅从环境变量动态注入，生成的 `dist/mcp-resolved.json` 与 `dist/mcp-preview.md` 自动执行掩码脱敏。
