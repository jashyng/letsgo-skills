#!/usr/bin/env python3
"""Antigravity 本地会话 gen_metadata Protobuf 与模型枚举的共享只读解析模块。"""

from __future__ import annotations

import re
from typing import Any


KNOWN_MODEL_ENUMS: dict[int, str] = {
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

SUBAGENT_ID_RE = re.compile(r'"conversationId"\s*:\s*"([a-zA-Z0-9_-]+)"')


def read_varint(buf: bytes, offset: int) -> tuple[int, int]:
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
        key, offset = read_varint(buf, offset)
        num = key >> 3
        wire = key & 7
        if num == 0:
            raise ValueError("Invalid protobuf field")
        if wire == 0:
            raw_u, offset = read_varint(buf, offset)
            val: Any = raw_u - (1 << 64) if raw_u & (1 << 63) else raw_u
        elif wire in (1, 2, 5):
            if wire == 2:
                size, offset = read_varint(buf, offset)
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
    """Return the first decoded value for field num, or default."""
    values = fields_map.get(num)
    return values[0] if values else default


def pb_nested(fields_map: dict[int, list[Any]], num: int) -> dict[int, list[Any]]:
    """Decode field num as a nested protobuf message when bytes-like."""
    raw = pb_first(fields_map, num)
    return decode_fields(raw) if isinstance(raw, (bytes, bytearray, memoryview)) else {}


def pb_str(fields_map: dict[int, list[Any]], num: int) -> str:
    """Decode field num as UTF-8 text when bytes-like."""
    raw = pb_first(fields_map, num)
    if isinstance(raw, (bytes, bytearray, memoryview)):
        return bytes(raw).decode("utf-8", errors="replace")
    return ""


def decode_step_indices(raw_values: list[Any]) -> list[int]:
    """Decode unpacked or packed varint step indices."""
    indices: list[int] = []
    for item in raw_values:
        if isinstance(item, int):
            indices.append(item)
        elif isinstance(item, (bytes, bytearray, memoryview)):
            buf = bytes(item)
            offset = 0
            while offset < len(buf):
                val, offset = read_varint(buf, offset)
                indices.append(val)
    return indices


def decode_generation(blob: bytes, *, split_system_skills: bool = False) -> dict[str, Any]:
    """Decode one gen_metadata protobuf blob for context_viewer or tune_ai."""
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

    if split_system_skills:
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
            "stepIndices": decode_step_indices(gen.get(2, [])),
            "context": {
                "usedTokens": used_tokens,
                "maxTokens": max_tokens,
                "categories": categories,
            }
            if max_tokens > 0
            else None,
        }

    categories_map: dict[str, int] = {}
    if max_tokens > 0:
        for grp_raw in breakdown.get(1, []):
            grp = decode_fields(grp_raw)
            label = pb_str(grp, 1)
            tokens = int(pb_first(grp, 4, 0) or 0)
            if label and tokens > 0:
                categories_map[label] = categories_map.get(label, 0) + tokens

    return {
        "modelName": model_name,
        "inputTokens": input_tokens,
        "outputTokens": output_tokens,
        "cacheReadTokens": cache_read_tokens,
        "providerInputTokens": provider_input,
        "usedTokens": used_tokens,
        "maxTokens": max_tokens,
        "categories": categories_map,
    }
