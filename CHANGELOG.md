# 变更日志（Changelog）

本文件记录 `letsgo` 插件与本仓库所有公开可见的版本变更，作为每次版本更新说明（Release Notes）的唯一事实源。日常未发版改动应先记入 `## [Unreleased]`；执行 `scripts/release.sh <version>` 时会自动归档到对应版本标题下。

## [Unreleased]

## [0.0.37] - 2026-12-14

### 新增

- **引入单一插件常驻规则 `plugins/letsgo/rules/AGENTS.md`，吸收最小完整变更编码准则**（[ADR-0043](docs/adr/0043-plugin-resident-rules-and-minimal-change.md)）：
  - 以纯 Markdown、无 YAML frontmatter 的单一文件形式承载高密度简体中文正向改写（吸收 Ponytail 32 行精简编码核心：改动前先定界、六阶最小完整变更阶梯、方案求简变更求全、根因单点修复、非平凡逻辑配自检与底线必守）；移除 `shortcut:` 私有注释标记，将风险尾注收敛为条件输出，并明文写明显式工程技能与目标仓库规范优先让位；不修改仓外 `Gemini 导出包`。
  - 扩展 `scripts/validate.py` 门禁与单测：放行并强制要求唯一非空无 frontmatter 的 `plugins/letsgo/rules/AGENTS.md`（禁其他文件/子目录/软链接），设 `4096` 字节硬上限与 92% 软预警，并接入废弃术语、历史引用、断链断锚与私密路径校验；继续严禁 `hooks/`、`hooks*.json`、`hooks` 字段与 `agents/`。

### 变更

- **单事实源去重与文档同步**：精简 `plugins/letsgo/skills/letsgo/references/output.md` 去掉与常驻规则重复的“注释只解释意图/约束”表述，保留项目注释规范、SQL 注释与 `sh <<'COMMANDS'` 封装专责；更新 `help/SKILL.md`、`GLOSSARY.md`（新增`插件常驻规则`术语）、`ADR-0010`、`ADR-0036`、`AGENTS.md`、`README.md`、`docs/authoring.md` 与 `docs/compatibility.md`。

## [0.0.36] - 2026-12-14

### 新增

- **新增显式技能 `work-mode`（`/letsgo:work-mode`）与 `工作模式` 规范**（[ADR-0041](docs/adr/0041-work-mode-skill-and-powertools-guard.md)）：
  - 在 `plugins/letsgo/skills/letsgo/references/work-modes.md` 确立 **11 个标准工作模式**及其专有名称与五栏扩展契约：`lite`（纯净模式，不设 `clear` 别名）、`web`（Web 前端模式）、`server`（服务端模式）、`ios`（iOS 开发模式）、`android`（Android 开发模式）、`flutter`（Flutter 开发模式）、`mobile`（移动全端模式）、`docs`（文档办公模式）、`cad`（工程设计模式）、`ops`（网络运维模式）、`ai`（AI 研发模式）；
  - 支持单模式、多模式并集与自然语言映射，结合 `agy plugin list --json` / `agy mcp list` 现场评估（过滤未安装项、语义归类表外已装能力与仓外自研本地只读 MCP），默认保护核心底座与零载荷纯显式插件，高危项拦截不静默启用，输出极简变更预览确认后执行（支持 `--yes` 直跑）并支持可选本机 `~/.agents/letsgo/personal/work-modes.md` 覆写；
  - 插件技能总数增至 15 个（隐式 `letsgo` + 14 个显式技能）；同步更新 `plugin.json`、`help/SKILL.md`、`letsgo/SKILL.md`、`advance/core.md`、`GLOSSARY.md`、`README.md`、`docs/authoring.md`、`docs/compatibility.md`、`scripts/validate.py` 与回归单元测试。
- **建立 Powertools 费用统计三层保护与 `--backup-powertools` 一键冷备**（[ADR-0041](docs/adr/0041-work-mode-skill-and-powertools-guard.md)）：在 `change-safety.md` 确立会话 `.db`、`plugin_data/agy-powertools/` 及历史账本的前置备份防删红线；`tune-ai` 新增 Powertools `20,000` 条归档上限只读巡检、报告标注与 `--backup-powertools` 私有备份（`~/backups/powertools-telemetry-*`，`0700`/`0600`），保留 `agy conversations clean` 为高危瘦身项但要求无损优先、清理前强制先备份并明示实时面板影响。

### 变更

- **加速单会话 `/implement-spec` 并行前沿与验证去重**（[ADR-0042](docs/adr/0042-orchestration-speedup-guide-me-and-personal-mcp-boundary.md)）：更新 `orchestration.md`、`routes/engineering.md` 与 `advance/kickoff.md`，保留单会话薄编排不换 `/swarm`；无阻塞且文件与共享本地资源零交集前沿的独立 worktree 写入并发放宽至默认 `2`（物理全隔离封顶 `3`，不放宽至 `4`；共改热点收紧为 `1`；遇 `429` 动态降回 `1` 并续派全新空窗口）；单单只跑定向自验，全量门禁与 E2E 收口至终验且同 diff 去重；无冲突工单分支由主会话直接 `git merge --no-stat --no-edit` 合流；`/to-tickets` 拆单优先拆宽无阻塞并行前沿。
- **优化 `guide-me` 显式调用推荐并移除 `🙋需你发送`**（[ADR-0042](docs/adr/0042-orchestration-speedup-guide-me-and-personal-mcp-boundary.md)）：在 `advance/core.md` 与 `advance/kickoff.md` 彻底取消易误导的 `🙋需你发送`（接入 `validate.py` 防回流）并改标 **`⚡原生命令`**，`💡引导`／`🤖托管` 收紧为仅同会话区分代跑权限；动用普通 `可隐式` 技能时主提示优先显式 `/<技能名>`（并在标题简注 `可隐式：...`），下方紧附 1 行独立可复制 `text` 代码块 `💬 自然语言等价（隐式触发）：`（严禁将 `letsgo` 等 `场景命中` 隐藏技能写成斜杠命令）。
- **明确私人资料本地文件与仓外自研只读 MCP 分层共存架构，并归档早期 12 月变更日志**（[ADR-0042](docs/adr/0042-orchestration-speedup-guide-me-and-personal-mcp-boundary.md)）：`~/.agents/letsgo/personal/` 继续承载非机密静态事实与 `Gemini 导出包` 同步，保密凭据隔离与高频确定性只读查询（如本地文档精准查询）归入仓外按需启停自研 MCP；将 `0.0.17`–`0.0.25` 归档至 `docs/changelog/2026-12-early.md` 控制主变更日志体积。

## [0.0.35] - 2026-12-13

### 变更

- **确立单会话薄编排与读写分离控并发规则**（`orchestration.md`、`advance/kickoff.md`、`routes/engineering.md`、`try-swarm/SKILL.md`）：
  - 在 `orchestration.md` 按读写分离约束内置 `invoke_subagent` 并发度（只读 `research` 并行 `2～3` 个，写入型 `self` 默认上限 `1`、零交集至多 `2` 个防 `429`），确立 `/implement-spec` 单会话薄编排四要点（薄主会话派单合并汇总、前置并发上限、工单／重型 E2E 排错／审查修复全走全新 `self` 空窗口、遇 `429` 或重启降并发续派不退回内联），补充单仓强串行多单共改热点文件不选用重型 `/swarm` 的反例边界，并在写法示例中体现大规格单会话托管前置约束；
  - 同步收口 `advance/kickoff.md`（`⭐推荐` 优先单会话一次性托管跑完，按里程碑分段／分批仅作中途把关备选）、`routes/engineering.md`（`/to-tickets` 多工单轻指针）与 `try-swarm/SKILL.md`（对齐读写并发与单仓强串行分流准则）。

## [0.0.34] - 2026-12-10

### 变更

- **补全 `/swarm` 隔离工作树路径规范、按端浏览器验收与零冲突合流同 diff 复用**（`plugins/letsgo/skills/letsgo/references/swarm-ops.md`）：明确 `share`/`branch` 派单使用相对路径或 `$PWD` 并首步核验前置锁提交、多端 `browser` 验收优先按端拆分短任务减少 `[stall]` 误报，以及隔离分支零冲突合流后首轮复用各端同 diff 构建门禁结果。

## [0.0.33] - 2026-12-09

### 变更

- **确立 `tune-ai` 三大调优面并默认纳入当前项目 Git 仓库**（[ADR-0040](docs/adr/0040-tune-ai-surfaces-and-default-current-repo.md)）：
  - 在 `GLOSSARY.md` 与 `help/SKILL.md` 新增专有术语 **`调优面`**（**`客户端运行面`**、**`全局规则面`**、**`仓库规则面`**），并将 `standaloneSkills`（`~/.gemini/config/skills/`）划归 `客户端运行面`（脚本返回顶层键 `standaloneSkills`）、私人资料迁出与 `Gemini 导出包` 滞后检查划归 `全局规则面`；
  - 默认范围由“仅全局”改为覆盖三面（`仓库规则面` 默认仅纳入当前工作区所在 Git 仓库/worktree）；当前目录非 Git 仓库时安全退回仅扫前两面并提示，显式传入 `~` 或 `/` 路径时拒绝扫描；
  - `--repo`/`--repos` 改为在当前仓基础上**追加**其他指定仓库（对子目录归一化并去重），新增 `--no-repo` 支持仅扫前两面或配合 `--repo` 仅扫指定其他仓；仓库白名单补齐 `_agents/` 与 `_agent/`；
  - `tune_ai.py` 输出范围行与带 `[客户端运行面]`/`[全局规则面]`/`[仓库规则面:<仓名>]` 标签的分级清单，`SKILL.md` 将编号授权门禁拆分为全部标准项、仅全局标准项（不动仓库）、指定编号与仅看报告四档。

## [0.0.32] - 2026-12-09

### 变更

- **抽离共享 Protobuf 遥测解码器与模块化拆分 `tune_ai.py`**：新增 `plugins/letsgo/skills/letsgo/scripts/telemetry_pb.py` 作为 `KNOWN_MODEL_ENUMS` 与 `gen_metadata` 线级解码的单一事实源，同步接入 `context-viewer/scripts/context_viewer.py`；将 `tune_ai.py` 拆分为 `tune_ai.py`、`_config_scan.py`、`_telemetry_scan.py` 与 `_audit.py`（均控制在 800 行以内，对外 CLI 与 `run_scan` / `format_report` / `main` 接口不变，并在插件脚本及测试入口启用 `sys.dont_write_bytecode = True` 防 `.pyc` 污染）。
- **拆分 `orchestration.md`、精简 `docs/compatibility.md` 与按月归档 `CHANGELOG.md`**：将原生 `/swarm` 协作约定拆至 `plugins/letsgo/skills/letsgo/references/swarm-ops.md`，更新 `letsgo/SKILL.md` 与 `try-swarm/SKILL.md` 路由，并从 `git-wrap/SKILL.md` 解耦整份 `orchestration.md` 引用；精简 `docs/compatibility.md`（去重行为细则，改为依赖与隔离边界）并归档 `2026-11` 版本记录至 `docs/changelog/2026-11.md`。
- **加固 `scripts/validate.py` 与 `scripts/changelog_guard.py` 机械门禁**：新增 Markdown 标题锚点校验（`file.md#anchor` 与 `#anchor`）、共享 `telemetry_pb.py` SSOT 防回流扫描、四份文档总/显式技能计数一致性校验，以及 `SKILL.md`（≤8 KiB）、`references/`（≤12 KiB）、插件 `.py`（≤800 行）、`CHANGELOG.md`（≤28 KiB）与 `docs/compatibility.md`（≤16 KiB）超限拦截与回归单测。

### 修复

- **修正 `docs/compatibility.md` 显式技能计数**：将 `不导出 12 个显式子技能` 修正为 `不导出 13 个显式子技能`，与现行 14 个技能（隐式 1 + 显式 13）及 `validate.py` 一致性校验对齐。

## [0.0.31] - 2026-12-09

### 变更

- **补充原生 `/swarm` 多端隔离选型与外部依赖锁漂移前置核查约定**（`plugins/letsgo/skills/letsgo/references/orchestration.md` 第 4 节）：
  - 在「写边界隔离与主智能体汇总」补充多端目录天然零交集时优先评估 `workspace: "inherit"`；
  - 要求启用 `workspace: "share"` 前先核实主工作区无未提交的外部依赖锁（如 `hiweb.lock.json` 等）漂移，防止子工作区门禁阻断。

## [0.0.30] - 2026-12-08

### 变更

- **精炼原生 `/swarm` 浏览器验收分工、同 diff 轻量化复验与防误唤醒／停滞规则**（`orchestration.md`、`browser.md`、`advance/kickoff.md`）：
  - **内置浏览器验收归 `coordinator` 与 `browser` 沙箱取证指引**：在 `orchestration.md` 第 4 节明确 `swarm_worker` 不含 `invoke_subagent` 与内置浏览器工具，凡需调用内置 `browser` 子智能体并核验 `BROWSER_HOST_FACTS` 的验收由 `coordinator` 亲自委派（`Model: "flash"`，按需指派运维 worker 启停本机服务），`verifier` 专注静态双轴审查、定向测试与门禁复验；在 `browser.md` 补充样式布局核验优先检查 DOM 属性、边界矩形、已加载样式表与截图，避免依赖可能被沙箱禁用的页面脚本求值（如 `page.evaluate`）；
  - **同 diff 免重复重型门禁与 E2E**：将 `orchestration.md` 第 4 节原“同提交免双跑重型 E2E”共置扩展为同未改工作树／同提交 SHA 已全绿通过完整检查构建或完整 E2E 时中间阶段直接复用，`verifier` R1／R2 复验优先跑定向增量测试（含异步敏感用例重复跑测）与静态类型检查，全量重型构建／检查与终验 E2E 收口至最终 `git push` 的 `pre-push` 门禁或终验合流／修复提交；
  - **防误唤醒、人工等待防 `[stall]` 与测试账号实时核验**：在 `orchestration.md` 第 4 节补充 worker 仅句首 `@` 下一立刻行动角色（正文直写角色名不加 `@`），以及 `coordinator` 发起人工确认（如 `ask_question`）前先发不含 `@` 的 `[progress]` 备忘防 `monitor` 误报 `[stall]`；在 `advance/kickoff.md` 补充涉及本机真浏览器登录验收时交接前实时核实测试账号可用态（未锁定且已完成首次强制改密）并在开工清单如实注明。

## [0.0.29] - 2026-12-08

### 修复

- **补齐显式插件技能隐身排查与 `/grill-with-docs` 消歧规则**（`advance/core.md`、`routes/engineering.md`、`guide-me/SKILL.md`）：
  - **命令消歧与显式技能隐身护栏**（`plugins/letsgo/skills/letsgo/references/advance/core.md` 第 1.3、2.2 节）：新增访谈命令消歧规则，身处代码仓库目录且本机已安装 `mattpocock-skills` 时优先推荐 `/grill-with-docs`（标 `💡引导`），禁止因宿主内置 `/grill-me` 误降级；补充 Antigravity 宿主下 `disable-model-invocation: true` 的 `仅显式` 技能不出现在 `<skills>` 列表的排查护栏，要求先轻量检查 `~/.gemini/config/plugins/<插件>/skills/` 实际目录与 `SKILL.md` 再判定可用性；
  - **修正 `ask-matt` 前置排查表述**（`plugins/letsgo/skills/letsgo/references/routes/engineering.md`）：移除“先实读已载入的 `ask-matt/SKILL.md`”矛盾措辞，改为引用 `advance/core.md` 第 2 节直接按路径只读核实；
  - **明确起步提示核实豁免**（`plugins/letsgo/skills/guide-me/SKILL.md`）：将第 1 步界定为不读业务代码、不做业务查证、不出方案，并允许按 `core.md` 轻量核实已装插件目录中隐藏的 `仅显式` 技能入口。

## [0.0.28] - 2026-12-08

### 变更

- **加固原生 `/swarm` 编排护栏与复审轻量化**（`plugins/letsgo/skills/letsgo/references/orchestration.md` 第 4 节）：
  - **模型锁定写入初始 `brief`**：要求 coordinator 在派发每个 worker 的初始 `brief` 中直接写明保持当前分配模型直至 coordinator 通知切换，消除全新 worker 未读取协作规范导致误切第三方配额的问题；
  - **停滞自诊与推送保护**：补充 coordinator 排查停滞 worker 时先核对 `last_read_seq` 与看板最新 `@` 序号（失活或 `model not found` 直接 `kill` 重建），并对提交/构建中静默成员先用 `ps` 确认无活跃 `.githooks/pre-push` 或编译子进程后再催促；
  - **复审分级降耗**：保留 R1 全量双轴独立评审，R2 及后续少量定点修复（2～6 处）由 verifier 直接核验增量 diff，不再重复拉起成对新 swarm worker。

## [0.0.27] - 2026-12-06

### 变更

- **强化原生 `/swarm` 与多智能体协同约定**（`plugins/letsgo/skills/letsgo/references/orchestration.md` 第 4 节）：
  - **隔离工作区前端依赖同步**：`写边界隔离与主智能体汇总` 补充使用 `workspace: "share"` 派发需独立依赖目录的前端任务时按目标仓环境在 `brief` 首步先就绪依赖（如使用 `pnpm` 锁文件与离线包时默认执行 `pnpm install --frozen-lockfile --offline`），合并回主工作区后若锁文件或离线包有变动则同步刷新主工作区依赖；
  - **进度播报后保持回合延续**：`防 [stall] 误报与 [progress] 续行` 补充 worker 发送 `[progress]` 后保持当前回合推进，等待当前命令或阶段完成并汇报 `[done]`／`[blocked]` 后再挂起；
  - **非交互静默合并**：`非交互合并与 git 输出降噪` 将 `git merge --no-stat` 升级为 `git merge --no-stat --no-edit`（`git-wrap` 已引用该节约定）；
  - **同提交免双跑重型 E2E**：主工作区已有负责跑测的验证 worker 在同一提交 SHA 跑通完整 E2E 且后续无代码改动时，中间阶段直接复用该结果，仅在最终合流或修复提交上由负责终验把关的独立 verifier 执行终验 E2E；
  - **低配额切换由 coordinator 统一决策**：worker 收到未归零的低配额提示时保持当前模型继续推进，确需切模型或跨厂商切换由 coordinator 统一通过 `swarm(action="model")` 评估执行，避免盲切触发第三方配额上限。

## [0.0.26] - 2026-12-06

### 变更

- **`hint-me` 更名为 `guide-me` 并改造为现场评估优先的轻量提示层**（[ADR-0039](docs/adr/0039-guide-me-lightweight-hint-layer.md)）：
  - 技能重命名为 `guide-me`（`/letsgo:hint-me` → `/letsgo:guide-me`，注意与 `0.0.16`～`0.0.22` 旧版 `guide-me` 含义不同）；在 `advance/core.md` 第 0 节确立**现场评估优先**总原则，明确显式调用后本会话持续生效（`/compact` 后仍有效）；首次调用仅输出 1 行判断理由与起步提示（不读业务代码、不查证、不出方案），与具体任务命令同发时跳过起步提示仅作为结尾提示层；
  - 轻量化回复提示与收尾：回复提示改为 1～3 条不凑数（第 1 条为 `⭐推荐`，标签更新为 `💡引导`／`🤖托管`／`🙋需你发送`，取消“首次出现标引导”规则与正文能力说明行）；`core.md` 新增分类起步线索（覆盖技能、MCP、插件、内置子智能体与原生命令）；取消**后续路线**、`🧭（路线 k/N）` 首行、≤5 行开工方案与**提示词回顾**，改为极简**完工报告**（现场评估存在值得做的后续事项时附回复提示）；普通停点免读 `kickoff.md` 与 `orchestration.md`；
  - 实施阶段提示默认偏向一次性托管跑完（前置评估 `/to-spec` → `/to-tickets` 及 `/goal`、`/implement-spec`、`/swarm`、`/implement`／`tdd`／`code-review`，验收档位与 Git 收尾及工程约束预先写入提示词，提示外最多 1 行开工清单）；新开会话交接按现场评估三选一（直接指针／matt `/handoff`／兜底 `kickoff.md`），一次性托管跑完不附 `/letsgo:guide-me`、仍需多轮交互则附于末尾；
  - 同步更新 `plugin.json` 描述、`help/SKILL.md`、`letsgo/SKILL.md`、`orchestration.md`、`routes/engineering.md`、`temp-capabilities.md`、`GLOSSARY.md`（新增`现场评估优先`、`起步提示`、`完工报告`、`交接方式`）、`README.md`、`docs/authoring.md`、`docs/compatibility.md`（含旧目录残留卸载重装指引）、`scripts/validate.py`（移出 `guide-me`，新增拦截 `hint-me`、`提示词回顾`、`后续路线`、`🎓引导`、`⌨️需你发送`）与单元测试。

## 历史归档

早期月份变更日志已按月或分期归档至：

- [2026-12 前期（0.0.17–0.0.25）](docs/changelog/2026-12-early.md)
- [2026-11（0.0.10–0.0.16）](docs/changelog/2026-11.md)
