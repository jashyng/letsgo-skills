# 以插件形式向 Codex 与 Claude Code 发布自建技能

> 状态：多端市场分发契约已被 [ADR-0031](0031-antigravity-only-and-quota-discipline.md) 收敛为仅支持 Antigravity 单端。
> 插件运行规则、私人资料与生成物位置已由 [ADR-0008](0008-plugin-runtime-and-personal-context.md) 重新定义。
> 发布标签与版本规则已由 [ADR-0027](0027-bare-xyz-versioning.md) 修订为不带 `v` 前缀的裸 `x.y.z` 标签。

自建技能原本放在 `~/.agents/skills`：Codex 直接读取这个目录，Claude Code 则要靠逐个建软链接。实际使用中，软链接漏建了也没人发现，环境资料靠 `~/.agents/contexts` 的绝对路径引用，整套做法也没法在多台机器之间同步。现在改为由本仓库同时充当两端的插件市场，发布一个 `letsgo` 插件：同一个 `skills/` 目录配两份宿主清单，按 `x.y.z` 标签发布。

## Considered Options

- **clone 加软链接**：改动即时生效，绝对路径也不用改，但两端发现技能仍依赖软链接，版本也不可追溯。
- **`npx skills add`**：只能管理技能本身，管不了共享资料；本地改过的技能还会在更新时被跳过。

## Consequences

- 安装后的插件是只读的缓存副本，所在路径带版本号，会随升级改变。因此全局入口文件只能按技能名称引用，不能写文件路径；所有编辑都只在开发副本里进行。
- 插件内部的资料一律用相对路径互相引用。技能运行时产生的文件写到 `~/.agents/generated/`，不写进插件目录。
- 采集得到的资产画像先在本机生效，等下一次发布后才成为所有机器的默认画像。
