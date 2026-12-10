# 原生 /swarm 协作约定

适用于 Antigravity 原生 `/swarm` 或多智能体协同实施（严禁调用第三方插件自定义子智能体，防 4× 扣费）；五种实施形态择优与编排器互斥见[实施形态与极简提示词](orchestration.md)。

- **写边界隔离与主智能体汇总**：不同智能体不得同时修改同一批文件（多人并行写仓时按目录／模块或 `workspace: "share"` / `"branch"` 隔离；多端目录天然零交集时优先评估 `workspace: "inherit"`），由主智能体或指定负责人集成汇总并验证后再交付；启用 `workspace: "share"` 前先核实主工作区无未提交的外部依赖锁（如 `hiweb.lock.json` 等）漂移以免子工作区门禁阻断，派发 `workspace: "share"` / `"branch"` worker 的 `brief` 与交接文档一律使用相对路径或 `$PWD` 并在首步用 `git log -1 --oneline` 核验已继承前置依赖锁提交，前端任务按目标仓环境在 `brief` 首步先就绪依赖（如使用 `pnpm` 锁文件与离线包时默认执行 `pnpm install --frozen-lockfile --offline`），合并回主工作区后若锁文件或离线包有变动，同步刷新主工作区依赖。
- **共享契约底座预登记或分模块拆分防并行冲突**：多 worker 并行改动会命中同一契约清单、路由注册表或共享入口时，先预登记底座骨架或按业务模块拆为独立子文件（由入口汇总），确认无文件交集后再并行派单。
- **防 `[stall]` 误报与 `[progress]` 续行**：worker 发起预计 >1 分钟的后台长任务（如编译、测试、`gh run watch` 等）前及长耗时多阶段推进中途，先在共享消息板发一条不含 `@` 的 `[progress]` 状态备忘（说明当前阶段与执行中的任务，防止 `monitor` 误报停滞并避免误唤醒等待成员），并在发送后保持当前回合推进、等待当前命令或阶段完成并汇报 `[done]`／`[blocked]` 后再挂起；coordinator 发起人工确认（如 `ask_question`）前同样先在看板发一条不含 `@` 的 `[progress]` 备忘说明正等待人工输入，防止 `monitor` 误报 `[stall]`；coordinator 收到 `monitor` 的 `[stall]` 通知或怀疑 worker 卡住时，先核对目标 worker 的 `last_read_seq` 与看板最新 `@` 序号（若新 `@` 未读且状态未推进，或日志出现 `model not found`，直接 `kill` 并重建替换）；对处于提交或构建阶段的静默 worker，先用 `ps` 确认无活跃 `.githooks/pre-push` 或编译子进程后再催促。
- **禁止 worker 内套娃调用其他编排器**：各 worker 只调用单任务粒度能力（如 `/implement`、`/tdd`），严禁在 worker 内套娃调用 `implement-spec`、`run_workflow` 或其他多代理／任务图编排器。
- **看板交接精准 `@` 唤醒与引用 `#seq`**：worker 仅在消息句首 `@` 下一立刻行动角色，正文提及后续角色时直写纯角色名（不加 `@`），避免误唤醒等待成员；交接、引述前文或汇报验收时直接引用消息序号（如 `#4`），无需重复摘抄正文或重贴长哈希（仅首次交付产物或门禁明确要求核验时附对应精确 SHA）。
- **非交互合并与 `git` 输出降噪**：合流、合并多提交分支或查看大范围变更时，优先使用 `git merge --no-stat --no-edit` 与 `git diff --shortstat` 免交互阻塞、降噪并保护上下文窗口。
- **大型跨仓并行配 2 位独立 verifier 与轻量复审**：当 ≥3 个大型多端仓并行推进时，建议拆分配备 2 位独立 verifier（例如按 Web/Server 与移动端／文档分流），避免单一审查排队瓶颈；R1 全量双轴审查保持独立评审，R2 及后续少量定点修复（如 2～6 处）由 verifier 直接核验增量 diff，不再重复拉起成对新 swarm worker。
- **内置浏览器验收归 coordinator**：由于 `swarm_worker` 工具集不含 `invoke_subagent` 与内置浏览器工具，凡需调用内置 `browser` 子智能体并核验 `BROWSER_HOST_FACTS` 的验收均由 coordinator 亲自委派（`Model: "flash"`），需启停本机开发服务时再由 coordinator 指派运维 worker 配合；涉及多端（如 3 个独立应用）实机验收时，优先按端拆分为独立 `browser` 短任务（每端约 3～5 分钟）并避开长链路串行静默，减少 `monitor` `[stall]` 误报与单端阻塞连带影响；verifier 专注静态双轴审查、定向测试与门禁复验。
- **同 diff 免重复重型门禁与 E2E**：同一未改工作树或同提交 SHA 上，`author`／`ops`（或隔离分支合流前各端独立 `share` worker）已全绿通过完整检查构建或完整 E2E 且合流后应用源码无新改动时，合流后首轮验证直接复用该结果，仅跑根级门禁与受影响端增量校验；verifier 在 R1／R2 复验优先执行定向增量测试（可对异步敏感用例重复跑测捕捉竞态）与静态类型检查，全量重型构建／检查与终验 E2E 收口至最终 `git push` 的 `pre-push` 门禁或终验合流／修复提交。
- **低配额切换由 coordinator 统一决策**：coordinator 须在派发每个 worker 的初始 `brief` 中直接写明“保持当前分配模型直至 coordinator 通知切换，收到低配额提示继续完成当前步骤”（因全新 worker 不会自动读取本文件）；确需切模型或跨厂商切换由 coordinator 统一通过 `swarm(action="model")` 评估执行，避免盲切触发第三方配额上限。
- **透传前置工程约束**：按[工程交付路线](routes/engineering.md)选用 `tdd` 或 `code-review` 时，同步将该路线要求锁定的接缝与基点透传至本轮派单 `brief` 与按需生成的交接载体。
