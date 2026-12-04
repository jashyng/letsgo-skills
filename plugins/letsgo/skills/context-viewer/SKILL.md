---
name: "letsgo:context-viewer"
description: 仅在显式调用时，只读查看当前会话或关联子智能体的上下文窗口占用百分比、已压缩次数、缓存命中率与使用模型（推荐配合 /btw 使用）。
argument-hint: "[--all|--subagents|<conversationId>]"
disable-model-invocation: true
---

# letsgo: context viewer

遵守[语言约定](../letsgo/references/language.md)；其他规则按[letsgo 规则入口](../letsgo/SKILL.md)命中时读取。

只读查询并输出当前会话（及可选关联子智能体）的上下文遥测卡片。推荐用户通过 `/btw /letsgo:context-viewer` 在旁支提问中无污染调用，也兼容直接 `/letsgo:context-viewer` 调用。

1. **解析参数**：
   - 传入 `--all`、`--subagents` 或表达展开子智能体时，传参 `--all`；
   - 传入具体会话或子智能体 ID 时，将该 ID 作为位置参数传给脚本；
   - 默认不加参数，输出当前会话紧凑卡片与子智能体 1 行摘要。
2. **运行只读脚本**：定位与本 `SKILL.md` 同技能目录下的 `scripts/context_viewer.py` 并执行（只读访问 `$ANTIGRAVITY_APP_DATA_DIR/conversations/<id>.db` 与 `transcript.jsonl`，绝不写入任何文件）：
   ```sh
   python3 -B "<本技能目录>/scripts/context_viewer.py" [参数]
   ```
3. **直接呈现卡片**：按脚本输出的紧凑排版原样呈现给用户，不附加冗余解释。若在终端沙箱或受限 `/btw` 模式下无法读取工作区外的 `~/.gemini/antigravity/` 目录，如实说明受限原因并提示改在主对话或放行只读权限后查看。
