# 界面设计路线

适用于 Web、移动（iOS／Android／Flutter／React Native）及桌面端（macOS／Windows／Electron／Tauri）的 UI/UX 设计、设计令牌构建、界面生产与双层视觉验收；若需联动工程建单、TDD 与双轴代码审查，一并参考[工程交付路线](engineering.md)。

## 1. 通用阶段与跨端要点

### 四类项目态势动态裁剪

首轮只读摸底项目技术栈、既有设计令牌、组件原语与测试门禁后，按用户目标与代码库现状现场裁剪 2～6 个阶段：

- **全新项目（0→1）**：厘清需求与界面流 → 跨档方向探索与交互预览 → 固化全局设计系统（如 `MASTER.md`）、三层令牌与品牌资产 → 页面级差异化覆写与模块拆解 → 全局主题底座与导航外壳先行 → 分模块界面实现 → 双层视觉验收与复盘。
- **全重设（存量项目保逻辑重塑视觉／布局）**：现状与硬约束只读摸底并做多方向预览 → 固化设计系统、令牌与品牌／Banner／Logo 方案 → 页面级覆写与技术栈规范补充 → 全局主题底座与布局外壳先行 → 分模块界面重构 → UX／令牌合规／双轴代码审查与复盘。
- **仅改进（局部打磨、新增单页或专项 UX／暗色／无障碍修复）**：收敛为 2～3 阶段：对齐既有令牌与平台规范定向诊断 → 局部预览或直接改造 → 专项校验收尾。
- **纯设计产出（仅出 UI/UX 规范、原型、Logo／CIP／Banner 或汇报 Slides，不改业务源码）**：保留探索选型、规范／资产生成与令牌合规校验阶段。

### Web 与移动／原生桌面双轨策略

| 维度 | Web 与 Web 容器桌面端（Electron / Tauri） | 移动与原生桌面端（iOS / Android / Flutter / macOS / Windows） |
| --- | --- | --- |
| **令牌导出与映射** | CSS 语义变量与三层令牌编译、硬编码颜色／间距扫描 | 平台中立 DTCG JSON（`--tokens dtcg`），映射至原生主题体系（SwiftUI `Color`/Asset Catalog、Compose Material 3 `ColorScheme`、Flutter `ThemeData`/`ThemeExtension`、WinUI/WPF `ResourceDictionary`），不执行纯 Web CSS/shadcn 脚本 |
| **样式与组件协同** | Tailwind 语义类与组件原语（非 shadcn 原语限定仅取 Tailwind 语义排版，不运行组件安装脚本） | 检索对应原生栈规范与通用 UX 原则，不使用 Web 专属样式技能 |
| **质量与合规基准** | 语义令牌扫描、对比度与键盘／焦点无障碍检查 | 安全区、触控热区、动态字体、高 DPI 缩放与原生键盘导航核查 |
| **视觉验收通道** | 项目自有 E2E／a11y 测试，或按[浏览器入口](../browser.md)用宿主内置 `browser` 实测深浅主题与桌面／移动视口 | 联动当前宿主已安装启用或按需临时启用的平台预览／构建／测试工具（如 `apple-docs`、`xcodebuildmcp`、`android-cli`、`compose-preview`、`flutter` MCP） |

若当前环境不具备图形渲染或模拟器条件，如实报告未目视验证范围并附本地预览命令，不把编译通过等同于视觉验收通过。

### 三类设计产物隔离与 UI 并行防撞

- **产物隔离**（遵守[文件位置](../file-paths.md)与[变更安全](../change-safety.md)）：
  1. 探索期候选预览与草稿放短期目录（或当前会话工件目录直接内嵌预览），远离源码树；
  2. 选定后的设计系统（`design-system/<slug>/MASTER.md`、令牌文件、`pages/*.md`、组件源码与矢量图标）落盘至对应端目录（纯设计产出放用户交付物或指定目录），落盘前先核查已有 `MASTER.md`，未获用户明确同意不用 `--force` 覆盖；
  3. 衍生汇报与线下物料（Slides、CIP 样机画廊、独立 UX 报告）默认放用户交付物或会话工件目录，不打入应用生产构建目录。
- **UI 并行防撞约定**：按[实施形态与极简提示词](../orchestration.md)选择编排形式；探索预览、固化全局设计系统与重构共享主题外壳保持单智能体直推；跨 ≥2 个无写冲突模块并行改造或收官多维只读审计时再启用并发，且确保底座外壳先行、各并行成员零文件交集、不并发争抢全局构建／E2E 锁与端口，由单一汇总者或验证者统跑构建与验收。

## 2. 参考能力族：`ui-ux-pro-max` 与工程选配

- **排查与实读**：优先实读 `ui-ux-pro-max` 及相关子技能的 `SKILL.md` 核验参数枚举与触发方式；未生效时按[推进核心规范](../advance/core.md)与[临时能力按需启停](../temp-capabilities.md)排查本机 `~/.gemini/config/plugins/ui-ux-pro-max/` 是否已安装但禁用（纯技能直接按路径直读免改全局开关）或被上下文预算挤出；确未安装时注明来源仓库 `https://github.com/nextlevelbuilder/ui-ux-pro-max-skill`。
- **核心设计技能与参数坑点**：
  - `ui-ux-pro-max`：整站／新页用 `--design-system` 搭配 `--variance` / `--motion` / `--density` 与 `--preview` 探索；`--persist --output-dir <端目录> --tokens css|dtcg` 固化 `MASTER.md`；`--page` 生成页面级覆写。注意 `--design-system` 会忽略 `--stack`，须独立或并列检索 `--stack`；高 `--variance` 倾向粗野主义，需 Bento 网格时补 `--domain style` 定向检索；零结果或跑偏时收敛行业词重试一次。
  - 同源配套子技能按分工选配：`design`（Logo／CIP／SVG 图标）、`design-system`（三层令牌与硬编码合规校验）、`ui-styling`（Web Tailwind／shadcn）、`brand`（品牌规范与资产校验）、`banner-design`（Banner 构图）、`slides`（Chart.js 汇报演示）。
- **工程与质量联动**：宿主同时装有 `mattpocock-skills` 且界面需求涉及复杂状态逻辑、多模块排期或源码规范验收时，联动[工程交付路线](engineering.md)选用 `/grill-with-docs`、`/prototype`、`/to-spec` → `/to-tickets`、`/implement`、`/tdd`、`/code-review`（Spec 轴对齐 `MASTER.md`）与 `/retro`。
