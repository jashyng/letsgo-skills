---
name: "letsgo:tune-ai"
description: 仅在显式调用时，按近期本地会话遥测与配置扫描对 Antigravity 客户端执行只读体检、风险巡检与分级授权调优（默认仅全局，可加 --repo/--repos 纳入仓库 AI 规则层）。
argument-hint: "[--days <N>] [--repo [<路径>...]]"
disable-model-invocation: true
---

# letsgo: tune ai

遵守[语言约定](../letsgo/references/language.md)、[临时能力按需启停](../letsgo/references/temp-capabilities.md)、[变更安全](../letsgo/references/change-safety.md)、[文件位置](../letsgo/references/file-paths.md)与[私人资料与远程连接](../letsgo/references/personal-context.md)；其余规则按[letsgo 规则入口](../letsgo/SKILL.md)命中时读取。

对长期使用的 Antigravity 客户端执行“先诊后治、分级授权”的只读体检与精准瘦身。**默认仅体检全局环境**；未显式传入 `--repo`/`--repos` 或自然语言点名仓库时，保持当前工作区仓库完全只读且不扫描。

## 阶段 1：只读体检与方案编制

**完成条件**：已运行扫描脚本、完成语义审计，输出 4 行健康仪表盘与 P0/P1/P2/保留项分级清单，并在未改动任何文件前停在编号授权门禁。

1. **解析范围参数**：
   - 仅当传入 `--repo`/`--repos`（零参取当前工作区 Git 仓，支持多路径）或用户在自然语言明确指定优化当前仓库／特定仓库时，将其转换为脚本的 `--repo` 参数；未指定时绝不传递 `--repo`。
   - 若指定统计天数或“最近 N 天”，透传 `--days <N>`（默认 30 天，不足 20 会话由脚本自动回溯最近 50 会话）。
2. **采集确定性只读事实**：运行本技能目录下的 `scripts/tune_ai.py`，以实测输出为唯一数据来源，绝不自行估算或回显凭据值与对话正文：
   ```sh
   python3 -B "<本技能目录>/scripts/tune_ai.py" --json [参数]
   ```
3. **语义审计与按需化设计**：
   - 精读 `~/.gemini/GEMINI.md`（若存在）及显式纳入仓库的白名单 AI 规则文件，按三层漏斗设计重构：① 剔除模型默认具备的无操作废话与跨层重复；② 将长篇分支细则下沉至 `~/.agents/rules/<主题>.md`（或仓库内按需参考文档），顶层只留单行触发条件与纯路径指针（避开加载即展开的 `@[label](path)` 语法）；③ 低频多步操作建议迁为显式技能。
   - 发现 `~/.gemini/GEMINI.md` 混入私人主机、SSH、域名或默认产出路径时，建议迁入 `~/.agents/letsgo/personal/`；若脚本提示 `geminiExportStale`，附 1 行重跑 `python3 scripts/export_gemini.py` 提醒。
   - **盲区与阈值保护**：`opaque_runtime_review`（含 Hook／Sidecar 插件）交由用户核对去留，`zero_load_explicit`（零常驻纯显式插件）不纳入省流禁用；低频有载荷常驻项（`downgrade_to_temp`）优先建议降级为临时能力（`disable`），`letsgo` 核心豁免，健康禁用项默认静默保留。
   - **敞口与白名单边界**：主动开启的高权限提速组合（`neutral_info`）仅作中性提示，仅在叠加风险放大器（`high_risk`）时列为待改项；对纳入的仓库只修改白名单 AI 规则与定制文件（`AGENTS.md`、`GEMINI.md`、`CLAUDE.md`、`.cursorrules`、`.windsurfrules`、`.agents/` 与 `docs/agents/*.md`），严禁修改业务源码、测试构建脚本、`GLOSSARY.md` 业务定义、业务 ADR 或削弱原有工程门禁本意。
4. **输出分级报告并停在授权门禁**：
   - **顶部 4 行健康仪表盘**：① 常驻载荷与 `20k` 规则预算占比；② 高频工作区与常用技能/MCP 画像；③ 首轮基线上下文、压缩率、缓存命中率与模型/配额状态；④ 本地存储占用。
   - **分级清单（每条附实测数据证据）**：`P0 风险与 4× 扣费止损`、`P1 省流提速（转临时能力）`、`P2 规则按需化重构（含具体拆分映射）与存储瘦身`、`✅ 建议保持常驻与盲区核对项`。
   - **编号授权门禁**：给出清晰编号选项（执行全部标准项 / 仅执行指定编号 / 仅看报告不改动）并停下等待用户明确授权。

## 阶段 2：按授权执行与备份验证

**完成条件**：仅执行用户明确授权的项，受改动文件均已提前备份并通过可读性与结构核验，且重新运行只读脚本确认前后常驻载荷差值。

1. **分级动作权限**：
   - **标准授权可直接代执行**：`agy plugin disable/enable <目录名>`、`agy mcp disable/enable <名称>`、重构 `~/.gemini/GEMINI.md` 与 `~/.agents/rules/*.md`（及授权的仓库白名单 AI 文件）、无损压缩 `agy conversations compact`。
   - **高危动作默认只输出命令，仅在用户点名二次确认后代执行**：`agy plugin uninstall`、`agy mcp remove`、`agy conversations clean`、修改 `config.json` 中全局权限或沙箱开关。
2. **备份与原子替换**：按[变更安全](../letsgo/references/change-safety.md)，改写任何规则或配置文件前先将原文件备份至 `~/backups/tune-ai-<YYYYMMDD-HHMMSS>/`（权限 `0700`），写入后校验文件可读、相对路径与指针完整；失败立即用备份恢复并报告。
3. **收尾复核**：重新执行 `python3 -B "<本技能目录>/scripts/tune_ai.py"` 对比优化前后常驻载荷差值，报告实际变更项、备份路径、需新开会话生效提醒与尚未执行的高危建议命令。
