# ADR-0033：新增显式技能 cad-qto（CAD/DWG 工程算量）

## 背景与问题

工程造价与施工图算量任务常面临双重痛点：一方面施工图 PDF 常因 CAD 字体编码（如 `PDFAUTOCAD-Indentity0`）无法直接提取文本；另一方面原生的 `.dwg` 源文件在 macOS 下缺乏轻量化读取与批量算量工具，而若将全套重型 CAD MCP 常驻接入插件包，既会在每次对话挤占上下文工具预算，又无法一次性确定性汇总数万个图元的长度、面积与块计数。

## 决策

1. 在 `plugins/letsgo/skills/cad-qto/` 新增显式技能 `letsgo:cad-qto`（`disable-model-invocation: true`），不引入任何自定义智能体或事件钩子，保持 1× 默认智能体配额。
2. 技能内置零外部重型服务的 Python CLI 脚本 `scripts/cad_qto.py`（通过 `uv run --with ezdxf` 按需执行），提供 `convert`、`inspect`、`measure`、`blocks`、`text` 五个确定性子命令：
   - `.dwg` 转档优先自动探测本机 `ODAFileConverter`（对中文及天正 T3 图纸保真度最高），缺失时自动回退至开源 `dwg2dxf`（`libredwg`），且所有中间 `.dxf` 一律输出至 `/tmp/`，绝不改写原图；
   - 批量几何算量与全量标注提取走脚本批处理，局部单图实体与图层交互探查则可按需搭配全局配置的 `cad-mcp`（`Codemod3/CAD-MCP`），并与配套 PDF 高清渲染图做双轨校对。
3. 同步更新 `scripts/validate.py`、`scripts/tests/test_plugin_validation.py`、`README.md`、`docs/authoring.md`、`docs/compatibility.md`、`GLOSSARY.md` 与 `CHANGELOG.md`，技能总数由 10 个增至 11 个（显式 10 个）。

## 影响

- 造价与工程交付任务在任意仓库中均可通过 `/letsgo:cad-qto` 直接复用标准化的 DWG/DXF 转档与算量流程，无需在业务仓重复造轮子；
- 未显式调用时仅占用 1 条技能元数据描述，零额外 MCP 上下文或 4× 配额开销。
