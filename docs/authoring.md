# 编写 letsgo 插件

本仓库是开发副本；用户通过 Antigravity CLI 或插件面板安装 `plugins/letsgo/`。仓库脚本只服务作者的校验、发布、本机同步与仓外 Gemini 导出。术语见 [GLOSSARY.md](../GLOSSARY.md)，核心决策见 [ADR-0017](adr/0017-minimal-plugin.md)、[ADR-0025](adr/0025-git-wrap-skill.md)、[ADR-0026](adr/0026-0.0.8-skills-update.md)、[ADR-0027](adr/0027-bare-xyz-versioning.md)、[ADR-0028](adr/0028-guide-skill-and-rules-update.md)、[ADR-0029](adr/0029-minimal-prompts-and-orchestrator-choice.md)、[ADR-0030](adr/0030-ui-design-skill.md)、[ADR-0031](adr/0031-antigravity-only-and-quota-discipline.md)、[ADR-0032](adr/0032-guide-me-handle-it-and-take-notes.md)、[ADR-0033](adr/0033-cad-qto-skill.md)、[ADR-0034](adr/0034-on-demand-disabled-capabilities.md)、[ADR-0035](adr/0035-context-viewer-script-it-help-and-workflow-refinements.md)、[ADR-0036](adr/0036-slash-hidden-letsgo-and-gemini-export.md)、[ADR-0037](adr/0037-hint-me-replaces-guide-me-and-handle-it.md)、[ADR-0038](adr/0038-tune-ai-skill.md)、[ADR-0039](adr/0039-guide-me-lightweight-hint-layer.md)、[ADR-0040](adr/0040-tune-ai-surfaces-and-default-current-repo.md)、[ADR-0041](adr/0041-work-mode-skill-and-powertools-guard.md)、[ADR-0042](adr/0042-orchestration-speedup-guide-me-and-personal-mcp-boundary.md) 与 [ADR-0043](adr/0043-plugin-resident-rules-and-minimal-change.md)。

## 布局

唯一的技能目录位于 `plugins/letsgo/skills/`，只含 15 个技能；根清单位于 `plugins/letsgo/plugin.json`：

```text
plugins/letsgo/
├── plugin.json                 Antigravity 插件清单（只允许受支持字段）
├── rules/
│   └── AGENTS.md               插件常驻规则（唯一纯 Markdown 文件，无 frontmatter，≤ 4 KiB）
└── skills/
    ├── letsgo/                 隐式技能：基础规则、共用规则、用户级规则与私人资料流程
    │   ├── SKILL.md            规则路由表
    │   ├── scripts/
    │   │   └── telemetry_pb.py 共享 Protobuf 会话遥测与模型枚举只读解码模块
    │   └── references/         基础、共用、领域路线与用户级规则
    │       ├── advance/        供 guide-me 使用的推进核心与开工续接规范
    │       ├── routes/         按需求领域读取的工程交付与界面设计路线
    │       ├── orchestration.md 供 letsgo（按需路由）、guide-me 与 try-swarm 共用的实施形态与极简提示词规范
    │       ├── swarm-ops.md    供 letsgo（按需路由）与 try-swarm 共用的原生 /swarm 协作约定
    │       ├── work-modes.md   供 work-mode 读取的 11 个标准工作模式目录与现场评估规范
    │       └── stepping/       步进专用规则
    ├── stepping-begin/         显式技能：建立步进会话（默认仅变动步骤，--full 含只读）
    ├── stepping-doit/
    ├── stepping-finish/
    ├── take-notes/             显式技能：生成长期保存的 Obsidian 笔记
    ├── cad-qto/                显式技能：DWG/DXF 转档与矢量算量提取（含 scripts/cad_qto.py）
    ├── guide-me/               显式技能：会话级提示层，起步提示、结尾回复提示与极简完工报告
    ├── prove-it/               显式技能：对当前改动现场评估测试验收层度，三选一后实施
    ├── try-swarm/              显式技能：按配额性价比在单智能体、并行 invoke_subagent 与原生 swarm 间择优
    ├── git-wrap/               显式技能：对涉及仓库执行英文提交、向源分支安全合并推送与清理评估
    ├── context-viewer/         显式技能：只读查看上下文窗口、压缩次数、缓存命中率与模型（`scripts/context_viewer.py` 复用 `letsgo/scripts/telemetry_pb.py`）
    ├── script-it/              显式技能：完成任务并沉淀健壮、参数化、可复用的脚本
    ├── help/                   显式技能：实时输出极简版插件规则、术语、技能与流程速览
    ├── tune-ai/                显式技能：按三大调优面执行客户端只读体检与分级授权调优，默认含当前项目仓库（`scripts/tune_ai.py` 协调 `_config_scan.py`、`_telemetry_scan.py`、`_audit.py` 并复用 `telemetry_pb.py`）
    └── work-mode/              显式技能：按工作模式与本机实况现场评估，极简预览确认后批量启停插件与全局 MCP
```

- 一条规则只写在 `letsgo/references/` 的一个文件里，其他文件链接它；显式技能以 `../letsgo/references/...` 引用（`advance/` 与 `routes/` 供 `guide-me` 读取，`orchestration.md` 供 `letsgo`、`guide-me` 与 `try-swarm` 共用，`swarm-ops.md` 供 `letsgo` 与 `try-swarm` 共用，`work-modes.md` 供 `work-mode` 读取）。`SKILL.md` 保持简短。
- 不使用符号链接，也不包含任何多端历史清单（`.claude-plugin/`、`.codex-plugin/`、`.antigravity-plugin/`、`marketplace.json`）与 Codex `agents/openai.yaml`。

## 命名与调用

| 技能 | `name` | 调用 |
| --- | --- | --- |
| `letsgo` | `letsgo` | 隐式：无 `disable-model-invocation`，设 `disable-slash-command: true` 从 `/` 菜单隐藏 |
| `stepping-*`、`take-notes`、`cad-qto`、`guide-me`、`prove-it`、`try-swarm`、`git-wrap`、`context-viewer`、`script-it`、`help`、`tune-ai`、`work-mode` | `letsgo:<目录名>` | 显式：`disable-model-invocation: true`，写作 `/letsgo:<目录名>` |

Antigravity 不会在技能 `name` 前自动拼接插件名，因此显式技能保留 `letsgo:` 命名空间前缀以提供 `/letsgo:<名称>` 调用形式。`agy plugin validate plugins/letsgo` 正常通过；带 `--strict` 参数时会因 `name` 与目录名不一致报预期警告。

## 规则

- **严禁事件钩子与自定义智能体**（[ADR-0010](adr/0010-no-hooks-skills-carry-rules.md)、[ADR-0031](adr/0031-antigravity-only-and-quota-discipline.md)、[ADR-0038](adr/0038-tune-ai-skill.md)、[ADR-0043](adr/0043-plugin-resident-rules-and-minimal-change.md)）：`validate.py` 拒绝 `hooks/`、`agents/` 目录、任何 `hooks` 配置与 `openai.yaml`，并对 `plugins/letsgo/rules/` 实施单文件 `AGENTS.md`、禁止 YAML frontmatter 与 `4096` 字节上限校验（其余规则仍由隐式技能 `letsgo` 按需路由）。严禁定义插件自定义智能体触发 4× 扣费，也不在安装或普通对话中静默修改用户的全局规则文件（仅显式调用 `tune-ai` 且经用户逐项授权后，允许在备份后重构 `~/.gemini/GEMINI.md`）。
- 插件包只含通用规则。主机、SSH 别名、私人域名、网络拓扑与产出路径偏好只在用户本机的 `~/.agents/letsgo/personal/`，不写进技能、示例或测试夹具。
- 新概念先进入 [GLOSSARY.md](../GLOSSARY.md)，难以逆转的取舍用 `docs/adr/` 记录。

## 新增/更名/删除技能核对清单

按操作顺序逐项核对，缺一不可：

1. **技能目录与元数据**：在 `plugins/letsgo/skills/<skill>/` 维护 `SKILL.md`（`name`、`description`、调用开关与必选 `../letsgo/references/...` 路由），严禁生成 `agents/` 目录或 `openai.yaml`；删除或更名时清理旧目录及不再被引用的 `references/` 文件。
2. **校验脚本与测试**：更新 `scripts/validate.py` 的 `EXPECTED_SKILLS` 与专属路由校验（如有）；更名或删除技能/规则文件时将废弃名称或路径加入 `LEGACY_PATTERNS` 防止回流；同步更新 `scripts/tests/test_plugin_validation.py`。
3. **四份同步文档**（`validate.py` 强制校验全部 `EXPECTED_SKILLS` 均出现）：[README.md](../README.md)（技能表与调用形式）、`docs/authoring.md`（布局树与命名/调用表）、[docs/compatibility.md](compatibility.md)（技能列表、依赖边界与历史迁移记录）、[GLOSSARY.md](../GLOSSARY.md)（`letsgo 插件` 技能计数/列表及对应术语）。
4. **决策与变更记录**：在 `docs/adr/` 新增 ADR 并在被修订的旧 ADR 顶部（`# ` 标题下方）补充状态说明；在 [CHANGELOG.md](../CHANGELOG.md) 的 `## [Unreleased]` 记入新增/变更/移除与迁移说明。
5. **验证与发布**：运行 `python3 scripts/validate.py`、`python3 -m unittest discover -s scripts/tests` 与 `agy plugin validate plugins/letsgo` 全绿，确认无断链与旧引用残留后再按下方“校验与发布”执行发版与本机同步。

## 校验与发布

- 编辑只在开发副本进行，不编辑 `~/.gemini/config/plugins/letsgo/`。
- **本地提交自动门禁**：首次克隆仓库运行 `git config core.hooksPath .githooks` 启用 `.githooks/pre-commit`；每次 `git commit` 会自动执行 `python3 -B scripts/validate.py`，当暂存改动涉及 `scripts/` 或 `.githooks/` 时同步运行单元测试。
- 校验：`python3 -B scripts/validate.py`；改动校验、发布或同步脚本时运行单元测试 `python3 -B -m unittest discover -s scripts/tests`，并以 `agy plugin validate plugins/letsgo` 检查 Antigravity 读取结果。
- **变更日志与兼容性文档门禁**：
  - 根目录 [CHANGELOG.md](../CHANGELOG.md) 是版本更新说明的唯一事实源；修改技能、规则或行为时须同步记入其 `## [Unreleased]` 节，`scripts/validate.py` 会校验 `## [Unreleased]` 与当前清单版本 `## [x.y.z]` 存在，发版时由 `scripts/release.sh` 自动归档至 `## [x.y.z] - YYYY-MM-DD`。接近 `28 KiB` 上限（触发 `validate.py` 92% 软预警）时，按月或分期归档早期条目至 `docs/changelog/`。
  - 涉及运行兼容边界、依赖前置、版本演进契约或升级迁移流程的调整，须同步更新 [docs/compatibility.md](compatibility.md)（`validate.py` 校验其存在且非空）。
- **版本规则与权限红线**（[ADR-0027](adr/0027-bare-xyz-versioning.md)）：
  - 插件 `version` 与 Git 标签统一使用不带 `v` 前缀的裸 `x.y.z`。
  - 当前处于制作期，从 `0.0.1` 起步并仅递增 `z`；正式对外推荐或上架外部技能平台时定为 `1.0.0`（`1.0.0` 后 `x` 对应重大架构/组织/品牌代际，`y` 对应开发期周期批次，`z` 对应同批次功能与修复递增）。
  - 智能体仅被授权递增 `z`；修改 `x` 或 `y` 必须经维护者明确同意并显式传 `--allow-xy-bump`（未传时 `scripts/release.sh` 默认阻断）。
  - 版本与发版治理规则只保存在仓库根级与 `docs/` 文档，严禁写入 `plugins/letsgo/` 运行时载荷。
- 发布：修改了 `plugins/letsgo/` 并完成验收后，先提交工作区改动，再运行 `scripts/release.sh x.y.z`（维护者同意修改 `x`/`y` 时传 `scripts/release.sh --allow-xy-bump x.y.z`）同步版本号、校验、提交、打标签并推送；仅修改仓库开发文档或脚本、未改动 `plugins/letsgo/` 时无需发版与更新本机客户端。
- **同步更新本机 Antigravity 与仓外 Gemini 导出包**：每次运行 `scripts/release.sh x.y.z` 发布成功后，立即在仓库根目录运行 `scripts/sync-local-clients.sh` 为本机 Antigravity 同步并核验版本号一致（仅核验不更新可加 `--check-only`）；正常同步完成后脚本会自动运行 `scripts/export_gemini.py` 刷新仓外 `~/.agents/letsgo/generated/gemini/` 产物（亦可随时单独运行 `python3 scripts/export_gemini.py` 同步私人资料更新）。若遇到版本重置或旧清单残留需干净重装，可先卸载旧副本再安装（见 [兼容性与升级指南](compatibility.md)）。更新后提示开启新会话生效。
