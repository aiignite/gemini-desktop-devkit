# 9 大正交通用全局 Skill 文档与打包规范手册

> 版本: 2.4.1 | 更新日期: 2026-12-28  
> 对应源码目录：`packages/gemini-desktop-devkit/skills/`（9 大正交技能，按 `${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}` 三级可移植寻址，100% 剥离特定业务硬编码）  
> 打包校验器：`packages/gemini-desktop-devkit/installer/skill_packager.py`（自动排除 `__pycache__` / `*.pyc`）

---

## 1. 9 大正交全局 Skill 全景矩阵

| Skill 名称（kebab-case） | 定位与职责（与 v1.x 映射） | 随包脚本 / 参考卡 | 典型触发场景 |
| :--- | :--- | :--- | :--- |
| **`gemini-workspace`** | 双平面路由（Mac 零 Cloud Bash + 纯云端沙箱）、Turn-1 `dev-turbo` MCP 展开、`domain-pack` 长上下文、批量改码与离线 HTML 预览 | `scripts/{verify_seams_and_gates.py,_ast_probes.py,_cache_store.py,md_to_canvas_html.py}` | 几乎所有本地仓库任务的基础伴随技能、快速文件/Git/HTML 排障 |
| **`gemini-plan`** | 契约优先 `/plan` 蓝图设计：1 轮 `dev_plan_pack` + `design_preflight` + AST 冻结签名 + PDF/线框图多模态摄取（默认 Phase 1 止步待批） | `scripts/{design_preflight.py,freeze_signatures.py}`、`references/{blueprint-9section-spec.md,host-agent-and-3d-rules.md}` | `>=3` 文件新功能、跨栈架构设计、`/plan` |
| **`gemini-code`** | 高完整性编码 + 反同义反复 TDD + YAGNI 纪律，支持 `--standard` / `--lean` / `--strict` 三档与 `dev_ast_patch` 单回合内联验证 | `references/trust-boundary-and-host-io.md` | `<=15` 文件单代理实现，或作为 `gemini-swarm` 单 Worker 编码契约 |
| **`gemini-swarm`** | Gemini 原生 Cloud VM 蜂群（「3 必选核心 `@lead / @worker-* / Wave-3 @tester & @reviewer` + 1 按需 `@planner`」）：右侧 Overview 扁平同步、`<= 28 KB` 内联极速通道、Delta Re-Verify 与 `--allowed-files` 越界强门禁 | `references/worker-prompt-template.md`（Template 1..4 + 4B） | `>15` 文件、`>=3` 层（Agent/BE/FE）或显式多代理并行任务 |
| **`gemini-workflow`** | `.agent/workflows/*.md` 可复用流水线引擎 + `--cloud-testable` 快照打包 + 自动单代理/蜂群路由 | `scripts/{workflow_runner.py,pack_repo_snapshot.py}`、`references/workflow-file-schema.md` | 保存/回放多阶段工程工作流、端到端 Plan→Code/Swarm→Review |
| **`gemini-review`** | 4 模合一只读红队质量门禁：`diff` / `spec` / `audit` / `debt`，6 类缺陷猎杀 + `<= 28 KB` 内联极速包冷启动云端复核 | `scripts/build_3hop_review_pack.py`、`references/redteam-6classes-and-format.md`（唯一 SSOT） | 代码评审、蓝图审查、全仓体检、技术债盘点 |
| **`gemini-frontend`** | 高完成度 Web UI 设计与实现 + Playwright 渲染截图 → Gemini 多模态视觉自检修复闭环 | 无（优先复用宿主仓库设计系统） | 新建工作台/看板/交互画布、界面重构与视觉打磨 |
| **`gemini-multimodal`** | 多模态工程摄取（PDF 规范/架构图/线框图/Bug 截图解析）+ 生成媒体归档与 `ffprobe` 校验 | 无 | 看图/读 PDF 生成设计或修 Bug、归档图片/配音/视频交付件 |
| **`gemini-research`** | 多轨道并发深度调研、一手证据矩阵与离线 Canvas HTML 报告交付 | 复用 `md_to_canvas_html.py` | 架构选型对比、技术标准调研、竞品生态分析 |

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

## 3. 打包、新增与原地无损替换规范（双平面内置存储接口 vs UI 导入）

### 3.1 为什么优先使用 `Gemini.app` 内置技能存储接口（会话内零 UI 热替换 / 新增）
- **规避宿主进程自控拦截**：在 `Gemini.app` 会话内部，`com.google.GeminiMacOS` 属于受保护的宿主系统进程，桌面 UI 自动化（CUA `open_app`）会被 `SECURITY_BLOCKED` 拒绝自控。
- **规避界面上传同名冲突**：`Gemini.app` 界面手工上传同名 `.zip` 会提示「已存在 / already exists」，必须先手工删除旧技能再重新上传；而内置接口 `skills:update_skill` 支持**免删重原地无损替换**（保留启用状态并完整覆盖全部附属文件），`skills:save_skill` 支持**直接新增技能**，落库后当前会话与新会话即时生效。

### 3.2 双平面多文件原地无损替换 / 新增 5 步标准流程
> **核心铁律**：`skills:save_skill(skill_dir=...)` 与 `skills:update_skill(name=..., skill_dir=...)` 的 `skill_dir` 参数解析的是**云端沙箱工作区目录**，严禁直接传入本机 Mac 路径（`/Users/...`），同时已连接本机目录的父会话严禁调用云端 `execute_bash`（防确认弹窗）。

1. **前置加载技能管理门禁**：在调用写接口前，先通过 `lookup_skills` 加载内置 `skill-creator`（新增技能时）或 `skill-updater`（更新已有技能时，同时先读取目标旧技能），否则服务端门禁会拦截写操作。
2. **单文件技能（仅 `SKILL.md`）**：用 `client:view_file` 读取本机 `skills/<name>/SKILL.md`：
   - **新增技能**：调用 `skills:save_skill(content=...)`（若返回 `already_exists`，切勿静默覆盖，需先向用户确认后再改调 `skills:update_skill`）；
   - **原地更新**：调用 `skills:update_skill(name="<name>", content=...)`。
3. **多文件技能（含 `references/` 或 `scripts/`，严禁传 `content` 以免丢失附属文件）**：
   - 按 `dist/skills/manifest.json` 的 `files` 清单，用 `client:view_file` 读取本机 `skills/<name>/` 下的每个文本/脚本文件，通过云端 `write_to_file(Overwrite=True)` 按相同相对路径镜像写入云端沙箱目录 `<cloud_workspace>/skills/<name>/<rel_path>`（若包含二进制或 `>45 KB` 大文件，使用 `client:view_file(AsUri=True)` → `materialize_contrib` 零拷贝转存，全程零 `execute_bash` 弹窗）；
   - **新增多文件技能**：调用 `skills:save_skill(skill_dir="<cloud_workspace>/skills/<name>")`；
   - **原地无损替换多文件技能**：调用 `skills:update_skill(name="<name>", skill_dir="<cloud_workspace>/skills/<name>")`。
4. **在线回读校验**：调用 `lookup_skills` 核对最新正文与 `file_names` 清单，并对多文件技能调用 `get_skill_resources` 抽检 `references/` 与 `scripts/` 已完整落库。
5. **一键批量提示词**：`build` 会自动将上述双平面 5 步规则及 9 个技能的文件清单渲染至 `dist/skills/bootstrap_prompt.md`，粘贴到已连接仓库的 Task 对话即可自动执行。

### 3.3 离线 `.zip` 打包、手工 UI 覆盖上传与跨工具镜像同步

```bash
# 1. 校验并打包全部 9 个 Skill 为 dist/skills/*.zip + 生成双平面 bootstrap_prompt.md + 建立 ~/.gemini-devkit 软链
python3 packages/gemini-desktop-devkit/installer/gemini_devkit_setup.py build --repo /path/to/repo

# 2. 导出手工导入路径与 bootstrap_prompt.md（或外部终端运行 --skill-mode ui / chat-bootstrap）
python3 packages/gemini-desktop-devkit/installer/gemini_devkit_setup.py install-skills --skill-mode manual

# 3. 将 9 个通用技能镜像到目标仓库 .claude/skills/（供 Claude Code / Cursor 共享）
python3 packages/gemini-desktop-devkit/installer/gemini_devkit_setup.py sync-local-skills --repo /path/to/repo
```
- **界面手工覆盖同名 `.zip` 提示**：在 `Gemini.app` 左侧栏 **自定义 → 技能** 中若需手工导入新版 `.zip`，请先删除列表中同名旧项，再点击 **上传 skill → 从文件或文件夹上传**（文件框内按 `Cmd+Shift+G` 粘贴 `dist/skills/<name>.zip` 路径回车即可）。
