# Gemini Desktop DevKit (`gemini-desktop-devkit`)

面向 **macOS Google `Gemini.app`（Task 模式）** 的通用化极速开发、渐进式文件操作、多智能体蜂群与 **CUA 自动化配置**独立工具包。

> **当前版本：`v1.2.0`（2026-12-08）**｜详见 [版本演进与优化记录 (`CHANGELOG.md`)](CHANGELOG.md)  
> 完全剥离特定业务硬编码，可一键复制到任意 Python / TypeScript / Go / Rust / Monorepo 代码仓库中使用；配套基于 `cua-driver` 的 CLI，自动将 7 大全局 Skill 与 6 大零弹窗本地 MCP 服务装配到 `Gemini.app`。

---

## 核心能力一览

| 维度 | 包含组件 | 解决的痛点 |
| :--- | :--- | :--- |
| **本地极速引擎 + 零弹窗 MCP** | `engine/dev_turbo.py`、`audit_engine.py`、`patch_engine.py`、`swarm_ctl.py`、`dev_turbo_mcp.py` | 将 10+ 轮云端—本机串行探索压缩为 1 次 `<0.5s` 设计/审计探针（含 `<0.3s` 3 跳拓扑 + AST 反模式雷达），提供零行号 AST 补丁与并发验证 |
| **7 大通用全局 Skill 包** | `skills/antigravity-dev-engine`、`fast-file-ops`、`ponytail-audit`、`repo-skill-router`、`antigravity-swarm`、`gemini-frontend-design`、`deep-research` | 复刻 Antigravity `/plan → /fast → /swarm` 与 `/ponytail-audit` 深度质量审计工作流，自动路由任意仓库本地技能与 `AGENTS.md` 家规 |
| **声明式 5 大 MCP 矩阵** | `config/mcp-catalog.template.json`（`dev-turbo`、`agy-fast`、`ast-grep`、`cua-driver`、可选 `aidrivenote`） | 路径参数化自适应每台 Mac，敏感 Token 走环境变量注入、绝不入仓 |
| **CUA 一键自动化装配器** | `installer/gemini_devkit_setup.py` + `cua_automator.py` | SQLite `mode=ro` 只读幂等 Diff + `cua-driver` 无障碍树驱动 `Gemini.app` 原生 UI 填表与 Skill 上传（默认半自动安全模式，支持 `--auto-approve`） |

---

## 目录结构

```text
gemini-desktop-devkit/
├── README.md                              # 本入口文档
├── CHANGELOG.md                           # 版本演进与防返工架构优化记录 (v1.0.0 -> v1.2.0)
├── config/
│   ├── devkit.config.example.json         # 目标项目可选 .gemini-devkit.json 模板
│   └── mcp-catalog.template.json          # 6 大 MCP 声明式配置模板
├── engine/
│   ├── dev_turbo.py                       # 通用单轮上下文探针 / 3跳审计雷达 / 架构地图 / 并发验证
│   ├── audit_engine.py                    # <0.3s 3 跳拓扑闭合 + Python AST 反模式 + TS 死文件雷达
│   ├── patch_engine.py                    # 零行号锚点 + Python/TS AST 符号级原子补丁
│   ├── swarm_ctl.py                       # 通用多智能体蜂群协调与看板镜像
│   ├── dev_turbo_mcp.py                   # 7 工具全免弹窗本地 MCP Server (v1/v2 兼容)
│   └── run_dev_turbo_mcp.sh               # 自适应 Node LTS / Python venv 启动脚本
├── skills/                                # 7 大通用 Skill（严格符合 Gemini.app UploadSkill 规则）
│   ├── antigravity-dev-engine/SKILL.md
│   ├── fast-file-ops/SKILL.md
│   ├── ponytail-audit/SKILL.md
│   ├── repo-skill-router/SKILL.md
│   ├── antigravity-swarm/SKILL.md
│   ├── gemini-frontend-design/SKILL.md
│   └── deep-research/SKILL.md
├── installer/                             # 基于 cua-driver 的自动化配置 CLI
│   ├── gemini_devkit_setup.py             # 主命令行入口
│   ├── env_detector.py                    # 环境与 TCC 权限体检
│   ├── skill_packager.py                  # Skill 严格合规校验 + .zip 打包
│   ├── mcp_renderer.py                    # 模板渲染 + 只读幂等 Diff + 密钥脱敏
│   └── cua_automator.py                   # Gemini.app 原生 UI 自动化状态机
├── docs/                                  # 完整方案与操作手册
│   ├── architecture-and-design.md
│   ├── skills-reference.md
│   ├── mcp-configuration-guide.md
│   └── cua-automation-guide.md
└── tests/                                 # 离线自动化测试套件
```

---

## 5 分钟快速上手

### 0. 新电脑一键初始化依赖（独立发仓 / GitHub 克隆后）
```bash
# 方式 A：标准 pip 可编辑安装（自动提供 gemini-devkit / dev-turbo / swarm-ctl 命令）
pip install -e .

# 方式 B：直接运行 bootstrap 自动创建独立 .venv 并安装 mcp / httpx，输出外置依赖安装命令
python3 installer/gemini_devkit_setup.py bootstrap --repo /path/to/your-repo
```

### 1. 环境体检
```bash
python3 installer/gemini_devkit_setup.py doctor --repo /path/to/your-repo
```

### 2. 可选：为大型仓库挂载深度设计、审计与验证钩子
在目标项目根目录放置 `.gemini-devkit.json`（参见 `config/devkit.config.example.json` 与 `examples/aiignite-plm/.gemini-devkit.json`），配置 `hooks.design_pack_cmd`、`hooks.audit_pack_cmd` 和 `hooks.verify_cmd` 即可无缝桥接项目专属设计/静态审计探针与并发测试门禁；不配置时自动使用内置通用引擎。

### 3. 校验打包 7 大 Skill & 渲染 MCP 配置（无副作用）
```bash
python3 installer/gemini_devkit_setup.py build --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py diff --repo /path/to/your-repo
```
生成的预览报告位于 `dist/mcp-preview.md`（自动脱敏），可直接上传的 Skill 压缩包位于 `dist/skills/*.zip`。

### 3. 预演 CUA 自动化流程（不操作窗口）
```bash
python3 installer/gemini_devkit_setup.py install-mcp --repo /path/to/your-repo --dry-run
python3 installer/gemini_devkit_setup.py install-skills --dry-run
```

### 4. 配置到 `Gemini.app`（支持「纯手工填表」或「CUA 自动化」二选一）

#### 方式 A：纯手工新建并粘贴填写（无需安装 CUA、零系统权限要求）
```bash
# 生成按 Gemini.app 表单顺序排版的速查卡片 dist/MANUAL_SETUP.md（自动脱敏）
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/your-repo

# 或启动交互式剪贴板向导：自动把 名称 / 命令 / 说明 逐项复制到 macOS 剪贴板，在输入框直接 Cmd+V 即可
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/your-repo --interactive
# 等价写法：
python3 installer/gemini_devkit_setup.py install-mcp --repo /path/to/your-repo --mode manual --interactive
python3 installer/gemini_devkit_setup.py install-skills --skill-mode manual
```

#### 方式 B：CUA 一键自动化装配到 `Gemini.app`（适合批量新机配置）
```bash
# 默认半自动安全模式：遇到权限/连接确认弹窗时暂停等待你确认
python3 installer/gemini_devkit_setup.py install-mcp --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py install-skills --skill-mode ui

# 如需在受信任本机全自动完成（或接入可选 aidrivenote MCP）：
# export AIDRIVENOTE_BASE_URL="https://..." AIDRIVENOTE_API_TOKEN="..."
python3 installer/gemini_devkit_setup.py all \
  --repo /path/to/your-repo --include-optional aidrivenote --auto-approve
```

### 5. 端到端握手与合规验收
```bash
python3 installer/gemini_devkit_setup.py verify --repo /path/to/your-repo
```

---

## 进阶文档导航

- [完整架构与设计方案](docs/architecture-and-design.md)
- [7 大通用全局 Skill 规范与路由手册](docs/skills-reference.md)
- [6 大 MCP 配置方法与免弹窗注解指南](docs/mcp-configuration-guide.md)
- [基于 `cua-driver` 的 UI 自动化与排障指南](docs/cua-automation-guide.md)
- [版本演进与防返工优化说明 (`CHANGELOG.md`)](CHANGELOG.md)

---

## v1.1.0 核心工程优化摘要（零额外轮次防返工机制）

在保持原有 **2-Round Read Budget** 与 **`~2s` 并发验证速度**的前提下，`v1.1.0` 针对大型全栈代码库多文件改造引入三道零返工防线（日常 `/fast` 单次仅增加 `+6%~9%` / 约 2–3 秒，大型 `/swarm` 增加 `+18%~22%`，直接消除整轮 100% 返工）：

1. **Slice +1 Layer（切片必扩一层，`+0.02s`）**：同一次 `dev_pack_slices` 强制连带打包兄弟状态转移出口（如 `start/pause/resume/stop`）、相邻配置项、被改公共函数/脚本的全部调用方以及跨文件部署拓扑（Compose/Nginx/双栈 IP）。
2. **Worker 仓库红线头注入（`+0.1s`）**：Swarm 派发自动携带目标仓库异常封装契约（禁裸 `HTTPException` 破坏反模式棘轮、保持 Ruff `I001` 导入排序、`TestClient` 端到端握手单测）与前端模块规范（非组件工具函数归入 `services/` 或 `utils/`，禁插 `import` 块中间或污染 `.tsx` Fast Refresh）。
3. **5-Lane + 收尾棘轮三件套 + 独立 `@verifier`（`+1.2s~2.8s`）**：在 `dev_fast_verify` 基础上联动增量 `ruff check` / 反模式脚本、`eslint` 与 `git diff --summary` 脚本 `100755` 可执行位检查；`4+` 文件改动强制保留独立只读 `@verifier` 对 `git diff` 挑刺。
