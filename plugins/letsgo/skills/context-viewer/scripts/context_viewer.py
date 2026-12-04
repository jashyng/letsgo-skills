#!/usr/bin/env python3
"""只读读取 Antigravity 本地会话数据库与 transcript，报告上下文窗口占用、压缩次数、缓存命中率与模型信息。"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any


KNOWN_MODEL_ENUMS = {
    342: "GPT-OSS 120B (Medium)",
    1016: "Gemini 3.1 Pro (High)",
    1026: "Claude Opus 4.6 (Thinking)",
    1035: "Claude Sonnet 4.6 (Thinking)",
    1071: "Gemini 3.6 Flash (High)",
    1132: "Gemini 3.5 Flash (High)",
    1298: "Gemini 3.7 Flash",
    1318: "Gemini 3.8 Flash",
    1319: "Gemini 3.8 Flash (Medium)",
    1320: "Gemini 3.8 Flash",
    1401: "Claude Opus 5.5 (Medium)",
    1402: "Claude Opus 5.5 (High)",
    1417: "Gemini 4 Argon (High)",
    1418: "Gemini 4 Argon (Medium)",
    1419: "Gemini 4 Argon (Low)",
    1427: "Gemini 4 Carbon (High)",
    1437: "Gemini 4 Carbon (Medium)",
    1525: "Gemini 4 Hydrogen (High)",
    1526: "Gemini 4 Hydrogen (Medium)",
    1528: "Gemini 4 Hydrogen (XHigh)",
    1530: "Gemini 4 Hydrogen (High)",
    1532: "Gemini 4 Neon (High)",
    1533: "Gemini 4 Neon (Medium)",
    1535: "Gemini 4 Neon (XHigh)",
    1537: "Orchestrator (Neon)",
    1668: "Orchestrator (Argon)",
    1669: "Gemini 4 Hydrogen (Orchestrator)",
}

CONV_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$")
SUBAGENT_ID_RE = re.compile(r'"conversationId"\s*:\s*"([a-zA-Z0-9_-]+)"')


def _read_varint(buf: bytes, offset: int) -> tuple[int, int]:
    """Decode one protobuf varint starting at offset and return (value, new_offset)."""
    val = 0
    shift = 0
    length = len(buf)
    while offset < length and shift < 70:
        byte = buf[offset]
        offset += 1
        val |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return val, offset
        shift += 7
    raise ValueError("Invalid protobuf varint")


def decode_fields(data: bytes | bytearray | memoryview | None) -> dict[int, list[Any]]:
    """Minimal protobuf wire decoder (unknown fields preserved by tag)."""
    if not data:
        return {}
    buf = bytes(data)
    result: dict[int, list[Any]] = {}
    offset = 0
    length = len(buf)

    while offset < length:
        key, offset = _read_varint(buf, offset)
        num = key >> 3
        wire = key & 7
        if num == 0:
            raise ValueError("Invalid protobuf field")
        if wire == 0:
            raw_u, offset = _read_varint(buf, offset)
            val: Any = raw_u - (1 << 64) if raw_u & (1 << 63) else raw_u
        elif wire in (1, 2, 5):
            if wire == 2:
                size, offset = _read_varint(buf, offset)
            else:
                size = 8 if wire == 1 else 4
            if size < 0 or offset + size > length:
                raise ValueError("Truncated protobuf")
            val = buf[offset : offset + size]
            offset += size
        else:
            raise ValueError(f"Unsupported protobuf wire type: {wire}")
        result.setdefault(num, []).append(val)
    return result


def pb_first(fields_map: dict[int, list[Any]], num: int, default: Any = None) -> Any:
    values = fields_map.get(num)
    return values[0] if values else default


def pb_nested(fields_map: dict[int, list[Any]], num: int) -> dict[int, list[Any]]:
    raw = pb_first(fields_map, num)
    return decode_fields(raw) if isinstance(raw, (bytes, bytearray, memoryview)) else {}


def pb_str(fields_map: dict[int, list[Any]], num: int) -> str:
    raw = pb_first(fields_map, num)
    if isinstance(raw, (bytes, bytearray, memoryview)):
        return bytes(raw).decode("utf-8", errors="replace")
    return ""


def _decode_step_indices(raw_values: list[Any]) -> list[int]:
    indices: list[int] = []
    for item in raw_values:
        if isinstance(item, int):
            indices.append(item)
        elif isinstance(item, (bytes, bytearray, memoryview)):
            buf = bytes(item)
            offset = 0
            while offset < len(buf):
                val, offset = _read_varint(buf, offset)
                indices.append(val)
    return indices


def _decode_generation(blob: bytes) -> dict[str, Any]:
    gen = decode_fields(blob)
    chat = pb_nested(gen, 1)
    usage = pb_nested(chat, 4)
    start = pb_nested(chat, 9)
    ctx = pb_nested(start, 10)
    breakdown = pb_nested(ctx, 3)

    model_enum = pb_first(chat, 3, 0) or 0
    model_name = pb_str(chat, 21) or pb_str(chat, 19) or KNOWN_MODEL_ENUMS.get(model_enum, "")

    has_usage = 2 in usage or 5 in usage
    input_tokens = int(pb_first(usage, 2, 0) or 0)
    output_tokens = int(pb_first(usage, 3, 0) or 0)
    cache_read_tokens = int(pb_first(usage, 5, 0) or 0)
    provider_input = (input_tokens + cache_read_tokens) if has_usage else None

    max_tokens = int(pb_first(ctx, 4, 0) or 0)
    used_tokens = int(pb_first(ctx, 1, 0) or 0)
    categories: list[dict[str, Any]] = []
    if max_tokens > 0:
        for grp_raw in breakdown.get(1, []):
            grp = decode_fields(grp_raw)
            label = pb_str(grp, 1)
            tokens = int(pb_first(grp, 4, 0) or 0)
            skill_tokens = 0
            if label == "System Prompt":
                for child_raw in grp.get(5, []):
                    child = decode_fields(child_raw)
                    if pb_str(child, 1) == "skills":
                        skill_tokens += int(pb_first(child, 3, 0) or 0)
            if skill_tokens > 0:
                remaining = max(0, tokens - skill_tokens)
                if remaining > 0:
                    categories.append({"label": label, "tokens": remaining})
                categories.append({"label": "Skills", "tokens": skill_tokens})
            elif label and tokens > 0:
                categories.append({"label": label, "tokens": tokens})

    return {
        "modelName": model_name,
        "modelEnum": model_enum,
        "inputTokens": input_tokens,
        "outputTokens": output_tokens,
        "cacheReadTokens": cache_read_tokens,
        "providerInputTokens": provider_input,
        "stepIndices": _decode_step_indices(gen.get(2, [])),
        "context": {
            "usedTokens": used_tokens,
            "maxTokens": max_tokens,
            "categories": categories,
        }
        if max_tokens > 0
        else None,
    }


def _is_compaction_step(status: int | None, step_payload: bytes | None, has_status: bool, has_payload: bool) -> bool:
    if not has_payload:
        return (not has_status) or status in (3, 5)
    if step_payload:
        try:
            payload = decode_fields(step_payload)
            checkpoint = pb_nested(payload, 30)
            if checkpoint:
                return bool(pb_str(checkpoint, 5))
            if has_status and status == 5:
                return True
            return False
        except ValueError:
            return False
    return bool(has_status and status == 5)


def _read_db_metrics(db_path: Path) -> dict[str, Any] | None:
    if not db_path.is_file():
        return None
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        conn.execute("PRAGMA query_only=ON")
        generations: list[dict[str, Any]] = []
        for (blob,) in conn.execute("SELECT data FROM gen_metadata ORDER BY idx"):
            try:
                generations.append(_decode_generation(blob))
            except ValueError:
                continue

        cols = {row[1] for row in conn.execute("PRAGMA table_info(steps)")}
        has_step_type = "step_type" in cols
        has_status = "status" in cols
        has_payload = "step_payload" in cols

        checkpoint_compactions = 0
        if has_step_type:
            select_cols = ["idx"]
            if has_status:
                select_cols.append("status")
            if has_payload:
                select_cols.append("step_payload")
            rows = conn.execute(f"SELECT {', '.join(select_cols)} FROM steps WHERE step_type = 23 ORDER BY idx")
            for row in rows:
                status = row[select_cols.index("status")] if has_status else None
                payload = row[select_cols.index("step_payload")] if has_payload else None
                if _is_compaction_step(status, payload, has_status, has_payload):
                    checkpoint_compactions += 1

        return {"generations": generations, "checkpointCompactions": checkpoint_compactions}
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _read_transcript(app_data_dir: Path, conv_id: str) -> list[dict[str, Any]]:
    path = app_data_dir / "brain" / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    if not path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    except OSError:
        return []
    return entries


def _parse_arg_str(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    if raw.startswith('"'):
        try:
            val = json.loads(raw)
            return str(val)
        except json.JSONDecodeError:
            pass
    return raw


def _discover_subagents(app_data_dir: Path, conv_id: str, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pending_calls: list[dict[str, str]] = []
    subagents: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for entry in entries:
        for tc in entry.get("tool_calls") or []:
            if tc.get("name") == "invoke_subagent":
                args = tc.get("args") or {}
                pending_calls.append(
                    {
                        "role": _parse_arg_str(args.get("Role")) or "subagent",
                        "typeName": _parse_arg_str(args.get("TypeName")) or "",
                    }
                )
        if entry.get("type") == "GENERIC":
            content = str(entry.get("content") or "")
            if "Created the following subagent:" in content or '"conversationId"' in content:
                match = SUBAGENT_ID_RE.search(content)
                if match:
                    sub_id = match.group(1)
                    if sub_id != conv_id and sub_id not in seen_ids:
                        seen_ids.add(sub_id)
                        meta = pending_calls.pop(0) if pending_calls else {"role": "subagent", "typeName": ""}
                        sub_info = inspect_conversation(sub_id, app_data_dir, include_subagents=False)
                        sub_cw = sub_info["contextWindow"]
                        subagents.append(
                            {
                                "conversationId": sub_id,
                                "role": meta["role"],
                                "typeName": meta["typeName"],
                                "modelName": sub_info["modelName"],
                                "usedTokens": sub_cw["usedTokens"],
                                "maxTokens": sub_cw["maxTokens"],
                                "usedPercent": sub_cw["usedPercent"],
                                "compactions": sub_info["compactions"],
                                "cacheHitPercent": sub_info["cache"]["sessionHitPercent"],
                            }
                        )
    return subagents


def _apportion_categories(categories: list[dict[str, Any]], used_tokens: int, max_tokens: int | None) -> list[dict[str, Any]]:
    total = sum(max(0, int(c["tokens"])) for c in categories)
    if not total or used_tokens <= 0:
        return []
    exact = [used_tokens * max(0, int(c["tokens"])) / total for c in categories]
    counts = [int(v) for v in exact]
    remainders = sorted(range(len(exact)), key=lambda i: exact[i] - counts[i], reverse=True)
    leftover = used_tokens - sum(counts)
    for i in range(leftover):
        counts[remainders[i % len(remainders)]] += 1
    result = []
    for idx, cat in enumerate(categories):
        tokens = counts[idx]
        pct = round(tokens / max_tokens * 100, 1) if max_tokens else None
        result.append({"label": cat["label"], "tokens": tokens, "percent": pct})
    if max_tokens and max_tokens >= used_tokens:
        free = max_tokens - used_tokens
        result.append({"label": "剩余空间", "tokens": free, "percent": round(free / max_tokens * 100, 1)})
    return result


def _accumulate_usage(records: list[dict[str, int | str]]) -> tuple[int, int, int, int, int, list[str]]:
    """Aggregate input/cache/output tokens, latest non-empty request cache, and ordered unique models."""
    total_input = 0
    total_cache = 0
    total_output = 0
    latest_input = 0
    latest_cache = 0
    models_seen: list[str] = []
    for rec in records:
        inp = int(rec["input"])
        cache = int(rec["cache"])
        out = int(rec["output"])
        total_input += inp
        total_cache += cache
        total_output += out
        if inp + cache > 0:
            latest_input = inp
            latest_cache = cache
        model = str(rec["model"])
        if model and (not models_seen or models_seen[-1] != model):
            models_seen.append(model)
    return total_input, total_cache, total_output, latest_input, latest_cache, models_seen


def inspect_conversation(
    conv_id: str,
    app_data_dir: Path | None = None,
    *,
    include_subagents: bool = True,
) -> dict[str, Any]:
    """Inspect a conversation's context window, compaction count, cache hit rate, model, and subagents."""
    base_dir = app_data_dir or Path(
        os.environ.get("ANTIGRAVITY_APP_DATA_DIR") or (Path.home() / ".gemini" / "antigravity")
    )
    db_data = _read_db_metrics(base_dir / "conversations" / f"{conv_id}.db")
    entries = _read_transcript(base_dir, conv_id)

    generations = db_data["generations"] if db_data else []
    landed = [
        g for g in generations
        if (g["providerInputTokens"] is not None and g["providerInputTokens"] > 0)
        or (g["context"] is not None and g["stepIndices"])
    ]
    ctx_gens = landed if landed else [g for g in generations if g["context"] is not None]
    latest_gen = ctx_gens[-1] if ctx_gens else None

    drop_compactions = 0
    prev_used = 0
    for g in ctx_gens:
        used = g["providerInputTokens"] if g["providerInputTokens"] else (g["context"]["usedTokens"] if g["context"] else 0)
        if prev_used > 0 and used > 0 and used < prev_used * 0.72 and (prev_used - used) > 30000:
            drop_compactions += 1
        if used > 0:
            prev_used = used

    source = "db" if latest_gen else "transcript"
    if generations:
        usage_records: list[dict[str, int | str]] = [
            {
                "input": g["inputTokens"],
                "cache": g["cacheReadTokens"],
                "output": g["outputTokens"],
                "model": g["modelName"],
            }
            for g in generations
        ]
    else:
        usage_records = [
            {
                "input": int(step.get("input_tokens") or 0),
                "cache": int(step.get("cache_read_tokens") or 0),
                "output": int(step.get("output_tokens") or 0),
                "model": str(step.get("model") or ""),
            }
            for step in entries
        ]
    total_input, total_cache, total_output, latest_input, latest_cache, models_seen = _accumulate_usage(usage_records)

    if latest_gen:
        ctx_meta = latest_gen["context"] or {}
        raw_max = ctx_meta.get("maxTokens") or None
        used_tokens = (
            latest_gen["providerInputTokens"]
            if latest_gen["providerInputTokens"]
            else int(ctx_meta.get("usedTokens") or (latest_input + latest_cache))
        )
        max_tokens = raw_max if (raw_max and used_tokens <= raw_max) else None
        used_pct = round(used_tokens / max_tokens * 100, 1) if max_tokens else None
        categories = _apportion_categories(ctx_meta.get("categories") or [], used_tokens, max_tokens)
        model_name = latest_gen["modelName"] or (models_seen[-1] if models_seen else "Unknown")
    else:
        used_tokens = latest_input + latest_cache
        max_tokens = None
        used_pct = None
        categories = []
        model_name = models_seen[-1] if models_seen else "Unknown"

    latest_total = latest_input + latest_cache
    session_total = total_input + total_cache
    latest_hit = round(latest_cache / latest_total * 100, 1) if latest_total > 0 else None
    session_hit = round(total_cache / session_total * 100, 1) if session_total > 0 else None

    compactions = max(db_data["checkpointCompactions"] if db_data else 0, drop_compactions)
    subagents = _discover_subagents(base_dir, conv_id, entries) if include_subagents else []

    return {
        "conversationId": conv_id,
        "source": source,
        "modelName": model_name,
        "modelsSeen": models_seen,
        "compactions": compactions,
        "contextWindow": {
            "usedTokens": used_tokens,
            "maxTokens": max_tokens,
            "usedPercent": used_pct,
            "categories": categories,
        },
        "cache": {
            "latestHitPercent": latest_hit,
            "sessionHitPercent": session_hit,
            "latestCacheReadTokens": latest_cache,
            "totalCacheReadTokens": total_cache,
            "totalNewInputTokens": total_input,
            "totalOutputTokens": total_output,
        },
        "subagents": subagents,
    }


def _fmt_k(tokens: int | None) -> str:
    if tokens is None:
        return "-"
    if tokens >= 1000:
        return f"{tokens / 1000:.1f}k"
    return str(tokens)


def _progress_bar(percent: float | None, width: int = 20) -> str:
    if percent is None:
        return "[" + "?" * width + "]"
    clamped = max(0.0, min(100.0, percent))
    filled = round(clamped / 100.0 * width)
    return "[" + "█" * filled + "░" * (width - filled) + "]"


def _condense_categories(categories: list[dict[str, Any]]) -> list[tuple[str, float | None, int]]:
    if not categories:
        return []
    label_map = {
        "Chat Messages": "对话消息",
        "Tools": "工具输出",
        "Skills": "技能/规则",
        "Rules": "技能/规则",
        "System Prompt": "系统提示",
        "Subagents": "子智能体",
        "Mcp Tools": "MCP工具",
        "Plugins": "插件注入",
        "剩余空间": "剩余空间",
    }
    merged: dict[str, int] = {}
    free_entry: tuple[str, float | None, int] | None = None
    max_tokens_est = sum(c["tokens"] for c in categories)
    for cat in categories:
        zh = label_map.get(cat["label"], cat["label"])
        if zh == "剩余空间":
            free_entry = (zh, cat["percent"], cat["tokens"])
            continue
        merged[zh] = merged.get(zh, 0) + int(cat["tokens"])

    top_items = sorted(merged.items(), key=lambda kv: kv[1], reverse=True)[:3]
    out: list[tuple[str, float | None, int]] = []
    for name, toks in top_items:
        pct = round(toks / max_tokens_est * 100, 1) if max_tokens_est > 0 else None
        out.append((name, pct, toks))
    if free_entry:
        out.append(free_entry)
    return out


def format_report(payload: dict[str, Any], *, show_all: bool = False) -> str:
    """Format a compact, readable context telemetry card."""
    cw = payload["contextWindow"]
    cache = payload["cache"]
    used_pct = cw["usedPercent"]
    pct_str = f"{used_pct:.1f}%" if used_pct is not None else "未知%"
    cap_str = f"{_fmt_k(cw['usedTokens'])} / {_fmt_k(cw['maxTokens'])}" if cw["maxTokens"] else _fmt_k(cw["usedTokens"])

    lines = [
        f"📊 Context Viewer · {payload['modelName']}",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"上下文窗口  {_progress_bar(used_pct)} {pct_str}  ({cap_str})",
    ]
    cats = _condense_categories(cw["categories"])
    for idx, (label, pct, toks) in enumerate(cats):
        branch = "└─" if idx == len(cats) - 1 else "├─"
        p_txt = f"{pct:.1f}%" if pct is not None else "-"
        lines.append(f"  {branch} {label:<6}  {p_txt:>5} ({_fmt_k(toks)})")

    lines.append(f"已压缩次数  {payload['compactions']} 次")
    latest_hit = f"{cache['latestHitPercent']:.1f}%" if cache["latestHitPercent"] is not None else "-"
    session_hit = f"{cache['sessionHitPercent']:.1f}%" if cache["sessionHitPercent"] is not None else "-"
    lines.append(f"缓存命中率  {latest_hit} (本轮) · {session_hit} (会话累计)")

    subs = payload["subagents"]
    if subs:
        if not show_all:
            lines.append(f"关联子智能体  {len(subs)} 个，加 --all 查看明细")
        else:
            lines.append(f"关联子智能体  {len(subs)} 个：")
            for sub in subs:
                sub_pct = f"{sub['usedPercent']:.1f}%" if sub["usedPercent"] is not None else "-"
                sub_hit = f"{sub['cacheHitPercent']:.1f}%" if sub["cacheHitPercent"] is not None else "-"
                lines.append(
                    f"  • {sub['role']} ({sub['modelName']}) · 上下文 {sub_pct} · 压缩 {sub['compactions']} 次 · 缓存 {sub_hit}"
                )
    return "\n".join(lines)


def _resolve_conv_id(explicit_id: str | None) -> str:
    if explicit_id:
        if not CONV_ID_RE.match(explicit_id):
            raise ValueError(f"无效会话 ID: {explicit_id}")
        return explicit_id
    env_id = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "")
    if env_id and CONV_ID_RE.match(env_id):
        return env_id
    raise ValueError("未提供会话 ID，且环境变量 ANTIGRAVITY_CONVERSATION_ID 不可用。")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="只读查看 Antigravity 会话上下文与缓存状态")
    parser.add_argument("target", nargs="?", help="可选目标会话或子智能体 ID")
    parser.add_argument("--id", dest="conv_id", help="指定会话 ID")
    parser.add_argument("--all", "--subagents", action="store_true", dest="show_all", help="展开关联子智能体明细")
    parser.add_argument("--json", action="store_true", dest="as_json", help="以 JSON 格式输出")
    args = parser.parse_args(argv)

    try:
        conv_id = _resolve_conv_id(args.conv_id or args.target)
        payload = inspect_conversation(conv_id)
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_report(payload, show_all=args.show_all))
    return 0


if __name__ == "__main__":
    sys.exit(main())
