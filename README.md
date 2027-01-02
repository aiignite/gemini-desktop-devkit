# Gemini Desktop DevKit (`gemini-desktop-devkit`)

面向 **macOS Google `Gemini.app`（Task 模式）**、**GeminiShell** 与 **Gemini 云端沙箱（Cloud VM）** 的通用化极速开发、双平面并行蜂群、Gemini 原生长上下文/多模态工程化与 **CUA / 纯手工双通道装配**独立工具包。

> **当前版本：`v2.4.5`（2027-01-02）**｜详见 [版本演进与优化记录 (`CHANGELOG.md`)](CHANGELOG.md)  
> 100% 通用化零业务硬编码（业务规则通过 `.gemini-devkit.json` 与 `.gemini-ops-policy.json` 声明式注入），开箱适配任意 Python / TypeScript / Go / Rust / Monorepo 代码仓库；内置 **9 大正交全局 Skill**、**4 套随包自包含 MCP（`dev-turbo` 18 工具主引擎 + `ops-bridge` 11 工具策略门禁运维/DB/HTTP/Docker/SSH/脚本桥 + `agy-fast` + `ast-grep-mcp`）**、**1-Turn 符号级精准切片与并发门禁验证**、**Gemini.app Overview + GeminiShell `.agent/swarm/board.json` 双端实时看板联动**与 `~/.gemini-devkit` 跨仓库可移植软链。

---

## v2.4.x 最新亮点

- **1-Turn AST/花括号符号切片（`dev_pack_slices`）**：直接传 `path/file.py:SymbolName` 或 `path/file.ts:applySettings`，单回合提取完整函数/类体（无需先跑 outline 再猜行号，彻底杜绝截断函数体与多轮翻页）。
- **并发验证 + 智能错误截断（`dev_ast_patch` / `dev_fast_verify`）**：`run_verify`（`pytest`/`vitest`/增量 `tsc`）与 `verify_seams_and_gates` 并发执行；通过通道压缩至 `<= 240` 字摘要，失败通道保留头尾栈信息（`1120 + 2000` 字）不丢根因。
- **GeminiShell & Overview 双端实时看板联动**：`dev_swarm_board`（多代理蜂群）与 `dev_task_tick`（单代理任务）在同步 Mac `artifacts/planner/task.md` 的同时，自动输出标准 `<repo>/.agent/swarm/board.json`（含 `wave`、`checklist` 与 `@lead`/`@worker-*`/`@reviewer` 实时状态）。
- **11 工具零弹窗运维/网络桥（`ops-bridge` MCP）**：声明式 `.gemini-ops-policy.json` 白名单 + Fail-Closed 策略守卫 + 密钥脱敏 + JSONL 审计；支持 PG 连接池断链自动重连、`SAVEPOINT` 权限隔离、Schema 缓存自动失效、以及大查询/大响应 `save_to` 落盘防上下文膨胀。
- **双平面（Cloud VM ↔ Mac）高韧性提速**：4 个技能脚本全量真进程内缓存调用（热执行 `< 1 ms`）；单文件 `dev_inline_shards` 提速 **9×（~25 ms）**；`dev_apply_patch` 支持 `partial_ok` 隔离单补丁冲突；`dev_ast_patch` 支持整文件覆写 `expected_sha256` 乐观锁、原生字节级 CRLF 保真、`.json`/`.toml` 预校验与 `"delete": true`；`--cloud-testable` 自动内嵌 `.snapshot_meta/bootstrap.sh` 与 TS/React 1-hop 导入闭包。
- **抗截断 MCP 工具描述与极简静态 HTML 预览**：全部 29 个 MCP 工具描述消除句中英文句点（避免 `Gemini.app` 延迟工具目录提前截断），并内置单测门禁；`md_to_canvas_html.py` 默认输出干净全宽单栏静态 HTML（`--with-toc` 按需开启左侧目录）。

---

## 核心能力一览

| 维度 | 包含组件 | 解决的痛点 |
| :--- | :--- | :--- |
| **18 工具零弹窗主引擎 (`dev-turbo`)** | `engine/dev_turbo.py`、`dev_turbo_v2.py`、`turbo_batch.py`、`inline_shards.py`、`audit_engine.py`、`patch_engine.py`、`swarm_ctl.py`、`swarm_board_html.py`、`dev_turbo_mcp.py` | 1-Turn 符号切片（`dev_pack_slices`）、Gemini 1M+ 全源码确定性打包（`dev_domain_pack`）、`<= 26 KB` Review/Audit/Wave-1 Worker 内联分片（`dev_inline_shards`）、并发检索与校验（`dev_batch_search`/`dev_run_checks`/`dev_fast_verify`）、单回合 AST 改码+并发验证（`dev_ast_patch`）、`partial_ok` 原子补丁回合（`dev_apply_patch`）、Overview + GeminiShell 实时看板与看门狗（`dev_swarm_board`/`dev_task_tick`） |
| **11 工具策略门禁运维/网络桥 (`ops-bridge`)** | `mcp-servers/ops-bridge/ops_bridge_mcp.py`、`policy.py`、`drivers_{db,net,sys}.py`、`vault.py`、`redactor.py`、`audit.py` | 通过声明式 `.gemini-ops-policy.json` Fail-Closed 白名单、密钥脱敏与审计日志，提供零弹窗 DB 只读/跨库对比、Schema 探测、受控本地写库、HTTP 探测/下载、`save_to` 大结果落盘、只读 SSH/Docker、端口探活及项目 `.venv` Python/脚本执行 |
| **9 大正交通用全局 Skill** | `gemini-workspace`、`gemini-plan`、`gemini-code`、`gemini-swarm`、`gemini-workflow`、`gemini-review`、`gemini-frontend`、`gemini-multimodal`、`gemini-research` | 严格 `< 6.5 KB` 体积与正交边界（`description <= 500` 字双语触发 + Skip 负触发）：Turn-1 双层按需展开 MCP、未挂 MCP 时自动切换 1-Command CLI 批量快路径、Mac 父代理零弹窗 + Cloud 子代理自由跑测出补丁 |
| **跨仓库可移植性与零硬编码** | `~/.gemini-devkit` 软链 + `.gemini-devkit.json` + `.gemini-ops-policy.json` | 全部 9 个技能按 `${GEMINI_DEVKIT_HOME:-$HOME/.gemini-devkit}` 三级自动寻址；权限映射、巨石基线、验证通道、DB/HTTP 白名单均由目标项目声明式注入 |
| **CUA 自动化 / 纯手工双模装配器** | `installer/gemini_devkit_setup.py`、`cua_automator.py`、`skill_packager.py`、`mcp_renderer.py` | 一键 `bootstrap` / `init-config` / `sync-local-skills` / `build` / `verify`（9 技能 + 29 工具双 MCP stdio 握手验收），支持 `cua-driver` 自动填表或零权限 `manual-guide --interactive` 剪贴板向导 |

---

## 9 大技能路由速查

| 技能 | 核心定位 | 典型触发场景 |
| :--- | :--- | :--- |
| **`gemini-workspace`** | 双平面总路由 + MCP 两层展开 + HTML 预览 | 仓库级任务底座（Turn-1 展开 Core 6 `dev_*`，按需追加 `ops_*`） |
| **`gemini-plan`** | 契约优先 `/plan` 架构师（Lite 契约卡 / 9 节双形态蓝图） | `>= 3` 文件功能设计、跨层方案比选、AST 签名冻结、PDF/线框图转规格 |
| **`gemini-code`** | 高完整性编码引擎（`<= 15` 文件，`<= 5` 文件原地快环） | Bug 修复、单/双层功能实现与重构（`--standard` / `--lean` / `--strict`） |
| **`gemini-swarm`** | Cloud VM 并行蜂群（`3 必选核心 + 1 按需架构师` + 双红队） | `> 15` 文件、`>= 3` 栈层或显式多代理并行开发 + Wave-3 `@tester`/`@reviewer` |
| **`gemini-review`** | 4 模合一红队门禁（`diff` / `spec` / `audit` / `debt`） | PR/提交审查、蓝图预审、全仓体检、5 阶证据链爆炸半径证伪、`shortcut:` 债扫描 |
| **`gemini-workflow`** | `.agent/workflows/*.md` 执行器 + `--cloud-testable` 快照打包 | 保存/回放多阶段流水线与端到端 `Plan -> Code -> Review` 编排 |
| **`gemini-frontend`** | Bespoke UI 工程 + Playwright 多模态视觉自检闭环 | 页面/看板/工作台搭建、界面重构与截图自查 |
| **`gemini-multimodal`** | 多模态工程摄取与生成媒体归档校验 | PDF 规格/架构图/报错截图解析、图片/音频/视频产物 `ffprobe` 校验归档 |
| **`gemini-research`** | 多轨道并发深度调研 + 证据矩阵 + 离线 Canvas 报告 | 广度技术选型、架构对比、竞品与生态深度调查 |

---

## 目录结构

```text
gemini-desktop-devkit/
├── README.md                              # 本入口文档
├── CHANGELOG.md                           # 版本演进记录 (v1.0.0 -> v2.4.5)
├── config/
│   ├── devkit.config.example.json         # 通用目标项目 .gemini-devkit.json 模板
│   └── mcp-catalog.template.json          # 7 大 MCP 声明式配置模板
├── examples/
│   ├── aiignite-plm.gemini-devkit.example.json  # 企业级全栈项目声明式配置样例
│   └── ops-policy.example.json            # ops-bridge Fail-Closed 策略白名单模板
├── engine/
│   ├── dev_turbo.py                       # 架构映射 / 上下文探针 / 符号切片 / 3跳审计 / trace / debt / verify
│   ├── dev_turbo_v2.py                    # Gemini 1M+ domain-pack / 原子 apply-patch / task-tick / GeminiShell board.json
│   ├── inline_shards.py                   # <= 26 KB Review/Audit/Wave-1 Worker 分片器引擎与符号微切片
│   ├── audit_engine.py                    # <0.3s 3 跳拓扑 + Python AST + Three.js 3D WebGL + TS 死文件雷达
│   ├── patch_engine.py                    # 符号范围解析 + CRLF 保真原子补丁 + SHA 乐观锁 + partial_ok 批量合入
│   ├── swarm_ctl.py                       # 多智能体蜂群协调与看板镜像
│   ├── swarm_board_html.py                # Overview 进度条与可选 HTML 看板渲染器
│   ├── turbo_batch.py                     # 进程内缓存技能执行 / 并发 batch_search / run_checks / plan_pack / snapshot
│   ├── dev_turbo_mcp.py                   # 18 工具全免弹窗本地 MCP Server (v1/v2 兼容，SSOT)
│   └── run_dev_turbo_mcp.sh               # 自适应 Node LTS / Python venv / SAFE_HOME 启动脚本
├── mcp-servers/                           # 4 套开箱即用内置 MCP 套件（详见 mcp-servers/README.md）
│   ├── README.md                          # 全部内置 & 可选 MCP 一键部署速查表
│   ├── dev-turbo/run_dev_turbo_mcp.sh     # 指向 engine/run_dev_turbo_mcp.sh 的统一入口
│   ├── ops-bridge/                        # 内置 11 工具策略门禁运维/DB/HTTP/Docker/SSH/脚本 MCP
│   ├── agy-fast/                          # 内置零依赖 agy-fast (MIT v0.3.4) dist/mcp-server.mjs + 启动脚本
│   └── ast-grep-mcp/                      # 内置 ast-grep-mcp (MIT) main.py + 启动脚本
├── skills/                                # 9 大正交通用 Skill（严格符合 Gemini.app UploadSkill 规则）
│   ├── gemini-workspace/                  # 双平面路由 + 驻留脚本 (verify_seams_and_gates / _ast_probes / _cache_store / md_to_canvas_html)
│   ├── gemini-plan/                       # 契约优先 /plan + design_preflight.py + freeze_signatures.py
│   ├── gemini-code/                       # 高完整性编码 + 1-Turn 符号切片 + 反同义反复 TDD + YAGNI
│   ├── gemini-swarm/                      # Cloud VM 并行蜂群 + Wave-3 双红队 + KV-Cache 共享前缀模板
│   ├── gemini-workflow/                   # .agent/workflows/*.md 编排 + pack_repo_snapshot.py (--cloud-testable + bootstrap.sh)
│   ├── gemini-review/                     # 4 模合一红队门禁 + pack_inline_review_shards.py + build_3hop_review_pack.py
│   ├── gemini-frontend/                   # 前端工程 + Playwright 截图 -> Gemini 多模态视觉自检闭环
│   ├── gemini-multimodal/                 # PDF/线框图/截图工程摄取 + 生成媒体归档与 ffprobe 校验
│   └── gemini-research/                   # 多轨道并发深度调研 + 离线静态 HTML 报告
├── installer/                             # 基于 cua-driver / 纯手工双模自动化装配 CLI
├── docs/                                  # 架构设计、Skill 手册、MCP 指南、ops-bridge 蓝图与 CUA 手册
└── tests/                                 # 离线自动化测试套件（112 项单测，含零业务泄漏/体积/版本/MCP 门禁）
```

---

## 5 分钟快速上手

### 0. 初始化独立环境与 `~/.gemini-devkit` 可移植软链
```bash
git clone https://github.com/aiignite/gemini-desktop-devkit.git
cd gemini-desktop-devkit
# 自动创建独立 .venv（安装 mcp / httpx / pyyaml / pytest）并建立 ~/.gemini-devkit 软链：
python3 installer/gemini_devkit_setup.py bootstrap --repo /path/to/your-repo
```

### 0.5 配套 MCP 一分钟部署到 `Gemini.app`（内置 4 套开箱即用）
运行完 `bootstrap` 后，所有配套 MCP 源码与启动脚本均已通过 `~/.gemini-devkit` 就位。在 `Gemini.app` 进入 **设置 → 应用/扩展 → 添加自定义应用 → 本地 MCP**（`dev-turbo` 勾选 **允许完整文件访问**），直接粘贴即可（详见 [`docs/mcp-configuration-guide.md`](docs/mcp-configuration-guide.md) 与 [`mcp-servers/README.md`](mcp-servers/README.md)）：

| MCP 名称 | 角色 | 粘贴到 `Gemini.app` 的启动命令（将 `<user>` 替换为本机用户名） |
| :--- | :---: | :--- |
| **`dev-turbo`**（18 工具主引擎） | **必选** | `/Users/<user>/.gemini-devkit/engine/run_dev_turbo_mcp.sh` |
| **`ops-bridge`**（11 工具 DB/HTTP/Docker/SSH/脚本桥） | **推荐** | `/Users/<user>/.gemini-devkit/mcp-servers/ops-bridge/run_ops_bridge_mcp.sh` |
| **`agy-fast`**（5 工具加速，零依赖内置） | 可选 | `/Users/<user>/.gemini-devkit/mcp-servers/agy-fast/run_agy_fast_mcp.sh` |
| **`ast-grep`**（4 工具 AST，已内置） | 可选 | `/Users/<user>/.gemini-devkit/mcp-servers/ast-grep-mcp/run_ast_grep_mcp.sh`（需 `brew install ast-grep`） |

> **启用 `ops-bridge` 白名单**：拷贝模板 `cp examples/ops-policy.example.json /path/to/your-repo/.gemini-ops-policy.json` 并按需填写只读 DB/HTTP/命令白名单（无配置或策略语法出错时自动 Fail-Closed 拒绝执行）。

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
# 1-Turn AST/花括号符号切片（支持行号范围与函数/方法/类名直接切片）
python3 engine/dev_turbo.py pack-slices --slices "src/auth.py:verify_token,src/ui.ts:applySettings" --repo /path/to/your-repo

# Gemini 1M+ 确定性全源码域打包（1-2 跳导入 + 匹配单测，Prefix KV-Cache 友好）
python3 engine/dev_turbo.py domain-pack src/auth src/billing --budget-kb 120 --repo /path/to/your-repo

# <= 26 KB 内联分片（diff / audit / Wave-1 worker 三模，干净提交自动兜底 HEAD~1..HEAD）
python3 engine/dev_turbo.py inline-shards --mode diff --max-kb 26 --shards 3 --repo /path/to/your-repo --json

# 原子应用 Cloud VM 子代理产出的 .patch（Owned Files 拦截 + AST/JSON/TOML 失败回滚）
python3 engine/dev_turbo.py apply-patch /tmp/worker_1.patch /tmp/worker_2.patch --repo /path/to/your-repo

# <10ms 更新规划清单 task.md 并自动同步 GeminiShell .agent/swarm/board.json
python3 engine/dev_turbo.py task-tick --file /path/to/task.md --done "Wave 1" --active "Wave 2"

# 打包 Cloud VM 可测试快照（自动携带单测、TS/React 1-hop 闭包、_ast_probes.py 与 .snapshot_meta/bootstrap.sh）
python3 skills/gemini-workflow/scripts/pack_repo_snapshot.py --repo /path/to/your-repo --auto-3hop --cloud-testable --out /tmp/swarm_snap.tar.gz

# 3 跳静态审计雷达 / 全调用方追踪 / 技术债账本 / 并发验证 / 全宽静态 HTML 预览
python3 engine/dev_turbo.py audit-pack src/ --repo /path/to/your-repo
python3 engine/dev_turbo.py trace "<symbol>" --callers-only --repo /path/to/your-repo
python3 engine/dev_turbo.py debt --strict --repo /path/to/your-repo
python3 engine/dev_turbo.py verify <changed_files...> --repo /path/to/your-repo
python3 skills/gemini-workspace/scripts/md_to_canvas_html.py report.md --out /tmp/report.html
```

### 4. 配置与原地热更新到 `Gemini.app`（内置技能存储接口 / 纯手工 / CUA）
- **会话内零 UI 原地无损替换 / 新增技能（推荐日常升级）**：在已连接仓库的 `Gemini.app` Task 对话中直接粘贴 `dist/skills/bootstrap_prompt.md`，代理会通过 `skills:update_skill` / `skills:save_skill` 免删重无损同步全部 `SKILL.md` + `references/` + `scripts/` 并即时生效（详见 [`docs/skills-reference.md` 第 3 节](docs/skills-reference.md)）。

```bash
# 方式 A：零 CUA 依赖纯手工向导（注：界面手工覆盖同名 .zip 需先删除旧项再上传）
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/your-repo --interactive
python3 installer/gemini_devkit_setup.py install-skills --skill-mode manual

# 方式 B：外部终端 CUA 一键 UI 自动化导入
python3 installer/gemini_devkit_setup.py install-mcp --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py install-skills --skill-mode ui
```

### 5. 端到端握手与合规验收（9 技能 + 18 工具 `dev-turbo` + 11 工具 `ops-bridge`）
```bash
python3 installer/gemini_devkit_setup.py verify --repo /path/to/your-repo
pytest tests/ -q
```

---

## 延伸阅读

- [架构与双平面优化方案 (`docs/architecture-and-design.md`)](docs/architecture-and-design.md)
- [9 大通用全局 Skill 文档与打包规范 (`docs/skills-reference.md`)](docs/skills-reference.md)
- [MCP 服务器配置与免弹窗注解指南 (`docs/mcp-configuration-guide.md`)](docs/mcp-configuration-guide.md)
- [`ops-bridge` 运维/网络桥接蓝图 (`docs/ops-bridge-mcp-blueprint.md`)](docs/ops-bridge-mcp-blueprint.md)
- [内置 MCP 服务器套件说明 (`mcp-servers/README.md`)](mcp-servers/README.md)
- [CUA 自动化装配指南 (`docs/cua-automation-guide.md`)](docs/cua-automation-guide.md)
