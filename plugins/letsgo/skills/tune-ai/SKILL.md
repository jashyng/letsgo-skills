---
name: "letsgo:tune-ai"
description: 仅在显式调用时，覆盖客户端运行面、全局规则面与仓库规则面（默认含当前项目仓库，支持 --repo 追加与 --no-repo 跳过）执行只读体检与分级授权调优。
argument-hint: "[--days <N>] [--repo [<路径>...]] [--no-repo] [--backup-powertools]"
disable-model-invocation: true
---

# letsgo: tune ai

遵守[语言约定](../letsgo/references/language.md)、[临时能力按需启停](../letsgo/references/temp-capabilities.md)、[变更安全](../letsgo/references/change-safety.md)、[文件位置](../letsgo/references/file-paths.md)与[私人资料与远程连接](../letsgo/references/personal-context.md)；其余规则按[letsgo 规则入口](../letsgo/SKILL.md)命中时读取。

对 Antigravity 客户端执行“先诊后治、分级授权”的只读体检与精准调优。所有诊断围绕三大**调优面**组织：

- **客户端运行面**：已装插件、全局独立技能（`~/.gemini/config/skills/`）、全局 MCP、`config.json` 权限配置、近期会话遥测、4× 配额风险与 `~/.gemini/antigravity` 本地存储。
- **全局规则面**：`~/.gemini/GEMINI.md`、`~/.agents/rules/*.md`，以及私人资料迁出（`~/.agents/letsgo/personal/`）与 `Gemini 导出包` 滞后检查。
- **仓库规则面**：目标 Git 仓库内的白名单 AI 规则与定制文件（`AGENTS.md`、`GEMINI.md`、`CLAUDE.md`、`.cursorrules`、`.windsurfrules`、`docs/agents/*.md`，及 `.agents/`、`.agent/`、`_agents/`、`_agent/` 下的 `rules`/`skills`/`hooks.json`/`agents`/`skills.json`/`plugins.json`）；业务源码、测试构建脚本、`GLOSSARY.md` 业务定义与业务 ADR 保持只读，原有工程门禁本意不变。

## 阶段 1：只读体检与方案编制

**完成条件**：已运行扫描脚本、按三大调优面完成语义审计，输出范围行、4 行健康仪表盘与带调优面标签的 P0/P1/P2/保留清单，且在未写入任何文件前停在四档编号授权门禁。

1. **解析范围参数**：
   - **默认范围**：覆盖`客户端运行面`、`全局规则面`与当前工作区所在 Git 仓库（含 worktree）的`仓库规则面`；若当前目录不在 Git 仓库内，安全退回仅扫前两面并在报告注明。
   - **仓库追加与跳过**：用户传入 `--repo`/`--repos` 或点名额外仓库时，透传 `--repo <路径>...` 在当前仓基础上追加扫描；要求仅扫前两面或排除当前仓时透传 `--no-repo`（可与 `--repo <其他路径>` 组合）；统计窗口透传 `--days <N>`（默认 30 天，不足 20 会话自动回溯最近 50 会话）。
   - **单面聚焦**：用户以自然语言聚焦某一个或两个调优面时，仍运行完整只读脚本以保留跨层标题去重与全局健康上下文，报告与执行清单仅聚焦所选调优面（其余面如存在 `P0` 阻断风险附 1 行提醒）。
2. **采集确定性只读事实**：运行本技能目录下的 `scripts/tune_ai.py`，以脚本实测输出为唯一数据来源，且报告只展示键名与路径而不回显凭据值或对话正文：
   ```sh
   python3 -B "<本技能目录>/scripts/tune_ai.py" --json [参数]
   ```
3. **分面语义审计与方案设计**：
   - **`客户端运行面`**：`opaque_runtime_review`（含 Hook／Sidecar 插件）交由用户核对去留，`zero_load_explicit`（零常驻纯显式插件）保留不禁用；低频有载荷常驻项（`downgrade_to_temp`）建议降级为临时能力（`disable`），`letsgo` 核心豁免，健康禁用项静默保留；高权限提速组合（`neutral_info`）作中性提示，仅在叠加风险放大器（`high_risk`）时列为 `P0` 待改项；同时核查 `standaloneSkills`、失效 MCP、4× 自定义 `agents/` 调用、超 5 GB 存储与 Powertools 2 万条归档上限预警（优先无损瘦身，`clean` 须前置备份）。
   - **`全局规则面`与`仓库规则面`**：精读 `~/.gemini/GEMINI.md` 与已纳入仓库的白名单 AI 文件，按三层漏斗设计重构——① 剔除模型默认具备的无操作废话与跨层重复（含仓库与全局的重复章节）；② 将长篇分支细则下沉至 `~/.agents/rules/<主题>.md`（或仓库内按需参考文档），顶层只留单行触发条件与纯路径指针（避免启动即展开的 `@[label](path)` 语法）；③ 低频多步操作建议迁为显式技能。同步核查遥测/费用统计防删护栏；发现 `GEMINI.md` 混入私人主机、SSH、域名或默认产出路径时建议迁入 `~/.agents/letsgo/personal/`；脚本提示 `geminiExportStale` 时附 1 行重跑 `python3 scripts/export_gemini.py` 提醒。
4. **输出分级报告并停在四档授权门禁**：
   - **范围行与 4 行健康仪表盘**：首行标明本次覆盖的调优面与纳入仓库（含非 Git 目录退回或被拒绝的家目录提示）；随后 4 行依次汇总① 常驻载荷与 `20k` 规则预算占比（含插件与独立技能）、② 统计窗口、高频工作区与常用技能/MCP 分布、③ 首轮基线上下文、压缩率、缓存命中率与模型/配额状态、④ 本地存储占用。
   - **带调优面标签的分级清单（每条附实测数据证据）**：按 `P0 风险与 4× 扣费止损`、`P1 省流提速（转临时能力）`、`P2 规则按需化重构（含拆分映射）与存储瘦身`、`✅ 建议保持常驻与盲区核对项` 分组，每条冠以 `[客户端运行面]`、`[全局规则面]` 或 `[仓库规则面:<仓名>]`。
   - **四档编号授权门禁**：停下等待用户选择后进入阶段 2：
     1. 执行全部标准项（含所列仓库改动）
     2. 仅执行全局标准项（`客户端运行面` + `全局规则面`，保持所有仓库只读）
     3. 仅执行指定编号（可跨面自由点选）
     4. 仅看报告不改动

## 阶段 2：按授权执行与备份验证

**完成条件**：仅改动用户明确授权的调优面与条目，所有修改文件提前备份且校验完整，并以相同范围参数复跑只读脚本核对前后常驻载荷差值。

1. **分级动作权限**：
   - **标准项可直接代执行**：`agy plugin disable/enable <目录名>`、`agy mcp disable/enable <名称>`、重构 `~/.gemini/GEMINI.md` 与 `~/.agents/rules/*.md`、按授权调整目标仓库白名单 AI 文件、无损压缩 `agy conversations compact`，以及单独执行 `python3 -B "<本技能目录>/scripts/tune_ai.py" --backup-powertools` 备份费用统计。
   - **高危项默认只输出命令，经用户点名二次确认后代执行**：`agy plugin uninstall`、`agy mcp remove`、`agy conversations clean`（执行前强制先跑 `--backup-powertools` 备份，超 2 万条时须明示实时费用面板仍会减少早期记录）、修改 `config.json` 中全局权限或沙箱开关。
2. **备份与原子替换**：按[变更安全](../letsgo/references/change-safety.md)，改写任何文件前先将原文件按来源相对路径备份至 `~/backups/tune-ai-<YYYYMMDD-HHMMSS>/`（权限 `0700`），写入后校验文件可读、相对路径与指针完整；失败立即恢复备份并报告。
3. **收尾复核**：以阶段 1 相同范围参数重新运行 `python3 -B "<本技能目录>/scripts/tune_ai.py"`，按调优面汇总实际变更项、优化前后常驻载荷差值、备份路径、需新开会话生效提醒与尚未执行的高危建议命令。
