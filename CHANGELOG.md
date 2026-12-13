# 变更日志（Changelog）

本文件记录 `letsgo` 插件与本仓库所有公开可见的版本变更，作为每次版本更新说明（Release Notes）的唯一事实源。日常未发版改动应先记入 `## [Unreleased]`；执行 `scripts/release.sh <version>` 时会自动归档到对应版本标题下。

## [Unreleased]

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

## [0.0.25] - 2026-12-06

### 变更

- **补充多智能体协同、工程交付与 `git-wrap` 复盘规则**：
  - `plugins/letsgo/skills/letsgo/references/orchestration.md` 第 4 节完善防 `[stall]` 误报（发起预计 >1 分钟长任务前及长耗时多阶段推进中途先发不含 `@` 的 `[progress]` 状态备忘），并新增“共享契约底座预登记或分模块拆分防并行冲突”与“合并与 `git` 输出降噪”（`git merge --no-stat` / `git diff --shortstat`）；
  - `plugins/letsgo/skills/letsgo/references/routes/engineering.md` 第 1 节补充将只读外部仓与独立构建／发布边界记入项目根 `CODING_STANDARDS.md`（作 Standards 审查轴显式例外）、将高耗时无障碍与色彩对比度数值校验左移至快速单元测试，以及将复盘沉淀的机械确定性规则优先固化为 lint／类型签名／校验脚本门禁；
  - `plugins/letsgo/skills/git-wrap/SKILL.md` 第 4 节关联引用 `orchestration.md` 第 4 节的合并与 `git` 输出降噪约定，消除跨文件规则重复。
- **串联 `shellcheck` 静态检查门禁**：在 `scripts/validate.py` 新增 `check_shell_scripts`（扫描 `scripts/*.sh`，`CI` 环境缺失 `shellcheck` 时阻断）并补充单元测试；修复 `scripts/release.sh` 与 `scripts/sync-local-clients.sh` 的 `SC1007` 告警；在 `.github/workflows/validate.yml` 补充 `shellcheck scripts/*.sh` CI 步骤。

## [0.0.24] - 2026-12-05

### 新增

- **新增显式技能 `tune-ai`（`/letsgo:tune-ai`）及内置只读体检脚本 `scripts/tune_ai.py`**（[ADR-0038](docs/adr/0038-tune-ai-skill.md)）：基于纯 Python 标准库实时只读扫描本机 Antigravity 配置、插件/MCP 真实常驻载荷、近 `--days` 天（默认 30 天，不足 20 会话自动回溯最近 50 会话）本地会话遥测、安全敞口与 4× 配额诱因及存储体积，输出 4 行健康仪表盘与 P0/P1/P2/保留项分级报告并停在授权门禁；默认仅面向全局环境，支持通过 `--repo`/`--repos`（或自然语言）按需纳入指定仓库白名单 AI 规则层；内置观测盲区保护（`hooks`/`sidecars` 与零载荷纯显式插件）、低频项优先降级为`临时能力`、`GEMINI.md` 三层按需重构（下沉 `~/.agents/rules/` 纯路径指针，避开内联 `@[label](path)` 展开）、私人资料与 `Gemini 导出包` 联动核验，以及改前备份与高危操作二次确认机制。

### 变更

- **同步扩展技能计数、校验门禁与授权豁免边界**：插件技能总数由 13 个增至 14 个（隐式 `letsgo` + 13 个显式技能）；更新 `plugins/letsgo/plugin.json` 描述、`help/SKILL.md`、`GLOSSARY.md`（新增`客户端调优`词条）、`docs/authoring.md`（界定全局规则修改的显式授权豁免边界）、`docs/compatibility.md`、`docs/adr/0037-hint-me-replaces-guide-me-and-handle-it.md`、`README.md`、`scripts/validate.py` 与测试套件。

## [0.0.23] - 2026-12-05

### 新增

- **新增显式技能 `hint-me`（`/letsgo:hint-me`），采用“提示式”推进方式**（[ADR-0037](docs/adr/0037-hint-me-replaces-guide-me-and-handle-it.md)）：
  - 每次停点给出 2～3 个独立代码块**回复提示**（标 `⭐推荐` 与 `🎓引导`／`🤖托管`／`⌨️需你发送`，纯决策直接列决策项，多问题合并为一条组合提示，不用 `ask_question`），选中 `🤖托管` 即授予本次需求内可撤销的**代跑授权**，改选任一 `🎓引导` 即撤销、重调 `/letsgo:hint-me` 时清零；
  - `原生命令`（`/goal`、`/swarm`、`/compact`）标 `⌨️需你发送`，与其非原生替代做法（内置 `invoke_subagent` 并行、同会话连续直推、同会话直接继续）同台择优加 `⭐`；
  - 3 步及以上或含停点需求首次回复（及开工停点或方案实质变化时）输出精简**后续路线**，停点首行标 `🧭 <任务摘要>（路线 k/N）：<当前焦点>`（完成标 `✅`）；1～2 步明确小改省略路线直接完成；
  - 全部完成且无待推进事项时输出**提示词回顾**（2～3 行交付摘要 + 关键提示词回顾表 + 脱离 `hint-me` 的一次性参考提示词 + 1～3 条写法要点）；回复提示、后续路线、新会话提示词（含代码块外）与回顾中一律剔除 `hint-me` 与 `stepping-*`。

### 变更

- **轻量化 `advance/` 规范、续接三选一与按选生成指针式 `kickoff.md`**（[ADR-0037](docs/adr/0037-hint-me-replaces-guide-me-and-handle-it.md)）：`advance/kickoff.md` 更名为《开工与续接规范》并按分支按需读取；开工停点仅在需选实施形态或改动多步且有风险时触发，开工方案压缩至 ≤5 行；跨阶段新增**续接方式**三选一（同会话直接推进／同会话先 `/compact` 再推进［压缩前先落盘关键决策，分两条先后发送］／新开会话），给出提示时不预写 `kickoff.md`，仅在用户选定新开会话且无现成 spec／Issue／ADR 指针时在当前旧会话生成 ≤30 行的指针式开工单（引导选项可示范 `/handoff`）；同步更新 `advance/core.md`、`orchestration.md`（“长程托管”更名为**长程自主**）、`routes/engineering.md`、`temp-capabilities.md`、`letsgo/SKILL.md`、`help/SKILL.md`、`plugin.json` 描述、`GLOSSARY.md`、`README.md`、`docs/authoring.md`、`docs/compatibility.md`、`scripts/validate.py` 与 `scripts/tests/test_plugin_validation.py`。

### 移除

- **移除旧推进技能 `guide-me` 与 `handle-it`**（[ADR-0037](docs/adr/0037-hint-me-replaces-guide-me-and-handle-it.md)）：插件技能总数由 14 个精简为 13 个（显式 12 个）；原有能力范围、`--skills`、纠偏、示范点点拨、精简查证、工程约束预锁透传、交付报告与独立手写参考提示词均已无损迁移至 `hint-me`；`scripts/validate.py` 新增 `guide-me`、`handle-it`、`长程托管`、`引导式`、`托管式` 拦截正则防止回流。迁移映射：原 `/letsgo:guide-me`、`/letsgo:handle-it` → `/letsgo:hint-me`。

## [0.0.22] - 2026-12-05

### 新增

- **新增仓外单向 `Gemini 导出包` 构建脚本 `scripts/export_gemini.py` 及测试套件 `scripts/tests/test_export_gemini.py`**（[ADR-0036](docs/adr/0036-slash-hidden-letsgo-and-gemini-export.md)）：面向个人 Gemini 客户端以最精简方式提供 `letsgo` 基础规则与本机私人资料支持，默认输出至仓外 `~/.agents/letsgo/generated/gemini/`（目录 `0700`、文件 `0600`），包含 4 句浓缩常驻指令 `GEMINI-INSTRUCTIONS.md` 与单包自包含隐式技能 `letsgo.zip`（含目录速查、科学上网／住宅 IP 口径、6 要素故障报告骨架、云端资料更新引导及内置私人资料副本）；内置凭据扫描硬阻断（零敏感原文回显）、非敏感主机别名／域名脱敏提取（支持 `--no-entity-hints` 关闭）、无私人资料优雅降级与 `.zip` 结构校验。
- **同步脚本联动刷新导出包**：更新 `scripts/sync-local-clients.sh` 与 `scripts/tests/test_sync_local_clients.py`，在正常同步完本机 Antigravity 后自动重刷 `~/.agents/letsgo/generated/gemini/` 下的 `Gemini 导出包`（`--check-only` 不触发）。

### 变更

- **隐藏 Antigravity `/` 菜单中的 `letsgo` 根条目，仅展示 13 个具体子技能**（[ADR-0036](docs/adr/0036-slash-hidden-letsgo-and-gemini-export.md)）：将 `plugins/letsgo/skills/letsgo/SKILL.md` 的旧字段 `user-invocable: false` 与 `metadata.short-description` 切换为 Antigravity 原生 `disable-slash-command: true`，保持模型 `<skills>` 注入与隐式命中率不变；同步更新 `advance/core.md`、`help/SKILL.md`、`references/personal.md`（补充更新资料后重导出提醒）、`scripts/validate.py`、`scripts/tests/test_plugin_validation.py`、`GLOSSARY.md`、`README.md`、`docs/authoring.md` 与 `docs/compatibility.md`。

## [0.0.21] - 2026-12-04

### 新增

- **新增显式技能 `context-viewer`（`/letsgo:context-viewer`）及内置只读脚本 `scripts/context_viewer.py`**（[ADR-0035](docs/adr/0035-context-viewer-script-it-help-and-workflow-refinements.md)）：零外部依赖只读解析 `$ANTIGRAVITY_APP_DATA_DIR/conversations/<id>.db` 与 `transcript.jsonl`，以极简紧凑卡片报告当前会话及可选 `--all` 关联子智能体的上下文窗口占用百分比与分项占比、已压缩次数、本轮与会话累计缓存命中率及使用模型（推荐配合 `/btw /letsgo:context-viewer` 无污染调用）。
- **新增显式技能 `script-it`（`/letsgo:script-it`）**（[ADR-0035](docs/adr/0035-context-viewer-script-it-help-and-workflow-refinements.md)）：在实现用户需求的同时生成或完善健壮、参数化、带 `--help`/输入校验/中文运行阶段日志与按需 `--dry-run` 的可复用脚本；支持 `--out` 指定路径与 `--use` 复用备份增强已有脚本，路径遵循“参数/自然语言 > 私人资料 `outputs.md` > 现场评估推荐”并克制建议写入私人资料。
- **新增显式技能 `help`（`/letsgo:help`）**（[ADR-0035](docs/adr/0035-context-viewer-script-it-help-and-workflow-refinements.md)）：实时核对 `plugin.json` 与 `skills/*/SKILL.md` 现状，输出极其精简的插件速览（基础规则、专有名称速查、全部 14 个技能一览表及核心单行 `→` 执行流程），支持按技能名、`terms` 或 `rules` 聚焦查看。

### 变更

- **优化 `guide-me` 与 `handle-it` 的工程闭环、参数、互斥与 `swarm` 消歧**（[ADR-0035](docs/adr/0035-context-viewer-script-it-help-and-workflow-refinements.md)）：更新 `advance/core.md`、`advance/kickoff.md`、`orchestration.md`、`routes/engineering.md`、`guide-me/SKILL.md` 与 `handle-it/SKILL.md`：分析阶段按需评估是否选用 `tdd`/`code-review`/`implement`（不强加），一旦选用即在开工前锁定测试接缝与审查基点／Spec 来源并透传至 `/swarm` 派单与托管自动推进；确立两技能双向互斥并移除 `guide-me` 收尾的 `handle-it` 提示词；新增 `--skills` 参数支持；明确 `swarm`/`/swarm` 指代原生 `/swarm` 并排除 `letsgo:try-swarm`。
- **为 `stepping-begin` 增加 `--full`/`--simple` 模式参数支持**（[ADR-0035](docs/adr/0035-context-viewer-script-it-help-and-workflow-refinements.md)）：默认模式（无参数或 `--simple`）下前置只读盘点由智能体在展示第 1 步前内部完成，步进仅保留变动步骤（纯只读任务保留单步兜底）；传 `--full`（兼容 `--total`、`--fully`）时将只读步骤一并纳入步进会话。
- **同步清单、校验门禁、单元测试与仓库文档**：更新 `plugins/letsgo/plugin.json` 描述、`scripts/validate.py`（`EXPECTED_SKILLS` 扩至 14 个及专属路由校验）、`scripts/tests/test_plugin_validation.py`、`scripts/tests/test_context_viewer.py`、`README.md`、`docs/authoring.md`、`docs/compatibility.md` 与 `GLOSSARY.md`。

## [0.0.20] - 2026-12-04

### 变更

- **收敛原生 `/swarm` 协作约定至单一事实源并补充 `letsgo` 按需路由**：将写边界隔离、防 `[stall]` 误报（发起预计 >1 分钟后台长任务前先发不含 `@` 的 `[progress]` 状态备忘）、禁止 worker 内套娃调用其他编排器、看板交接引用 `#seq` 而非重贴长哈希及 ≥3 个大型多端仓配 2 位独立 verifier 约定统一沉淀至 `plugins/letsgo/skills/letsgo/references/orchestration.md`；在隐式技能 `letsgo/SKILL.md` 的 `description` 与条件路由表补充按需读取入口并在 `scripts/validate.py` 纳入必填路由校验；精简 `try-swarm/SKILL.md` 重复段落为单一引用，并同步更新 `docs/authoring.md`、`docs/compatibility.md` 与 `README.md`。
- **补充 `scripts/validate.py` 非 CI 本地 Git 钩子激活提示**：在非 CI 环境、存在 `.githooks/` 且处于 Git 工作树但未激活 `core.hooksPath = .githooks` 时输出 `[WARN]` 激活提示（不影响非 Git 或临时目录校验结果），并在 `scripts/tests/test_pre_commit_hook.py` 补充对应单元测试。

## [0.0.19] - 2026-12-04

### 变更

- **更新作者与仓库迁移引用**：将插件清单 `plugins/letsgo/plugin.json` 的 `author.name` 设为 `Jashon Yang`、`author.url` 设为 `https://github.com/jashyng`、`repository` 设为 `https://github.com/jashyng/letsgo-skills`，并同步更新 `AGENTS.md` 与 `docs/agents/issue-tracker.md` 等仓库引用至 `jashyng/letsgo-skills`。

## [0.0.18] - 2026-12-01

### 新增

- **新增全局按需基础规则 `references/temp-capabilities.md`（临时能力按需启停）**（[ADR-0034](docs/adr/0034-on-demand-disabled-capabilities.md)）：支持在已启用能力不足或涉及特定工具链时，按“纯 Skill／静态规则直读免开关、运行时 MCP 按需安全启停、任务完结即关防误关、无状态尽力清理与热重载兜底衔接”策略自动调度本机已安装但禁用的插件与 MCP，并输出 `【临时能力】` 单行极简说明；含 `hooks/`、缺登录凭证或未安装能力仍交由用户确认，含 `agents/` 插件严禁调用第三方自定义子智能体。

### 变更

- **接入临时能力规则并收编推进开工清单边界**（[ADR-0034](docs/adr/0034-on-demand-disabled-capabilities.md)）：更新 `letsgo/SKILL.md` 路由表与触发描述、`advance/core.md`、`advance/kickoff.md`、`routes/engineering.md`、`routes/interface.md`、`GLOSSARY.md`（新增“临时能力”词条并修订“开工清单”）、`docs/compatibility.md`（含 2026-12-01 `agy mcp/plugin enable` 热重载实测边界）及 `scripts/validate.py` 必填路由校验。

## [0.0.17] - 2026-12-01

### 新增

- **新增显式技能 `cad-qto`（`/letsgo:cad-qto`）及内置脚本 `scripts/cad_qto.py`**（[ADR-0033](docs/adr/0033-cad-qto-skill.md)）：支持自动优先调用本机 `ODAFileConverter`（回退 `dwg2dxf`）将 `.dwg` 转为临时 `.dxf`（不改写原图），并通过 `uv run --with ezdxf` 执行 `inspect` / `measure` / `blocks` / `text` 批量矢量算量与 PDF 双轨复核；技能总数由 10 个增至 11 个（显式技能 10 个）。

## 历史归档

早期月份变更日志已按月归档至：

- [2026-11（0.0.10–0.0.16）](docs/changelog/2026-11.md)
