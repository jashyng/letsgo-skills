# 收敛为仅支持 Antigravity 单端并收紧配额与多智能体护栏

> 状态：技能列表与数量已由 [ADR-0032](0032-guide-me-handle-it-and-take-notes.md) 修订（由 11 个精简为 10 个）；`letsgo` 斜杠隐藏方式与仓库侧仓外 `Gemini 导出包` 由 [ADR-0036](0036-slash-hidden-letsgo-and-gemini-export.md) 补充决策。

修订 [ADR-0001](0001-publish-as-plugin.md)、[ADR-0016](0016-support-antigravity.md)、[ADR-0018](0018-single-skills-directory.md)、[ADR-0027](0027-bare-xyz-versioning.md)、[ADR-0029](0029-minimal-prompts-and-orchestrator-choice.md) 与 [ADR-0030](0030-ui-design-skill.md) 中关于 Codex、Claude Code 多端清单、市场分发及多智能体阈值策略的部分。

2026-11-29 决定将 `letsgo` 插件彻底收敛为仅支持 Antigravity 单端，并针对 `google-antigravity/antigravity-cli#1890` 的自定义智能体 4× 扣费机制与原生 `/swarm` 高配额消耗特征收紧插件结构与编排规则：

- **单端清单与目录精简**：
  - 移除 `.claude-plugin/marketplace.json`、`.agents/plugins/marketplace.json`、仓库根级 `CLAUDE.md`、`plugins/letsgo/.claude-plugin/plugin.json`、`plugins/letsgo/.codex-plugin/plugin.json` 以及 11 个技能下的 `agents/openai.yaml`。
  - 将 Antigravity 插件清单从 `plugins/letsgo/.antigravity-plugin/plugin.json` 规范化至根路径 `plugins/letsgo/plugin.json`。
  - 保留 11 个技能目录与 `/letsgo:<名称>` 调用形式不变；各技能正文与共用规则去除 Codex（`$` 语法、`multi_agent_v2`）与 Claude Code（`Agent Teams`）分支，统一输出 Antigravity 原生语法。
- **4× 扣费机械防线与配额分层**：
  - `scripts/validate.py` 新增机械拦截，严禁插件载荷中出现任何 `agents/` 目录或自定义智能体文件（防 4× 扣费），同时拒绝已废除的 `.claude-plugin/`、`.codex-plugin/`、`.antigravity-plugin/`、`marketplace.json` 与 `openai.yaml` 回流。
  - 更新 `try-swarm` 与 `orchestration.md`：明确原生 `/swarm` 为 `Quota Heavy` 高配额消耗机制，取消临界放宽倾向；2～3 个独立调研、审查或单轮局部修改优先并行调用轻量的官方内置 `invoke_subagent`（严禁调用第三方插件自定义子智能体），仅在跨多仓库或复杂长链路确需共享消息板协同时启用原生 `/swarm`。
- **三方能力本地插件化适配与原生能力对齐**：
  - 适配本机清理 `~/.agents/skills/` 软链接并迁入 `~/.gemini/config/plugins/` 按提供商拆分本地插件的新布局：`matt-route.md`、`ui-design/SKILL.md` 与 `guide/SKILL.md` 在前置未生效时先排查对应本地插件是否处于禁用状态并给出 `customization://<dir>` 启用链接，或检查是否因上下文预算被挤出。
  - 更新 `browser.md` 对齐 Antigravity 原生内置 `search_web` 与 `browser` 子智能体。
- **领域与治理同步**：
  - 从 [GLOSSARY.md](../../GLOSSARY.md) 移除已不再适用的“市场”词条，同步更新 `AGENTS.md`、`README.md`、`docs/authoring.md`、`docs/compatibility.md`、`CHANGELOG.md`、`scripts/release.sh`、`scripts/sync-local-clients.sh` 与全套单元测试，发布版本 `0.0.15`。

## Considered Options

- **继续保留三端清单与脚本作为兼容空壳**：每次增改规则和脚本测试仍需兼顾 Codex/Claude 契约，且持续维护双份市场清单与 `openai.yaml` 的同步校验，与当前 90% 以上仅使用 Antigravity 的实际研发流背离，维护成本无实质收益。
- **改名技能目录以消除 `agy plugin validate --strict` 的名称前缀警告**：会把 `/letsgo:guide` 改为 `/letsgo-guide` 或 `/guide`，破坏已有使用习惯与命名空间隔离；选择继续保留 `letsgo:<目录名>` 并在规范中明确该行为属预期设计。

## Consequences

- `letsgo` 插件从此仅面向 Antigravity 演进，开发与发版链路大幅精简（`release.sh` 与 `sync-local-clients.sh` 仅维护唯一 `plugins/letsgo/plugin.json` 与 `agy` 同步）。
- 未来若重新需要支持 Codex 或 Claude Code，可在对应版本重新补回独立清单并显式更新相关 ADR 与校验门禁。
