# Gemini App Desktop v2.0 双平面极速开发与 Cloud VM 蜂群架构方案

> 版本: 2.1.1 | 日期: 2026-12-25 | 状态: active  
> 适用范围: macOS `Gemini.app`（`com.google.GeminiMacOS`）Task 模式 + Cloud VM 沙箱 + 任意代码仓库（Python / TypeScript / Go / Rust / Monorepo）

---

## 1. 背景与 v2.0 架构重构目标

相比 IDE 内置代理（如 Antigravity），macOS `Gemini.app` Desktop 同时具备**本机文件夹连接**与**云端 Linux VM 沙箱**两个执行平面，但也面临三大固有差距：

1. **双平面弹窗矛盾**：当 Mac 已连接工作区时，父代理在云端直接调用 `execute_bash` 会触发敏感确认弹窗；而纯云端 `invoke_subagent` 没有挂载 Mac 目录，可无弹窗自由运行 Linux Bash/Git/Pytest。
2. **上下文与模型优势错配**：盲目沿用“80 次微型片段读取”浪费 Gemini 的 **1M+ 长上下文**与 **Prefix KV-Cache**；同时前端/规划未充分释放 Gemini 原生**多模态视觉与 PDF 理解**能力。
3. **技能膨胀与仓库耦合**：旧版 13 个技能存在功能重叠（如 3 个 ponytail 技能与重复参考卡），且脚本路径硬编码在特定仓库下导致跨项目失效。

**v2.0.0 的核心解法**：确立严格的**双平面职责边界**、将 13 技能精炼为 **9 大正交技能**、扩展 `dev-turbo` 至 **12 个零弹窗原语**，并完成 100% 通用化与 `~/.gemini-devkit` 跨仓库软链。

---

## 2. 双平面与四层通用架构

```mermaid
flowchart LR
    subgraph Mac["本机 Mac 平面（父代理 · 零 Cloud execute_bash）"]
        L1["L1 极速引擎 & Cloud 补丁桥<br/>dev_turbo / dev_turbo_v2 / patch_engine"] --> L2["L2 12工具零弹窗 MCP<br/>dev_domain_pack / dev_apply_patch / dev_task_tick"]
    end
    subgraph Cloud["Gemini Cloud VM 平面（纯云端 subagent · 自由 execute_bash）"]
        W1["Cloud Worker 1..N<br/>解包 -> 改码 -> pytest + _ast_probes -> stage_for_device(.patch)"]
        R1["Cold-Start Cloud Reviewer<br/>6类红队审计 -> <=4KB 结构化报告"]
    end
    L2 -- "client:view_file(AsUri=true) -> contrib:// (--cloud-testable)" --> W1
    L2 -- "client:view_file(AsUri=true) -> contrib:// (review_3hop.md)" --> R1
    W1 -- "contrib:// (.patch) -> client:write_to_file -> dev_apply_patch" --> L1
```

| 层级 | 核心资产 | 职责边界 |
| :--- | :--- | :--- |
| **L1 本地极速引擎 + Cloud 桥** | `engine/dev_turbo.py`、`dev_turbo_v2.py`、`audit_engine.py`、`patch_engine.py`、`swarm_ctl.py` | 1M+ `domain-pack` 确定性打包、原子 `apply-patch`（含语法回滚）、`<10ms` `task-tick`、`<0.3s` 3 跳静态雷达、`trace --callers-only`、`debt` 账本与并发门禁 |
| **L2 13 工具零弹窗 MCP 层** | `dev-turbo`（13 个 `readOnlyHint=True, destructiveHint=False` 工具，含 `dev_swarm_board`）及可选外部 MCP | 日常优先本地离线命令与 13 个免确认 MCP 原语，杜绝中断式确认弹窗 |
| **L3 9 大正交全局 Skill 层** | `skills/*/SKILL.md`（9 项零重叠） | 完整覆盖 `workspace` / `plan` / `code` / `swarm` / `workflow` / `review` / `frontend` / `multimodal` / `research` |
| **L4 仓库本地 SSOT 适配层** | `.gemini-devkit.json`、`.agent/workflows/`、`AGENTS.md`、`.claude/skills/` | 通过 `init-config` 与 `sync-local-skills` 一键初始化；业务专属权限映射、巨石基线、镜像规则与门禁均声明式接入 |

---

## 3. Gemini 模型原生能力释放设计

1. **1M+ 长上下文 `domain-pack`**：替代 20+ 次碎片读取，一次性打包目标模块 + 1–2 跳导入 + 匹配单测（默认 `120 KB`，按路径确定性排序、零易变时间戳），既消除跨文件猜签名，又天然适配 **Prefix KV-Cache**。
2. **Cloud VM 可测试蜂群（`--cloud-testable`）**：`pack_repo_snapshot.py --auto-3hop --cloud-testable` 自动打包单测、`conftest.py`、`pyproject.toml` 与 `_ast_probes.py`；纯云端 Worker 在交付 `.patch` 前就在云端 Linux VM 跑完真实单测与静态探针，Mac 端通过 `dev_turbo.py apply-patch` 原子合入。
3. **原生多模态闭环**：`gemini-plan` 与 `gemini-multimodal` 直接解析 PDF 规范/线框图/架构图；`gemini-frontend` 引入 Playwright 渲染截图 → Gemini 视觉自检修复闭环。

---

## 4. 目标项目可插拔接入契约（`.gemini-devkit.json`）

- `cloud_core_files`：声明同步进 Cloud 快照的额外核心契约文件；
- `guardrails`：支持 `max_new_file_lines`、`monolith_baseline`、`boundary_baseline`、`permission_map_path`、`high_risk_paths`、`mirror_sync_rules`、`forbid_ts_any`、`check_ts_relative_imports`、`check_doc_code_paths`；
- `hooks`：支持 `design_pack_cmd`、`audit_pack_cmd`、`verify_cmd` 及按改动前缀触发的 `gate_cmds`。
