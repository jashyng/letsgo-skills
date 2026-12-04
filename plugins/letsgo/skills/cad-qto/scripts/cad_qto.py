#!/usr/bin/env python3
"""CAD (DWG/DXF) 工程算量提取工具：转档、体检、图层长度/面积统计、块计数与文本标注提取。"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


ODA_MAC_PATHS = (
    Path("/Applications/ODAFileConverter.app/Contents/MacOS/ODAFileConverter"),
    Path("/Applications/ODAFileConverter/ODAFileConverter.app/Contents/MacOS/ODAFileConverter"),
)

INSUNITS_MAP = {
    0: "未指定(Unitless)",
    1: "英寸(Inches)",
    2: "英尺(Feet)",
    4: "毫米(Millimeters)",
    5: "厘米(Centimeters)",
    6: "米(Meters)",
}

MTEXT_CTRL_RE = re.compile(r"\\([A-Za-z][^;]*;|[\\{}~]|P)")


def find_oda_binary() -> str | None:
    for candidate in ODA_MAC_PATHS:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which("ODAFileConverter")


def find_dwg2dxf_binary() -> str | None:
    return shutil.which("dwg2dxf")


def convert_dwg(input_path: Path, out_dir: Path, prefer: str = "auto") -> dict[str, Any]:
    if not input_path.is_file():
        raise FileNotFoundError(f"输入文件不存在: {input_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    if input_path.suffix.lower() == ".dxf":
        return {"engine": "native-dxf", "input": str(input_path), "output": str(input_path)}

    oda_bin = find_oda_binary()
    dwg2dxf_bin = find_dwg2dxf_binary()

    use_oda = (prefer == "oda") or (prefer == "auto" and oda_bin is not None)
    if use_oda:
        if not oda_bin:
            raise RuntimeError("未找到 ODAFileConverter，请安装或改用 --prefer dwg2dxf")
        with tempfile.TemporaryDirectory(prefix="cad_qto_oda_") as tmp_in:
            in_copy = Path(tmp_in) / input_path.name
            shutil.copy2(input_path, in_copy)
            cmd = [oda_bin, tmp_in, str(out_dir), "ACAD2018", "DXF", "0", "1", input_path.name]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            out_dxf = out_dir / f"{input_path.stem}.dxf"
            if proc.returncode != 0 or not out_dxf.is_file():
                raise RuntimeError(
                    f"ODAFileConverter 转换失败 (code={proc.returncode}): {(proc.stderr or proc.stdout).strip()}"
                )
            return {"engine": "ODAFileConverter", "input": str(input_path), "output": str(out_dxf)}

    if not dwg2dxf_bin:
        raise RuntimeError("未找到 ODAFileConverter 或 dwg2dxf（可通过 brew install libredwg 安装）")

    out_dxf = out_dir / f"{input_path.stem}.dxf"
    cmd = [dwg2dxf_bin, "-o", str(out_dxf), str(input_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if not out_dxf.is_file() or out_dxf.stat().st_size == 0:
        raise RuntimeError(
            f"dwg2dxf 转换失败 (code={proc.returncode}): {(proc.stderr or proc.stdout).strip()}"
        )
    return {
        "engine": "dwg2dxf (libredwg)",
        "input": str(input_path),
        "output": str(out_dxf),
        "warning": (proc.stderr or "").strip()[:300] or None,
    }


def _load_dxf(path: Path):
    import ezdxf

    if not path.is_file():
        raise FileNotFoundError(f"DXF 文件不存在: {path}")
    return ezdxf.readfile(str(path))


def _dist2d(p1: tuple[float, ...], p2: tuple[float, ...]) -> float:
    return math.hypot(p2[0] - p1[0], p2[1] - p1[1])


def _polyline_metrics(pts: list[tuple[float, float, float]], closed: bool) -> tuple[float, float]:
    """计算带可选 bulge 圆弧段的多段线长度与闭合面积（Shoelace 近似 + 直线段精确值）。"""
    n = len(pts)
    if n < 2:
        return 0.0, 0.0
    length = 0.0
    seg_count = n if closed else n - 1
    for i in range(seg_count):
        x1, y1, bulge = pts[i]
        x2, y2, _ = pts[(i + 1) % n]
        chord = math.hypot(x2 - x1, y2 - y1)
        if chord == 0:
            continue
        if abs(bulge) < 1e-9:
            length += chord
        else:
            theta = 4.0 * math.atan(abs(bulge))
            radius = chord / (2.0 * math.sin(theta / 2.0))
            length += radius * theta

    area = 0.0
    if closed and n >= 3:
        s = 0.0
        for i in range(n):
            x1, y1, _ = pts[i]
            x2, y2, _ = pts[(i + 1) % n]
            s += x1 * y2 - x2 * y1
        area = abs(s) * 0.5
    return length, area


def cmd_inspect(args: argparse.Namespace) -> None:
    doc = _load_dxf(Path(args.file))
    msp = doc.modelspace()
    entity_counts: Counter[str] = Counter()
    layer_counts: Counter[str] = Counter()
    for ent in msp:
        entity_counts[ent.dxftype()] += 1
        layer_counts[ent.dxf.layer] += 1

    insunits = int(doc.header.get("$INSUNITS", 0))
    extmin = doc.header.get("$EXTMIN")
    extmax = doc.header.get("$EXTMAX")
    data = {
        "file": str(args.file),
        "dxf_version": doc.dxfversion,
        "encoding": doc.encoding,
        "insunits_code": insunits,
        "insunits_name": INSUNITS_MAP.get(insunits, f"未知({insunits})"),
        "extmin": [round(float(v), 3) for v in extmin] if extmin else None,
        "extmax": [round(float(v), 3) for v in extmax] if extmax else None,
        "layers_total": len(doc.layers),
        "blocks_total": len(doc.blocks),
        "modelspace_entities": sum(entity_counts.values()),
        "entity_types": dict(entity_counts.most_common()),
        "top_layers": [{"layer": k, "entities": v} for k, v in layer_counts.most_common(args.top_layers)],
    }
    if args.format == "json":
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return

    print(f"# CAD 图纸体检：{Path(args.file).name}")
    print(f"- DXF 版本：`{data['dxf_version']}` | 编码：`{data['encoding']}` | `$INSUNITS`：`{data['insunits_name']}`")
    print(f"- 范围：`EXTMIN={data['extmin']}` → `EXTMAX={data['extmax']}`")
    print(f"- 图层总数：`{data['layers_total']}` | 块定义总数：`{data['blocks_total']}` | 模型空间图元数：`{data['modelspace_entities']}`\n")
    print("## 实体类型分布")
    print("| 实体类型 | 数量 |")
    print("| --- | ---: |")
    for et, cnt in data["entity_types"].items():
        print(f"| `{et}` | {cnt} |")
    print("\n## 图元数最多的图层")
    print("| 图层名 | 图元数 |")
    print("| --- | ---: |")
    for row in data["top_layers"]:
        print(f"| `{row['layer']}` | {row['entities']} |")


def cmd_measure(args: argparse.Namespace) -> None:
    doc = _load_dxf(Path(args.file))
    msp = doc.modelspace()
    layer_pat = re.compile(args.layer_regex, re.IGNORECASE) if args.layer_regex else None
    scale = float(args.unit_scale)

    stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"entities": 0, "closed_count": 0, "length_raw": 0.0, "area_raw": 0.0, "types": Counter()}
    )

    for ent in msp:
        layer = ent.dxf.layer
        if layer_pat and not layer_pat.search(layer):
            continue
        etype = ent.dxftype()
        length = 0.0
        area = 0.0
        is_closed = False

        if etype == "LINE":
            length = _dist2d(tuple(ent.dxf.start), tuple(ent.dxf.end))
        elif etype == "LWPOLYLINE":
            pts = [(float(x), float(y), float(b)) for x, y, _, _, b in ent.get_points("xyseb")]
            is_closed = bool(ent.closed)
            length, area = _polyline_metrics(pts, is_closed)
        elif etype == "POLYLINE":
            if ent.is_2d_polyline or ent.is_3d_polyline:
                pts = [(float(v.dxf.location.x), float(v.dxf.location.y), float(v.dxf.bulge)) for v in ent.vertices]
                is_closed = bool(ent.is_closed)
                length, area = _polyline_metrics(pts, is_closed)
        elif etype == "CIRCLE":
            r = float(ent.dxf.radius)
            length = 2.0 * math.pi * r
            area = math.pi * r * r
            is_closed = True
        elif etype == "ARC":
            r = float(ent.dxf.radius)
            ang = (float(ent.dxf.end_angle) - float(ent.dxf.start_angle)) % 360.0
            length = 2.0 * math.pi * r * (ang / 360.0)
        elif etype == "SPLINE":
            try:
                pts_sp = [tuple(p) for p in ent.flattening(0.5)]
                for i in range(len(pts_sp) - 1):
                    length += _dist2d(pts_sp[i], pts_sp[i + 1])
            except Exception:
                pass
        else:
            continue

        row = stats[layer]
        row["entities"] += 1
        row["closed_count"] += 1 if is_closed else 0
        row["length_raw"] += length
        row["area_raw"] += area
        row["types"][etype] += 1

    rows = []
    for layer, row in stats.items():
        len_scaled = row["length_raw"] * scale
        area_scaled = row["area_raw"] * (scale * scale)
        rows.append(
            {
                "layer": layer,
                "entities": row["entities"],
                "closed_count": row["closed_count"],
                "length_scaled": round(len_scaled, 3),
                "area_scaled": round(area_scaled, 3),
                "types": dict(row["types"]),
            }
        )
    rows.sort(key=lambda x: (x["length_scaled"], x["area_scaled"]), reverse=True)

    if args.format == "json":
        print(json.dumps({"file": str(args.file), "unit_scale": scale, "layers": rows}, ensure_ascii=False, indent=2))
        return

    print(f"# 图层几何算量统计（缩放系数 `{scale}`）")
    print("| 图层名 | 实体数 | 闭合数 | 折算长度(m) | 折算面积(m²) | 主要实体 |")
    print("| --- | ---: | ---: | ---: | ---: | --- |")
    for r in rows[: args.limit]:
        t_str = ", ".join(f"{k}:{v}" for k, v in r["types"].items())
        print(f"| `{r['layer']}` | {r['entities']} | {r['closed_count']} | {r['length_scaled']:,.3f} | {r['area_scaled']:,.3f} | {t_str} |")


def cmd_blocks(args: argparse.Namespace) -> None:
    doc = _load_dxf(Path(args.file))
    msp = doc.modelspace()
    layer_pat = re.compile(args.layer_regex, re.IGNORECASE) if args.layer_regex else None
    name_pat = re.compile(args.name_regex, re.IGNORECASE) if args.name_regex else None

    counts: Counter[tuple[str, str]] = Counter()
    for ent in msp.query("INSERT"):
        layer = ent.dxf.layer
        bname = ent.dxf.name
        if layer_pat and not layer_pat.search(layer):
            continue
        if name_pat and not name_pat.search(bname):
            continue
        counts[(bname, layer)] += 1

    rows = [{"block": b, "layer": l, "count": c} for (b, l), c in counts.most_common()]
    if args.format == "json":
        print(json.dumps({"file": str(args.file), "total_inserts": sum(counts.values()), "blocks": rows}, ensure_ascii=False, indent=2))
        return

    print(f"# 图块（INSERT）计数统计（总计 `{sum(counts.values())}` 个）")
    print("| 块名 | 所在图层 | 数量 |")
    print("| --- | --- | ---: |")
    for r in rows[: args.limit]:
        print(f"| `{r['block']}` | `{r['layer']}` | {r['count']} |")


def _clean_mtext(raw: str) -> str:
    txt = MTEXT_CTRL_RE.sub(lambda m: "\n" if m.group(1) == "P" else "", raw)
    return txt.replace("{", "").replace("}", "").strip()


def cmd_text(args: argparse.Namespace) -> None:
    doc = _load_dxf(Path(args.file))
    msp = doc.modelspace()
    layer_pat = re.compile(args.layer_regex, re.IGNORECASE) if args.layer_regex else None
    text_pat = re.compile(args.regex, re.IGNORECASE) if args.regex else None

    items = []
    for ent in msp:
        etype = ent.dxftype()
        if etype not in {"TEXT", "MTEXT", "DIMENSION"}:
            continue
        layer = ent.dxf.layer
        if layer_pat and not layer_pat.search(layer):
            continue
        content = ""
        if etype == "TEXT":
            content = str(ent.dxf.text or "").strip()
        elif etype == "MTEXT":
            content = _clean_mtext(ent.text or "")
        elif etype == "DIMENSION":
            content = str(ent.dxf.text or "").strip()
            if not content or content == "<>":
                try:
                    content = f"<测量值:{round(float(ent.get_measurement()), 3)}>"
                except Exception:
                    content = "<>"
        if not content:
            continue
        if text_pat and not text_pat.search(content):
            continue
        items.append({"type": etype, "layer": layer, "text": content})

    if args.format == "json":
        print(json.dumps({"file": str(args.file), "total": len(items), "items": items[: args.limit]}, ensure_ascii=False, indent=2))
        return

    print(f"# 文本与尺寸标注提取（匹配 `{len(items)}` 条，展示前 `{min(len(items), args.limit)}` 条）")
    print("| 类型 | 图层 | 内容 |")
    print("| --- | --- | --- |")
    for it in items[: args.limit]:
        safe_txt = it["text"].replace("\n", " / ").replace("|", "\\|")
        print(f"| `{it['type']}` | `{it['layer']}` | {safe_txt} |")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CAD (DWG/DXF) 工程算量提取工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_conv = sub.add_parser("convert", help="将 DWG 转换为 DXF（优先 ODAFileConverter，兜底 dwg2dxf）")
    p_conv.add_argument("input", help="输入 .dwg 或 .dxf 文件路径")
    p_conv.add_argument("--out-dir", required=True, help="输出 DXF 目录（建议 /tmp/...）")
    p_conv.add_argument("--prefer", choices=("auto", "oda", "dwg2dxf"), default="auto")

    p_ins = sub.add_parser("inspect", help="图纸基础体检（版本、单位、图层与实体统计）")
    p_ins.add_argument("file", help="输入 .dxf 文件路径")
    p_ins.add_argument("--top-layers", type=int, default=25)
    p_ins.add_argument("--format", choices=("md", "json"), default="md")

    p_mea = sub.add_parser("measure", help="按图层统计线长与闭合多段线/圆面积")
    p_mea.add_argument("file", help="输入 .dxf 文件路径")
    p_mea.add_argument("--layer-regex", default=None, help="图层过滤正则")
    p_mea.add_argument("--unit-scale", type=float, default=0.001, help="长度换算至米的系数（mm图=0.001，m图=1.0）")
    p_mea.add_argument("--limit", type=int, default=60)
    p_mea.add_argument("--format", choices=("md", "json"), default="md")

    p_blk = sub.add_parser("blocks", help="按块名与图层统计 INSERT 图块数量")
    p_blk.add_argument("file", help="输入 .dxf 文件路径")
    p_blk.add_argument("--layer-regex", default=None)
    p_blk.add_argument("--name-regex", default=None)
    p_blk.add_argument("--limit", type=int, default=80)
    p_blk.add_argument("--format", choices=("md", "json"), default="md")

    p_txt = sub.add_parser("text", help="提取 TEXT/MTEXT/DIMENSION 文本与标注")
    p_txt.add_argument("file", help="输入 .dxf 文件路径")
    p_txt.add_argument("--layer-regex", default=None)
    p_txt.add_argument("--regex", default=None)
    p_txt.add_argument("--limit", type=int, default=120)
    p_txt.add_argument("--format", choices=("md", "json"), default="md")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "convert":
        res = convert_dwg(Path(args.input), Path(args.out_dir), prefer=args.prefer)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.command == "inspect":
        cmd_inspect(args)
        return 0
    if args.command == "measure":
        cmd_measure(args)
        return 0
    if args.command == "blocks":
        cmd_blocks(args)
        return 0
    if args.command == "text":
        cmd_text(args)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
