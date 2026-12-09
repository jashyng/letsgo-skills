# ADR-0038：新增显式技能 tune-ai（客户端调优）

> 状态：术语分面、默认范围与仓库参数语义已由 [ADR-0040](0040-tune-ai-surfaces-and-default-current-repo.md) 修订（正式划分三大`调优面`，默认范围由“仅全局”调整为“客户端运行面 + 全局规则面 + 当前项目所在 Git 仓库的仓库规则面”，并新增 `--no-repo` 与 `_agents/`、`_agent/` 白名单支持）。

修订 [ADR-0010](0010-no-hooks-skills-carry-rules.md)、[ADR-0031](0031-antigravity-only-and-quota-discipline.md) 与 [ADR-0037](0037-hint-me-replaces-guide-me-and-handle-it.md) 中关于全局规则文件修改边界及插件技能总数（由 13 个扩展至 14 个，隐式 `letsgo` + 13 个显式技能）的部分。

## 背景与问题

1. **长期高强度使用导致客户端隐性膨胀**：日常不断安装插件与 MCP、在全局 `~/.gemini/GEMINI.md` 叠加约束或误用启动即内联展开的 `@[label](path)` 引用，以及开启同步生命周期钩子，会持续拉高每轮系统提示词常驻载荷与工具调用耗时。
2. **本地存储堆积与风控/配额隐患缺乏定期巡检**：历史会话数据库与 `brain/` 目录可膨胀至数十 GB；同时高权限提速设置叠加第三方 Hook 或明文密钥、插件或仓库自带自定义 `agents/` 触发 4× 扣费、高频 `/swarm` 扇出与失效 MCP 路径缺少按需只读巡检手段。
3. **跨全局与仓库调优需严守作用域边界**：用户在项目目录内呼出调优时，默认只应体检全局环境，不得擅自修改当前仓库；即使显式纳入特定仓库，也只能面向 AI 规则与定制层，绝不能触碰业务源码或削弱工程门禁。

## 决策

2026-12-05 决定新增显式技能 `tune-ai`（`/letsgo:tune-ai`，`disable-model-invocation: true`，常驻开销为 0）：

1. **双阶段“先诊后治、分级授权”与零依赖只读扫描脚本**：
   - 内建纯 Python 标准库只读脚本 `plugins/letsgo/skills/tune-ai/scripts/tune_ai.py`（`sqlite3` `mode=ro`，不写状态文件、不回显凭据值与对话正文），先精确采集本机配置、遥测与健康度指标，再由模型精读规则文件做语义去重与分级规划。
   - 第 1 阶段强制只读停在授权门禁，输出顶部 4 行健康仪表盘与分级清单（`P0 风险与 4× 扣费止损`、`P1 省流提速`、`P2 规则按需化重构与存储瘦身`、`建议保持常驻项［附证据］`）；第 2 阶段仅按用户明确授权执行（标准项自动备份至 `~/backups/tune-ai-<时间戳>/` 后原子替换，卸载/删库/改全局权限开关等高危项仅给命令或须单独二次确认）。
2. **默认仅全局、`--repo`/`--repos` 显式纳入仓库 AI 规则白名单**：
   - 未显式传入 `--repo`、`-` 别名 `--repos` 或自然语言点名仓库时，严禁扫描或修改当前工作区仓库。
   - 支持无路径参数（当前 Git 仓）及空格/逗号/重复多路径，仓库内仅扫改 `AGENTS.md`、`GEMINI.md`、`CLAUDE.md`、`.cursorrules`、`.windsurfrules`、`.agents/`（`rules`、`skills`、`hooks.json`、`agents`、`skills.json`、`plugins.json`）与 `docs/agents/*.md`，严禁修改业务源码、测试构建脚本、`GLOSSARY.md` 业务术语、业务 ADR 或削弱原有工程门禁本意。
3. **真实常驻载荷计费、观测盲区防误伤与优先降级为临时能力**：
   - 按“隐式技能描述字节 + 常驻 `rules/` 字节 + 启用 MCP 工具数 + 同步 Hook 数”测算真实常驻开销，将纯显式无常驻载荷插件单列为 `zero_load_explicit`；
   - 将含 `hooks`/`sidecars` 的运行态插件标为 `opaque_runtime_review`，防止因会话日志无 `SKILL.md` 读取记录而误判停用；
   - 对统计窗口（默认 30 天，不足 20 会话自动回溯最近 50 会话）内使用 `<= 2` 次的常驻有载荷插件/MCP 优先推荐降级为[临时能力](../../GLOSSARY.md)（`disable`），`letsgo` 核心豁免，健康禁用项默认静默保留。
4. **`GEMINI.md` 三层按需重构与 `authoring.md` 显式授权豁免**：
   - 通过“剔除废话与跨层重复 → 长篇细则下沉至 `~/.agents/rules/<主题>.md` 并在 `GEMINI.md` 保留单行触发条件与纯路径指针（避开加载即展开的 `@[label](path)`）→ 低频流程转显式技能”压缩常驻规则；
   - 精确界定 [docs/authoring.md](../authoring.md) 与 [docs/compatibility.md](../compatibility.md) 红线：维持插件安装、升级及普通对话绝不静默改写全局规则文件的禁令，仅允许用户在显式调用 `/letsgo:tune-ai` 并逐项授权后备份重构 `~/.gemini/GEMINI.md`。
5. **安全敞口中性提示、4× 配额审计、存储膨胀与私人资料/导出包联动**：
   - 主动开启的高权限提速配置（如 `TURBO`/`EAGER`/无沙箱/`remoteControlEnabled`）默认以 `neutral_info` 中性提示组合敞口，仅当叠加第三方 Hook、明文 MCP 密钥或过宽权限时升级为 `high_risk`；
   - 审计自定义 `agents/` 与历史非内置子智能体 4× 扣费、高频 `/swarm`、触顶异常及疑似残留 stdio MCP 进程；`~/.gemini/antigravity` 超 5 GB 时提示 `agy conversations compact`/`clean`；
   - 发现 `GEMINI.md` 混入私人主机/SSH/域名/默认产出路径时建议迁入 `~/.agents/letsgo/personal/`，发现 `Gemini 导出包` 滞后时提醒重跑 `python3 scripts/export_gemini.py`；所有日常使用画像实时只读聚合，绝不落盘持久快照。

## Considered Options

- **纯由大模型逐文件翻阅会话日志与插件配置**：每轮审计即消耗数万 token 且计数易产生幻觉；采用标准库只读脚本先产出确定性 JSON 摘要，再由模型做语义裁决。
- **仅保留 `--repos` 或新增 `--repo-only`**：单仓零参敲 `--repos` 语感生硬，新增 `--repo-only` 增加参数复杂度；决定主推 `--repo [<路径>...]` 并在脚本与技能中原生等价兼容 `--repos` 与自然语言。
- **把每次统计结果缓存为本机画像 JSON**：违背 [GLOSSARY.md](../../GLOSSARY.md) 与 `validate.py` 对“环境画像/本机快照”的禁令且易与实际配置漂移；决定每次实时聚合、用完即弃。

## Consequences

- `plugins/letsgo/skills/` 技能总数扩展至 14 个（1 隐式 + 13 显式），仍严守无事件钩子、零插件自定义智能体约束。
- 同步更新 `GLOSSARY.md`、`docs/adr/0037-hint-me-replaces-guide-me-and-handle-it.md`、`docs/authoring.md`、`docs/compatibility.md`、`README.md`、`CHANGELOG.md`、`plugins/letsgo/plugin.json`、`plugins/letsgo/skills/help/SKILL.md`、`scripts/validate.py` 与单元测试套件。
