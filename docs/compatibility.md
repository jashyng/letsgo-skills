# 兼容性与升级指南

本文档定义 `letsgo` 插件在 Antigravity 运行时的环境兼容边界、外部依赖前置、版本演进契约与升级迁移步骤；上述治理内容仅保存在 `docs/`，不写入 `plugins/letsgo/` 运行时载荷。

## 环境与依赖兼容边界

### 宿主端支持与清单映射

| 宿主端 | 插件清单 | 安装来源 | 技能调用形式 | 备注 |
| --- | --- | --- | --- | --- |
| Antigravity（CLI / Desktop / IDE） | `plugins/letsgo/plugin.json`（仅允许受支持字段） | 本地开发副本 `agy plugin install plugins/letsgo` | 隐式 `letsgo`（`/` 菜单隐藏）；显式 `/letsgo:<名称>` | 不使用市场清单；`agy plugin validate --strict` 因 `name` 与目录名不一致产生的警告为预期行为 |

### 技能布局与配额红线

插件仅包含唯一 `plugins/letsgo/skills/` 目录，共 15 个技能（[ADR-0018](adr/0018-single-skills-directory.md)、[ADR-0031](adr/0031-antigravity-only-and-quota-discipline.md)、[ADR-0032](adr/0032-guide-me-handle-it-and-take-notes.md)、[ADR-0033](adr/0033-cad-qto-skill.md)、[ADR-0035](adr/0035-context-viewer-script-it-help-and-workflow-refinements.md)、[ADR-0036](adr/0036-slash-hidden-letsgo-and-gemini-export.md)、[ADR-0037](adr/0037-hint-me-replaces-guide-me-and-handle-it.md)、[ADR-0038](adr/0038-tune-ai-skill.md)、[ADR-0039](adr/0039-guide-me-lightweight-hint-layer.md)、[ADR-0040](adr/0040-tune-ai-surfaces-and-default-current-repo.md)、[ADR-0041](adr/0041-work-mode-skill-and-powertools-guard.md)、[ADR-0042](adr/0042-orchestration-speedup-guide-me-and-personal-mcp-boundary.md)、[ADR-0043](adr/0043-plugin-resident-rules-and-minimal-change.md)）：

- 隐式基础规则技能：`letsgo`（`name: "letsgo"`，`disable-slash-command: true`，在 `/` 菜单隐藏但保持隐式自动选用）。
- 显式技能（共 14 个，均配置 `disable-model-invocation: true`，`name` 为 `letsgo:<目录名>`）：`stepping-begin`、`stepping-doit`、`stepping-finish`、`take-notes`、`cad-qto`、`guide-me`、`prove-it`、`try-swarm`、`git-wrap`、`context-viewer`、`script-it`、`help`、`tune-ai`、`work-mode`。
- **常驻规则、无钩子与防 4× 扣费边界**（[ADR-0010](adr/0010-no-hooks-skills-carry-rules.md)、[ADR-0031](adr/0031-antigravity-only-and-quota-discipline.md)、[ADR-0043](adr/0043-plugin-resident-rules-and-minimal-change.md)）：仅开放单一无 frontmatter 的 `plugins/letsgo/rules/AGENTS.md`（≤ 4 KiB），严禁 `hooks/`、`hooks` 字段、`agents/` 与 `openai.yaml`，均由 `scripts/validate.py` 拦截。

### 依赖前置与运行边界

具体技能执行逻辑与规范以各 `SKILL.md` 及 `plugins/letsgo/skills/letsgo/references/` 为单一事实源；本节仅记录跨宿主运行环境、外部工具链、权限与隔离边界：

- **提示层与编排规范边界**（[ADR-0039](adr/0039-guide-me-lightweight-hint-layer.md)、[ADR-0042](adr/0042-orchestration-speedup-guide-me-and-personal-mcp-boundary.md)）：`guide-me` 仅作为会话级提示层在结尾输出可复制回复提示（原生命令标 `⚡原生命令`，`可隐式` 技能优先显式并附自然语言等价代码块）；具体交互流程、能力范围排查及与工程/界面参考能力族（`mattpocock-skills`、`ui-ux-pro-max`）的解耦规则见 [推进核心规范](../plugins/letsgo/skills/letsgo/references/advance/core.md)、[开工与续接规范](../plugins/letsgo/skills/letsgo/references/advance/kickoff.md)、[工程交付路线](../plugins/letsgo/skills/letsgo/references/routes/engineering.md) 与 [界面设计路线](../plugins/letsgo/skills/letsgo/references/routes/interface.md)；多智能体配额分层、`try-swarm` 互斥择优、单会话并行 worktree 并发上限与原生 `/swarm` 协作边界见 [实施形态与极简提示词](../plugins/letsgo/skills/letsgo/references/orchestration.md) 与 [原生 /swarm 协作约定](../plugins/letsgo/skills/letsgo/references/swarm-ops.md)；`stepping-begin`/`stepping-doit`/`stepping-finish` 的模式参数与步进约束见 [步进工作流](../plugins/letsgo/skills/letsgo/references/stepping/workflow.md)；`prove-it`、`git-wrap`、`script-it`、`help` 分别直接从对应 `SKILL.md` 与当前仓库配置读取现状，不依赖外部服务或持久化缓存。
- **本机私人资料与仓外 MCP 隔离**（[ADR-0042](adr/0042-orchestration-speedup-guide-me-and-personal-mcp-boundary.md)）：宿主主机、SSH、域名与默认产出目录等非机密静态事实仅保存于当前用户本机 `~/.agents/letsgo/personal/`（入口为 `index.md`），保密凭据隔离与高频确定性只读查询（如本地文档精准查询）置于仓外按需启停的本地只读 MCP（并可通过可选 `~/.agents/letsgo/personal/work-modes.md` 挂入 `work-mode`）；`take-notes` 等交付笔记按[文件位置](../plugins/letsgo/skills/letsgo/references/file-paths.md)存放在指定目录、`outputs.md` 记录目录或兜底目录 `~/.agents/letsgo/generated/product/notes/`；安装或升级插件不创建用户目录，也不静默改写用户的全局规则文件。
- **临时能力按需启停与 `work-mode` 边界**（[ADR-0034](adr/0034-on-demand-disabled-capabilities.md)、[ADR-0041](adr/0041-work-mode-skill-and-powertools-guard.md)）：纯 Skill 禁用插件及仅需静态文件的复合插件按路径直读免改开关；确需运行时 MCP 且通过安全检查时由 `agy mcp enable` / `agy plugin enable` 按需临时启停（见下方 2026-12-01 热重载实测边界与[临时能力按需启停](../plugins/letsgo/skills/letsgo/references/temp-capabilities.md)），含 `agents/` 插件严禁调用自定义子智能体；`work-mode` 依据 [工作模式规范](../plugins/letsgo/skills/letsgo/references/work-modes.md) 与 `agy` CLI 按本机实况批量启停插件与全局 MCP（保护核心底座与零载荷纯显式项，高危项拦截待确认，切换后须开启新会话生效）。
- **`cad-qto` CAD/DWG 解析依赖边界**：内置 `scripts/cad_qto.py` 依赖 `uv` 与 `ezdxf` 执行 `.dxf` 矢量算量；转换 `.dwg` 时优先调用本机 `ODAFileConverter`，未安装时回退开源 `dwg2dxf`（`libredwg`），可按需搭配客户端配置的 `cad-mcp`；详见 [cad-qto 技能](../plugins/letsgo/skills/cad-qto/SKILL.md)。
- **`context-viewer` 与 `tune-ai` 运行时与遥测备份边界**（[ADR-0038](adr/0038-tune-ai-skill.md)、[ADR-0041](adr/0041-work-mode-skill-and-powertools-guard.md)）：[context_viewer.py](../plugins/letsgo/skills/context-viewer/scripts/context_viewer.py) 与 [tune_ai.py](../plugins/letsgo/skills/tune-ai/scripts/tune_ai.py) 均严格使用 **Python 3 标准库**（`sqlite3` `mode=ro` 只读查询 `$ANTIGRAVITY_APP_DATA_DIR`）并共享 [telemetry_pb.py](../plugins/letsgo/skills/letsgo/scripts/telemetry_pb.py) 遥测解码实现与 `sys.dont_write_bytecode = True`（防止插件目录残留 `__pycache__`）；`/btw /letsgo:context-viewer` 若在受限终端沙箱被拦截读取 `~/.gemini/antigravity/`，须放行只读权限或改在主对话调用；`tune-ai` 默认覆盖三调优面（非 Git 目录自动退回仅扫前两面，拒绝 `~` 或 `/` 仓库扫描），新增 Powertools `20,000` 条归档上限预警与 `--backup-powertools` 私有备份（`0700`/`0600`），且任何删库或 `agy conversations clean` 前必须前置备份并明示实时面板影响，严禁未二次确认执行高危动作或未备份覆盖全局规则。
- **仓外 `Gemini 导出包` 边界**（[ADR-0036](adr/0036-slash-hidden-letsgo-and-gemini-export.md)）：`scripts/export_gemini.py` 仅将 `letsgo` 通用基础规则子集与经凭据扫描的本机私人资料单向导出至仓外 `~/.agents/letsgo/generated/gemini/`（目录 `0700`、文件 `0600`），生成 `GEMINI-INSTRUCTIONS.md` 与单技能 `letsgo.zip`（支持 `--no-entity-hints`）；**不导出 14 个显式子技能**，且在 Gemini 云端收到私人资料更新请求时仅引导回 Antigravity 或输出本机更新与重导出命令集。

## 演进阶段与版本兼容契约

依据 [ADR-0027](adr/0027-bare-xyz-versioning.md) 与 [ADR-0031](adr/0031-antigravity-only-and-quota-discipline.md)，本仓库版本号与分发契约遵循以下约定：

- **裸 `x.y.z` 统一格式**：`plugins/letsgo/plugin.json` 的 `version` 以及 Git 发布标签一律使用不带 `v` 前缀的裸 `x.y.z`。
- **`0.0.x` 制作期契约**：插件处于 `0.0.x` 制作期，从 `0.0.1` 起步并仅递增 `z`；智能体仅被授权递增 `z`，任何 `x` 或 `y` 变更必须经维护者明确同意并在发布时显式传入 `scripts/release.sh --allow-xy-bump x.y.z`。
- **`1.0.0` 公开推荐分界与 `x/y/z` 语义**：仅当插件正式对外推荐或上架外部技能平台时定为 `1.0.0`（此后 `x` 为重大代际变更，`y` 为周期批次演进，`z` 为同批次增补与修复）。

## 升级与迁移指南

### 标准升级与版本核验命令

发布新版本 `x.y.z` 后，在仓库根目录同步更新本机 Antigravity 插件与仓外 `Gemini 导出包`，并开启新会话使其生效：

```sh
sh scripts/sync-local-clients.sh
```

或手工安装核验（指向检出目标版本标签的开发副本）：

```sh
agy plugin install plugins/letsgo
agy plugin list | grep -F 'letsgo'
```

> 注：请勿直接编辑已安装副本目录 `~/.gemini/config/plugins/letsgo/`，所有修改应在本开发副本完成并经发布流程分发。

### 版本重置或清单布局变更时先卸载再重装

当发生版本序列重置（[ADR-0027](adr/0027-bare-xyz-versioning.md)）、根目录布局变更（`0.0.15`）或旧技能目录更名删除（如 `hint-me` → `guide-me`）时，先卸载旧安装目录清理残留，再重新安装并核验版本：

```sh
agy plugin uninstall letsgo
agy plugin install plugins/letsgo
agy plugin list | grep -F 'letsgo'
```

### Antigravity CLI 实测注意事项

- **本地插件默认禁用须显式执行命令**：仅在 `plugin.json` 声明 `"disabled": true` 不会被 `agy plugin list` 视为禁用，须显式运行 `agy plugin disable <插件目录名>`。
- **子命令不解析 `--help` 标志**：`agy plugin uninstall`、`disable`、`enable` 会将紧随参数视为插件目录名，查阅帮助统一运行 `agy plugin --help`。
- **大体积上游 `SKILL.md` 的校验模式**：第三方上游 `SKILL.md` 超过 24,000 字节时使用不带 `--strict` 的 `agy plugin validate <目录>`。
- **临时启停与热重载边界（2026-12-01 实测）**：
  - `agy plugin enable/disable <dir>` 写入 `config.json` 并保留已有键，运行中桌面客户端无需重启即可感知状态；
  - `agy mcp enable/disable <name>` 立即更新 `mcp_config.json`，但当前会话单轮内已注入模型的工具清单冻结（例如启用 `markitdown` 后同轮调用 `call_mcp_tool` 会报未启用）；启用后如当前轮尚无新 MCP 工具声明，先完成前置工作并引导用户进入下一轮、从面板刷新或新开会话。
- **会话目录边界与 Powertools 归档上限（2026-12-14 实测）**：`agy conversations list/clean/compact` 默认管理 CLI 会话目录（`~/.gemini/antigravity-cli/conversations/`），桌面端会话库位于 `~/.gemini/antigravity/conversations/`；`agy-powertools` 汇总两处并受 `usage-history-cache.json` 90 天 / `20,000` 条上限约束，删除超限旧 `.db` 即使已前置冷备仍会使实时面板缺少对应早期费用。

### 历史迁移记录

下表仅保留涉及目录残留卸载、技能更名或跨版本重装的破坏性/结构性迁移节点；日常新增能力与常规变更见 [CHANGELOG.md](../CHANGELOG.md) 与 `docs/adr/`：

| 迁移节点 | 变更与重映射说明 | 参考决策 |
| --- | --- | --- |
| `0.0.26`（2026-12-06） | `hint-me` 更名为 `guide-me`（`/letsgo:hint-me` → `/letsgo:guide-me`；与 0.0.16～0.0.22 旧版 `guide-me` 含义不同），改为现场评估优先的轻量会话级提示层。若本机升级后仍残留 `hint-me` 目录，先 `agy plugin uninstall letsgo` 再重新安装同步 | [ADR-0039](adr/0039-guide-me-lightweight-hint-layer.md) |
| `0.0.23`（2026-12-05） | 新增显式技能 `hint-me` 并移除旧 `guide-me` 与 `handle-it`（原 `/letsgo:guide-me`、`/letsgo:handle-it` → `/letsgo:hint-me`）。若本机原地升级仍有旧目录残留，先 `agy plugin uninstall letsgo` 再重新安装同步 | [ADR-0037](adr/0037-hint-me-replaces-guide-me-and-handle-it.md) |
| `0.0.16`（2026-11-30） | 整合 `guide`、`matt-flow`、`ui-design` 为 `guide-me` 与 `handle-it` 并拆出 `routes/engineering.md`、`routes/interface.md`；`write-an-article` 更名为 `take-notes`（`/letsgo:write-an-article` → `/letsgo:take-notes`） | [ADR-0032](adr/0032-guide-me-handle-it-and-take-notes.md) |
| `0.0.15`（2026-11-29） | 收敛为仅支持 Antigravity 单端：移除 `.claude-plugin`/`.codex-plugin`/市场清单/`openai.yaml`，清单迁至根路径 `plugins/letsgo/plugin.json` 并机械禁止 `agents/`；需卸载旧多端副本后重装 | [ADR-0031](adr/0031-antigravity-only-and-quota-discipline.md) |
| `0.0.10`（2026-11-25） | 废弃 `v` 前缀标签与 `3.x` 编号序列（原 `v1.0.8` 与 `3.0.0`–`3.6.0` 重映射为 `0.0.1`–`0.0.8`，`0.0.9` 完成身份迁移），统一切换裸 `x.y.z`；旧版升级须先卸载旧缓存再重装 | [ADR-0027](adr/0027-bare-xyz-versioning.md) |
