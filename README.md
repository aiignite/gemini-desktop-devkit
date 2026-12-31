# Gemini Desktop DevKit (`gemini-desktop-devkit`)

面向 **macOS Google `Gemini.app`（Task 模式）** 与 **Gemini 云端沙箱（Cloud VM）** 的通用化极速开发、双平面并行蜂群、Gemini 原生长上下文/多模态工程化与 **CUA/纯手工双通道装配**独立工具包。

> **当前版本：`v2.4.4`（2026-12-29）**｜详见 [版本演进与优化记录 (`CHANGELOG.md`)](CHANGELOG.md)  
> 100% 通用化零业务硬编码（业务专属配置通过 `.gemini-devkit.json` 与 `.gemini-ops-policy.json` 声明式注入），可开箱用于任意 Python / TypeScript / Go / Rust / Monorepo 代码仓库；内置 **9 大正交全局 Skill（MCP 优先低往返 + Gemini 原生蜂群「3 必选核心 + 1 按需架构师」+ Wave-1 零 `materialize_contrib` 并行微片 + Turn-1 重叠并行审查）**、**随包自包含 MCP 套件（`dev-turbo` 18 工具全免弹窗主引擎 + `ops-bridge` 11 工具策略门禁运维/DB/HTTP/Docker/SSH/脚本 MCP + 内置 `agy-fast` + 内置 `ast-grep-mcp`）**、**防卡死熔断看门狗 + Gemini.app 右侧 Overview `client:write_to_file` 实时联动看板**与 `~/.gemini-devkit` 跨仓库可移植软链。

---

## 核心能力一览

| 维度 | 包含组件 | 解决的痛点 |
| :--- | :--- | :--- |
| **本地极速引擎 + Cloud 补丁桥 + 18 工具零弹窗 MCP** | `engine/dev_turbo.py`、`dev_turbo_v2.py`、`turbo_batch.py`、`audit_engine.py`、`patch_engine.py`、`swarm_ctl.py`、`dev_turbo_mcp.py` | 面向 Gemini 1M+ 长上下文的 `domain-pack` 全源码确定性打包（Prefix KV-Cache 友好）、`dev_inline_shards`（Review/Audit 干净提交兜底 + Wave-1 并行编码微片）、`dev_batch_search`、`dev_run_checks`、`dev_plan_pack`、`dev_snapshot_pack`、`dev_ast_patch` 单回合内联验证、`apply-patch --allowed-files` 越界拦截与语法回滚、`swarm-board` 看门狗与右侧看板联动 |
| **11 工具零弹窗运维/网络/DB 桥接 MCP (`ops-bridge`)** | `mcp-servers/ops-bridge/ops_bridge_mcp.py`、`policy.py`、`drivers_{db,net,sys}.py`、`vault.py`、`redactor.py`、`audit.py` | 通过声明式 `.gemini-ops-policy.json` 白名单与脱敏审计，提供零弹窗 DB 查询/Schema、本机与白名单 HTTP 探测/下载、Docker/SSH/端口诊断及 `.venv` Python/脚本执行 |
| **9 大正交通用全局 Skill** | `gemini-workspace`、`gemini-plan`、`gemini-code`、`gemini-swarm`、`gemini-workflow`、`gemini-review`、`gemini-frontend`、`gemini-multimodal`、`gemini-research` | 彻底消除重叠技能与双平面弹窗矛盾：Mac 父代理严格只跑本地离线命令与 `contrib://` 零 Token 传包；纯云端 `invoke_subagent` 自由使用 Cloud VM `execute_bash` 跑 `pytest` + `_ast_probes.py` 并导出可原子回合的 `.patch` |
| **跨仓库可移植性与零硬编码** | `~/.gemini-devkit` 软链 + `.gemini-devkit.json` + `examples/aiignite-plm.gemini-devkit.example.json` | 全部 9 个技能按 `${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}` 三级自动寻址；权限映射、巨石基线、镜像同步与云端核心文件均由目标项目 `.gemini-devkit.json` 声明 |
| **CUA 自动化 / 纯手工双模装配器** | `installer/gemini_devkit_setup.py` + `cua_automator.py` + `skill_packager.py` | 一键 `bootstrap` / `init-config` / `sync-local-skills` / `build` / `verify`，支持 `cua-driver` 无障碍树自动填表或零权限 `manual-guide --interactive` 剪贴板向导 |

---

## 目录结构

```text
gemini-desktop-devkit/
├── README.md                              # 本入口文档
├── CHANGELOG.md                           # 版本演进记录 (v1.0.0 -> v2.4.4)
├── config/
│   ├── devkit.config.example.json         # 通用目标项目 .gemini-devkit.json 模板
│   └── mcp-catalog.template.json          # 7 大 MCP 声明式配置模板
├── examples/
│   ├── aiignite-plm.gemini-devkit.example.json  # 企业级全栈项目声明式配置样例
│   └── ops-policy.example.json            # ops-bridge 策略白名单模板
├── engine/
│   ├── dev_turbo.py                       # 架构映射 / 上下文探针 / 3跳审计 / trace / debt / check-docs / verify
│   ├── dev_turbo_v2.py                    # Gemini 1M+ domain-pack / 原子 apply-patch / <10ms task-tick
│   ├── audit_engine.py                    # <0.3s 3 跳拓扑 + Python AST + Three.js 3D WebGL + TS 死文件雷达
│   ├── patch_engine.py                    # 零行号锚点 + Python/TS AST 符号级原子补丁
│   ├── swarm_ctl.py                       # 多智能体蜂群协调与看板镜像
│   ├── turbo_batch.py                     # 并发 batch_search / run_checks / 单回合 plan_pack / snapshot / inline_shards 封装
│   ├── dev_turbo_mcp.py                   # 18 工具全免弹窗本地 MCP Server (v1/v2 兼容，SSOT)
│   └── run_dev_turbo_mcp.sh               # 自适应 Node LTS / Python venv 启动脚本
├── mcp-servers/                           # 开箱即用内置 MCP 套件（新用户克隆即可配套部署，详见 mcp-servers/README.md）
│   ├── README.md                          # 全部内置 & 可选 MCP 一键部署速查表
│   ├── dev-turbo/run_dev_turbo_mcp.sh     # 指向 engine/run_dev_turbo_mcp.sh 的统一入口
│   ├── ops-bridge/                        # 内置 11 工具策略门禁运维/DB/HTTP/Docker/SSH/脚本 MCP
│   ├── agy-fast/                          # 内置零依赖 agy-fast (MIT v0.3.4) dist/mcp-server.mjs + run_agy_fast_mcp.sh
│   └── ast-grep-mcp/                      # 内置 ast-grep-mcp (MIT) main.py + run_ast_grep_mcp.sh
├── skills/                                # 9 大正交通用 Skill（严格符合 Gemini.app UploadSkill 规则）
│   ├── gemini-workspace/                  # 双平面路由 + 驻留脚本 (verify_seams_and_gates / _ast_probes / _cache_store / md_to_canvas_html)
│   ├── gemini-plan/                       # 契约优先 /plan + design_preflight.py + freeze_signatures.py + 多模态规格解析
│   ├── gemini-code/                       # 高完整性编码 + 反同义反复 TDD + YAGNI (--standard/--lean/--strict)
│   ├── gemini-swarm/                      # Cloud VM 可测试并行蜂群 + KV-Cache 共享前缀模板
│   ├── gemini-workflow/                   # .agent/workflows/*.md 编排 + pack_repo_snapshot.py (--cloud-testable)
│   ├── gemini-review/                     # 4 模合一红队门禁 (diff/spec/audit/debt) + build_3hop_review_pack.py + 唯一 SSOT 参考卡
│   ├── gemini-frontend/                   # 前端工程 + Playwright 截图 -> Gemini 多模态视觉自检闭环
│   ├── gemini-multimodal/                 # PDF/线框图/截图工程摄取 + 生成媒体归档与 ffprobe 校验
│   └── gemini-research/                   # 多轨道并发深度调研 + 零 Token Canvas HTML 报告
├── installer/                             # 基于 cua-driver / 纯手工双模自动化装配 CLI
├── docs/                                  # 架构设计、Skill 手册、MCP 指南与 CUA 自动化手册
└── tests/                                 # 离线自动化测试套件（含零 PLM 泄漏与版本一致性门禁）
```

---

## 5 分钟快速上手

### 0. 初始化独立环境与 `~/.gemini-devkit` 可移植软链
```bash
pip install -e .
# 推荐：自动创建独立 .venv（安装 mcp / httpx / pyyaml / pytest）并建立 ~/.gemini-devkit 软链：
python3 installer/gemini_devkit_setup.py bootstrap --repo /path/to/your-repo
```

### 0.5 配套 MCP 一分钟部署到 `Gemini.app`（`dev-turbo` + 内置 `agy-fast` / `ast-grep`）
运行完 `bootstrap` 后，所有配套 MCP 源码与启动脚本均已通过 `~/.gemini-devkit` 就位。在 `Gemini.app` 中进入 **设置 → 应用/扩展 → 添加自定义应用 → 本地 MCP**（勾选 **允许完整文件访问**），直接粘贴即可（详见 [`docs/mcp-configuration-guide.md`](docs/mcp-configuration-guide.md) 与 [`mcp-servers/README.md`](mcp-servers/README.md)）：

| MCP 名称 | 是否必选 | 粘贴到 `Gemini.app` 的启动命令（将 `<user>` 替换为本机用户名） |
| :--- | :---: | :--- |
| **`dev-turbo`**（18 工具主引擎） | **必选** | `/Users/<user>/.gemini-devkit/engine/run_dev_turbo_mcp.sh`（或加 `/usr/bin/env DEVKIT_REPO_DIR=<repo> DEVKIT_PYTHON=/Users/<user>/.gemini-devkit/.venv/bin/python ...` 极速免探测） |
| **`agy-fast`**（5 工具加速，已内置） | 可选 | `/Users/<user>/.gemini-devkit/mcp-servers/agy-fast/run_agy_fast_mcp.sh` |
| **`ast-grep`**（4 工具 AST，已内置） | 可选 | `/Users/<user>/.gemini-devkit/mcp-servers/ast-grep-mcp/run_ast_grep_mcp.sh`（需先 `brew install ast-grep`） |

### 1. 为任意新项目生成 `.gemini-devkit.json`、工作流与本地技能镜像
```bash
python3 installer/gemini_devkit_setup.py init-config --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py sync-local-skills --repo /path/to/your-repo
```

### 2. 环境体检、打包 9 大 Skill 与渲染 MCP 配置
```bash
python3 installer/gemini_devkit_setup.py doctor --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py build --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py diff --repo /path/to/your-repo
```

### 3. 日常高频本地 CLI 速查（100% 免确认弹窗、`RequiresNetworkAccess: false`）
```bash
# Gemini 1M+ 确定性全源码域打包（1-2 跳导入 + 匹配单测，Prefix KV-Cache 友好）
python3 engine/dev_turbo.py domain-pack src/auth src/billing --budget-kb 120 --repo /path/to/your-repo

# 原子应用 Cloud VM 子代理产出的 .patch（自动 git apply --check + AST/JSON 校验失败回滚）
python3 engine/dev_turbo.py apply-patch /tmp/worker_1.patch /tmp/worker_2.patch --repo /path/to/your-repo

# <10ms 更新规划清单 task.md（串联在验证命令后零额外往返）
python3 engine/dev_turbo.py task-tick --file /path/to/task.md --done "Wave 1" --active "Wave 2"

# 打包 Cloud VM 可测试快照（自动携带匹配单测、conftest/pyproject 与 _ast_probes.py）
python3 skills/gemini-workflow/scripts/pack_repo_snapshot.py --repo /path/to/your-repo --auto-3hop --cloud-testable --out /tmp/swarm_snap.tar.gz

# 3 跳静态审计雷达 / 全调用方追踪 / 技术债账本 / 并发验证
python3 engine/dev_turbo.py audit-pack src/ --repo /path/to/your-repo
python3 engine/dev_turbo.py trace "<symbol>" --callers-only --repo /path/to/your-repo
python3 engine/dev_turbo.py debt --strict --repo /path/to/your-repo
python3 engine/dev_turbo.py verify <changed_files...> --repo /path/to/your-repo
```

### 4. 配置与原地热更新到 `Gemini.app`（内置技能存储接口 / 纯手工 / CUA）
- **会话内零 UI 原地无损替换 / 新增技能（推荐日常升级）**：`Gemini.app` 会话内受宿主进程自保护（`SECURITY_BLOCKED`）限制无法用 CUA 自控点击界面，且 UI 上传同名 `.zip` 会报「已存在」。在已连接仓库的 Task 对话中直接粘贴 `dist/skills/bootstrap_prompt.md`（或指令「按双平面无损流程原地更新/新增 `<skill>`」），代理会先加载 `skill-updater` / `skill-creator` 门禁，将本机多文件技能镜像至云端沙箱 `skills/<name>/` 后经 `skills:update_skill(skill_dir=...)` / `skills:save_skill(skill_dir=...)` 免删重无损同步全部 `SKILL.md` + `references/` + `scripts/` 并即时生效（详见 [`docs/skills-reference.md` 第 3 节](docs/skills-reference.md)）。

```bash
# 方式 A：零 CUA 依赖纯手工向导（注：界面手工覆盖同名 .zip 需先在「自定义 -> 技能」删除旧项再上传）
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/your-repo --interactive
python3 installer/gemini_devkit_setup.py install-skills --skill-mode manual

# 方式 B：外部终端 CUA 一键 UI 自动化导入
python3 installer/gemini_devkit_setup.py install-mcp --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py install-skills --skill-mode ui
```

### 5. 端到端握手与合规验收（9 技能 + 18 工具 stdio JSON-RPC 握手）
```bash
python3 installer/gemini_devkit_setup.py verify --repo /path/to/your-repo
```

---

## 延伸阅读

- [架构与双平面优化方案 (`docs/architecture-and-design.md`)](docs/architecture-and-design.md)
- [9 大通用全局 Skill 文档与打包规范 (`docs/skills-reference.md`)](docs/skills-reference.md)
- [MCP 服务器配置与 18 工具免弹窗注解指南 (`docs/mcp-configuration-guide.md`)](docs/mcp-configuration-guide.md)
- [内置 MCP 服务器套件说明 (`mcp-servers/README.md`)](mcp-servers/README.md)
- [CUA 自动化装配指南 (`docs/cua-automation-guide.md`)](docs/cua-automation-guide.md)
