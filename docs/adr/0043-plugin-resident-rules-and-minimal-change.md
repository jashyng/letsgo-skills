# ADR-0043：开放单一插件常驻规则并吸收最小完整变更准则

修订 [ADR-0010](0010-no-hooks-skills-carry-rules.md) 与 [ADR-0036](0036-slash-hidden-letsgo-and-gemini-export.md) 中关于禁止插件使用 `rules/` 目录的部分；事件钩子禁令、自定义智能体禁令（防 4× 扣费）、`letsgo` 隐式技能斜杠隐藏方式及仓外 `Gemini 导出包` 边界均保持不变。

## 背景与问题

1. **反过度设计编码纪律需要全局稳定生效**：将 Ponytail 32 行精简编码准则放进隐式技能 `letsgo` 的按需路由表时，日常编码对话未必触发技能选用，无法像全局规则那样稳定约束“改动前先定界、最小完整变更阶梯与必守底线”。
2. **宿主原生能力与预算隔离已具备**：Antigravity 原生支持插件内 `rules/AGENTS.md`（纯 Markdown、无 frontmatter）随插件启用自动合并为全局常驻规则，且为常驻/全局规则单独分配 `20,000` tokens 预算（与技能/MCP 预算隔离）；开关 `letsgo` 插件即可一键启停，无需改动用户本机 `~/.gemini/GEMINI.md`。

## 决策

2026-12-14 决定在 `plugins/letsgo/` 中开放**单一插件常驻规则** `plugins/letsgo/rules/AGENTS.md`，并同步收紧校验门禁：

1. **单文件、无 frontmatter 与严格体积上限**：
   - `plugins/letsgo/rules/` 仅允许存在唯一非空常规文件 `AGENTS.md`（禁止其他文件、子目录或软链接），且严禁包含 YAML frontmatter（保证 Antigravity 稳定常驻加载）；
   - `scripts/validate.py` 设定 `4096` 字节硬上限（沿用 92% 软预警），并将该文件纳入废弃术语、历史引用、断链断锚与私密路径检查；继续严禁 `hooks/`、`hooks*.json`、`hooks` 字段、`agents/` 与 `openai.yaml`。
2. **高密度简体中文正向重写与边界收敛**：
   - 吸收 Ponytail 32 行核心工程原则（改动前先定界、六阶最小完整变更阶梯、方案求简变更求全、根因单点修复、非平凡逻辑配自检、信任边界/防数据丢失/安全/无障碍等底线必守），去除角色扮演口吻与自指彩蛋，明确仅适用于编写/修改/重构/评审代码与脚本任务；
   - 移除 `shortcut: <limit>, <when to upgrade>` 私有注释格式，改为确需折中时按目标项目注释约定注明局限与升级条件或在答复末尾说明；
   - 结尾 1～2 行“跳过/未验证/风险”尾注改为条件输出（有实质项才写，无则省略，不破坏 `guide-me` 完工报告或 `fault-report` 固定格式）；
   - 写明优先级让位条款：作为日常编码默认底线生效；当显式调用专项工程技能（如 `tdd`、`codebase-design`、`improve-codebase-architecture`、`prove-it`）或目标仓库 `AGENTS.md` / `CODING_STANDARDS.md` 有更具体约定时，冲突部分以专项技能或仓库规则为准。
3. **单事实源去重与仓外导出边界**：
   - `skills/letsgo/references/` 既有按需规则资料不向 `rules/AGENTS.md` 搬迁；精简 [output.md](../../plugins/letsgo/skills/letsgo/references/output.md) 去掉与常驻规则重复的“注释只解释 why”半句，保留项目注释规范、SQL 注释与 `sh <<'COMMANDS'` 专责；
   - 不修改 `scripts/export_gemini.py` 及仓外 `Gemini 导出包` 的 `GEMINI-INSTRUCTIONS.md`（仅在 Antigravity `letsgo` 插件内生效）。

## Considered Options

- **继续禁止 `rules/`，改放入隐式技能 `letsgo` 的按需路由**：日常编码未必触发技能选用，违背“作为全局规则稳定生效”的目标。
- **直接写入用户本机 `~/.gemini/GEMINI.md`**：脱离 `letsgo` 插件版本治理与一键启停能力，也违背不静默修改用户全局规则文件的原则。
- **同步将 `language.md` 等既有 `references/` 迁入 `rules/AGENTS.md`**：会导致常驻规则膨胀并挤占全局 20k 预算；选择仅纳入本次极简编码纪律并设 4 KiB 机械上限。

## Consequences

- `plugins/letsgo/` 仍严守零事件钩子、零自定义智能体（1× 费率）红线；`agy plugin validate plugins/letsgo` 预期显示 `skills 15 · agents 0 · rules 1 · hooks 0 · mcpServers 0 · sidecars 0`。
- 同步更新 `GLOSSARY.md`、`docs/adr/0010-no-hooks-skills-carry-rules.md`、`docs/adr/0036-slash-hidden-letsgo-and-gemini-export.md`、`AGENTS.md`、`README.md`、`docs/authoring.md`、`docs/compatibility.md`、`plugins/letsgo/skills/help/SKILL.md`、`CHANGELOG.md`、`scripts/validate.py` 与单元测试。
