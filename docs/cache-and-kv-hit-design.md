# `gemini-desktop-devkit` 分层缓存与对话 KV-Cache 命中优化设计文档

> 版本: 1.0.0 | 日期: 2026-12-17 | 状态: implemented  
> 适用范围: `` 全部 13 项技能、5 个驻留脚本与引擎模块  
> 基准仓库实测规模（AIIgnitePLM）: `backend/app/*.py = 4,190`、`frontend/src/*.ts* = 4,957`、`scripts/check_*.py = 57`

---

## 1. 背景、实测热点与两类缓存的边界

在大型仓库下，开发工具链存在**两类本质不同、但强耦合的缓存需求**：

1. **本地跨进程计算缓存（L1–L3）**：解决本地脚本冷启动重复扫描与 10 秒同步超时问题。
   - `verify_seams_and_gates.py`（2–3 个后端文件）：**7.27s–7.74s**（紧贴 8s 预算红线）；
   - `_probe_fastapi_routes`（触碰 `routers/` 或 `modules/` 触发 `from app.main import app`）：**16.85s**（直接击穿 10s 同步超时，强迫转后台并多消耗 1–2 轮 LLM 轮询）；
   - `_ast_probes.py`（全仓 4,190 文件扫描）：**25.16s**；
   - Stage 2 → Stage 3 门禁双跑：`verify_seams_and_gates.py` 刚跑完，`build_3hop_review_pack.py --seam-script` 在工作树零变动时原样重跑一遍（再耗 7.3–16.8s）；
   - Stage 1 → Stage 1.5 重复解析：`design_preflight.py` 与 `build_3hop_review_pack.py --spec` 重复解析 `api_permission_map.py`、`service_module_boundary_baseline.json` 与路由目录。
2. **对话侧 Prompt Prefix KV-Cache（L4）**：直接决定大模型输入 Token 费用（命中前缀通常折减 75%–90%）。
   - **间接协同（保活 TTL）**：主流 LLM Prompt Cache 具备分钟级空闲 TTL；L1–L3 将本地命令压缩至 `<2s` 且保持零弹窗，可防止单轮长阻塞触发整段对话上下文缓存过期重建。
   - **直接命中（逐字节前缀稳定）**：消除并发 Subagent 前缀不对齐、工具输出非确定性抖动（`elapsed_sec`、线程池完成顺序、`tar mtime`）、会话中途加载技能/工具以及 `task.md` 全量覆写带来的未缓存 Token 膨胀。

---

## 2. 五条不可逾越的无冲突红线

1. **严禁写入业务仓库目录**：缓存必须物理隔离在 `$GEMINI_WORKSPACE_DIR/.devkit_cache/<repo_sha1>/cache.sqlite3`（未设置时回退 `/tmp/gemini-devkit-cache/<repo_sha1>/cache.sqlite3`），杜绝污染 `git status`、干扰 `discover_touched_files`、或被 `pack_repo_snapshot.py` / `skill_packager.py` 误打包；同时天然位于 `client:run_command` 免确认可写白名单内，零弹窗。
2. **严禁缓存 LLM 审查结论或弱化 Author != Reviewer**：仅缓存确定性机械派生数据（AST、拓扑、门禁结果、快照），绝不缓存模型评审结论；保留 `--no-cache` 与 `DEVKIT_DISABLE_CACHE=1` 强制冷跑逃生舱。
3. **严禁膨胀 `SKILL.md` 或破坏 CLI 契约**：所有现有脚本参数、退出码、输出结构 100% 向后兼容；缓存实现下沉到共享纯标准库模块 `skills/gemini-file-ops/scripts/_cache_store.py`。
4. **纯 Python 3.9+ 标准库零外部依赖**：仅用 `sqlite3`（WAL 模式）、`hashlib`、`json`、`os`、`pathlib`，可离线在 macOS `/usr/bin/python3` 及 Cloud VM 快照内无痛运行。
5. **并发安全与 Fail-Open 计算 / Fail-Closed 门禁**：SQLite 启用 `PRAGMA journal_mode=WAL` + `busy_timeout=2000`；任何缓存读写异常静默降级为无缓存直算，绝不因缓存故障误放行门禁。

---

## 3. 四层无冲突缓存架构（L1–L4）

### L1 · 文件级 AST 与探针结果缓存（`_ast_probes.py`）
- **缓存键**：`(namespace="ast_probe_file", rel_path, script_sha256[:12])`
- **双重校验**：先比对 `(st_mtime_ns, st_size)` 实现毫秒级命中（4,190 次 `stat()` 仅 ~15ms）；`stat` 变化时再计算 `sha256`，内容未变仅刷新 `stat` 跳过重解析。
- **单文件存储内容**：单文件静态违规列表（不含依赖跨文件 `diff_added_lines` 或全仓 grep 的项）、发布的事件列表 `published_events`、路由缺失权限候选行号 `(lineno, desc)`、孤立模块候选标记。跨文件 `DEAD_EVENT_PUBLISH`、`ORPHAN_BACKEND_MODULE` 与 `check_alembic_single_head` 仍在汇总阶段实时核验，确保零漏报。
- **批量提交**：通过 `set_files()` 单事务落盘，4,190 文件首次建库 `<50ms`，二次全仓运行 `<0.5s`。

### L2 · 仓库拓扑、权限映射与 AST 静态路由图缓存
- **共享权限表与边界基线**：`design_preflight.py` 与 `build_3hop_review_pack.py` 共享按 `(file_sha256)` 缓存的 `api_permission_map.py` 与 `service_module_boundary_baseline.json` 解析结果。
- **AST 静态路由冲突图替代默认 16.85s 冷启动**：
  - 在 `verify_seams_and_gates.py` 默认迭代模式中，对 `backend/app/routers/**/*.py` 使用纯 AST 提取 `(router_prefix, method, path, file:fn)` 构建静态路由冲突图（耗时 `<0.15s`），直接拦截同前缀重复注册的路由遮蔽，不再因修改普通路由文件而每次承受 16.85s 的 `from app.main import app` 导入超时。
  - 当触碰 `backend/app/main.py` / `backend/app/modules/` 或显式传入 `--all-gates` / `--real-app-probe` 时，仍执行真实 `from app.main import app` 导入探测，并按所有路由/入口文件的聚合哈希在 L2 缓存探测结果。

### L3 · 工作树指纹、域门禁复用与确定性快照打包
- **精确工作树指纹 `W`**：
  ```text
  W = sha256(git_HEAD + git_index_stat + base_ref + sorted(touched_rel:sha256) + sorted(script_path:sha256))
  ```
- **Stage 2 → Stage 3 零重复**：`verify_seams_and_gates.py` 将结果按 `(mode, W)` 存入 L3；随后 `build_3hop_review_pack.py --seam-script` 检测到完全相同的 `W` 时直接命中复用（`<0.02s`），且工作树任意一字节变更即刻失效。高敏门禁在 `--no-cache` 时强制穿透。
- **域门禁单脚本缓存**：`scripts/check_*.py` 中每个脚本按 `(script_sha256, domain_touched_files_sha256, git_head)` 缓存结果，修复单一文件时未受影响的域门禁直接命中。
- **确定性快照（`pack_repo_snapshot.py`）**：
  - 固定归档条目 `mtime = 0`（含源码与 `.snapshot_meta/`），移除 `int(time.time())` 非确定性噪音；
  - 计算 `snapshot_sha256`（基于输入文件列表与内容哈希 + `extra_file` 哈希），若目标 `--out` 已存在且匹配相同 `snapshot_sha256` 且未传 `--no-cache`，直接复用已有归档并打印 `cache_hit: true`。

### L4 · 对话 Prompt Prefix KV-Cache 协同优化
1. **Turn-1 冻结技能与工具集**：在 `gemini-workflow/SKILL.md` 与 `gemini-file-ops/SKILL.md` 明确 Turn 1 批量加载本卷必需技能，避免任务中途动态追加 `lookup_skills` / `retriever:expand_tools` 导致系统与工具定义前缀失效。
2. **全多子代理技能统一共享前缀模板**：
   - 修复 `gemini-swarm/references/worker-prompt-template.md` 中 Template 2（`@redteam-tests`），使其与 Template 1/3 一致，将 `[SHARED PREFIX]` 置顶、差异字段置底；
   - 在 `gemini-ponytail-audit/references/redteam-6classes-and-format.md` 新增标准并发 Track 共享前缀模板，确保 2–4 路并发审计子代理共享头部 KV-Cache。
3. **工具输出确定性剥离**：
   - `verify_seams_and_gates.py` 对 `pre_existing_counts` 执行 `dict(sorted(...))` 确定性排序，消除 `as_completed` 线程抖动；新增 `--stable-output`（由 `build_3hop_review_pack.py` 默认透传）将 `elapsed_sec` 移出嵌入审查包的顶部摘要行。
4. **`task.md` 增量翻勾**：首次建表用 `write_to_file`，后续翻勾改用 `replace_file_content` 局部替换并 piggyback 到实质工具回合，降低每轮未缓存输入 Token。

---

## 4. 逐技能无冲突兼容性矩阵

| 技能 | 接入层级 | 变更文件 | 无冲突保证 |
| :--- | :--- | :--- | :--- |
| `gemini-file-ops` | L1 + L2 + L3 + L4 | `_cache_store.py`、`_ast_probes.py`、`verify_seams_and_gates.py`、`SKILL.md` | CLI 100% 向后兼容；`SKILL.md` 维持精简；支持 `--no-cache` |
| `gemini-design` | L2 | `design_preflight.py` | 权限表与基线严格按文件 `sha256` 校验，零猜测事实不变 |
| `gemini-ponytail-review` | L2 + L3 | `build_3hop_review_pack.py` | 仅复用确定性门禁雷达与权限表，绝不缓存 LLM 审查结论 |
| `gemini-ponytail-audit` | L1 + L4 | `references/redteam-6classes-and-format.md` | 只读审计不变，并发 Track 共享前缀提升 KV 命中率 |
| `gemini-workflow` | L3 + L4 | `pack_repo_snapshot.py`、`SKILL.md` | 单卷串行、`--strict` 与 Honest `implemented` 阈值不变 |
| `gemini-swarm` | L4 | `references/worker-prompt-template.md` | 补齐 Template 2 共享前缀，增强既有 KV-Cache 规则 |
| 其余 7 项技能 | 零侵入 | 无 | 不受影响 |

---

## 5. 验证与实测验收标准

1. **单元测试（`tests/test_devkit_cache.py`）**：
   - L1 文件级命中、`mtime` 变动但内容未变跳过重算、文件内容变更精确失效、脚本版本变更全量失效；
   - L2 静态路由冲突图准确检出同前缀重复路由；
   - L3 工作树指纹命中与单字节改动即刻失效、`--no-cache` 与 `DEVKIT_DISABLE_CACHE=1` 强制穿透；
   - `pack_repo_snapshot.py` 两次打包字节流 `sha256` 100% 一致且二次命中复用；
   - 8 线程并发写入 SQLite WAL 无锁崩溃。
2. **打包与回归（实测通过）**：
   - `backend/.venv/bin/python -m pytest -q`：**23 passed in 3.51s**（含 `tests/test_devkit_cache.py` 7 项新增缓存与并发测试）。
   - `python3 installer/gemini_devkit_setup.py build --repo /Users/wyh/Documents/AIIgnite/AIIgnitePLM`：**13/13 技能打包零报错**（`skill_errors: []`）。
   - 仓库隔离校验：`git status` 确认仓库内 **0 个**缓存文件，独立基准 SQLite 库体积约 **2.9 MB**（远低于 50 MB LRU 上限）。
3. **AIIgnitePLM 真实仓库实测对比（2026-12-17）**：

| 场景 / 脚本 | 冷启动耗时 | 热命中耗时 | 加速比 / 确定性验证 |
| :--- | :---: | :---: | :--- |
| `verify_seams_and_gates.py`（3 真实业务文件、11 个域门禁 + L2 静态路由图） | **7.512s** | **0.050s**（`--stable-output` 0.049s） | **150.2×**；跳过 16.85s `app.main` 导入；`--stable-output` 逐字节一致 |
| `_ast_probes.py`（全仓 `backend/app/` 4,190 文件，6,179 条发现） | **25.346s** | **1.360s** | **18.6×**；两次输出 100% 一致 |
| `build_3hop_review_pack.py --seam-script`（`HEAD~1..HEAD`，128.9 KB 审查包） | **0.471s** | **0.167s** | **2.8×**；二次产物逐字节一致 |
| `pack_repo_snapshot.py --auto-3hop`（250 文件，0.86 MB） | **0.715s** | **0.577s** | `cache_hit: true`；跨 1.1s 打包 `snapshot_sha256` 与 `.tar.gz` 字节流 100% 一致 |
| `design_preflight.py`（3 真实业务文件） | **0.513s** | **0.505s** | L2 权限表/边界基线命中；两次输出 100% 一致 |
