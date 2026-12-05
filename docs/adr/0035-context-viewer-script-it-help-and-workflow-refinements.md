# ADR-0035：新增 context-viewer、script-it、help 技能并优化推进与步进机制

> 状态：文中 `guide-me` 与 `handle-it` 及双入口互斥规则已由 [ADR-0037](0037-hint-me-replaces-guide-me-and-handle-it.md) 替换为单入口 `hint-me`（`--skills` 参数、`swarm` 消歧与工程接缝／基点预锁持续保留）。

修订 [ADR-0032](0032-guide-me-handle-it-and-take-notes.md) 中关于 `guide-me` 与 `handle-it` 跨技能引导、参数指定、`swarm` 消歧与工程质量闭环约束，以及 `stepping-begin` 步骤粒度过滤规则；新增 `context-viewer`、`script-it` 与 `help` 三个显式技能，插件技能总数由 11 个增至 14 个（隐式技能 `letsgo` + 13 个显式技能）。

## 背景与问题

1. **工程交付 `tdd` 与 `code-review` 在多代理及自动推进下存在隐藏停顿与漏跑隐患**：当在 `guide-me` / `handle-it` 中选用 `/swarm` 或无人值守推进时，`tdd` 要求写测试前确认接缝、`code-review` 要求给定对比基点与 Spec 来源，若未在开工前预锁就会导致 worker 中途停下复问或漏审；但若写成所有任务必跑的硬规则，又会给非编码或简单微改强加负担。
2. **`guide-me` 与 `handle-it` 存在串扰与命令歧义**：`guide-me` 收尾附带 `handle-it` 提示词容易造成概念串扰，且未在能力筛选中显式互斥；同时两者能力初筛会把用户指定的 `swarm` 误匹配为清单中的 `letsgo:try-swarm`，而非宿主原生 `/swarm`。
3. **缺少可控步进粒度、无污染上下文观察、脚本沉淀与极简插件速览能力**：`stepping-begin` 此前默认把只读盘点拆作步骤；查看上下文占用、压缩次数、缓存命中率与模型缺少配合 `/btw` 的自包含只读技能；经常复用的自动化任务缺少“边完成任务边沉淀健壮脚本”的专属技能；用户与维护者也缺少一屏可览的插件现状与内部流程总览。

## 决策

2026-12-04 决定实施以下六项改进：

1. **按需评估工程质量并前置锁死约束（不写死硬规则）**：在 `routes/engineering.md`、`advance/kickoff.md` 与 `orchestration.md` 中明确——先在分析阶段按任务复杂度与性质现场评估是否选用 `tdd`、`code-review` 或 `implement`；**仅当方案确认选用时**，必须在开工停点前完成测试接缝确认（注明“接缝已预确认，不得停下复问”）与审查基点／Spec 来源锁定（单任务优选 `/implement`，多工单 `/swarm` 优选“逐单 `tdd` + 收口双轴 `code-review` 清零”），并透传至 `/swarm` 派单与托管自动推进。
2. **`guide-me` 与 `handle-it` 双向互斥、`--skills` 参数与 `swarm` 消歧**：
   - 在 `advance/core.md`、`guide-me/SKILL.md` 与 `handle-it/SKILL.md` 中确立双向互斥（筛选互不纳入、同消息同调停下二选一），并移除 `guide-me` 收尾的 `handle-it` 提示词；
   - 增加 `argument-hint` 与 `--skills <技能或插件组>` 参数格式（与既有自然语言指定等价，不增设改变范围规则的 `--only`）；
   - 规定 `guide-me` / `handle-it` 中的 `swarm` / `/swarm` 一律指代 Antigravity 原生 `/swarm`，并在能力初筛中默认排除 `letsgo:try-swarm`。
3. **`stepping-begin` 模式参数化**：增加 `argument-hint: "[--full|--simple] <需求>"`；默认（无参数或 `--simple`）由智能体在展示第 1 步前自行完成前置只读调查，仅将变动动作拆入步骤（整任务纯只读时保留单步兜底）；传 `--full`（兼容 `--total`、`--fully` 别名）时纳入只读盘点步骤。
4. **新增 `letsgo:context-viewer`**：内建仅使用 Python 标准库（`sqlite3` `mode=ro`）的 `scripts/context_viewer.py`，直接从 `$ANTIGRAVITY_APP_DATA_DIR/conversations/<id>.db` 与 `transcript.jsonl` 读取上下文窗口占用率与分项占比、压缩次数、本轮/累计缓存命中率、使用模型及可选 `--all` 子智能体明细，推荐配合原生 `/btw /letsgo:context-viewer` 调用，不依赖任何第三方插件。
5. **新增 `letsgo:script-it`**：在执行当前任务的同时产出健壮、参数化、含 `--help`/输入校验/中文运行阶段日志/按需 `--dry-run` 的可复用脚本；按“参数 `--out`／自然语言 > 私人资料 `outputs.md` > 现场评估推荐”定路径并克制评估是否建议写入私人资料；支持 `--use` 复用与备份增强已有脚本。
6. **新增 `letsgo:help`**：实时核对插件 `plugin.json` 与 `skills/*/SKILL.md` 现状，输出包含基础规则、专有名称速查、全技能一览表与单行 `→` 内部执行流程的极简速览，支持按技能名、`terms` 或 `rules` 聚焦查看。

## Considered Options

- **将 `tdd` 与 `code-review` 设为所有工程任务硬性必选**：能确保最高覆盖率，但会导致配置调整、简单微改与一次性脚本也背负完整红绿循环与双轴审查开销，降低灵活性；改为“现场评估是否选用 + 一旦选用即前置锁死”。
- **`guide-me` / `handle-it` 增设 `--only` 严格限定参数**：可提供硬性白名单，但会破坏两技能原有“优先范围 + 允许 `（范围外）` 更优补充”的一致语义；仅引入 `--skills` 作为与自然语言等价的显式参数格式。
- **在 `context-viewer` 中依赖第三方插件运行时代码解析会话指标**：开发省事但破坏插件自包含性（未装或禁用第三方插件即失效）；改为内置零依赖标准库只读脚本。
- **为 `stepping-begin` 采用 `--fully` / `--total` 作为主参数名**：`--total` 易与数值总计混淆、`--fully` 易被误解为自动执行全流程；主推单单词 `--full`（默认无参数或 `--simple` 为精简仅变动模式）并兼容别名。

## Consequences

- `plugins/letsgo/skills/` 技能总数扩展至 14 个，同步更新 `scripts/validate.py`、`scripts/tests/`（新增 `test_context_viewer.py` 与校验用例）以及 `README.md`、`docs/authoring.md`、`docs/compatibility.md`、`GLOSSARY.md` 与 `CHANGELOG.md`。
- 保持 [ADR-0010](0010-no-hooks-skills-carry-rules.md) 与 [ADR-0031](0031-antigravity-only-and-quota-discipline.md) 约束：新增技能均为显式技能（`disable-model-invocation: true`），不引入任何事件钩子或自定义智能体。
