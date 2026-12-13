---
name: "letsgo:work-mode"
description: 仅在显式调用时，按一个或多个标准工作模式或自然语言描述，结合本机实装插件与 MCP 现场评估并批量切换常驻工作台（支持 lite 纯净模式与 --yes 直跑）。
argument-hint: "[--yes] <模式键...|lite|自然语言描述>"
disable-model-invocation: true
---

# letsgo: work mode

遵守[语言约定](../letsgo/references/language.md)、[临时能力按需启停](../letsgo/references/temp-capabilities.md)、[工作模式目录与现场评估规范](../letsgo/references/work-modes.md)与[私人资料与远程连接](../letsgo/references/personal-context.md)；其余规则按[letsgo 规则入口](../letsgo/SKILL.md)命中时读取。

按当前阶段工作重心批量启用对应`工作模式`的已装插件与全局 MCP，并关闭不相关的有载荷垂直能力，让客户端保持轻量高效。

## 执行步骤

1. **解析目标与只读盘点**（完成条件：已确定目标模式集合、本机实时清单与可选个人覆写）：
   - 提取 `--yes` / `-y` 标记与目标模式（支持单选、多选并集与自然语言映射；未传参且上下文无法推断时，输出当前启用摘要与 `work-modes.md` 的 11 个模式键速览后停下）。
   - 运行 `agy plugin list --json`（按 `temp-capabilities.md` 使用 `path` 末段目录名）与 `agy mcp list`，并按 `work-modes.md` 合并可选本机个人覆写。

2. **现场评估与极简变更预览**（完成条件：计算精确差集；无 `--yes` 时已输出极简预览并停下等待确认）：
   - 依 `work-modes.md` 完成现场评估、底座／零载荷纯显式保护与表外语义归类，并按 `temp-capabilities.md` 排查安全拦截项，将已装项划分为 `拟启用`、`拟关闭`、`安全拦截` 与 `保持不变`。
   - **极简输出预览**（只列实际变动项，不展开冗长的未变动列表）：
     - 首行：`工作模式目标：<专有名称（模式键）>`（如 `Web 前端模式（web）+ 服务端模式（server）`）；
     - `+ 拟启用`：逐项列出名称与极简用途；
     - `- 拟关闭`：逐项列出名称；
     - `🔒 安全拦截（跳过自动启用）`：仅在存在时列出名称与原因；
     - 尾注 1 行：说明核心底座与零载荷显式插件保持不变（未安装的头部推荐项至多附半句提示）。
   - 未传 `--yes` / `-y` 时停下等待用户确认或微调；传入 `--yes` / `-y` 时跳过等待，直接执行安全变动项（`🔒 安全拦截` 项仍保持跳过）。

3. **批量切换与生效提示**（完成条件：全部授权变动项执行完成并核验结果）：
   - 执行 `agy plugin enable/disable <目录名>` 与 `agy mcp enable/disable <name>` 应用已确认安全项（安全拦截项未获本轮点名放行时跳过）。
   - 核验命令退出状态，输出极简执行计数并提醒**开启新会话使更新后的工作台生效**。
