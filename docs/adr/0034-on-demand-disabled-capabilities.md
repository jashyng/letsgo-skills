# ADR-0034：新增临时能力按需直读与启停基础规则

> 状态：文中涉及 `guide-me`／`handle-it` 的推进技能阶段引用已由 [ADR-0037](0037-hint-me-replaces-guide-me-and-handle-it.md) 修订为 `hint-me`。

修订 [ADR-0032](0032-guide-me-handle-it-and-take-notes.md) 中关于本机已安装但禁用能力的排查方式与开工清单边界。

## 背景与问题

日常工作跨多种技术栈与外部工具链，Antigravity 本机往往安装有大量插件与 MCP Server；为减少常驻工具描述与规则注入的 token 开销并提升客户端响应速度，日常只启用最常用的少数能力，其余能力保持禁用。此前 `letsgo` 插件在 `guide-me`、`handle-it` 与领域路线中将“启用本机已安装但禁用的插件／MCP”一律视为人工操作（仅提供 `customization://<dir>` 链接或列入开工清单），在普通对话中也缺乏按需自动直读或临时启停的统一基础规则，导致冷门任务仍需人工介入排查与开关。

## 决策

2026-12-01 决定在不增加常驻上下文注入、不引入事件钩子与自定义智能体的前提下，于隐式基础规则技能 `letsgo` 下新增规则资料 `plugins/letsgo/skills/letsgo/references/temp-capabilities.md`（并在 [GLOSSARY.md](../../GLOSSARY.md) 确立**临时能力**术语、修订**开工清单**边界）：

1. **维持 ADR-0010 隐式规则资料架构**：沿用 [ADR-0010](0010-no-hooks-skills-carry-rules.md) 由 `letsgo` 隐式技能按场景命中读取 `references/temp-capabilities.md`（同步加入 `scripts/validate.py` 必填路由检查），并由 `advance/core.md`、`advance/kickoff.md` 与 `routes/` 直接引用，不在插件包内破例增设常驻 `rules/AGENTS.md`。
2. **按需排查门槛**：仅在当前已启用能力不足以直接胜任、任务涉及特定垂直领域／外部工具链或用户点名未载入能力时才运行只读排查（`agy plugin list --json` 取 `path` 末段 `<dir>`，与 `agy mcp list`）；常规简单任务不扫描禁用清单。
3. **静态直读免开关 + 运行时启停分层**：
   - 纯 Skill 禁用插件及仅需读取 `SKILL.md`／静态规则／内置脚本而不调用其 MCP Server 的复合禁用插件，直接按路径读取 `~/.gemini/config/plugins/<dir>/...` 执行，零全局配置改写；
   - 确需运行时 MCP 工具且通过安全检查的禁用全局 MCP 或复合插件，在确认原状态确为禁用后免逐次询问执行 `agy mcp enable <name>` / `agy plugin enable <dir>`；在 `guide-me`／`handle-it` 分析阶段，仅当分析阶段本身需要该 MCP 查证时才立即启用，否则留待进入实施阶段时自动启用。
4. **安全拦截与配额红线**：含 `hooks/` 的插件、需 OAuth 登录／账号绑定（`list_plugin_accounts` 核查）或缺失环境变量与交互凭证的能力以及未安装外部能力，禁止静默自动启用或安装，须停下交由用户处理（在推进技能中列入开工清单）；含自定义 `agents/` 的插件允许临时启用其 MCP，但严禁调用第三方插件自定义子智能体（防 4× 扣费）。
5. **生效边界、任务完结即关与无状态防误关**：依据 2026-12-01 本机实测（`agy plugin enable` 后运行中 Language Server 对 `GetAllPlugins` 实时返回 `disabled: false` 且完整保留 `config.json` 原有键；`agy mcp enable` 后当前轮冻结的工具清单与权限校验不会在同轮即时放行，调用新 MCP 工具报未启用），要求启用后若当前上下文尚未出现对应工具声明，先完成前置工作并按最短路径极简提示衔接下一轮／面板刷新／新开会话。坚持绝不误关（只关闭本次自启项）、任务完结或切题即 `disable` 恢复、不维护本机锁文件或引用计数、异常阻塞前尽力清理以及遇并发声明跳过关闭。
6. **统一极简说明与开工清单收编**：不新增第 8 类触发标签，统一输出 `【临时能力】` 单行极简说明；将“启用本机已装但通过安全检查的禁用插件／MCP”从[开工清单](../../GLOSSARY.md)移出，开工清单仅保留登录、授权、凭证配置、市场安装、含钩子确认与未热重载时的手动刷新／新开会话。

## Considered Options

- **破例在 `plugins/letsgo/rules/AGENTS.md` 放置常驻规则指针**：能保证普通对话 100% 每轮可见，但打破 [ADR-0010](0010-no-hooks-skills-carry-rules.md) 与 `validate.py` 的零常驻注入约定；先通过精准编写 `letsgo/SKILL.md` 触发描述与接入推进规范落地，兼顾省 token 初衷。
- **对所有禁用插件一律调用 `agy plugin enable/disable`**：无需区分纯 Skill 与 MCP 插件，但会对大量纯静态知识插件频繁改写全局 `config.json` 且增加并发会话互踩风险；分层直读消除了半数以上不必要的配置写入。
- **在 `~/.agents/letsgo/` 维护本地锁文件与引用计数脚本**：可为多会话并发提供强引用追踪，但引入状态文件清理、孤儿锁恢复与额外脚本复杂度；先采纳“任务级即用即关 + 绝不误关 + 并发声明跳过”的无状态轻量方案。

## Consequences

- 用户无需预先全局开启大量冷门插件与 MCP 即可在需要时自动获得支持，并在任务结束时恢复精简的常驻配置。
- `letsgo/SKILL.md` 必选路由新增 `references/temp-capabilities.md`，由 `scripts/validate.py` 与单元测试机械守卫；`docs/compatibility.md`、`docs/authoring.md`、`README.md` 与 `CHANGELOG.md` 同步记录上述契约与实测边界。
