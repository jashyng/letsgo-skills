# 整合推进技能为 guide-me 与 handle-it，并将 write-an-article 更名为 take-notes

> 状态：本地禁用能力排查与开工清单边界已由 [ADR-0034](0034-on-demand-disabled-capabilities.md) 修订；`guide-me` 与 `handle-it` 双向互斥、`--skills` 参数、`swarm` 消歧与工程接缝／基点预锁已由 [ADR-0035](0035-context-viewer-script-it-help-and-workflow-refinements.md) 修订；`guide-me` 与 `handle-it` 已由 [ADR-0037](0037-hint-me-replaces-guide-me-and-handle-it.md) 移除并取代为 `hint-me`，推进机制、条件开工停点、长程自主命名与按选生成 `kickoff.md` 同步修订。

修订 [ADR-0017](0017-minimal-plugin.md)、[ADR-0019](0019-write-an-article-skill.md)、[ADR-0020](0020-matt-flow-skill.md)、[ADR-0028](0028-guide-skill-and-rules-update.md)、[ADR-0029](0029-minimal-prompts-and-orchestrator-choice.md)、[ADR-0030](0030-ui-design-skill.md) 与 [ADR-0031](0031-antigravity-only-and-quota-discipline.md) 中关于技能列表、数量、流程边界、多工单编排与触发标签的部分；插件技能总数由 11 个精简为 10 个（隐式技能 `letsgo` + 9 个显式技能），计划发布为 `0.0.16`。

2026-11-30 决定对 `letsgo` 插件做以下五项调整：

- **推进技能 3 合 2（`guide-me` 与 `handle-it`）**：
  - 移除职责高度重叠的 `guide`、`matt-flow` 与 `ui-design`，整合为一对互补且共用能力筛选规则的显式技能 `guide-me`（引导式）与 `handle-it`（托管式）：
  - **`guide-me`（引导式，学习优先）**：面向“知道或不知道该用哪些能力，但希望边完成需求边学会手写提示词与参数”的场景。在**门禁**与**示范点**（下一步适合由用户亲自显式调用能力以学习用法）停下并给出包含完整技能名与参数的极简提示词；未指定**能力范围**时，说明行补充半句选用理由；收尾复盘除提供脱离本技能的独立复用提示词外，另给出同类需求下次改用 `handle-it` 的参考提示词；取消旧 `guide` 中“调用时授权代跑显式技能”的分支，以保持与托管式边界清晰。
  - **`handle-it`（托管式，熟手省心）**：面向“已熟悉对应能力用法、希望少参与”的熟手场景。调用即授权代为执行仅显式技能，只在**门禁**停下，**分析阶段**保持精简（能自行核实的事实与可取默认值不再逐项追问，理想情况首轮即给出**开工方案**与**开工选项**）；采用能力时以极简说明行告知用户，但说明本身不干扰推进节奏（该停就停、不该停就不停）。
  - **统一的能力范围与纠偏规则**：两者共用同一套能力范围判定优先级（本次消息明确指定 > 上下文明确“用 X 来做” > 默认全部能力）、范围外更优能力直接采用并标明`（范围外）`、缺失能力先查本地禁用插件再检索市场、以及指定能力明显不适配时推荐更优替代的规则。区别仅在呈现节奏：`guide-me` 在分析阶段直接指出纠偏作为学习点；`handle-it` 将替换理由写进开工方案在**开工停点**一并确认（仅分歧影响整体方案方向时才提前作为门禁停下）。
- **限定范围的两阶段推进与开工机制**：
  - 对 [ADR-0017](0017-minimal-plugin.md) 废除通用流程的禁令作有限修订（且不复用任何已废除术语）：仅对 `guide-me` 与 `handle-it` 引入**分析阶段** → **实施阶段**的两阶段结构，其余技能与普通对话继续不受流程阶段约束。
  - **开工方案与强制开工停点**：分析阶段完成需求澄清与方案设计后产出**开工方案**，包含实施编排、会话形态、所用能力与触发标签、按需纳入的验收档位与 Git 收尾方案、**开工清单**以及预知的中途门禁。分析结束必须停在**开工停点**（不设例外），按需求从单会话直推、任务图编排、协同编排、分段实施、长程托管（`/goal`）五种**实施形态**中现场选出 2～3 个**开工选项**（其中 1 个标为推荐；`guide-me` 优先考虑学习收益，可推荐分段实施并将显式技能与参数写入提示词；`handle-it` 优先少停点、提示词极简），等待用户发送所选提示词后才进入实施。
  - **验收与 Git 收尾按需纳入**：仅当需求适合且现场评估推荐时，读取 `prove-it` 与 `git-wrap` 的 `SKILL.md`，在开工方案中分别给出 A/B/C 验收档位与 Git 收尾选项（不处理 / 仅提交 / 完整执行 `git-wrap`）；用户选定即视为预授权合并、推送与安全清理，但不削弱 `git-wrap` 原有的冲突即停、保护分支与禁 `--force` 等安全门槛。
  - **开工门禁与无人值守连续性**：开工停点前先由智能体自行核查环境，开工清单只列确实缺失且须人工处理的事项（含确定需要安装或启用的能力）。**实施阶段**第 1 步执行**开工门禁**集中清空开工清单，随后按所选实施形态尽量无人值守完成后续工作；若途中遇到意料外的人工阻塞，先完成不依赖该事项的全部工作后再一次性停下。
  - **新会话衔接策略**：推荐新会话且无现成 spec／Issue／handoff 载体时，按[文件位置](../../plugins/letsgo/skills/letsgo/references/file-paths.md)短期文件规则生成开工单作为最小指针；若新会话方案的开工清单包含需 AI 交互配合的事项，先在当前会话完成开工门禁清空，再交出干净的新会话原生提示词，仅当确需在新会话内处理门禁时才以 `/letsgo:handle-it`（或 `/letsgo:guide-me`）加开工单指针启动。
- **规则资料重组、领域路线与 Antigravity 多斜杠命令修正**：
  - 新增共用推进规则 `plugins/letsgo/skills/letsgo/references/advance/core.md`（能力范围、纠偏、触发标签、说明行、停点与提示词规范）与 `plugins/letsgo/skills/letsgo/references/advance/kickoff.md`（两阶段、开工方案、开工选项、开工门禁与按需验收／Git 收尾）。
  - 将原绑定特定插件的 `matt-route.md` 与 `ui-route.md` 通用化更名为按需求领域读取的**领域路线** `references/routes/engineering.md`（工程交付）与 `references/routes/interface.md`（界面设计），内部拆分为“通用阶段与要点”与“参考能力族”（`mattpocock-skills` 与 `ui-ux-pro-max`），即使未安装对应三方插件也可按通用阶段推进。
  - 扩充 `references/orchestration.md` 纳入五种实施形态及 `/goal` 适用条件（耗时长、完成条件可客观验证、开工门禁已清空人工依赖；不适用于分段实施或纯主观目测验收）。基于 2026-11-30 Antigravity 实测（单条消息任意位置的多个斜杠命令均可被识别注入，且 `/goal` 不会阻止技能在停点交互提问），移除过时的“仅识别位于开头的命令”与冗余脱离前缀限制，并将确认的交互选择前置写入长程开工提示词。停点主答复沿用 `stepping/workflow.md#进度标识` 格式并标明当前所属阶段。
- **7 类触发标签与“场景命中”正名**：
  - 触发标签固定为 `可隐式`、`仅显式`、`场景命中`（替代原“仅隐式”，准确表达菜单不可见、仅在场景相符时由宿主自动选用）、`内部路由`、`MCP 直调`、`内置工具`、`原生命令`（`/swarm`、`/goal`、`/plan`、`/compact` 等只能由用户发出的宿主命令，在两种推进方式中均构成门禁）。托管式代跑仅显式技能时标为 `仅显式·代跑`，让用户仍能看清该技能平时须显式调用。
- **更名 `write-an-article` → `take-notes`**：
  - 显式技能 `write-an-article` 更名为 `take-notes`（`/letsgo:take-notes`），对应 [GLOSSARY.md](../../GLOSSARY.md) 术语及正文文案由“文章”改为“笔记”；`file-paths.md` 兜底默认目录由 `~/.agents/letsgo/generated/product/articles/` 改为 `~/.agents/letsgo/generated/product/notes/`（已有文件按既有规则不迁移）；Obsidian properties 格式、四级编号及不读 vault 其他笔记规则保持不变。

## Considered Options

- **继续保留 `guide`、`matt-flow`、`ui-design` 三技能各自演化**：三者选能、推进、停点接力与复盘骨架高度重复，每次新增能力域或修正提示词规则都要同步改三处；且 `matt-flow` 与 `ui-design` 各自偏重工作流式或分阶指引式，用户无法对同一领域自由切换学习／托管节奏。
- **将托管式技能命名为 `workflow` 或 `autopilot`**：`workflow` 与宿主内置 `run_workflow` 工具、历史 workflow 概念及 `GLOSSARY.md` 中“步进会话”明确规避词冲突；`autopilot` 为名词短语，与 `guide-me`、`prove-it`、`try-swarm`、`git-wrap` 的动宾短语风格不统一，且容易被误解为完全无门禁自动执行；最终定名为 `handle-it`。
- **把 `prove-it` 与 `git-wrap` 的验收／收尾规则抽取复制进推进规则资料**：违背“一条规则只写一处”的插件架构约束，且会导致两份独立技能后续演进时口径分叉；改为现场按需实读两个 `SKILL.md` 并在开工方案中引用。
- **将“开工门禁之后全自动实施”设为硬性要求**：对于小型单次改动或用户希望在各环节审阅学习的场景过于僵硬，反而掩盖了更轻量的单会话 `/implement` 或分段实施形态；改为提供 2～3 个开工选项让用户按现场推荐与个人偏好选择。

## Consequences

- 本次整合移除 `guide`、`matt-flow`、`ui-design` 并重命名 `write-an-article`，属于破坏性变更；依据 [ADR-0027](0027-bare-xyz-versioning.md) `0.0.x` 制作期契约仍仅递增 `z` 发布为 `0.0.16`，并在 `docs/compatibility.md` 与 `CHANGELOG.md` 给出迁移映射（`guide` → `guide-me`；`matt-flow`、`ui-design` → 按学习或托管需求选用 `guide-me` 或 `handle-it` 并指定对应能力范围；`write-an-article` → `take-notes`）。
- `try-swarm`、`prove-it`、`git-wrap` 与 `stepping-*` 均保持独立调用入口与原有职责不变。
- 实施阶段将同步更新 `scripts/validate.py`（调整 `EXPECTED_SKILLS`、`LEGACY_PATTERNS` 与路由常量）、`scripts/tests/` 及 `README.md`、`docs/authoring.md`、`docs/compatibility.md`、`CHANGELOG.md`。
