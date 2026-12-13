# ADR-0041：新增 work-mode 工作模式切换技能与 Powertools 费用统计保护

> 状态：已采纳（2026-12-14），计划发布为 `0.0.36`；补充修订 [ADR-0040](0040-tune-ai-surfaces-and-default-current-repo.md) 的存储瘦身与备份边界。

## 背景与问题

1. **按工作重心批量切换常驻能力的缺口**：`tune-ai` 面向长期调优体检，`临时能力` 面向单次任务借用；但用户在多技术栈／多业务领域间按周或按阶段切换重心（如专注 Web 与服务端、或处理文档办公／CAD 工程）时，缺少一键启用目标领域已装插件/MCP 并关闭不相关有载荷能力的显式入口。
2. **Powertools 费用统计随会话清理静默丢失风险**：实测 `agy-powertools` 的费用统计依赖 `~/.gemini/antigravity/conversations/*.db` 与 `plugin_data/agy-powertools/account-timeline.json`；其 `usage-history-cache.json` 归档上限为 90 天且最多 `20,000` 条请求，而 `tune-ai` 原先将 `agy conversations clean` 直接列为 P2 常规瘦身建议，一旦超限删库便会导致早期账号费用从实时面板与缓存中丢失。

## 决策

1. **新增显式技能 `work-mode`（`/letsgo:work-mode`，插件技能总数增至 15 个）**，参考资料置于 `plugins/letsgo/skills/letsgo/references/work-modes.md`：
   - 确立 **11 个标准`工作模式`**及其专有中文名称与五栏扩展契约：`lite`（**纯净模式**，不设 `clear` 别名）、`web`（**Web 前端模式**）、`server`（**服务端模式**）、`ios`（**iOS 开发模式**）、`android`（**Android 开发模式**）、`flutter`（**Flutter 开发模式**）、`mobile`（**移动全端模式**，复合展开）、`docs`（**文档办公模式**）、`cad`（**工程设计模式**）、`ops`（**网络运维模式**）、`ai`（**AI 研发模式**）；
   - 支持单模式、多模式并集及自然语言映射，**预置表只作参考、必须结合本机 `agy plugin list --json` / `agy mcp list` 实况现场评估**（过滤未安装项、语义归类表外已装能力含仓外自研本地 MCP）；
   - 默认保护核心底座（`letsgo`、通用监控底座）与零常驻载荷纯显式插件，含 `hooks/`／缺登录或凭据的高危项绝不静默启用；交互默认输出极简变更预览（仅列变动与拦截项）确认后执行（支持 `--yes` 跳过预览），并支持可选只读本机个人覆写 `~/.agents/letsgo/personal/work-modes.md`。
2. **建立 Powertools 费用统计三层防线（保留 `clean` 但强制先备份与明示风险）**：
   - 在 `change-safety.md` 确立通用防删红线（涉及会话 `.db`、`plugin_data/agy-powertools/` 及历史 `token_usage_archive_*`／`pricing_ledger_*`／`account_ledgers/` 未前置备份严禁删除），并在本机全局指令中补充对应护栏；
   - 在 `tune-ai` 新增只读 `20,000` 条归档上限巡检与 `--backup-powertools` 一键私有备份（`~/backups/powertools-telemetry-*`，权限 `0700`/`0600`）；
   - **保留 `agy conversations clean` 作为高危可选瘦身项**，但调整策略为无损项优先，执行 `clean` 前强制先跑 `--backup-powertools` 备份，并在超 `20,000` 条时明确告知删旧 `.db` 虽有冷备仍会减少 Powertools 实时面板历史费用。

## Considered Options

- **在 `tune-ai` 内增加 `--mode` 参数代替独立技能**：`tune-ai` 职责是全量遥测审计与三面规则重构，会破坏极简交互边界；拆分为 `work-mode` 更符合单一职责与低认知负荷。
- **彻底禁用 `agy conversations clean`**：在 3.7 GB+ 本地会话磁盘占用场景下用户仍需要可控的深度瘦身出口，因此改为保留高危项 + 强制前置备份 + 明示实时面板截断风险。
- **为 `lite` 增加 `clear` 别名**：维护者明确否决 `clear` 别名，避免与清空/删除类操作混淆。

## Consequences

- `work-mode` 与 `tune-ai`、`临时能力` 形成清晰分工（阶段切换 / 深度体检 / 单次临时借用）。
- `scripts/validate.py` 新增 `work-mode` 预期技能与必填路由校验，四份同步文档更新为 15 技能（显式 14 个）。
