# 9 大正交通用全局 Skill 文档与打包规范手册

> 版本: 2.1.1 | 更新日期: 2026-12-25  
> 对应源码目录：`packages/gemini-desktop-devkit/skills/`（9 大正交技能，按 `${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}` 三级可移植寻址，100% 剥离特定业务硬编码）  
> 打包校验器：`packages/gemini-desktop-devkit/installer/skill_packager.py`（自动排除 `__pycache__` / `*.pyc`）

---

## 1. 9 大正交全局 Skill 全景矩阵

| Skill 名称（kebab-case） | 定位与职责（与 v1.x 映射） | 随包脚本 / 参考卡 | 典型触发场景 |
| :--- | :--- | :--- | :--- |
| **`gemini-workspace`** | 双平面路由（Mac 零 Cloud Bash + 纯云端沙箱）、`domain-pack` 长上下文、本地技能发现、批量改码与离线 HTML 预览（合并 `file-ops` + `domain-router`） | `scripts/{verify_seams_and_gates.py,_ast_probes.py,_cache_store.py,md_to_canvas_html.py}` | 几乎所有本地仓库任务的基础伴随技能、快速文件/Git/HTML 排障 |
| **`gemini-plan`** | 契约优先 `/plan` 蓝图设计：1 轮 `domain-pack` + `design_preflight` + AST 冻结签名 + PDF/线框图多模态摄取（默认 Phase 1 止步待批） | `scripts/{design_preflight.py,freeze_signatures.py}`、`references/{blueprint-9section-spec.md,host-agent-and-3d-rules.md}` | `>=3` 文件新功能、跨栈架构设计、`/plan` |
| **`gemini-code`** | 高完整性编码 + 反同义反复 TDD + YAGNI 纪律，支持 `--standard` / `--lean` / `--strict` 三档（合并 `dev-engine` + `ponytail`） | `references/trust-boundary-and-host-io.md` | `<=10` 文件单代理实现，或作为 `gemini-swarm` 单 Worker 编码契约 |
| **`gemini-swarm`** | 5 角色 Cloud VM 蜂群编排（`@lead / @planner / @worker-* / @monitor / @tester & @reviewer`）：`BOARD.md` 看门狗看板、`CONTRACT_GAP` 动态重规划、共享 KV-Cache 前缀与 `--allowed-files` 补丁越界强门禁 | `references/worker-prompt-template.md`（5 角色模板） | `>10` 文件、多层级（Agent/BE/FE）或显式多代理并行任务 |
| **`gemini-workflow`** | `.agent/workflows/*.md` 可复用流水线引擎 + `--cloud-testable` 快照打包 + 自动单代理/蜂群路由 | `scripts/{workflow_runner.py,pack_repo_snapshot.py}`、`references/workflow-file-schema.md` | 保存/回放多阶段工程工作流、端到端 Plan→Code/Swarm→Review |
| **`gemini-review`** | 4 模合一只读红队质量门禁：`diff` / `spec` / `audit` / `debt`，6 类缺陷猎杀 + 冷启动云端复核（合并 `ponytail-review`/`audit`/`debt`） | `scripts/build_3hop_review_pack.py`、`references/redteam-6classes-and-format.md`（唯一 SSOT） | 代码评审、蓝图审查、全仓体检、技术债盘点 |
| **`gemini-frontend`** | 高完成度 Web UI 设计与实现 + Playwright 渲染截图 → Gemini 多模态视觉自检修复闭环（升级自 `frontend-design`） | 无（优先复用宿主仓库设计系统） | 新建工作台/看板/交互画布、界面重构与视觉打磨 |
| **`gemini-multimodal`** | 多模态工程摄取（PDF 规范/架构图/线框图/Bug 截图解析）+ 生成媒体归档与 `ffprobe` 校验（升级自 `media-intake`） | 无 | 看图/读 PDF 生成设计或修 Bug、归档图片/配音/视频交付件 |
| **`gemini-research`** | 多轨道并发深度调研、一手证据矩阵与离线 Canvas HTML 报告交付（精炼自 `deep-research`） | 复用 `md_to_canvas_html.py` | 架构选型对比、技术标准调研、竞品生态分析 |

---

## 2. `Gemini.app` `UploadSkill` 严格校验规范

`skill_packager.py` 对所有技能包执行 6 项硬约束校验：
1. 根目录存在 `SKILL.md`；
2. 合法 YAML Frontmatter（`---` 包裹）；
3. 必填 `name` 且严格符合 `kebab-case`；
4. 目录名与 `name` 完全一致；
5. 必填精炼 `description` 且 `<= 500` 字符；
6. 闭合 `---` 后具备非空可执行指令正文（且打包自动剔除 `__pycache__` 与 `*.pyc`）。

---

## 3. 打包、导入与跨工具本地镜像同步

```bash
# 1. 校验并打包全部 9 个 Skill 为 dist/skills/*.zip + 建立 ~/.gemini-devkit 软链
python3 packages/gemini-desktop-devkit/installer/gemini_devkit_setup.py build --repo /path/to/repo

# 2. 导入到 Gemini.app（支持 ui / chat-bootstrap / manual）
python3 packages/gemini-desktop-devkit/installer/gemini_devkit_setup.py install-skills --skill-mode manual

# 3. 将 9 个通用技能镜像到目标仓库 .claude/skills/（供 Claude Code / Cursor 共享）
python3 packages/gemini-desktop-devkit/installer/gemini_devkit_setup.py sync-local-skills --repo /path/to/repo
```
