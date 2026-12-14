# letsgo-skills

本仓库开发仅面向 Antigravity 的 `letsgo` 插件。插件由单一插件常驻规则（`rules/AGENTS.md`）、技能与规则资料组成，不使用事件钩子或自定义智能体（保持默认智能体 1× 标准配额费率）；使用者通过 Antigravity CLI 或插件面板安装与更新插件，无需在目标业务仓库嵌入安装脚本。

## 安装与更新

| 操作 | 命令 |
| --- | --- |
| 安装或更新插件 | `agy plugin install <插件目录>`（指向本仓库下的 `plugins/letsgo`） |
| 作者发布后同步本机 | `sh scripts/sync-local-clients.sh` |
| 核验已安装版本 | `agy plugin list \| grep -F 'letsgo'` |
| 导出个人 Gemini 导入包 | `python3 scripts/export_gemini.py`（输出至仓外 `~/.agents/letsgo/generated/gemini/`） |

安装或更新后开启新会话生效。

## 技能

| 技能 | Antigravity 调用 | 作用 |
| --- | --- | --- |
| `letsgo` | 隐式，按场景自动选用 | 基础规则、共用规则与用户级规则：语言、临时能力按需启停、实施形态与原生 `/swarm` 协作约定、私人资料与远程连接、浏览器入口、代码输出、文件位置、变更安全、故障报告；用户说“更新我的 letsgo 私人资料：……”时在 `~/.agents/letsgo/personal/` 创建或更新分类私人资料 |
| `stepping-begin` | `/letsgo:stepping-begin` | 把需求当作明确需求，建立步进会话并给出第一步；默认跳过前置只读调查步（传 `--full` 纳入，纯只读任务保留单步兜底） |
| `stepping-doit` | `/letsgo:stepping-doit` | 由智能体执行当前步骤，并展示下一步 |
| `stepping-finish` | `/letsgo:stepping-finish` | 由智能体完成全部剩余步骤 |
| `take-notes` | `/letsgo:take-notes` | 按主题（未给主题时整理当前对话）生成一篇长期保存的 Obsidian 笔记，存放到私人资料指定的目录（兜底 `~/.agents/letsgo/generated/product/notes/`） |
| `cad-qto` | `/letsgo:cad-qto` | 借助 `ODAFileConverter` 或 `dwg2dxf` 与 `ezdxf`（及可选 `cad-mcp`）执行 DWG/DXF 转档、图层审计、长度/面积/块计数/标注提取与 PDF 双轨工程算量核验 |
| `guide-me` | `/letsgo:guide-me` | **提示式**会话级提示层（支持 `--skills` 指定范围、`swarm` 指原生 `/swarm`）：遵守现场评估优先，首次只给起步提示词，此后每次答复结尾给 1～3 条极简回复提示（`⭐推荐`，原生命令标 `⚡原生命令`，同会话按需标 `💡引导`／`🤖托管`，含 `可隐式` 技能时主推显式调用并紧附 1 行可复制自然语言等价代码块），用户逐停点选择亲手发送或授予可撤销的代跑授权；实施提示倾向一次性托管跑完，交接按现场评估选指针／`/handoff`／兜底 `kickoff.md`，完成时输出极简完工报告 |
| `prove-it` | `/letsgo:prove-it` | 对当前改动现场评估适合的测试验收层度与方法，给出推荐、轻量、深度三个选项供用户选择后实施 |
| `try-swarm` | `/letsgo:try-swarm` | 按配额性价比评估当前需求应保持单智能体、改用轻量并行内置 `invoke_subagent`（严禁插件自定义子智能体防 4× 扣费），还是启用原生 `/swarm`，遇同类编排器时现场择优选一并提示避坑，不干预任务执行节奏 |
| `git-wrap` | `/letsgo:git-wrap` | 全部任务完成后，仅在显式调用（或在实施提示中经用户预选授权）时对涉及的所有 Git 仓库执行英文提交、工作树或任务临时分支向源分支的安全合并与推送，并按安全门槛评估清理工作树与临时分支 |
| `context-viewer` | `/letsgo:context-viewer` | 只读查看当前会话（及可选 `--all` 关联子智能体）上下文窗口占用百分比、分项占比、已压缩次数、缓存命中率与使用模型；推荐配合 `/btw /letsgo:context-viewer` 无污染调用 |
| `script-it` | `/letsgo:script-it` | 完成需求的同时生成或完善健壮、参数化、带中文运行日志的可复用脚本（路径按参数/自然语言 > 私人资料 `outputs.md` > 现场推荐决定，支持 `--use` 复用已有脚本） |
| `help` | `/letsgo:help` | 实时核对插件现状，输出极简清晰的插件速览（基础规则、专有名称、全技能表与核心单行执行流程） |
| `tune-ai` | `/letsgo:tune-ai` | 基于本机配置与近期会话遥测，按三大调优面（客户端运行面、全局规则面、仓库规则面）执行只读体检、风险/4× 配额与 Powertools 2 万条归档上限巡检及分级授权调优（默认含当前项目 Git 仓库，可加 `--repo` 追加、`--no-repo` 跳过或 `--backup-powertools` 单独备份费用统计） |
| `work-mode` | `/letsgo:work-mode` | 按阶段性工作重心（11 个标准`工作模式`单选、组合或自然语言映射，支持 `lite` 纯净模式与 `--yes` 直跑）结合本机实装状态现场评估，输出极简变更预览确认后批量启停相关插件与全局 MCP（保护核心底座与零载荷显式项，高危项拦截不静默启用） |

`letsgo` 是唯一的隐式技能（`disable-slash-command: true`），从 `/` 斜杠菜单隐藏但会在场景命中时由宿主自动选用；其余 14 个技能均为显式斜杠命令。私人资料只保存在用户本机，安装本身不创建任何用户目录。

## Gemini 导出包（仓外单向导出）

`plugins/letsgo/` 仍严格保持纯 Antigravity 插件形态，不引入双端载荷。如需在个人 Gemini 客户端（网页版／Mac 客户端）使用基础规则与本机私人资料，可在本机运行：

```sh
python3 scripts/export_gemini.py
```

脚本会在仓库之外的 `~/.agents/letsgo/generated/gemini/` 生成两份文件（每次执行 `sh scripts/sync-local-clients.sh` 同步本机时也会自动刷新）：

- `GEMINI-INSTRUCTIONS.md`：4 句浓缩常驻规则，粘贴至 Gemini「个人背景信息／自定义指令」；
- `letsgo.zip`：自包含单技能归档（内置条件路由与经凭据扫描过滤后的本机私人资料，并自动提取非敏感主机别名／域名写入本地描述以提升隐式命中率；可传 `--no-entity-hints` 关闭），上传至 Gemini「自定义 → 技能」即可。更新 `~/.agents/letsgo/personal/` 后重跑脚本并覆盖上传 `letsgo.zip`。

## 开发与发布

只在本开发副本修改插件；规范见 [docs/authoring.md](docs/authoring.md)。作者运行 `python3 scripts/validate.py` 校验，使用 `scripts/release.sh x.y.z` 发布版本。版本更新记录见 [CHANGELOG.md](CHANGELOG.md)，兼容边界、演进契约与升级迁移步骤见 [docs/compatibility.md](docs/compatibility.md)。
