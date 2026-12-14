---
name: "letsgo:help"
description: 仅在显式调用时，实时汇总并输出极其精简、排版清晰的 letsgo 插件速览（基础规则、专有名称、全技能表与核心内部执行流程）。
argument-hint: "[<技能名>|terms|rules]"
disable-model-invocation: true
---

# letsgo: help

遵守[语言约定](../letsgo/references/language.md)；其他规则按[letsgo 规则入口](../letsgo/SKILL.md)命中时读取。

向用户与维护者输出一份极其简练、结构美观的 `letsgo` 插件现状速览，用于快速上手与掌握插件当前结构；所有版本与技能列表须核对插件根目录现状，不凭记忆编造。

1. **核对现状**：
   - 读取本技能上两级插件根目录的 `plugin.json` 获取当前真实 `version`；
   - 核对插件根目录 `rules/AGENTS.md`（若存在）获取插件常驻规则概况；
   - 扫描 `skills/*/SKILL.md` 的 `name`、`argument-hint` 与 `description`，并按需对照 [letsgo 规则入口](../letsgo/SKILL.md) 核对规则路由；若用户传参聚焦某个技能名、`terms` 或 `rules`，仅精读对应文件并输出聚焦视图。
2. **默认极简总览排版**（控制篇幅、多用表格与单行 `→` 流程，不写冗长段落）：
   - **一、版本与基础规则**：标明当前版本与技能总数；3～5 条要点概括插件红线（1× 配额禁自定义子智能体、无事件钩子、私人资料隔离于 `~/.agents/letsgo/personal/`）、插件常驻规则（`rules/AGENTS.md`，最小完整变更编码准则）与核心隐式规则（语言、临时能力按需启停、变更安全、文件位置、代码输出）。
   - **二、专有名称速查**：2 列表格（术语｜1 句极简含义），覆盖 `插件常驻规则`、`推进方式`、`提示式`、`回复提示`、`代跑授权`、`门禁/示范点`、`起步提示/完工报告`、`现场评估优先`、`续接方式/交接方式`、`触发标签`、`步进会话`、`用户交付物`、`私人资料`、`临时能力`、`客户端调优`、`调优面（客户端运行面／全局规则面／仓库规则面）`、`工作模式`。
   - **三、全部技能一览**：表格列明 `技能 / 调用`、`参数` 与 `1 句话定位`（区分唯一隐式技能 `letsgo`［注明“隐式场景命中，`/` 菜单隐藏”］与全部显式技能）。
   - **四、核心执行流程**：每个核心技能仅用 1 行 `→` 箭头链展示内部路径（含 `letsgo`、`guide-me`、`stepping-begin/doit/finish`、`script-it`、`context-viewer`、`tune-ai`、`work-mode`、`prove-it`、`try-swarm`、`git-wrap`、`cad-qto`、`take-notes`、`help`）。
