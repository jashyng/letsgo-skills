# 工作模式目录与现场评估规范

适用于 `letsgo:work-mode` 按阶段性工作重心批量配置 Antigravity 客户端常驻工作台。所有规则仅包含通用行业名目与现场判断准则，不包含私人项目名或主机信息。

## 1. 标准工作模式（11 个）

支持单选、多选组合（按并集启用，关闭未命中并集的其余有载荷垂直能力）及自然语言自动映射。**`lite` 不设 `clear` 别名**；未来扩充新模式须按本表五栏结构登记唯一模式键、中文专有名称与边界，并同步至领域术语。

| 模式键 | 专有名称 | 适用工作类型 | 预置头部能力参考（插件与全局 MCP） | 现场评估要点 |
| --- | --- | --- | --- | --- |
| `lite` | **纯净模式** | 日常简单问答、轻量文字或通用小改 | 仅保留核心底座与零载荷纯显式插件；关闭其余全部有载荷垂直插件与全局 MCP | 不设 `clear` 别名；遇未列出的第三方插件/MCP 一律纳入待关闭候选评估 |
| `web` | **Web 前端模式** | React / Next.js / Vue、后台管理系统、UI/UX 设计与浏览器调试 | 插件：`react-nextjs-skills`、`ui-ux-pro-max`、`shadcn-skills`、`chrome-devtools-plugin`、`ast-grep-skills`、`context7`；MCP：`next-devtools`，`playwright` / `chrome-devtools` | `playwright` 与 `chrome-devtools` 按当前项目测试工具或调试习惯择一，避免冗余双开 |
| `server` | **服务端模式** | 后端 API、数据库 / Supabase、OpenAPI 契约、容器与服务端安全审计 | 插件：`supabase`、`redocly-skills`、`duckdb-skills`、`trailofbits-security`、`sentry`、`context7`；MCP：`docker`、`deepwiki` | 若当前仓不含 Supabase 或 OpenAPI，可现场裁剪；`sentry` 需登录授权时按安全门禁交由用户确认 |
| `ios` | **iOS 开发模式** | Swift / SwiftUI / Xcode 苹果生态原生开发与构建 | 插件：`swift-ios-skills`；MCP：`apple-docs`、`xcode`、`xcodebuild` | 无本地 Xcode 工程或未装对应 CLI 时不强启 `xcode`/`xcodebuild` |
| `android` | **Android 开发模式** | Kotlin / Jetpack Compose / Android CLI 安卓原生开发 | 插件：`android-kotlin-skills`、`android-cli-plugin`、`google-developer-knowledge` | 检查本机 SDK 与 ADB 环境可用性 |
| `flutter` | **Flutter 开发模式** | Dart / Flutter 跨端开发与界面调试 | 插件：`flutter`、`google-developer-knowledge` | 提示 `flutter` 含自定义 `agents/`，严禁调用以免触发 4× 扣费 |
| `mobile` | **移动全端模式** | 同时涉及多端原生或跨端移动开发（复合模式） | 自动展开为 `ios` + `android` + `flutter` 并集 | 若所在工作区明显只含单一端目录（如仅 Android），提示现场裁剪为对应单端模式 |
| `docs` | **文档办公模式** | 标书制作、采购/报销文档、Word/Excel/PPT/PDF 处理与知识笔记 | 插件：`anthropic-document-skills`、`mineru-skills`、`obsidian-skills`、`duckdb-skills`；MCP：`office-word`、`office-ppt`、`excel`、`docling`、`markitdown`、`excalidraw` | 按本轮实际文件格式精简开启（如仅处理 PDF/Word 时可不启 `excel`/`office-ppt`） |
| `cad` | **工程设计模式** | CAD 图纸审阅、DWG/DXF 转档算量与工程量清单输出 | 插件：`letsgo`（内置 `cad-qto`）；MCP：`cad-mcp` | 需导出清单或解析配套 PDF 图表时可按需联动 `excel` / `docling` |
| `ops` | **网络运维模式** | VPS / NAS、云主机、域名/CDN、科学上网/代理网络、容器部署与桌面排障 | 插件：`cloudflare`、`trailofbits-security`；MCP：`docker`、`alibaba-cloud-ops`、`firecrawl`（按需） | 需桌面对话框或原生应用排障时按需评估 `cua-driver`；涉云/代理鉴权项先核验凭证 |
| `ai` | **AI 研发模式** | AI Agent / MCP / Antigravity 插件研发、大模型 API 接入与深度调研 | 插件：`gemini-api`、`google-antigravity-sdk`、`google-developer-knowledge`、`context7`；MCP：`deepwiki`、`firecrawl`、`excalidraw`、`serena`（按需） | 做代码库符号级重构才按需启 `serena`；一般小脚本保持关闭 |

## 2. 底座保护、现场评估与安全门禁

1. **底座与零载荷显式项默认保持启用**（含 `lite` 模式）：
   - **核心底座**：`letsgo`、通用客户端增强与监控底座（如 `agy-powertools`）。
   - **零常驻载荷纯显式插件**：插件内全部技能均为 `disable-model-invocation: true`、且无隐式规则、无内置 MCP Server、无主动 Hook 的插件（如 `mattpocock-skills`），常驻上下文开销为 `0`，默认保留以免破坏显式命令调用（用户点名禁用时除外）。
2. **现场评估与表外能力归类**：
   - 预置表只列行业头部参考，**严禁仅按表名机械开关**：只对 `agy plugin list --json` 与 `agy mcp list` 中**本机确已安装**的项做启停计算；未安装的头部推荐项最多附 1 行极简提示，绝不静默安装。
   - 不在预置表内的本机已装插件与全局 MCP（包括用户自行编写的仓外本地只读 MCP），根据其名称、`SKILL.md` 描述、可执行路径或工具用途现场语义归类到对应模式；若语义不明且处于启用态，保留并在预览末尾附 1 句确认。
3. **高危项绝不静默启用**：继承[临时能力按需启停](temp-capabilities.md)第 3 节红线——含 `hooks/` 的插件、需 OAuth 登录／账号绑定（可用 `list_plugin_accounts` 核查）或缺失环境变量／凭据的 MCP，即使命中目标模式也**严禁在未二次确认下静默启用**，在预览中单独标出交由用户决定（已安装且无高危门禁但当前可执行路径无效的失效 MCP 不主动启用）。
4. **可选本机个人覆写**：若 `~/.agents/letsgo/personal/work-modes.md` 存在，只读读取并将其中的个人模式别名或固定增删偏好合并到本次目标清单；文件不存在时静默跳过，不要求创建。
