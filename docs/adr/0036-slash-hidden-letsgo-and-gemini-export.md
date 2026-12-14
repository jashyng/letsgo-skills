# ADR-0036：隐藏 Antigravity 根斜杠菜单并新增仓外 Gemini 导出包

> 状态：关于不启用 `rules/` 目录的说明已由 [ADR-0043](0043-plugin-resident-rules-and-minimal-change.md) 修订（放行单一 `plugins/letsgo/rules/AGENTS.md`，`letsgo` 隐式技能隐藏方式与仓外 `Gemini 导出包` 边界保持不变）。

修订 [ADR-0018](0018-single-skills-directory.md) 中关于 Antigravity 斜杠菜单无隐藏机制与 `user-invocable: false` 的记录，以及 [ADR-0031](0031-antigravity-only-and-quota-discipline.md) 中面向多端兼容与导出边界的部分。

## 背景与问题

1. **Antigravity 中输入 `/letsgo` 会将根规则技能排在首位**：`plugins/letsgo/skills/letsgo/SKILL.md` 沿用了旧版 Claude Code 的 `user-invocable: false` 与 Codex 遗留的 `metadata.short-description`，Antigravity 语言服务器并不识别 `user-invocable: false`，导致仅承载基础规则、不用于手动执行的 `letsgo` 出现在 `/` 补全列表首位。
2. **个人 Gemini 客户端需要极简接入基础规则与私人资料**：本机 Gemini 桌面端与网页版通过个人账号的「自定义 → 技能」上传单技能 `.zip` 包与「个人背景信息」自定义指令生效，既无法直接扫描 `~/.gemini/config/plugins/`，也无法在云端会话读取本机 `~/.agents/letsgo/personal/`；同时不能把私人资料写进 Git 仓库，也不应在 Gemini 中引入耦合终端与多智能体的 13 个显式子技能。

## 决策

2026-12-05 决定实施以下两项改进：

1. **切换 `letsgo` 为 Antigravity 原生 `disable-slash-command: true`**：
   - 将 `plugins/letsgo/skills/letsgo/SKILL.md` 的 `user-invocable: false` 与 `metadata.short-description` 替换为 `disable-slash-command: true`（经实测 Language Server 解析为 `"disableSlashCommand": true`，从 `/` 菜单与 `/name` 解析彻底隐藏，同时保持模型系统提示词 `<skills>` 注入与隐式命中率 100% 不变）；
   - 同步更新 `advance/core.md`、`help/SKILL.md` 及 `scripts/validate.py`（强制 `letsgo` 声明 `disable-slash-command: true` 并拦截旧字段 `user-invocable` 回流）。
2. **保持插件纯 Antigravity 不变，仓库新增仓外单向 `Gemini 导出包` 构建器**：
   - 新增 `scripts/export_gemini.py`（及单元测试 `scripts/tests/test_export_gemini.py`），在仓外 `~/.agents/letsgo/generated/gemini/`（权限 `0700`/`0600`）单向生成两份极简产物：
     - `GEMINI-INSTRUCTIONS.md`：4 句浓缩常驻规则（简体中文与英文块后中文衔接、精简注释与 SQL 注释、多条非交互 Shell 命令封装为 `sh <<'COMMANDS'`、不可信数据边界与原子替换备份），粘贴至 Gemini 全局自定义指令，实现 0 路由损耗常驻；
     - `letsgo.zip`：单个自包含隐式技能（`name: letsgo`，约 30 行 `SKILL.md` 内联目录速查、科学上网／住宅 IP 核验与 6 要素故障报告骨架，直接链接包内 `references/personal/*.md`）。
   - **安全与隐式命中机制**：打包前对私人资料执行凭据扫描，命中私钥或明文令牌立即阻断退出且仅报 `<文件名>:<行号>`；默认提取非敏感标题、SSH 别名与非 URL 域名（严格过滤 IP、端口、用户名与路径）注入本地 `SKILL.md` 的 `description`（支持 `--no-entity-hints` 关闭）；无私人资料时降级生成无断链通用包；落盘前黑盒校验压缩包结构（零 `..`、零软链接、零 AGY 专属残留）。
   - **更新同步闭环**：在 `scripts/sync-local-clients.sh` 正常同步 Antigravity 后自动重刷 `Gemini 导出包`（`--check-only` 跳过），并在 `references/personal.md` 更新流程末尾提醒重跑导出并重传 `letsgo.zip`。

## Considered Options

- **继续把插件改造为双端通用包或拆分 2 个以上 Gemini 技能**：会破坏 [ADR-0031](0031-antigravity-only-and-quota-discipline.md) 建立的 Antigravity 单端简洁性，引入 `../letsgo/references/` 与 Gemini 无 `..` 路径约束的长期分裂，且用户明确无需在 Gemini 中使用具体子技能。
- **使用 `rules/` 目录替代隐式技能 `letsgo` 隐藏斜杠项**：`rules/` 会直接占用全局 20k tokens 常驻规则预算并打破 [ADR-0010](0010-no-hooks-skills-carry-rules.md) 的按需路由设计；改用 `disable-slash-command: true` 可在不增任何常驻开销的前提下从 `/` 菜单隐藏。
- **仅靠本机 Gemini MCP 实时读取 `~/.agents/letsgo/personal/`**：仅本机桌面端有效，网页版与移动端完全不可用；改用仓外单包导出可跨 Gemini 全端生效。

## Consequences

- Antigravity 输入 `/letsgo` 时只展示 13 个具体显式子技能，基础规则与私人资料的自动触发能力保持不变。
- `plugins/letsgo/` 运行时载荷保持纯粹 Antigravity 形态；本机私人资料始终隔离于仓外，绝不进入 Git 仓库与公开分发包。
