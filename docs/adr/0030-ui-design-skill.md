# 新增显式技能 ui-design：分阶界面设计引导与跨端双轨协同

> 状态：三端提示词语法及原生多智能体配额分层已由 [ADR-0031](0031-antigravity-only-and-quota-discipline.md) 收敛为 Antigravity 单端；`ui-design` 技能已由 [ADR-0032](0032-guide-me-handle-it-and-take-notes.md) 移除并取代，`ui-route.md` 演进为 `routes/interface.md`。

修订 [ADR-0017](0017-minimal-plugin.md)、[ADR-0026](0026-0.0.8-skills-update.md)、[ADR-0028](0028-guide-skill-and-rules-update.md) 与 [ADR-0029](0029-minimal-prompts-and-orchestrator-choice.md) 中关于插件技能列表、数量与 `orchestration.md` 共用范围的部分；插件技能总数由 10 个增至 11 个（隐式技能 `letsgo` + 10 个显式技能）。

2026-11-28 决定新增显式技能 `plugins/letsgo/skills/ui-design/`（`name: "letsgo:ui-design"`，Codex 菜单显示 `letsgo: ui design`，设 `disable-model-invocation: true`、`allow_implicit_invocation: false`）及其专属路由参考 `plugins/letsgo/skills/letsgo/references/ui-route.md`，并同步扩展 `plugins/letsgo/skills/letsgo/references/orchestration.md` 为 `matt-flow`、`try-swarm` 与 `ui-design` 共用：

- **定位与启动节奏**：`ui-design` 面向 Web、移动（iOS / Android / Flutter / React Native）及桌面端（macOS / Windows / Electron / Tauri）的 UI/UX 设计、规范文档与页面生产。首轮只执行只读摸底（核验核心前置 `ui-ux-pro-max`、探测技术栈、既有令牌与门禁），按 **全新项目（0→1）／全重设／仅改进／纯设计产出** 四类项目态势动态裁剪 2～6 个阶段路线后，输出第 1 阶段现场分析推荐方案与第 1 条极简可复制代码块提示词并停下（除非首条消息明确要求直跑第 1 阶段），每阶段主答复首行带 `第 K/M 阶段` 进度标识，后续逐阶段验收后递进推荐下一阶段。
- **极简显式教学规范**：凡本阶段用到 `ui-ux-pro-max` 家族子技能及关键参数（`--design-system`、旋钮、`--persist`、`--tokens`、`--page`、`--domain`、`--stack`、`validate-tokens.cjs` 等），均强制翻成显式命令与参数写进 **1～3 行代码块**，并随本阶段现场选配的 `mattpocock-skills` 主干技能与宿主原生多智能体机制一同呈现；施工清单留在 `MASTER.md`、`pages/*.md` 或正文中，底层平台工具后台自动配合。代码块适配 `/` 与 `$` 三端语法，同会话接力脱离 `letsgo:ui-design` 前缀，代码块外附 1～3 行参数分工速记。
- **跨端双轨令牌与产物隔离**：Web 及 Web 容器桌面端走 `--tokens css`、`design-system` 校验、`ui-styling`（非 shadcn 原语限定仅取 Tailwind 语义类）与 `quick-reference.md`；移动与原生桌面端走平台中立 `--tokens dtcg`（JSON）与原生主题映射、对应 `--stack` 及 `pro-rules.md` 核查，屏蔽纯 Web 的 CSS/shadcn 脚本。探索期预览放短期路径，选定规范与资产入项目目录（未获明确授权不用 `--force` 覆盖已有 `MASTER.md`），衍生汇报物料默认写至会话工件目录或 `~/.agents/letsgo/generated/product/<任务>/`。
- **单前置分级与编排互斥防撞**：仅将 `ui-ux-pro-max` 设为核心必需前置；同家族其余 6 个子技能、`mattpocock-skills` 与宿主原生多智能体（Antigravity `/swarm`、Claude Code `Agent Teams`、Codex `multi_agent_v2`）均按宿主实装与阶段收益现场选配，直出原生表达且与 `/implement-spec` 严格二选一不叠加；并行改 UI 时遵守底座外壳先行、零文件交集与单一 verifier 统跑校验防撞约定，收官提供双层视觉验收与实战速查复盘。

## Considered Options

- **继续复用通用能力路由 `letsgo:guide` 处理 UI 设计**：`ui-ux-pro-max` 家族技能大多未设 `disable-model-invocation: true`，`guide` 的默认策略是不停下静默直接推进，既无法形成“探索预览选型 → 固化 `MASTER.md` → `--page` 覆写 → 底座先行 → 分批实施 → 双层验收”的分阶段视觉拍板门禁，也不会主动把隐式触发转写为显式参数代码块教给用户；保留 `guide` 无领域预设、独立新增 `ui-design` 更正交清晰。
- **沿用 250～350 字长代码块把所有组件文件路径与检查命令全写进提示词**：虽然脱离上下文也能读懂，但手写复用门槛高、与已落盘的 `MASTER.md`/`pages/*.md` 重复；改为“1～3 行最小显式技能+关键参数+指针”并将施工明细沉淀于规范文档与正文，兼顾教学性与极简复用。
- **对所有端统一套用 `--tokens css` 与 `ui-styling`**：会在 iOS / Android / Flutter / macOS / Windows 原生客户端产生误导且触发不存在的 Tailwind/shadcn 脚本；改为按摸底技术栈在 `css` 与平台无关 `dtcg` 双轨间自动切换。
- **硬性捆绑 `mattpocock-skills` 与 `/swarm`**：简单局部 UI 改进或纯设计产出并不需要建 Spec/Tickets 或拉起多智能体；改为仅 `ui-ux-pro-max` 硬前置，其余三方能力视现场收益动态推荐。

## Consequences

- `letsgo` 插件技能数量增至 11 个；需同步更新三端 `plugin.json`、`scripts/validate.py`（新增 `UI_DESIGN_ROUTES` 与 `EXPECTED_SKILLS`）、`scripts/tests/test_plugin_validation.py`、`GLOSSARY.md`（新增 `界面设计引导` 词条）、`README.md`、`docs/authoring.md`、`docs/compatibility.md` 与 `CHANGELOG.md`（`## [Unreleased]`）。
- `ui-design` 与 `matt-flow`、`try-swarm` 共享 `orchestration.md` 的三端原生多智能体映射、互斥择优与最小上下文指针规则，保持插件规则单点维护不重复。
