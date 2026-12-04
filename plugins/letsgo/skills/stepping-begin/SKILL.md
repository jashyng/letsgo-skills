---
name: "letsgo:stepping-begin"
description: 仅在显式调用时，把用户的需求当作明确需求建立步进会话，并立即给出第一步的完整内容。
argument-hint: "[--full|--simple] <需求>"
disable-model-invocation: true
---

# letsgo: stepping begin

遵守[语言约定](../letsgo/references/language.md)、[步进会话](../letsgo/references/stepping/workflow.md)和[步骤输出格式](../letsgo/references/stepping/instruction-format.md)；其他规则按[letsgo 规则入口](../letsgo/SKILL.md)命中时读取。

建立新的步进会话，只展示第一步，不执行步骤。

1. **解析模式参数**：
   - **默认模式**（未带参数或传 `--simple`）：步进列表仅包含涉及变动动作（新建、修改、删除、变更、重建、安装、发布）的步骤；前置只读盘点与信息采集由智能体在输出第一步前自行只读完成，不计入步骤。仅当整项任务本身为纯只读排查或报告、无任何变动动作时，保留 1 个 `只读` 或 `报告` 步骤兜底。
   - **完整模式**（传 `--full`，亦兼容 `--total`、`--fully` 别名）：将只读盘点与调查一并拆入步进会话的步骤序列中。
2. 把用户的需求当作明确需求：不做需求评估、方案讨论或追问。存在多种理解时取最合理的一种，在第一步开头用一行写明“按此理解：……”；用户之后的纠正按返工处理。能从环境、文件或上下文核实的事实由智能体自行核实。
3. 按步骤粒度与上述模式把任务拆成有独立完成条件的步骤，保存在内部会话状态中。
4. 直接展示第一步的完整具体操作、完成证据和停止条件，不提示控制选项。
