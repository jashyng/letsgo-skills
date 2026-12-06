# 兼容性与升级指南

本文档定义 `letsgo` 插件在 Antigravity 运行时的环境兼容边界、版本演进契约与升级迁移步骤；上述治理内容仅保存在 `docs/`，不写入 `plugins/letsgo/` 运行时载荷。

## 环境与依赖兼容边界

### 宿主端支持与清单映射

| 宿主端 | 插件清单 | 安装来源 | 技能调用形式 | 备注 |
| --- | --- | --- | --- | --- |
| Antigravity（CLI / Desktop / IDE） | `plugins/letsgo/plugin.json`（仅允许受支持字段） | 本地开发副本 `agy plugin install plugins/letsgo` | 隐式 `letsgo`（`/` 菜单隐藏）；显式 `/letsgo:<名称>` | 不使用市场清单；`agy plugin validate --strict` 因 `name` 与目录名不一致产生的警告为预期行为 |

### 技能布局与配额红线

插件仅包含唯一 `plugins/letsgo/skills/` 目录，共 14 个技能（[ADR-0018](adr/0018-single-skills-directory.md)、[ADR-0031](adr/0031-antigravity-only-and-quota-discipline.md)、[ADR-0032](adr/0032-guide-me-handle-it-and-take-notes.md)、[ADR-0033](adr/0033-cad-qto-skill.md)、[ADR-0035](adr/0035-context-viewer-script-it-help-and-workflow-refinements.md)、[ADR-0036](adr/0036-slash-hidden-letsgo-and-gemini-export.md)、[ADR-0037](adr/0037-hint-me-replaces-guide-me-and-handle-it.md)、[ADR-0038](adr/0038-tune-ai-skill.md)、[ADR-0039](adr/0039-guide-me-lightweight-hint-layer.md)）：

- 隐式基础规则技能：`letsgo`（`name: "letsgo"`，`disable-slash-command: true`，在 `/` 菜单隐藏但保持隐式自动选用）。
- 显式技能（共 13 个，均配置 `disable-model-invocation: true`，`name` 为 `letsgo:<目录名>`）：`stepping-begin`、`stepping-doit`、`stepping-finish`、`take-notes`、`cad-qto`、`guide-me`、`prove-it`、`try-swarm`、`git-wrap`、`context-viewer`、`script-it`、`help`、`tune-ai`。
- **防 4× 扣费与无钩子边界**（[ADR-0010](adr/0010-no-hooks-skills-carry-rules.md)、[ADR-0031](adr/0031-antigravity-only-and-quota-discipline.md)）：`letsgo` 插件不使用任何生命周期事件钩子（`hooks/`、`rules/`、`hooks` 字段），也不包含任何 `agents/` 自定义智能体或 `openai.yaml`（防止触发自定义智能体 4× 扣费），均由 `scripts/validate.py` 机械拦截。

### 依赖前置与运行边界

- **`guide-me` 提示层、回复提示与续接边界**（[ADR-0037](adr/0037-hint-me-replaces-guide-me-and-handle-it.md)、[ADR-0039](adr/0039-guide-me-lightweight-hint-layer.md)）：
  - **现场评估优先与会话级提示层**：起步线索、实施形态择优、交接方式与 `⭐` 判定都只是预判线索，每条回复提示必须是当前 AI 现场评估后仍然推荐的做法；显式调用后本会话持续生效（`/compact` 后仍有效），首次只给 1 行判断理由与起步提示（不读业务代码、不出方案），与具体任务命令同发时只作为提示层；正文交给实际执行的技能，`guide-me` 只负责结尾提示区。
  - **能力范围与 `swarm` 消歧**：能力范围优先级为本次消息 `--skills` 参数或自然语言指定 > 上下文明确“用 X 来做” > 默认全部能力；范围外更优能力直接推荐（选项理由加注`（范围外）`）；优先按能力名称与描述判断，需写参数时才实读 `SKILL.md` / MCP Schema，不建持久化能力索引文件；7 类触发标签只用于内部判断门禁、示范点与选项标签，不再逐个输出能力说明行。`swarm` / `/swarm` 一律指代 Antigravity 原生 `/swarm`，能力初筛默认排除 `letsgo:try-swarm`。
  - **剔除清单、回复提示与可撤销代跑授权**：回复提示与新会话提示词中剔除 `stepping-*`；每次停下时在答复结尾给出 1～3 条（不凑数）独立代码块**回复提示**（不用 `ask_question`），第 1 条为 `⭐推荐`，按需标 `💡引导`／`🤖托管`／`🙋需你发送`；原生命令（`/goal`、`/swarm`、`/compact`）与其非原生替代做法同台择优加 `⭐`；选中 `🤖托管` 即授予本次需求内的**代跑授权**，改选任一 `💡引导` 即撤销，重新调用 `/letsgo:guide-me` 时清零。全部完成时输出极简**完工报告**，现场评估有后续事项时附回复提示。
  - **按需评估工程质量与前置锁死**：在开工停点前现场评估是否选用 `tdd`、`code-review` 或 `implement`（不适用于简单微改或非编码任务时不强加）；一旦选用，须在开工前确认并锁定测试接缝与审查基点／Spec 来源（单任务优选 `/implement`，多工单 `/swarm` 优先逐单 `tdd` + 收口双轴 `code-review` 清零），透传至 `/swarm` 派单与持有代跑授权连续推进。
  - 缺失必要支持或域内参考能力族（`mattpocock-skills`、`ui-ux-pro-max` 等）未生效时，按 `letsgo/references/temp-capabilities.md` 优先排查本机已安装但处于禁用状态的插件与 MCP（纯技能／静态规则直接按路径直读免改全局开关；确需运行时 MCP 且通过安全检查的按需自动启停，不列入人工开工清单）或是否因上下文预算被挤出；确未安装时再检索官方市场（`search_marketplace`，必要时 `search_web`）并只报告不安装，仅将缺安装、缺登录凭证、含钩子确认或未热重载需手动刷新事项列入开工清单。
  - **条件开工停点、续接与交接三选一**：1～2 步明确小改直推；需选实施形态或改动多步且有风险时设开工停点，给出 1～3 条实施提示（倾向一次性托管跑完：验收档位、Git 收尾与工程约束预先写入，提示外最多 1 行开工清单），按现场评估决定是否先 `/to-spec` → `/to-tickets`，以及选用 `/goal`、`/implement-spec`、`/swarm` 或 `/implement`。**续接方式**三选一：同会话直接推进、同会话先 `/compact` 再推进（压缩前先落盘关键决策，分两条先后发送）或新开会话；新开会话的**交接方式**按现场评估三选一：直接指针、用户发送（或代跑）matt `/handoff`、`handoff` 不可用时兜底生成 ≤30 行指针式 `kickoff.md`（不预写）。一次性托管跑完的新会话提示词不附 `/letsgo:guide-me`，仍需多轮交互的在末尾附上。
- **领域路线与参考能力族解耦**：`references/routes/engineering.md`（工程交付）与 `references/routes/interface.md`（界面设计，含 Web `--tokens css` 与移动／原生桌面 `--tokens dtcg` 双轨及产物隔离）按需求领域读取；即使宿主机未安装 `mattpocock-skills` 或 `ui-ux-pro-max`，两份路线中的通用阶段与质量要求仍独立生效。
- **多智能体配额分层、编排器互斥与协作约定**：隐式基础规则 `letsgo`（使用原生 `/swarm` 或多智能体编排时按需读取）、`try-swarm` 与 `orchestration.md` 统一承载五种实施形态择优、防 4× 扣费（严禁第三方插件自定义子智能体）、编排器互斥择优选一，以及原生 `/swarm` 协作约定（写边界隔离、防 `[stall]` 误报的 `[progress]` 状态备忘、禁止 worker 内套娃调用其他编排器、看板 `#seq` 交接及 ≥3 个大型多端仓配 2 位独立 verifier）。
- **本机私人资料隔离**：宿主主机、SSH、域名与默认产出目录等私人事实仅保存于当前用户本机 `~/.agents/letsgo/personal/`（入口为 `index.md`），`take-notes` 等交付笔记存放在指定目录、`outputs.md` 记录的目录或兜底目录 `~/.agents/letsgo/generated/product/notes/`；安装或升级插件本身不会创建用户目录，也不会静默改写用户的全局 `GEMINI.md` 或客户端配置文件（仅显式调用 `tune-ai` 且经用户逐项授权后，允许备份并重构 `~/.gemini/GEMINI.md`）。
- **`cad-qto` CAD/DWG 解析依赖边界**：内置 `scripts/cad_qto.py` 依赖 `uv` 与 `ezdxf` 执行 `.dxf` 矢量算量统计；处理 `.dwg` 二进制图纸时优先调用本机 `ODAFileConverter`（官方免费工具，对中文与天正 T3 保真度最高），未安装时自动回退至开源 `dwg2dxf`（`libredwg`），并要求结合 PDF 渲染图做双轨复核；可按需搭配客户端全局配置的 `cad-mcp`（`Codemod3/CAD-MCP`）做交互式局部探查。
- **临时能力按需启停边界**（[ADR-0034](adr/0034-on-demand-disabled-capabilities.md)）：`letsgo/references/temp-capabilities.md` 仅在当前已启用能力不足以胜任、涉及特定工具链或用户点名未载入能力时才排查禁用清单。纯 Skill 禁用插件及仅需静态文件的复合插件直读 `~/.gemini/config/plugins/<dir>/...` 不改开关；确需运行时 MCP 且通过安全检查（不含 `hooks/`、不缺登录与凭证）时免逐次询问执行 `agy mcp enable` / `agy plugin enable`，任务完结或切题后仅恢复关闭本次自启项，遇含 `agents/` 插件仍严禁调用自定义子智能体（防 4× 扣费）。
- **`stepping-begin` 模式参数边界**：默认不传参数（或传 `--simple`）时仅将涉及状态变动的动作拆入步进列表，前置只读盘点与调查由智能体在展示第 1 步前内部完成（纯只读任务保留单步 `只读` 或 `报告` 兜底）；传 `--full`（兼容 `--total`、`--fully`）时才纳入只读步骤。
- **`context-viewer` 与 `/btw` 边界**：内置 `scripts/context_viewer.py` 仅依赖 Python 标准库（`sqlite3` `mode=ro` 只读查询 `$ANTIGRAVITY_APP_DATA_DIR/conversations/<id>.db` 与 `transcript.jsonl`），不依赖任何外部插件。`/btw` 为 Antigravity 宿主原生斜杠命令，须由用户在输入框发送 `/btw /letsgo:context-viewer` 在旁支标签页无污染查看，亦支持直接 `/letsgo:context-viewer` 调用；若受限终端沙箱或 CLI `/btw` 模式拦截工作区外 `~/.gemini/antigravity/` 读取，须放行只读权限或改在主对话查看。
- **`script-it` 与 `help` 运行边界**：`script-it` 优先按“参数 `--out`／自然语言 > 私人资料 `outputs.md` > 现场推荐（仓内 `scripts/`／个人 `~/.agents/letsgo/generated/scripts/`／服务目录）”落盘，参考或增强 `--use` 已有脚本时遵守 `change-safety.md` 备份边界；`help` 实时读取当前插件 `plugin.json` 与 `skills/*/SKILL.md` 输出速览，不硬编码过期版本。
- **`tune-ai` 客户端调优边界**（[ADR-0038](adr/0038-tune-ai-skill.md)）：内置 `scripts/tune_ai.py` 仅使用 Python 标准库（`sqlite3` `mode=ro` 只读查询），实时聚合近 `--days` 天（默认 30 天，不足 20 会话自动回溯最近 50 会话）遥测而不落盘持久画像、不回显凭据值或对话正文；默认仅扫描全局环境，仅当显式传入 `--repo`/`--repos` 或自然语言点名时才扫描目标仓库的白名单 AI 规则与定制文件（严禁修改业务源码、测试构建脚本、`GLOSSARY.md` 业务词条、业务 ADR 或削弱原有工程门禁）。第 1 阶段强制只读停在编号授权门禁；第 2 阶段改写文件前备份至 `~/backups/tune-ai-<时间戳>/`，高危动作（卸载插件、移除 MCP、`agy conversations clean` 及修改全局 `userSettings` 权限开关）默认仅输出命令、须用户点名二次确认后方可执行。
- **仓外 `Gemini 导出包` 边界**（[ADR-0036](adr/0036-slash-hidden-letsgo-and-gemini-export.md)）：`scripts/export_gemini.py` 仅将 `letsgo` 通用基础规则子集与经凭据扫描的本机私人资料单向导出至仓外 `~/.agents/letsgo/generated/gemini/`（目录 `0700`、文件 `0600`），包含 `GEMINI-INSTRUCTIONS.md`（4 句全局自定义指令）与单技能 `letsgo.zip`（根 `SKILL.md` + `references/personal/*`，默认注入脱敏后的主机别名与域名，支持 `--no-entity-hints` 关闭；本机无私人资料时降级为通用包）；不导出 12 个显式子技能，且在 Gemini 云端收到私人资料更新请求时仅说明限制并引导回 Antigravity 或输出本机更新与重导出命令集。

## 演进阶段与版本兼容契约

依据 [ADR-0027](adr/0027-bare-xyz-versioning.md) 与 [ADR-0031](adr/0031-antigravity-only-and-quota-discipline.md)，本仓库版本号与分发契约遵循以下约定：

- **裸 `x.y.z` 统一格式**：`plugins/letsgo/plugin.json` 的 `version` 以及 Git 发布标签一律使用不带 `v` 前缀的裸 `x.y.z`。
- **`0.0.x` 制作期契约**：插件处于 `0.0.x` 制作期，从 `0.0.1` 起步并仅递增 `z`；在此阶段允许围绕核心技能与规则路由持续打磨。智能体仅被授权递增 `z`，任何 `x` 或 `y` 变更必须经维护者明确同意并在发布时显式传入 `scripts/release.sh --allow-xy-bump x.y.z`。
- **`1.0.0` 公开推荐分界与 `x/y/z` 语义**：仅当插件正式对外推荐或上架外部技能平台时，才将版本定为 `1.0.0`。进入 `1.0.0` 后：
  - `x`：重大架构调整、组织形态或品牌代际变更；
  - `y`：开发期周期批次演进；
  - `z`：同批次内的功能增补与缺陷修复递增。

## 升级与迁移指南

### 标准升级与版本核验命令

发布新版本 `x.y.z` 后，在仓库根目录同步更新本机 Antigravity 插件、核验已生效版本与 `x.y.z` 一致，并开启新会话使其生效：

```sh
sh scripts/sync-local-clients.sh
```

或手工执行安装与版本核验（指向检出目标版本标签的本仓库副本）：

```sh
agy plugin install plugins/letsgo
agy plugin list | grep -F 'letsgo'
```

> 注：请勿直接编辑已安装副本目录 `~/.gemini/config/plugins/letsgo/`，所有修改应在本开发副本完成并经发布流程分发。

### 版本重置或清单布局变更时先卸载再重装

当发生版本序列重置（例如 [ADR-0027](adr/0027-bare-xyz-versioning.md) 将历史 `3.6.0` 重置对齐至 `0.0.10`），或插件根目录布局变更（例如 `0.0.15` 移除多端历史隐藏清单并迁至根级 `plugin.json`）时，先卸载旧安装目录清理历史文件残留，再重新安装并核验版本：

```sh
agy plugin uninstall letsgo
agy plugin install plugins/letsgo
agy plugin list | grep -F 'letsgo'
```

### Antigravity CLI 实测注意事项

- **本地插件默认禁用须显式执行命令**：仅在本地插件 `plugin.json` 中声明 `"disabled": true` 不会被 `agy plugin list` 视为禁用，须显式运行 `agy plugin disable <插件目录名>`（或在客户端 Customizations 面板切换）写入配置。
- **子命令不解析 `--help` 标志**：`agy plugin uninstall`、`disable`、`enable` 会将紧随的参数直接视为目标插件目录名（例如 `agy plugin uninstall --help` 会尝试卸载名为 `--help` 的插件），查阅帮助统一运行 `agy plugin --help`。
- **大体积上游 `SKILL.md` 的校验模式**：第三方上游 `SKILL.md` 正文超过 24,000 字节时，标准 `agy plugin validate <目录>` 正常通过（退出码 `0`），而 `--strict` 会将长度提示判为失败（退出码 `1`）；校验保持原貌的第三方插件包使用不带 `--strict` 的 `agy plugin validate` 即可。
- **临时启停与热重载边界（2026-12-01 实测）**：
  - `agy plugin enable/disable <dir>` 写入 `~/.gemini/config/config.json` 时完整保留既有 `plugins`、`sidecars` 与 `userSettings` 全部子键，运行中的 Language Server 对 `GetAllPlugins` 实时返回更新后的 `disabled` 状态，无需重启桌面客户端。
  - `agy mcp enable/disable <name>` 立即更新 `~/.gemini/config/mcp_config.json` 与 `agy mcp list` 状态；但当前会话单轮内已注入模型的工具清单与工具权限校验在轮内冻结（实测同轮内对刚启用的 `markitdown` 调用 `call_mcp_tool` 报错 `tool convert_to_markdown is not enabled for server markitdown`，而 `list_resources` 可被服务端识别）。规则要求若启用后当前上下文尚无新 MCP 工具声明，应先完成前置工作并极简引导用户进入下一轮、从面板刷新或新开会话，绝不硬猜未挂载工具名空转。

### 历史迁移记录

| 迁移节点 | 变更与重映射说明 | 参考决策 |
| --- | --- | --- |
| `0.0.26`（2026-12-06） | `hint-me` 更名为 `guide-me`（`/letsgo:hint-me` → `/letsgo:guide-me`；注意与 0.0.16～0.0.22 旧版“引导式” `guide-me` 含义不同），改为现场评估优先的会话级提示层：首次只给起步提示，回复提示改为 1～3 条不凑数，标签改为 `💡引导`／`🤖托管`／`🙋需你发送`，取消后续路线、`（路线 k/N）` 首行、能力说明行、≤5 行开工方案与提示词回顾，改为极简完工报告；实施提示倾向一次性托管跑完，交接按现场评估选指针／`/handoff`／兜底 `kickoff.md`。若本机升级后仍残留 `hint-me` 目录，先 `agy plugin uninstall letsgo` 再重新安装同步 | [ADR-0039](adr/0039-guide-me-lightweight-hint-layer.md) |
| `0.0.24`（2026-12-05） | 新增显式技能 `tune-ai`（`/letsgo:tune-ai`）及内置零依赖只读脚本 `scripts/tune_ai.py`（技能总数由 13 个扩展至 14 个，显式 13 个）；支持默认仅全局与 `--repo`/`--repos` 纳入仓库白名单 AI 规则层、观测盲区保护、低频转`临时能力`、`GEMINI.md` 三层按需重构（下沉 `~/.agents/rules/` 纯路径指针，避开 `@[label](path)` 展开）、安全与 4× 配额审计及存储膨胀提示，并精确界定显式授权重构全局规则文件的边界 | [ADR-0038](adr/0038-tune-ai-skill.md) |
| `0.0.23`（2026-12-05） | 新增显式技能 `hint-me`（`/letsgo:hint-me`）并移除 `guide-me` 与 `handle-it`（技能总数由 14 个精简为 13 个，显式 12 个）；建立逐停点回复提示（`🎓引导`／`🤖托管`／`⌨️需你发送` 与 `⭐推荐`）、可撤销代跑授权、首次／变更加载后续路线与 `（路线 k/N）` 标记、条件开工停点（≤5 行开工方案）、收尾提示词回顾、续接三选一（含先 `/compact` 两步发送）与按选按需生成 ≤30 行指针式 `kickoff.md`，“长程托管”统一更名为“长程自主”；原 `/letsgo:guide-me`、`/letsgo:handle-it` → `/letsgo:hint-me`。若本机原地升级后仍有旧目录残留，先 `agy plugin uninstall letsgo` 再重新安装同步 | [ADR-0037](adr/0037-hint-me-replaces-guide-me-and-handle-it.md) |
| `0.0.22`（2026-12-05） | 将 `letsgo` 隐式技能由遗留 `user-invocable: false` 切换为 Antigravity 原生 `disable-slash-command: true`（仅从 `/` 菜单隐藏，保留完整隐式发现）；`validate.py` 拦截 `user-invocable` 回流；仓库新增仓外单向 `scripts/export_gemini.py` 生成个人 Gemini 导入包（`GEMINI-INSTRUCTIONS.md` + `letsgo.zip`），并接入 `scripts/sync-local-clients.sh` 自动刷新 | [ADR-0036](adr/0036-slash-hidden-letsgo-and-gemini-export.md) |
| `0.0.21`（2026-12-04） | 新增三个显式技能：`context-viewer`（`/letsgo:context-viewer`，含只读 `scripts/context_viewer.py`，推荐配合 `/btw` 使用）、`script-it`（`/letsgo:script-it`）与 `help`（`/letsgo:help`）；`guide-me` 与 `handle-it` 确立双向互斥、`--skills` 参数、`swarm` 指代原生 `/swarm` 消歧以及按需评估并预锁 `tdd`/`code-review`/`implement` 接缝与基点；`stepping-begin` 默认仅拆变动步骤、支持 `--full`/`--simple` 参数；技能总数由 11 个增至 14 个（显式 13 个） | [ADR-0035](adr/0035-context-viewer-script-it-help-and-workflow-refinements.md) |
| `0.0.17`（2026-12-01） | 新增显式技能 `cad-qto`（`/letsgo:cad-qto`，含 `scripts/cad_qto.py`），支持 `ODAFileConverter` / `dwg2dxf` 转档与 `ezdxf` 矢量算量（图层长度、面积、块计数、标注提取与 PDF 双轨核验）；技能数由 10 个增至 11 个（显式 10 个） | [ADR-0033](adr/0033-cad-qto-skill.md) |
| `0.0.16`（2026-11-30） | 整合 `guide`、`matt-flow`、`ui-design` 为配对推进技能 `guide-me`（引导式）与 `handle-it`（托管式），共用 `advance/` 与按领域读取的 `routes/engineering.md`、`routes/interface.md`；`write-an-article` 更名为 `take-notes`（术语改为笔记，兜底目录改为 `notes/`）；插件技能数由 11 个精简为 10 个。旧 `/letsgo:guide` → `/letsgo:guide-me`（需代跑少参与用 `/letsgo:handle-it`）；旧 `/letsgo:matt-flow`、`/letsgo:ui-design` → 依偏好用 `/letsgo:guide-me` 或 `/letsgo:handle-it`；旧 `/letsgo:write-an-article` → `/letsgo:take-notes` | [ADR-0032](adr/0032-guide-me-handle-it-and-take-notes.md) |
| `0.0.15`（2026-11-29） | 收敛为仅支持 Antigravity 单端：移除 `.claude-plugin`/`.codex-plugin`/市场清单/`openai.yaml`，清单迁至根路径 `plugins/letsgo/plugin.json`；机械禁止 `agents/` 防 4× 扣费，收紧 `try-swarm` 与 `orchestration.md` 轻量 `invoke_subagent` / 重型 `/swarm` 配额分层，并适配本地插件化第三方技能与原生 `browser` | [ADR-0031](adr/0031-antigravity-only-and-quota-discipline.md) |
| `0.0.14`（2026-11-28） | 新增显式技能 `ui-design` 与专属规则 `references/ui-route.md`，`orchestration.md` 扩展为 `matt-flow`、`try-swarm` 与 `ui-design` 共用，技能数由 10 个增至 11 个 | [ADR-0030](adr/0030-ui-design-skill.md) |
| `0.0.13`（2026-11-26） | 新增共用规则 `orchestration.md`（多工单实施三档择优、编排器互斥择优选一与极简提示词规范），`matt-flow` 实施类新会话提示词脱离前置前缀并改为最小上下文指针，`guide` 规范 6 类触发标签与停下必给极简接力代码块、收尾给出简洁复盘 | [ADR-0029](adr/0029-minimal-prompts-and-orchestrator-choice.md) |
| `0.0.11`（2026-11-25） | 将 `skill-walk` 更名并扩展为 `guide`（覆盖 skill、MCP 与内置工具），移除 `grill-gate.md` 隐式门禁并放松 `matt-flow` 选型措辞；原 `/letsgo:skill-walk` 迁移至 `/letsgo:guide`，需要拷问收敛后停下可在调用时显式声明 | [ADR-0028](adr/0028-guide-skill-and-rules-update.md) |
| `0.0.10`（2026-11-25） | 废弃历史带 `v` 前缀标签与 `3.x` 编号序列（原 `v1.0.8` 与 `3.0.0`–`3.6.0` 按演进节点重映射为 `0.0.1`–`0.0.8`，身份迁移后版本记为 `0.0.9`），统一切换为裸 `x.y.z` 标签并从 `0.0.10` 续接；从旧版升级需按上节先卸载旧缓存再重装 | [ADR-0027](adr/0027-bare-xyz-versioning.md) |
| `0.0.8`（2026-11-24） | 移除 `matt-guide`、将 `swarm-up` 重命名为 `try-swarm`（不再干预任务节奏），新增 `prove-it`、`skill-walk` 与 `grill-gate.md` 收敛门禁，技能数由 9 个增至 10 个 | [ADR-0026](adr/0026-0.0.8-skills-update.md) |
| `0.0.7`（2026-11-22） | 新增显式技能 `git-wrap`，专门承担多仓库与链接工作树的安全收尾（含长期保护分支校验与清理评估） | [ADR-0025](adr/0025-git-wrap-skill.md) |
