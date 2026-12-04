---
name: "letsgo:cad-qto"
description: 仅在显式调用时，借助 ODA File Converter 或 dwg2dxf 与 ezdxf（及可选 cad-mcp）执行 DWG/DXF 转档、图层审计、长度/面积/块计数/文本标注提取与 PDF 双轨工程算量核验。
disable-model-invocation: true
---

# letsgo: cad qto

遵守[语言约定](../letsgo/references/language.md)；过程文件与交付位置按[文件位置](../letsgo/references/file-paths.md)执行；不修改原始图纸文件并遵守[变更安全](../letsgo/references/change-safety.md)；其他规则按[letsgo 规则入口](../letsgo/SKILL.md)命中时读取。

对工程施工图（`.dwg` / `.dxf`）执行确定性矢量算量提取，并与配套 PDF 渲染图进行双轨校对，产出可追溯的工程量底稿。

## 前置与分工

- **转档工具**：`.dwg` 解析优先调用本机 `ODAFileConverter`（推荐，对中文及天正 T3 图纸保真度最高）；未安装时自动回退至开源 `dwg2dxf`（`libredwg`）。
- **脚本优先原则**：大批量工程量统计（图层全量长度、面积、块计数、标注汇总）优先运行内置脚本 `scripts/cad_qto.py`，避免反复用 MCP 逐条拉取数万个图元消耗上下文；局部实体探查或单图交互查询可搭配已接入的 `cad-mcp`。
- **绝不改写原图**：所有转档产物与中间 `.dxf` 一律写入 `/tmp/` 或短期工作目录，禁止覆盖原 `.dwg`。

## 执行步骤

1. **DWG 转档（若输入已是 `.dxf` 则跳过）**：
   - 运行转档命令生成只读中间 `.dxf` 并确认所选引擎与输出路径：
     ```sh
     uv run --with ezdxf python3 -B scripts/cad_qto.py convert "<图纸路径.dwg>" --out-dir /tmp/cad_qto_work
     ```
   - 若回退使用 `dwg2dxf` 时发现大量中文乱码或高版本实体缺失，明确提示用户安装免费版 `ODAFileConverter` 并用 PDF 视觉核验兜底。
2. **图纸体检与单位确认（`inspect`）**：
   - 运行 `inspect` 检查 DXF 版本、`$INSUNITS` 插入单位、坐标范围（`EXTMIN/EXTMAX`）、图层列表及实体分布，判断绘图比例（建筑/结构/水电施工图通常为 `mm`，折算米时 `--unit-scale 0.001`；总图常见 `m` 或 `mm`，须先用已知轴距/柱距实测验证）。
3. **批量矢量算量（`measure` / `blocks` / `text`）**：
   - **线长与闭合面积**（道路、围墙、管线、墙体、屋面与池体）：
     ```sh
     uv run --with ezdxf python3 -B scripts/cad_qto.py measure "<文件.dxf>" --unit-scale 0.001 --format md
     ```
   - **图块计数**（门窗、灯具、开关插座、洁具、阀门、消火栓）：
     ```sh
     uv run --with ezdxf python3 -B scripts/cad_qto.py blocks "<文件.dxf>" --format md
     ```
   - **标注、配筋表与说明提取**：
     ```sh
     uv run --with ezdxf python3 -B scripts/cad_qto.py text "<文件.dxf>" --limit 200 --format md
     ```
   - 需要按专业图层过滤时追加 `--layer-regex "<正则>"`；需要机器消费时改用 `--format json`。
4. **PDF 双轨核验与清理**：
   - 核对提取出的轴距、尺寸标注与图面视觉（PDF 渲染图）是否一致，确认是否存在块嵌套（`INSERT` 内部几何）或文字编码截断。
   - 汇总输出带“图名/图层/单位换算系数/原始图元数/复核结论”的算量底稿，并清理 `/tmp/` 下的临时转档文件。
