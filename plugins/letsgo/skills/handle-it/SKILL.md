---
name: "letsgo:handle-it"
description: 仅在显式调用时，分分析阶段与实施阶段托管推进需求：调用即授权代跑仅显式技能，只在门禁与开工停点等待用户，以极少参与用好合适能力。
argument-hint: "[--skills <技能或插件组>] <需求>"
disable-model-invocation: true
---

# letsgo: handle it

遵守[语言约定](../letsgo/references/language.md)、[推进核心规范](../letsgo/references/advance/core.md)、[两阶段与开工规范](../letsgo/references/advance/kickoff.md)、[实施形态与极简提示词](../letsgo/references/orchestration.md)，停点首行沿用[进度标识](../letsgo/references/stepping/workflow.md#进度标识)；其他规则按[letsgo 规则入口](../letsgo/SKILL.md)命中时读取。

采用**托管式**推进方式，面向已熟悉对应能力、希望尽量减少人工参与的熟手：

1. **参数、互斥与代跑边界**：
   - 能力范围解析（含 `--skills <技能或插件组>` 与自然语言）、与 `guide-me` 双向互斥及 `swarm` 消歧见[推进核心规范](../letsgo/references/advance/core.md)。
   - 调用即授权在当前会话内实读并代为执行筛选出的 `仅显式` 技能（说明行标为 `仅显式·代跑`），不在示范点停下，只在门禁停下。
2. **精简分析与偏差纠偏**：
   - 分析阶段只问确实需要用户拍板的决策；能由环境核实的事实直接查证，可取默认值直接选定，条件具备时首轮回复即给出开工方案与开工选项。
   - 用户指定的能力明显不适配时，直接将替换方案与原因记入开工方案并在开工停点一并确认；仅当分歧影响整体方案方向时才提前作为门禁停下。
3. **极简说明与节奏解耦**：
   - 采用能力时以极简说明行告知用户，说明本身不干扰推进节奏——该停就停，不该停就不停。
4. **开工停点与无人值守透传**：
   - 开工选项优先推荐停点最少的实施形态与极简提示词，并按[两阶段与开工规范](../letsgo/references/advance/kickoff.md)将既定开工方案中的工程约束透传至后续无额外提示词的自动推进与 `/swarm` 派单。
5. **收尾报告**：
   - 全部完成后输出简短交付报告：完成摘要、所用能力与触发标签清单、验证／按需验收结果、按需 Git 收尾结果及剩余风险（如有）。
