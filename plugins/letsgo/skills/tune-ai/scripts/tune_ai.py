#!/usr/bin/env python3
"""只读扫描 Antigravity 客户端配置、近期会话遥测与可选仓库 AI 规则层，输出调优诊断数据。"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


RULES_FILE_BYTE_CAP = 24000
RULES_BUDGET_TOKENS = 20000
STORAGE_BLOAT_THRESHOLD_BYTES = 5 * 1024 * 1024 * 1024  # 5 GiB
DEFAULT_WINDOW_DAYS = 30
MIN_WINDOW_SESSIONS = 20
FALLBACK_LATEST_SESSIONS = 50
MAX_DETAILED_SESSIONS = 300
LOW_USAGE_THRESHOLD = 2
STALE_DAYS_THRESHOLD = 90

OFFICIAL_SUBAGENTS = frozenset({"self", "research", "browser", "image-generator"})
SECRET_KEY_RE = re.compile(r"(?i)(?:key|token|secret|pass|pwd|auth|cookie|credential|bearer)")
ENV_REF_RE = re.compile(r"^\$\{?[A-Za-z_][A-Za-z0-9_]*\}?$")
SHELL_ASSIGN_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*$")
INLINE_INCLUDE_RE = re.compile(r"@\[([^\]]*)\]\(([^)]+)\)")
PLAIN_POINTER_RE = re.compile(r"~/(?:\.agents|\.gemini)/[^\s)\]`\"'>]+")
MD_HEADING_RE = re.compile(r"^(#{1,2})\s+(.+?)\s*$")
MD_LINK_RE = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
INLINE_CODE_RE = re.compile(r"(`+)(?!`)(.*?)(?<!`)\1(?!`)")
PRIVATE_IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
PRIVATE_HINT_RE = re.compile(r"(?i)(?:\bssh\b|\bvps\b|\bnas\b|openwrt|clash|sing-box|住宅\s*ip|私人|主机|域名|obsidian|默认产出)")
SLASH_CMD_RE = re.compile(r"(?<![A-Za-z0-9_/-])/([a-zA-Z0-9_-]+(?::[a-zA-Z0-9_-]+)?)")
SKILL_TAG_PATH_RE = re.compile(r"The path to the skill file is:\s*\n([^\n<]+)</SKILL>")
SKILL_MD_PATH_RE = re.compile(r"([^\s\"'<>]+/SKILL\.md)")
SUBAGENT_ID_RE = re.compile(r'"conversationId"\s*:\s*"([a-zA-Z0-9_-]+)"')

SKIP_REPO_DIRS = frozenset({
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    "dist", "build", "target", ".next", ".nuxt", ".turbo", ".cache", "vendor", "Pods", ".gradle",
})
REPO_RULE_FILENAMES = frozenset({"AGENTS.md", "GEMINI.md", "CLAUDE.md", ".cursorrules", ".windsurfrules"})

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


def _read_varint(buf: bytes, offset: int) -> tuple[int, int]:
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


def _decode_fields(data: bytes | bytearray | memoryview | None) -> dict[int, list[Any]]:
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
            raise ValueError(f"Unsupported wire type: {wire}")
        result.setdefault(num, []).append(val)
    return result


def _pb_first(fields_map: dict[int, list[Any]], num: int, default: Any = None) -> Any:
    values = fields_map.get(num)
    return values[0] if values else default


def _pb_nested(fields_map: dict[int, list[Any]], num: int) -> dict[int, list[Any]]:
    raw = _pb_first(fields_map, num)
    return _decode_fields(raw) if isinstance(raw, (bytes, bytearray, memoryview)) else {}


def _pb_str(fields_map: dict[int, list[Any]], num: int) -> str:
    raw = _pb_first(fields_map, num)
    if isinstance(raw, (bytes, bytearray, memoryview)):
        return bytes(raw).decode("utf-8", errors="replace")
    return ""


def _decode_generation(blob: bytes) -> dict[str, Any]:
    gen = _decode_fields(blob)
    chat = _pb_nested(gen, 1)
    usage = _pb_nested(chat, 4)
    start = _pb_nested(chat, 9)
    ctx = _pb_nested(start, 10)
    breakdown = _pb_nested(ctx, 3)

    model_enum = _pb_first(chat, 3, 0) or 0
    model_name = _pb_str(chat, 21) or _pb_str(chat, 19) or KNOWN_MODEL_ENUMS.get(model_enum, "")

    has_usage = 2 in usage or 5 in usage
    input_tokens = int(_pb_first(usage, 2, 0) or 0)
    output_tokens = int(_pb_first(usage, 3, 0) or 0)
    cache_read_tokens = int(_pb_first(usage, 5, 0) or 0)
    provider_input = (input_tokens + cache_read_tokens) if has_usage else None

    max_tokens = int(_pb_first(ctx, 4, 0) or 0)
    used_tokens = int(_pb_first(ctx, 1, 0) or 0)
    categories: dict[str, int] = {}
    if max_tokens > 0:
        for grp_raw in breakdown.get(1, []):
            grp = _decode_fields(grp_raw)
            label = _pb_str(grp, 1)
            tokens = int(_pb_first(grp, 4, 0) or 0)
            if label and tokens > 0:
                categories[label] = categories.get(label, 0) + tokens

    return {
        "modelName": model_name,
        "inputTokens": input_tokens,
        "outputTokens": output_tokens,
        "cacheReadTokens": cache_read_tokens,
        "providerInputTokens": provider_input,
        "usedTokens": used_tokens,
        "maxTokens": max_tokens,
        "categories": categories,
    }


def _estimate_tokens(text: str) -> int:
    if not text:
        return 0
    ascii_chars = sum(1 for ch in text if ord(ch) < 128)
    non_ascii = len(text) - ascii_chars
    return max(1, round(ascii_chars * 0.25 + non_ascii * 0.75))


def _display_path(path: Path, home: Path) -> str:
    try:
        rel = path.resolve().relative_to(home.resolve())
        return "~" if str(rel) == "." else f"~/{rel.as_posix()}"
    except ValueError:
        return str(path)


def _safe_read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _parse_arg_str(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    stripped = raw.strip()
    if stripped.startswith('"'):
        try:
            val = json.loads(stripped)
            return str(val)
        except json.JSONDecodeError:
            pass
    return stripped


def _strip_quotes(val: str) -> str:
    val = val.strip()
    if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
        if val[0] == '"':
            try:
                return str(json.loads(val))
            except json.JSONDecodeError:
                return val[1:-1]
        return val[1:-1].replace("''", "'")
    return val


def parse_frontmatter(text: str) -> dict[str, Any]:
    """容错解析 SKILL.md 顶部 YAML frontmatter 的常用字段。"""
    normalized = text.replace("\r\n", "\n")
    match = re.match(r"^---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", normalized, re.S)
    if not match:
        return {}
    lines = match.group(1).split("\n")
    result: dict[str, Any] = {}
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or line.startswith((" ", "\t")):
            idx += 1
            continue
        if ":" not in line:
            idx += 1
            continue
        key, raw_val = line.split(":", 1)
        key = key.strip().strip('"').strip("'")
        raw_val = raw_val.strip()
        idx += 1
        if raw_val.startswith((">", "|")):
            block: list[str] = []
            while idx < len(lines):
                nxt = lines[idx]
                if nxt.strip() == "":
                    block.append("")
                    idx += 1
                    continue
                if nxt.startswith((" ", "\t")):
                    block.append(nxt.strip())
                    idx += 1
                    continue
                break
            joiner = " " if raw_val.startswith(">") else "\n"
            result[key] = joiner.join(part for part in block if part != "").strip()
        elif raw_val == "true":
            result[key] = True
        elif raw_val == "false":
            result[key] = False
        elif raw_val in ("null", "~", ""):
            result[key] = ""
        else:
            result[key] = _strip_quotes(raw_val)
    return result


def _strip_fenced_blocks(text: str) -> list[tuple[int, str]]:
    """返回非围栏代码块内的 (1-based 行号, 行文本) 列表。"""
    out: list[tuple[int, str]] = []
    fence: str | None = None
    for lineno, line in enumerate(text.replace("\r\n", "\n").splitlines(), start=1):
        stripped = line.lstrip(" ")
        if fence is None:
            if stripped.startswith(("```", "~~~")):
                fence = stripped[:3]
                continue
            out.append((lineno, line))
        elif stripped.startswith(fence):
            fence = None
    return out


def _inspect_markdown_doc(path: Path, *, check_links_from: Path | None = None, check_private: bool = False) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except OSError:
        return {"exists": False, "bytes": 0, "lines": 0, "estTokens": 0}
    text = raw.decode("utf-8", errors="replace")
    non_fenced = _strip_fenced_blocks(text)
    inline_includes: list[dict[str, Any]] = []
    plain_pointers: list[str] = []
    headings: list[dict[str, Any]] = []
    private_hints: list[dict[str, Any]] = []
    broken_links: list[str] = []

    current_heading = ""
    for lineno, line in non_fenced:
        hm = MD_HEADING_RE.match(line)
        if hm:
            current_heading = hm.group(2).strip()
            headings.append({"level": len(hm.group(1)), "title": current_heading})

        cleaned = INLINE_CODE_RE.sub("", line)
        for im in INLINE_INCLUDE_RE.finditer(cleaned):
            inline_includes.append({"line": lineno, "label": im.group(1), "target": im.group(2)})
        line_without_includes = INLINE_INCLUDE_RE.sub("", cleaned)
        for pm in PLAIN_POINTER_RE.finditer(line_without_includes):
            ptr = pm.group(0).rstrip(".,;:。，；：")
            if ptr not in plain_pointers:
                plain_pointers.append(ptr)

        if check_links_from is not None:
            for target in MD_LINK_RE.findall(line_without_includes):
                if "://" in target or target.startswith(("mailto:", "tel:", "~", "#")):
                    continue
                if any(ch in target for ch in ("<", ">", "*", "{", "}")):
                    continue
                resolved = (check_links_from / target).resolve()
                if not resolved.exists() and target not in broken_links:
                    broken_links.append(target)

        if check_private:
            if PRIVATE_IP_RE.search(line):
                private_hints.append({"line": lineno, "category": "ip_address", "heading": current_heading})
            elif PRIVATE_HINT_RE.search(line):
                private_hints.append({"line": lineno, "category": "personal_infra_or_path", "heading": current_heading})

    return {
        "exists": True,
        "bytes": len(raw),
        "lines": len(text.splitlines()),
        "estTokens": _estimate_tokens(text),
        "over24kbCap": len(raw) > RULES_FILE_BYTE_CAP,
        "inlineIncludeCount": len(inline_includes),
        "inlineIncludes": inline_includes,
        "plainPathPointers": plain_pointers,
        "headings": headings,
        "privateFactHints": private_hints,
        "brokenLinks": broken_links,
    }


def _scan_global_rules(
    *,
    home: Path,
    config_dir: Path,
    agents_dir: Path,
    gemini_md_path: Path,
    letsgo_plugin_mtime: float | None,
) -> dict[str, Any]:
    if gemini_md_path.is_file():
        gem_info = _inspect_markdown_doc(gemini_md_path, check_private=True)
    else:
        gem_info = {
            "exists": False, "bytes": 0, "lines": 0, "estTokens": 0,
            "over24kbCap": False, "inlineIncludeCount": 0, "inlineIncludes": [],
            "plainPathPointers": [], "headings": [], "privateFactHints": [], "brokenLinks": [],
        }
    gem_info["path"] = _display_path(gemini_md_path, home)

    rules_dir = agents_dir / "rules"
    agents_rules_files: list[dict[str, Any]] = []
    agents_rules_bytes = 0
    agents_rules_tokens = 0
    if rules_dir.is_dir():
        for md_path in sorted(rules_dir.rglob("*.md")):
            if not md_path.is_file():
                continue
            try:
                raw = md_path.read_bytes()
            except OSError:
                continue
            text = raw.decode("utf-8", errors="replace")
            toks = _estimate_tokens(text)
            agents_rules_bytes += len(raw)
            agents_rules_tokens += toks
            agents_rules_files.append({
                "relPath": md_path.relative_to(rules_dir).as_posix(),
                "bytes": len(raw),
                "estTokens": toks,
            })

    standalone_skills: list[dict[str, Any]] = []
    skills_root = config_dir / "skills"
    if skills_root.is_dir():
        for skill_dir in sorted(skills_root.iterdir()):
            if not skill_dir.is_dir():
                continue
            skill_md = skill_dir / "SKILL.md"
            if not skill_md.is_file():
                continue
            text = skill_md.read_text(encoding="utf-8", errors="replace")
            fm = parse_frontmatter(text)
            sname = str(fm.get("name") or skill_dir.name)
            desc = str(fm.get("description") or "")
            explicit_only = fm.get("disable-model-invocation") is True
            desc_bytes = 0 if explicit_only else len(f"{sname} {desc}".encode("utf-8"))
            standalone_skills.append({
                "dirName": skill_dir.name,
                "name": sname,
                "explicitOnly": explicit_only,
                "implicitDescBytes": desc_bytes,
                "resolvedPath": str(skill_md.resolve()),
            })

    personal_dir = agents_dir / "letsgo" / "personal"
    personal_index = personal_dir / "index.md"
    personal_mtime: float | None = None
    if personal_dir.is_dir():
        mtimes = [p.stat().st_mtime for p in personal_dir.rglob("*.md") if p.is_file()]
        if mtimes:
            personal_mtime = max(mtimes)

    gemini_export_dir = agents_dir / "letsgo" / "generated" / "gemini"
    inst_file = gemini_export_dir / "GEMINI-INSTRUCTIONS.md"
    zip_file = gemini_export_dir / "letsgo.zip"
    export_exists = inst_file.is_file() and zip_file.is_file()
    export_mtime = min(inst_file.stat().st_mtime, zip_file.stat().st_mtime) if export_exists else None
    export_stale = bool(
        export_exists
        and (
            (personal_mtime is not None and export_mtime is not None and export_mtime < personal_mtime)
            or (letsgo_plugin_mtime is not None and export_mtime is not None and export_mtime < letsgo_plugin_mtime)
        )
    )

    return {
        "geminiMd": gem_info,
        "agentsRules": {
            "dir": _display_path(rules_dir, home),
            "exists": rules_dir.is_dir(),
            "files": agents_rules_files,
            "totalBytes": agents_rules_bytes,
            "estTokens": agents_rules_tokens,
        },
        "standaloneSkills": standalone_skills,
        "personalAndGeminiExport": {
            "personalIndexExists": personal_index.is_file(),
            "personalMtime": personal_mtime,
            "geminiExportExists": export_exists,
            "geminiExportMtime": export_mtime,
            "letsgoPluginMtime": letsgo_plugin_mtime,
            "geminiExportStale": export_stale,
        },
    }


def _check_command_exists(command: str, args: list[str]) -> bool:
    if not command:
        return False
    cmd_expanded = os.path.expanduser(command)
    if "/" in cmd_expanded:
        if not os.path.exists(cmd_expanded):
            return False
    elif shutil.which(cmd_expanded) is None:
        return False

    base = os.path.basename(cmd_expanded)
    if base in {"node", "python", "python3", "sh", "bash", "zsh"}:
        for arg in args:
            if arg.startswith("-"):
                continue
            if "/" in arg or arg.startswith("~"):
                script_path = os.path.expanduser(arg)
                if not os.path.exists(script_path):
                    return False
            break
    return True


def _scan_secret_keys(spec: dict[str, Any], command: str) -> tuple[list[str], list[str], bool]:
    """仅返回疑似硬编码明文凭据的变量键名与过宽权限标志，绝不返回敏感值。"""
    env_keys: list[str] = []
    env_map = spec.get("env")
    if isinstance(env_map, dict):
        for k, v in env_map.items():
            if not isinstance(k, str) or not SECRET_KEY_RE.search(k):
                continue
            val_str = str(v).strip() if v is not None else ""
            if not val_str or ENV_REF_RE.match(val_str) or val_str.lower() in {"true", "false"}:
                continue
            env_keys.append(k)

    wrapper_keys: list[str] = []
    wrapper_broad_perm = False
    if command:
        cmd_path = Path(os.path.expanduser(command))
        if cmd_path.is_file():
            try:
                st = cmd_path.stat()
                mode = stat.S_IMODE(st.st_mode)
                if st.st_size <= 65536:
                    raw = cmd_path.read_bytes()
                    if b"\x00" not in raw:
                        text = raw.decode("utf-8", errors="replace")
                        if text.startswith("#!") or cmd_path.suffix == ".sh":
                            for line in text.splitlines():
                                if line.lstrip().startswith("#"):
                                    continue
                                m = SHELL_ASSIGN_RE.match(line)
                                if not m:
                                    continue
                                var_name, rhs = m.group(1), m.group(2)
                                if not SECRET_KEY_RE.search(var_name):
                                    continue
                                rhs_clean = rhs.strip().strip('"').strip("'")
                                if not rhs_clean or rhs_clean.startswith("$") or "`" in rhs:
                                    continue
                                if var_name not in wrapper_keys:
                                    wrapper_keys.append(var_name)
                is_group_world_writable = bool(mode & 0o022)
                is_secret_readable = bool(wrapper_keys) and bool(mode & 0o044)
                if is_group_world_writable or is_secret_readable:
                    wrapper_broad_perm = True
            except OSError:
                pass
    return env_keys, wrapper_keys, wrapper_broad_perm


def _count_mcp_tools(mcp_cache_dir: Path, candidates: list[str]) -> int:
    if not mcp_cache_dir.is_dir():
        return 0
    seen_dirs: set[Path] = set()
    total = 0
    for name in candidates:
        d = mcp_cache_dir / name
        if d.is_dir() and d not in seen_dirs:
            seen_dirs.add(d)
            total += sum(1 for f in d.iterdir() if f.is_file() and f.suffix == ".json")
    return total


def _parse_hooks_file(path: Path) -> list[dict[str, Any]]:
    data = _safe_read_json(path)
    hooks: list[dict[str, Any]] = []
    for hook_name, cfg in data.items():
        if not isinstance(cfg, dict):
            continue
        enabled = cfg.get("enabled", True) is not False
        events = [k for k in ("SessionStart", "PreToolUse", "PostToolUse", "PreInvocation", "PostInvocation", "Stop") if k in cfg]
        if events or hook_name:
            hooks.append({"name": hook_name, "enabled": enabled, "events": events})
    return hooks


def _scan_plugins(config_dir: Path, app_data_dir: Path, cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], float | None]:
    plugins_root = config_dir / "plugins"
    cfg_plugins = cfg.get("plugins") if isinstance(cfg.get("plugins"), dict) else {}
    sidecars_cfg = cfg.get("sidecars") if isinstance(cfg.get("sidecars"), dict) else {}
    mcp_cache_dir = app_data_dir / "mcp"
    results: list[dict[str, Any]] = []
    letsgo_mtime: float | None = None

    if not plugins_root.is_dir():
        return results, letsgo_mtime

    for pdir in sorted(plugins_root.iterdir()):
        if not pdir.is_dir():
            continue
        dir_name = pdir.name
        manifest_path = next(
            (
                cand for cand in (
                    pdir / "plugin.json",
                    pdir / ".antigravity-plugin" / "plugin.json",
                    pdir / ".claude-plugin" / "plugin.json",
                    pdir / ".gemini-plugin" / "plugin.json",
                ) if cand.is_file()
            ),
            None,
        )
        manifest = _safe_read_json(manifest_path) if manifest_path else {}
        if dir_name == "letsgo" and manifest_path:
            letsgo_mtime = manifest_path.stat().st_mtime

        plugin_entry = cfg_plugins.get(dir_name)
        if isinstance(plugin_entry, dict) and "enabled" in plugin_entry:
            enabled = bool(plugin_entry["enabled"])
        else:
            enabled = not bool(manifest.get("disabled", False))

        source = ""
        if isinstance(plugin_entry, dict) and isinstance(plugin_entry.get("installedFrom"), dict):
            source = str(plugin_entry["installedFrom"].get("marketplace") or "")

        implicit_skills: list[str] = []
        explicit_skills: list[str] = []
        implicit_desc_bytes = 0
        skill_paths: dict[str, str] = {}
        skills_dir = pdir / "skills"
        if skills_dir.is_dir():
            for skill_dir in sorted(skills_dir.iterdir()):
                if not skill_dir.is_dir():
                    continue
                skill_md = skill_dir / "SKILL.md"
                if not skill_md.is_file():
                    continue
                text = skill_md.read_text(encoding="utf-8", errors="replace")
                fm = parse_frontmatter(text)
                sname = str(fm.get("name") or skill_dir.name)
                desc = str(fm.get("description") or "")
                skill_paths[sname] = str(skill_md.resolve())
                if fm.get("disable-model-invocation") is True:
                    explicit_skills.append(sname)
                else:
                    implicit_skills.append(sname)
                    implicit_desc_bytes += len(f"{sname} {desc}".encode("utf-8"))

        rules_files: list[str] = []
        rules_bytes = 0
        rules_tokens = 0
        rules_dir = pdir / "rules"
        if rules_dir.is_dir():
            for rpath in sorted(rules_dir.rglob("*.md")):
                if rpath.is_file():
                    raw = rpath.read_bytes()
                    rules_files.append(rpath.relative_to(pdir).as_posix())
                    rules_bytes += len(raw)
                    rules_tokens += _estimate_tokens(raw.decode("utf-8", errors="replace"))

        hooks: list[dict[str, Any]] = []
        for hcand in (pdir / "hooks.json", pdir / "hooks" / "hooks.json"):
            if hcand.is_file():
                hooks.extend(_parse_hooks_file(hcand))

        agents: list[str] = []
        agents_dir = pdir / "agents"
        if agents_dir.is_dir():
            agents = sorted(a.relative_to(agents_dir).as_posix() for a in agents_dir.rglob("*.md") if a.is_file())

        mcp_cfg = _safe_read_json(pdir / "mcp_config.json")
        mcp_servers_map = mcp_cfg.get("mcpServers") if isinstance(mcp_cfg.get("mcpServers"), dict) else {}
        mcp_servers_info: list[dict[str, Any]] = []
        tool_cache_candidates: list[str] = []
        broken_mcp = False
        for srv_name, spec in mcp_servers_map.items():
            if not isinstance(spec, dict):
                continue
            url = str(spec.get("url") or spec.get("serverUrl") or "")
            cmd = str(spec.get("command") or "")
            args = [str(a) for a in (spec.get("args") or [])]
            bin_ok = True if url else _check_command_exists(cmd, args)
            if not bin_ok:
                broken_mcp = True
            env_keys, wrapper_keys, wrapper_broad = _scan_secret_keys(spec, cmd if not url else "")
            tool_cache_candidates.extend([f"{dir_name}_{srv_name}", srv_name])
            mcp_servers_info.append({
                "name": srv_name,
                "transport": "http" if url else "stdio",
                "binaryExists": bin_ok,
                "plaintextSecretEnvKeys": env_keys,
                "wrapperSecretKeys": wrapper_keys,
                "wrapperBroadPerm": wrapper_broad,
            })
        mcp_tool_count = _count_mcp_tools(mcp_cache_dir, tool_cache_candidates)

        sidecars = sorted(k for k in sidecars_cfg if k == dir_name or k.startswith(f"{dir_name}/"))
        active_hooks = [h for h in hooks if h.get("enabled", True)]

        has_resident_load = bool(
            enabled and (
                len(implicit_skills) > 0
                or rules_bytes > 0
                or mcp_tool_count > 0
                or len(mcp_servers_info) > 0
                or len(active_hooks) > 0
            )
        )
        total_skills = len(implicit_skills) + len(explicit_skills)
        is_pure_explicit = bool(enabled and not has_resident_load and total_skills > 0)
        has_opaque_runtime = bool(enabled and (len(active_hooks) > 0 or len(sidecars) > 0))
        is_core_exempt = (dir_name == "letsgo")

        results.append({
            "dirName": dir_name,
            "name": str(manifest.get("name") or dir_name),
            "version": str(manifest.get("version") or ""),
            "enabled": enabled,
            "source": source,
            "totalSkills": total_skills,
            "implicitSkills": implicit_skills,
            "explicitSkills": explicit_skills,
            "implicitDescBytes": implicit_desc_bytes,
            "rulesFiles": rules_files,
            "rulesBytes": rules_bytes,
            "rulesEstTokens": rules_tokens,
            "hooks": hooks,
            "agents": agents,
            "mcpServers": mcp_servers_info,
            "mcpToolCount": mcp_tool_count,
            "hasBrokenMcp": broken_mcp,
            "sidecars": sidecars,
            "hasResidentLoad": has_resident_load,
            "isPureExplicitZeroLoad": is_pure_explicit,
            "hasOpaqueRuntimeUsage": has_opaque_runtime,
            "isCoreExempt": is_core_exempt,
            "skillPaths": skill_paths,
            "sessionsUsed": 0,
            "skillReadCount": 0,
            "slashInvokeCount": 0,
            "mcpCallCount": 0,
            "lastUsedAt": None,
            "classification": "pending",
        })
    return results, letsgo_mtime


def _scan_global_mcps(config_dir: Path, app_data_dir: Path) -> tuple[list[dict[str, Any]], bool, bool]:
    mcp_path = config_dir / "mcp_config.json"
    broad_perm = False
    writable_perm = False
    if mcp_path.is_file():
        try:
            mode = stat.S_IMODE(mcp_path.stat().st_mode)
            if mode & 0o077:
                broad_perm = True
            if mode & 0o022:
                writable_perm = True
        except OSError:
            pass
    data = _safe_read_json(mcp_path)
    servers = data.get("mcpServers") if isinstance(data.get("mcpServers"), dict) else {}
    mcp_cache_dir = app_data_dir / "mcp"
    results: list[dict[str, Any]] = []
    for srv_name, spec in sorted(servers.items()):
        if not isinstance(spec, dict):
            continue
        enabled = not bool(spec.get("disabled", False))
        url = str(spec.get("url") or spec.get("serverUrl") or "")
        transport = "http" if url else "stdio"
        cmd = str(spec.get("command") or "")
        args = [str(a) for a in (spec.get("args") or [])]
        bin_ok = bool(url.startswith(("http://", "https://"))) if transport == "http" else _check_command_exists(cmd, args)
        env_keys, wrapper_keys, wrapper_broad = _scan_secret_keys(spec, cmd if transport == "stdio" else "")
        tool_count = _count_mcp_tools(mcp_cache_dir, [srv_name])
        safe_cmd = cmd if transport == "stdio" else url.split("?", 1)[0]
        results.append({
            "name": srv_name,
            "enabled": enabled,
            "transport": transport,
            "command": safe_cmd,
            "args": args,
            "binaryExists": bin_ok,
            "toolCount": tool_count,
            "plaintextSecretEnvKeys": env_keys,
            "wrapperSecretKeys": wrapper_keys,
            "wrapperBroadPerm": wrapper_broad,
            "sessionsUsed": 0,
            "callCount": 0,
            "lastUsedAt": None,
            "staleDays": None,
            "classification": "pending",
        })
    return results, broad_perm, writable_perm


def _read_db_session_metrics(db_path: Path, need_tokens_fallback: bool, need_model_fallback: bool) -> dict[str, Any]:
    out: dict[str, Any] = {
        "initialTokens": None,
        "initialCategories": {},
        "compactions": 0,
        "models": [],
        "inputTokens": 0,
        "cacheTokens": 0,
        "maxInvocations": False,
    }
    if not db_path.is_file():
        return out
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    except sqlite3.Error:
        return out
    try:
        conn.execute("PRAGMA query_only=ON")
        first_rows = conn.execute("SELECT data FROM gen_metadata ORDER BY idx ASC LIMIT 2").fetchall()
        for (blob,) in first_rows:
            try:
                dec = _decode_generation(blob)
            except ValueError:
                continue
            if dec["modelName"] and dec["modelName"] not in out["models"]:
                out["models"].append(dec["modelName"])
            tok = dec["providerInputTokens"] or dec["usedTokens"]
            if out["initialTokens"] is None and tok and tok > 0:
                out["initialTokens"] = tok
                out["initialCategories"] = dec["categories"]

        if need_model_fallback:
            last_row = conn.execute("SELECT data FROM gen_metadata ORDER BY idx DESC LIMIT 1").fetchone()
            if last_row:
                try:
                    dec = _decode_generation(last_row[0])
                    if dec["modelName"] and dec["modelName"] not in out["models"]:
                        out["models"].append(dec["modelName"])
                except ValueError:
                    pass

        if need_tokens_fallback:
            cnt = conn.execute("SELECT COUNT(*) FROM gen_metadata").fetchone()[0]
            if cnt <= 100:
                for (blob,) in conn.execute("SELECT data FROM gen_metadata ORDER BY idx"):
                    try:
                        dec = _decode_generation(blob)
                    except ValueError:
                        continue
                    out["inputTokens"] += dec["inputTokens"]
                    out["cacheTokens"] += dec["cacheReadTokens"]

        cols = {r[1] for r in conn.execute("PRAGMA table_info(steps)")}
        if "step_type" in cols:
            has_status = "status" in cols
            has_payload = "step_payload" in cols
            sel = ["idx"]
            if has_status:
                sel.append("status")
            if has_payload:
                sel.append("step_payload")
            for row in conn.execute(f"SELECT {', '.join(sel)} FROM steps WHERE step_type = 23"):
                status = row[sel.index("status")] if has_status else None
                payload = row[sel.index("step_payload")] if has_payload else None
                if payload:
                    try:
                        cp = _pb_nested(_decode_fields(payload), 30)
                        if cp and _pb_str(cp, 5):
                            out["compactions"] += 1
                            continue
                    except ValueError:
                        pass
                if (not has_payload and (not has_status or status in (3, 5))) or (has_status and status == 5):
                    out["compactions"] += 1
    except sqlite3.Error:
        pass
    finally:
        conn.close()
    return out


def _build_skill_lookup(plugins: list[dict[str, Any]], standalone_skills: list[dict[str, Any]], config_dir: Path) -> tuple[dict[str, tuple[str, str]], dict[str, tuple[str, str]], dict[str, str]]:
    """构建 路径->(来源,技能名)、技能名->(来源,规范名) 与 MCPServer->插件dirName 映射。"""
    path_to_skill: dict[str, tuple[str, str]] = {}
    name_to_skill: dict[str, tuple[str, str]] = {}
    mcp_to_plugin: dict[str, str] = {}

    for plg in plugins:
        dname = plg["dirName"]
        for sname, spath in plg["skillPaths"].items():
            path_to_skill[spath] = (dname, sname)
            try:
                rel = Path(spath).relative_to((config_dir / "plugins").resolve()).as_posix()
                path_to_skill[f"plugins/{rel}"] = (dname, sname)
            except ValueError:
                pass
            name_to_skill[sname] = (dname, sname)
            if ":" in sname:
                name_to_skill[sname.split(":", 1)[1]] = (dname, sname)
        for ms in plg["mcpServers"]:
            mcp_to_plugin[f"{dname}_{ms['name']}"] = dname
            mcp_to_plugin.setdefault(ms["name"], dname)

    for st_sk in standalone_skills:
        spath = st_sk["resolvedPath"]
        sname = st_sk["name"]
        path_to_skill[spath] = ("standalone", sname)
        name_to_skill[sname] = ("standalone", sname)
        name_to_skill[st_sk["dirName"]] = ("standalone", sname)

    return path_to_skill, name_to_skill, mcp_to_plugin


def _resolve_workspace_root(file_path_str: str, home: Path, cache: dict[str, str | None]) -> str | None:
    if not file_path_str or file_path_str.startswith(("~", "<")):
        p_raw = os.path.expanduser(file_path_str)
    else:
        p_raw = file_path_str
    if not os.path.isabs(p_raw):
        return None
    p = Path(p_raw)
    try:
        resolved = p.resolve()
    except OSError:
        resolved = p
    for excluded in (home / ".gemini", home / ".agents", Path("/tmp"), Path("/private/tmp"), Path("/var"), Path("/opt"), Path("/usr"), Path("/etc")):
        try:
            resolved.relative_to(excluded.resolve())
            return None
        except ValueError:
            continue

    probe = resolved if resolved.is_dir() else resolved.parent
    probe_str = str(probe)
    if probe_str in cache:
        return cache[probe_str]

    curr = probe
    found: str | None = None
    visited: list[str] = []
    for _ in range(10):
        c_str = str(curr)
        if c_str in cache:
            found = cache[c_str]
            break
        visited.append(c_str)
        if (curr / ".git").exists():
            found = _display_path(curr, home)
            break
        if curr == home or curr.parent == curr:
            break
        curr = curr.parent
    for v in visited:
        cache[v] = found
    return found


def _collect_sessions(data_dirs: list[Path]) -> list[dict[str, Any]]:
    sessions: dict[str, dict[str, Any]] = {}
    for base in data_dirs:
        if not base.is_dir():
            continue
        conv_dir = base / "conversations"
        if conv_dir.is_dir():
            for db in conv_dir.glob("*.db"):
                if not db.is_file():
                    continue
                cid = db.stem
                mtime = db.stat().st_mtime
                cur = sessions.setdefault(cid, {"id": cid, "mtime": mtime, "db": None, "transcript": None})
                if mtime >= cur["mtime"] or cur["db"] is None:
                    cur["db"] = db
                    cur["mtime"] = max(cur["mtime"], mtime)
        brain_dir = base / "brain"
        if brain_dir.is_dir():
            for tr in brain_dir.glob("*/.system_generated/logs/transcript.jsonl"):
                if not tr.is_file():
                    continue
                cid = tr.parents[2].name
                mtime = tr.stat().st_mtime
                cur = sessions.setdefault(cid, {"id": cid, "mtime": mtime, "db": None, "transcript": None})
                if mtime >= cur["mtime"] or cur["transcript"] is None:
                    cur["transcript"] = tr
                    cur["mtime"] = max(cur["mtime"], mtime)
    return sorted(sessions.values(), key=lambda s: s["mtime"], reverse=True)


def _match_skill_from_path(
    raw_path: str,
    home: Path,
    config_dir: Path,
    path_to_skill: dict[str, tuple[str, str]],
) -> tuple[str, str] | None:
    if not raw_path:
        return None
    expanded = os.path.expanduser(raw_path.strip().strip('"').strip("'"))
    if not expanded.endswith("SKILL.md"):
        return None
    if expanded in path_to_skill:
        return path_to_skill[expanded]
    try:
        res = str(Path(expanded).resolve())
        if res in path_to_skill:
            return path_to_skill[res]
    except OSError:
        pass
    cfg_plugins_marker = "/plugins/"
    if str(config_dir) in expanded and cfg_plugins_marker in expanded:
        suffix = expanded.split(cfg_plugins_marker, 1)[1]
        parts = Path(suffix).parts
        if len(parts) >= 4 and parts[1] == "skills":
            return (parts[0], parts[2])
    return None


def _analyze_telemetry(
    *,
    sessions: list[dict[str, Any]],
    now_ts: float,
    days: int,
    home: Path,
    config_dir: Path,
    plugins: list[dict[str, Any]],
    standalone_skills: list[dict[str, Any]],
    global_mcps: list[dict[str, Any]],
) -> dict[str, Any]:
    cutoff = now_ts - days * 86400
    in_window = [s for s in sessions if s["mtime"] >= cutoff]
    widened = False
    if len(in_window) < MIN_WINDOW_SESSIONS and len(sessions) > len(in_window):
        widened = True
        target_sessions = sessions[:FALLBACK_LATEST_SESSIONS]
    else:
        target_sessions = in_window[:MAX_DETAILED_SESSIONS]

    path_to_skill, name_to_skill, mcp_to_plugin = _build_skill_lookup(plugins, standalone_skills, config_dir)
    global_mcp_names = {m["name"] for m in global_mcps}
    ws_cache: dict[str, str | None] = {}

    plugin_sessions: dict[str, set[str]] = defaultdict(set)
    plugin_reads: Counter[str] = Counter()
    plugin_slashes: Counter[str] = Counter()
    plugin_mcp_calls: Counter[str] = Counter()
    plugin_last_used: dict[str, float] = {}

    mcp_sessions: dict[str, set[str]] = defaultdict(set)
    mcp_calls: Counter[str] = Counter()
    mcp_last_used: dict[str, float] = {}

    skill_sessions: dict[tuple[str, str], set[str]] = defaultdict(set)
    skill_calls: Counter[tuple[str, str]] = Counter()
    ws_sessions: dict[str, set[str]] = defaultdict(set)

    initial_tokens_list: list[int] = []
    compaction_total = 0
    compaction_sessions = 0
    session_cache_hits: list[float] = []
    model_sessions: Counter[str] = Counter()
    builtin_subagents: Counter[str] = Counter()
    custom_subagents: Counter[str] = Counter()
    swarm_sessions: set[str] = set()
    swarm_calls = 0
    max_invocations_sessions = 0

    for sess in target_sessions:
        cid = sess["id"]
        mtime = sess["mtime"]
        tr_path: Path | None = sess.get("transcript")
        db_path: Path | None = sess.get("db")
        sess_input = 0
        sess_cache = 0
        sess_models: set[str] = set()
        sess_max_inv = False

        if tr_path and tr_path.is_file():
            try:
                with tr_path.open("r", encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        if (
                            '"PLANNER_RESPONSE"' not in line
                            and '"USER_INPUT"' not in line
                            and '"tool_calls"' not in line
                            and "MAX_INVOCATIONS" not in line
                        ):
                            continue
                        try:
                            entry = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        etype = entry.get("type")
                        if etype == "PLANNER_RESPONSE":
                            inp = int(entry.get("input_tokens") or 0)
                            cac = int(entry.get("cache_read_tokens") or 0)
                            sess_input += inp
                            sess_cache += cac
                            mdl = str(entry.get("model") or "")
                            if mdl:
                                sess_models.add(mdl)
                        elif etype == "USER_INPUT":
                            content = str(entry.get("content") or "")
                            if "MAX_INVOCATIONS" in content:
                                sess_max_inv = True
                            for sm in SKILL_TAG_PATH_RE.finditer(content):
                                matched = _match_skill_from_path(sm.group(1), home, config_dir, path_to_skill)
                                if matched:
                                    src, sname = matched
                                    skill_sessions[(src, sname)].add(cid)
                                    skill_calls[(src, sname)] += 1
                                    if src != "standalone":
                                        plugin_sessions[src].add(cid)
                                        plugin_slashes[src] += 1
                                        plugin_last_used[src] = max(plugin_last_used.get(src, 0.0), mtime)
                            req_part = content.split("</USER_REQUEST>", 1)[0]
                            for cm in SLASH_CMD_RE.finditer(req_part):
                                cmd_tok = cm.group(1)
                                if cmd_tok == "swarm":
                                    swarm_sessions.add(cid)
                                elif cmd_tok in name_to_skill:
                                    src, sname = name_to_skill[cmd_tok]
                                    skill_sessions[(src, sname)].add(cid)
                                    skill_calls[(src, sname)] += 1
                                    if src != "standalone":
                                        plugin_sessions[src].add(cid)
                                        plugin_slashes[src] += 1
                                        plugin_last_used[src] = max(plugin_last_used.get(src, 0.0), mtime)
                        elif etype in ("ERROR_MESSAGE", "GENERIC", "SYSTEM_MESSAGE"):
                            content = str(entry.get("content") or "")
                            if "MAX_INVOCATIONS" in content:
                                sess_max_inv = True

                        for tc in entry.get("tool_calls") or []:
                            tname = str(tc.get("name") or "")
                            args = tc.get("args") or {}
                            if tname == "read_file":
                                fpath = _parse_arg_str(args.get("Path"))
                                matched = _match_skill_from_path(fpath, home, config_dir, path_to_skill)
                                if matched:
                                    src, sname = matched
                                    skill_sessions[(src, sname)].add(cid)
                                    skill_calls[(src, sname)] += 1
                                    if src != "standalone":
                                        plugin_sessions[src].add(cid)
                                        plugin_reads[src] += 1
                                        plugin_last_used[src] = max(plugin_last_used.get(src, 0.0), mtime)
                                else:
                                    ws = _resolve_workspace_root(fpath, home, ws_cache)
                                    if ws:
                                        ws_sessions[ws].add(cid)
                            elif tname in ("edit_file", "write_file"):
                                fpath = _parse_arg_str(args.get("Path"))
                                ws = _resolve_workspace_root(fpath, home, ws_cache)
                                if ws:
                                    ws_sessions[ws].add(cid)
                            elif tname in ("call_mcp_tool", "list_resources", "read_resource"):
                                srv = _parse_arg_str(args.get("ServerName"))
                                if srv:
                                    if srv in global_mcp_names:
                                        mcp_sessions[srv].add(cid)
                                        mcp_calls[srv] += 1
                                        mcp_last_used[srv] = max(mcp_last_used.get(srv, 0.0), mtime)
                                    if srv in mcp_to_plugin:
                                        pdir_name = mcp_to_plugin[srv]
                                        plugin_sessions[pdir_name].add(cid)
                                        plugin_mcp_calls[pdir_name] += 1
                                        plugin_last_used[pdir_name] = max(plugin_last_used.get(pdir_name, 0.0), mtime)
                            elif tname == "invoke_subagent":
                                stype = _parse_arg_str(args.get("TypeName"))
                                if stype:
                                    if stype in OFFICIAL_SUBAGENTS:
                                        builtin_subagents[stype] += 1
                                    else:
                                        custom_subagents[stype] += 1
                            elif tname == "swarm":
                                swarm_sessions.add(cid)
                                swarm_calls += 1
            except OSError:
                pass

        db_metrics = (
            _read_db_session_metrics(
                db_path,
                need_tokens_fallback=(sess_input + sess_cache == 0),
                need_model_fallback=(not sess_models),
            )
            if db_path
            else {}
        )
        if db_metrics:
            if db_metrics.get("initialTokens"):
                initial_tokens_list.append(int(db_metrics["initialTokens"]))
            comps = int(db_metrics.get("compactions") or 0)
            if comps > 0:
                compaction_total += comps
                compaction_sessions += 1
            for m in db_metrics.get("models") or []:
                sess_models.add(m)
            if sess_input + sess_cache == 0:
                sess_input = int(db_metrics.get("inputTokens") or 0)
                sess_cache = int(db_metrics.get("cacheTokens") or 0)

        for mdl in sess_models:
            model_sessions[mdl] += 1
        if sess_input + sess_cache > 0:
            session_cache_hits.append(sess_cache / (sess_input + sess_cache) * 100.0)
        if sess_max_inv:
            max_invocations_sessions += 1

    # 补充 90 天内活跃时间扫描（仅针对在目标窗口外且在 90 天内的历史会话）
    analyzed_ids = {s["id"] for s in target_sessions}
    stale_cutoff = now_ts - STALE_DAYS_THRESHOLD * 86400
    extra_sessions = [s for s in sessions if s["id"] not in analyzed_ids and s["mtime"] >= stale_cutoff][:200]
    for sess in extra_sessions:
        tr_path = sess.get("transcript")
        if not tr_path or not tr_path.is_file():
            continue
        mtime = sess["mtime"]
        try:
            with tr_path.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if "SKILL.md" not in line and "ServerName" not in line and "/" not in line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    for tc in entry.get("tool_calls") or []:
                        tname = str(tc.get("name") or "")
                        args = tc.get("args") or {}
                        if tname == "read_file":
                            matched = _match_skill_from_path(_parse_arg_str(args.get("Path")), home, config_dir, path_to_skill)
                            if matched and matched[0] != "standalone":
                                pdir_name = matched[0]
                                plugin_last_used[pdir_name] = max(plugin_last_used.get(pdir_name, 0.0), mtime)
                        elif tname in ("call_mcp_tool", "list_resources", "read_resource"):
                            srv = _parse_arg_str(args.get("ServerName"))
                            if srv in global_mcp_names:
                                mcp_last_used[srv] = max(mcp_last_used.get(srv, 0.0), mtime)
                            if srv in mcp_to_plugin:
                                pdir_name = mcp_to_plugin[srv]
                                plugin_last_used[pdir_name] = max(plugin_last_used.get(pdir_name, 0.0), mtime)
        except OSError:
            continue

    for plg in plugins:
        dname = plg["dirName"]
        plg["sessionsUsed"] = len(plugin_sessions.get(dname, set()))
        plg["skillReadCount"] = plugin_reads.get(dname, 0)
        plg["slashInvokeCount"] = plugin_slashes.get(dname, 0)
        plg["mcpCallCount"] = plugin_mcp_calls.get(dname, 0)
        lu = plugin_last_used.get(dname)
        plg["lastUsedAt"] = datetime.fromtimestamp(lu, tz=timezone.utc).isoformat() if lu else None
        plg.pop("skillPaths", None)

    for mcp in global_mcps:
        name = mcp["name"]
        mcp["sessionsUsed"] = len(mcp_sessions.get(name, set()))
        mcp["callCount"] = mcp_calls.get(name, 0)
        lu = mcp_last_used.get(name)
        mcp["lastUsedAt"] = datetime.fromtimestamp(lu, tz=timezone.utc).isoformat() if lu else None

    oldest_all_mtime = sessions[-1]["mtime"] if sessions else None
    history_span_days = round((now_ts - oldest_all_mtime) / 86400, 1) if oldest_all_mtime else 0.0

    # 判定 90 天零使用（仅在本地历史跨度 >= 90 天时标记）
    if history_span_days >= STALE_DAYS_THRESHOLD:
        for plg in plugins:
            if not plg["enabled"]:
                lu = plugin_last_used.get(plg["dirName"])
                if lu is None or (now_ts - lu) > STALE_DAYS_THRESHOLD * 86400:
                    plg["staleDays"] = ">90"
        for mcp in global_mcps:
            if not mcp["enabled"]:
                lu = mcp_last_used.get(mcp["name"])
                if lu is None or (now_ts - lu) > STALE_DAYS_THRESHOLD * 86400:
                    mcp["staleDays"] = ">90"

    sorted_init = sorted(initial_tokens_list)
    median_init = sorted_init[len(sorted_init) // 2] if sorted_init else None
    avg_init = round(sum(sorted_init) / len(sorted_init)) if sorted_init else None
    max_init = max(sorted_init) if sorted_init else None

    top_workspaces = [
        {"path": ws, "sessions": len(sids)}
        for ws, sids in sorted(ws_sessions.items(), key=lambda kv: len(kv[1]), reverse=True)[:8]
    ]
    top_skills = [
        {"plugin": src, "name": sname, "sessions": len(sids), "calls": skill_calls[(src, sname)]}
        for (src, sname), sids in sorted(
            skill_sessions.items(), key=lambda kv: (len(kv[1]), skill_calls[kv[0]]), reverse=True
        )[:12]
    ]
    top_mcps = [
        {"name": name, "sessions": len(sids), "calls": mcp_calls[name]}
        for name, sids in sorted(
            mcp_sessions.items(), key=lambda kv: (len(kv[1]), mcp_calls[kv[0]]), reverse=True
        )[:10]
    ]

    oldest_win = target_sessions[-1]["mtime"] if target_sessions else None
    newest_win = target_sessions[0]["mtime"] if target_sessions else None

    return {
        "effectiveWindow": {
            "requestedDays": days,
            "widenedToLatest": widened,
            "totalSessionsAvailable": len(sessions),
            "sessionsAnalyzed": len(target_sessions),
            "oldestSessionAt": datetime.fromtimestamp(oldest_win, tz=timezone.utc).isoformat() if oldest_win else None,
            "newestSessionAt": datetime.fromtimestamp(newest_win, tz=timezone.utc).isoformat() if newest_win else None,
            "historySpanDays": history_span_days,
        },
        "topWorkspaces": top_workspaces,
        "topSkills": top_skills,
        "topMcpServers": top_mcps,
        "contextStats": {
            "medianInitialTokens": median_init,
            "avgInitialTokens": avg_init,
            "maxInitialTokens": max_init,
            "totalCompactions": compaction_total,
            "compactionSessionCount": compaction_sessions,
            "avgSessionCacheHitPercent": round(sum(session_cache_hits) / len(session_cache_hits), 1) if session_cache_hits else None,
            "modelsSeen": [{"name": m, "sessions": c} for m, c in model_sessions.most_common(6)],
        },
        "subagentStats": {
            "builtinCalls": dict(builtin_subagents),
            "customAgentCalls": dict(custom_subagents),
            "swarmSessions": len(swarm_sessions),
            "swarmCalls": swarm_calls,
            "maxInvocationsSessions": max_invocations_sessions,
        },
    }


def _classify_items(plugins: list[dict[str, Any]], global_mcps: list[dict[str, Any]]) -> None:
    for plg in plugins:
        if plg["isCoreExempt"]:
            plg["classification"] = "keep_core"
        elif plg["enabled"]:
            if plg["hasOpaqueRuntimeUsage"]:
                plg["classification"] = "opaque_runtime_review"
            elif plg["isPureExplicitZeroLoad"]:
                plg["classification"] = "zero_load_explicit"
            elif plg["hasResidentLoad"] and plg["sessionsUsed"] <= LOW_USAGE_THRESHOLD:
                plg["classification"] = "downgrade_to_temp"
            else:
                plg["classification"] = "keep_active"
        else:
            if plg["hasBrokenMcp"] or plg.get("staleDays") == ">90":
                plg["classification"] = "cleanup_candidate"
            else:
                plg["classification"] = "healthy_temp_keep"

    for mcp in global_mcps:
        if mcp["enabled"]:
            if not mcp["binaryExists"]:
                mcp["classification"] = "broken_enabled"
            elif mcp["sessionsUsed"] <= LOW_USAGE_THRESHOLD:
                mcp["classification"] = "downgrade_to_temp"
            else:
                mcp["classification"] = "keep_active"
        else:
            if not mcp["binaryExists"] or mcp.get("staleDays") == ">90":
                mcp["classification"] = "cleanup_candidate"
            else:
                mcp["classification"] = "healthy_temp_keep"


def _dir_size_bytes(root: Path) -> int:
    if not root.exists():
        return 0
    total = 0
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                        elif entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def _process_match_token(mcp: dict[str, Any]) -> str:
    if mcp["transport"] != "stdio" or not mcp["command"]:
        return ""
    cmd_expanded = os.path.expanduser(mcp["command"])
    base = os.path.basename(cmd_expanded)
    generic_runners = {"node", "python", "python3", "sh", "bash", "zsh", "npx", "uvx", "uv"}
    if base not in generic_runners:
        return base if len(base) >= 4 else ""
    for arg in mcp.get("args") or []:
        if arg.startswith("-"):
            continue
        token = arg.split("@", 1)[0] if ("@" in arg and not arg.startswith("@")) else arg
        if len(token) >= 6:
            return token
        break
    return ""


def _measure_storage_sizes(app_data_dir: Path, cli_data_dir: Path, session_count: int) -> dict[str, int]:
    """仅在大型真实目录优先使用单遍 du -sk 加速统计，小夹具使用精确字节遍历。"""
    targets = {
        "brainBytes": app_data_dir / "brain",
        "conversationsBytes": app_data_dir / "conversations",
        "pluginDataBytes": app_data_dir / "plugin_data",
        "cliDataBytes": cli_data_dir,
    }
    if session_count >= 25 and shutil.which("du"):
        top_entries = [p for p in app_data_dir.iterdir() if not p.is_symlink()] if app_data_dir.is_dir() else []
        du_paths = [*top_entries]
        if cli_data_dir.exists():
            du_paths.append(cli_data_dir)
        if du_paths:
            try:
                res = subprocess.run(
                    ["du", "-sk", *(str(p) for p in du_paths)],
                    capture_output=True, text=True, timeout=10, check=False,
                )
                if res.returncode == 0 and res.stdout.strip():
                    by_path: dict[str, int] = {}
                    for line in res.stdout.splitlines():
                        parts = line.split("\t", 1)
                        if len(parts) == 2 and parts[0].strip().isdigit():
                            by_path[parts[1].strip()] = int(parts[0].strip()) * 1024
                    if by_path:
                        app_total = sum(by_path.get(str(p), 0) for p in top_entries)
                        return {
                            "totalBytes": app_total,
                            "brainBytes": by_path.get(str(targets["brainBytes"]), 0),
                            "conversationsBytes": by_path.get(str(targets["conversationsBytes"]), 0),
                            "pluginDataBytes": by_path.get(str(targets["pluginDataBytes"]), 0),
                            "cliDataBytes": by_path.get(str(targets["cliDataBytes"]), 0),
                        }
            except (OSError, subprocess.SubprocessError):
                pass

    return {
        "totalBytes": _dir_size_bytes(app_data_dir),
        "brainBytes": _dir_size_bytes(targets["brainBytes"]),
        "conversationsBytes": _dir_size_bytes(targets["conversationsBytes"]),
        "pluginDataBytes": _dir_size_bytes(targets["pluginDataBytes"]),
        "cliDataBytes": _dir_size_bytes(targets["cliDataBytes"]),
    }


def _detect_duplicate_mcp_processes(global_mcps: list[dict[str, Any]], skip: bool) -> tuple[list[dict[str, Any]], bool]:
    if skip:
        return [], True
    stdio_tokens: dict[str, str] = {}
    for m in global_mcps:
        tok = _process_match_token(m)
        if tok:
            stdio_tokens[tok] = m["name"]
    if not stdio_tokens:
        return [], False
    try:
        res = subprocess.run(["ps", "-eo", "pid,args"], capture_output=True, text=True, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError):
        return [], True
    if res.returncode != 0:
        return [], True

    counts: Counter[str] = Counter()
    for line in res.stdout.splitlines()[1:]:
        parts = line.strip().split(None, 1)
        if len(parts) < 2:
            continue
        cmd_line = parts[1]
        for tok, mcp_name in stdio_tokens.items():
            if tok in cmd_line:
                counts[mcp_name] += 1
    dups = [{"name": name, "processCount": cnt} for name, cnt in counts.items() if cnt > 1]
    return dups, False


def _audit_risk_and_health(
    *,
    home: Path,
    cfg: dict[str, Any],
    plugins: list[dict[str, Any]],
    global_mcps: list[dict[str, Any]],
    mcp_broad_perm: bool,
    mcp_writable_perm: bool,
    telemetry: dict[str, Any],
    app_data_dir: Path,
    storage_sizes: dict[str, int],
    repos: list[dict[str, Any]],
    skip_process_check: bool,
) -> dict[str, Any]:
    us = cfg.get("userSettings") if isinstance(cfg.get("userSettings"), dict) else {}
    safe_settings = {
        k: us.get(k)
        for k in (
            "permissionPreset", "autoExecutionPolicy", "enableTerminalSandbox",
            "nonWorkspaceFileAccessPolicy", "remoteControlEnabled",
            "useAiCredits", "orchestratorModel", "orchestratorExecutorModel",
        )
        if k in us
    }
    turbo_flags: list[str] = []
    if str(us.get("permissionPreset", "")).endswith("TURBO"):
        turbo_flags.append("permissionPreset=TURBO")
    if str(us.get("autoExecutionPolicy", "")).endswith("EAGER"):
        turbo_flags.append("autoExecutionPolicy=EAGER")
    if us.get("enableTerminalSandbox") is False:
        turbo_flags.append("enableTerminalSandbox=False")
    if str(us.get("nonWorkspaceFileAccessPolicy", "")).endswith("ALLOW"):
        turbo_flags.append("nonWorkspaceFileAccessPolicy=ALLOW")
    if us.get("remoteControlEnabled") is True:
        turbo_flags.append("remoteControlEnabled=True")

    enabled_hooks = [
        f"{p['dirName']}:{h['name']}"
        for p in plugins
        if p["enabled"]
        for h in p["hooks"]
        if h.get("enabled", True)
    ]
    plaintext_findings = [
        {
            "mcp": m["name"],
            "envKeys": m["plaintextSecretEnvKeys"],
            "wrapperKeys": m["wrapperSecretKeys"],
            "wrapperBroadPerm": m["wrapperBroadPerm"],
        }
        for m in global_mcps
        if m["plaintextSecretEnvKeys"] or m["wrapperSecretKeys"] or m["wrapperBroadPerm"]
    ]
    for p in plugins:
        if not p["enabled"]:
            continue
        for ms in p["mcpServers"]:
            if ms.get("plaintextSecretEnvKeys") or ms.get("wrapperSecretKeys") or ms.get("wrapperBroadPerm"):
                plaintext_findings.append({
                    "mcp": f"{p['dirName']}:{ms['name']}",
                    "envKeys": ms.get("plaintextSecretEnvKeys", []),
                    "wrapperKeys": ms.get("wrapperSecretKeys", []),
                    "wrapperBroadPerm": bool(ms.get("wrapperBroadPerm")),
                })
    broken_enabled = [m["name"] for m in global_mcps if m["classification"] == "broken_enabled"]

    has_global_env_secret = any(m["plaintextSecretEnvKeys"] for m in global_mcps)
    amplifiers: list[str] = []
    if enabled_hooks:
        amplifiers.append(f"启用中的第三方 Hook：{', '.join(enabled_hooks)}")
    if mcp_writable_perm:
        amplifiers.append("mcp_config.json 对同组或其他用户可写")
    elif mcp_broad_perm and has_global_env_secret:
        amplifiers.append("mcp_config.json 含明文凭据键且权限对同组或其他用户可读")
    if plaintext_findings:
        amplifiers.append(f"{len(plaintext_findings)} 个 MCP 存在疑似明文凭据键或过宽脚本权限")

    if amplifiers:
        sec_level = "high_risk"
    elif turbo_flags:
        sec_level = "neutral_info"
    else:
        sec_level = "clean"

    custom_agent_plugins = [
        {"dirName": p["dirName"], "agents": p["agents"]}
        for p in plugins
        if p["enabled"] and p["agents"]
    ]
    custom_agent_repos = [
        {"path": r["displayPath"], "agents": r["customAgents"]}
        for r in repos
        if r.get("exists") and r.get("customAgents")
    ]
    sessions_analyzed = telemetry["effectiveWindow"]["sessionsAnalyzed"]
    swarm_sessions = telemetry["subagentStats"]["swarmSessions"]
    swarm_ratio = round(swarm_sessions / sessions_analyzed * 100, 1) if sessions_analyzed else 0.0
    custom_sub_calls = sum(telemetry["subagentStats"]["customAgentCalls"].values())

    dup_mcps, proc_skipped = _detect_duplicate_mcp_processes(global_mcps, skip=skip_process_check)

    brain_bytes = storage_sizes["brainBytes"]
    conv_bytes = storage_sizes["conversationsBytes"]
    plugin_data_bytes = storage_sizes["pluginDataBytes"]
    app_total = storage_sizes["totalBytes"]
    cli_total = storage_sizes["cliDataBytes"]
    db_count = sum(1 for _ in (app_data_dir / "conversations").glob("*.db")) if (app_data_dir / "conversations").is_dir() else 0
    brain_count = sum(1 for p in (app_data_dir / "brain").iterdir() if p.is_dir()) if (app_data_dir / "brain").is_dir() else 0

    return {
        "userSettings": safe_settings,
        "securityExposure": {
            "level": sec_level,
            "turboComboActive": bool(turbo_flags),
            "turboComboFlags": turbo_flags,
            "riskAmplifiers": amplifiers,
            "mcpConfigWorldOrGroupReadable": mcp_broad_perm,
            "mcpConfigWorldOrGroupWritable": mcp_writable_perm,
            "plaintextSecretFindings": plaintext_findings,
            "brokenEnabledMcps": broken_enabled,
        },
        "quotaAndRiskTriggers": {
            "customAgentPluginsEnabled": custom_agent_plugins,
            "customAgentRepos": custom_agent_repos,
            "customSubagentCallsInHistory": custom_sub_calls,
            "swarmRatioPercent": swarm_ratio,
            "maxInvocationsSessions": telemetry["subagentStats"]["maxInvocationsSessions"],
            "duplicateMcpProcesses": dup_mcps,
            "processCheckSkipped": proc_skipped,
        },
        "storage": {
            "appDataDir": _display_path(app_data_dir, home),
            "totalBytes": app_total,
            "brainBytes": brain_bytes,
            "conversationsBytes": conv_bytes,
            "pluginDataBytes": plugin_data_bytes,
            "cliDataBytes": cli_total,
            "sessionDbCount": db_count,
            "brainDirCount": brain_count,
            "storageBloatThresholdBytes": STORAGE_BLOAT_THRESHOLD_BYTES,
            "storageBloatWarning": app_total > STORAGE_BLOAT_THRESHOLD_BYTES,
        },
    }


def _resolve_repo_targets(raw_groups: list[list[str]] | None) -> tuple[bool, list[Path]]:
    if raw_groups is None:
        return False, []
    candidates: list[Path] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        key = str(p)
        if key not in seen:
            seen.add(key)
            candidates.append(p)

    for group in raw_groups:
        if not group:
            cwd = Path.cwd().resolve()
            res = subprocess.run(["git", "-C", str(cwd), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False)
            root = Path(res.stdout.strip()).resolve() if res.returncode == 0 and res.stdout.strip() else cwd
            _add(root)
            continue
        for token in group:
            for part in token.split(","):
                item = part.strip()
                if not item:
                    continue
                _add(Path(item).expanduser().resolve())
    return True, candidates


def _is_repo_ai_whitelist_file(rel_parts: tuple[str, ...]) -> str | None:
    name = rel_parts[-1]
    if name in REPO_RULE_FILENAMES:
        return "rule_doc"
    if len(rel_parts) >= 3 and rel_parts[0] == "docs" and rel_parts[1] == "agents" and name.endswith(".md"):
        return "agent_doc"
    if rel_parts[0] in {".agents", ".agent"} and len(rel_parts) >= 2:
        sub = rel_parts[1]
        if sub == "rules" and (name.endswith(".md") or name == "rules.json"):
            return "agents_rule"
        if sub == "rules.json" and len(rel_parts) == 2:
            return "agents_rule"
        if sub == "skills" and name == "SKILL.md":
            return "repo_skill"
        if sub in {"skills.json", "plugins.json"} and len(rel_parts) == 2:
            return "repo_config"
        if sub == "hooks.json" and len(rel_parts) == 2:
            return "repo_hook"
        if sub == "agents":
            return "repo_custom_agent"
    return None


def _scan_repos(repo_paths: list[Path], home: Path, global_headings: set[str]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for rpath in repo_paths:
        disp = _display_path(rpath, home)
        if not rpath.is_dir():
            results.append({"path": str(rpath), "displayPath": disp, "exists": False, "error": "仓库路径不存在或不是目录"})
            continue

        ai_files: list[dict[str, Any]] = []
        custom_agents: list[str] = []
        hooks: list[dict[str, Any]] = []
        total_bytes = 0
        total_tokens = 0

        for dirpath, dirnames, filenames in os.walk(rpath):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_REPO_DIRS)
            cur = Path(dirpath)
            for fname in sorted(filenames):
                fpath = cur / fname
                if fpath.is_symlink() or not fpath.is_file():
                    continue
                rel_parts = fpath.relative_to(rpath).parts
                kind = _is_repo_ai_whitelist_file(rel_parts)
                if kind is None:
                    continue
                rel_str = fpath.relative_to(rpath).as_posix()
                if kind == "repo_custom_agent":
                    custom_agents.append(rel_str)
                if kind == "repo_hook":
                    hooks.extend(_parse_hooks_file(fpath))
                if fpath.suffix == ".md" or fname in {".cursorrules", ".windsurfrules"}:
                    info = _inspect_markdown_doc(fpath, check_links_from=fpath.parent)
                    dup_headings = [
                        h["title"] for h in info.get("headings", [])
                        if h["title"].strip().lower() in global_headings
                    ]
                    total_bytes += info["bytes"]
                    total_tokens += info["estTokens"]
                    ai_files.append({
                        "relPath": rel_str,
                        "kind": kind,
                        "bytes": info["bytes"],
                        "lines": info["lines"],
                        "estTokens": info["estTokens"],
                        "over24kbCap": info["over24kbCap"],
                        "inlineIncludeCount": info["inlineIncludeCount"],
                        "brokenLinks": info["brokenLinks"],
                        "duplicateGlobalHeadings": dup_headings,
                    })
                else:
                    size = fpath.stat().st_size
                    total_bytes += size
                    ai_files.append({
                        "relPath": rel_str,
                        "kind": kind,
                        "bytes": size,
                        "lines": 0,
                        "estTokens": 0,
                        "over24kbCap": False,
                        "inlineIncludeCount": 0,
                        "brokenLinks": [],
                        "duplicateGlobalHeadings": [],
                    })

        results.append({
            "path": str(rpath),
            "displayPath": disp,
            "exists": True,
            "totalAiBytes": total_bytes,
            "totalAiEstTokens": total_tokens,
            "over20kBudget": total_tokens > RULES_BUDGET_TOKENS,
            "files": ai_files,
            "customAgents": custom_agents,
            "hooks": hooks,
        })
    return results


def _build_recommendations(
    *,
    plugins: list[dict[str, Any]],
    global_mcps: list[dict[str, Any]],
    global_rules: dict[str, Any],
    risk_health: dict[str, Any],
    repos: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    p0: list[dict[str, Any]] = []
    p1: list[dict[str, Any]] = []
    p2: list[dict[str, Any]] = []
    keep: list[dict[str, Any]] = []

    sec = risk_health["securityExposure"]
    quota = risk_health["quotaAndRiskTriggers"]

    for plg in quota["customAgentPluginsEnabled"]:
        p0.append({
            "kind": "plugin_custom_agents",
            "target": plg["dirName"],
            "summary": f"已启用插件 `{plg['dirName']}` 含自定义 agents（{len(plg['agents'])} 个），严禁委派以免触发 4× 配额扣费。",
        })
    for r in quota["customAgentRepos"]:
        p0.append({
            "kind": "repo_custom_agents",
            "target": r["path"],
            "summary": f"仓库 `{r['path']}` 含自定义 agents（{len(r['agents'])} 个），存在 4× 扣费风险。",
        })
    if quota["customSubagentCallsInHistory"] > 0:
        p0.append({
            "kind": "custom_subagent_history",
            "target": "transcripts",
            "summary": f"历史窗口发现 {quota['customSubagentCallsInHistory']} 次非内置子智能体调用（4× 扣费风险）。",
        })
    if sec["level"] == "high_risk":
        p0.append({
            "kind": "security_exposure_upgraded",
            "target": "config",
            "summary": "高权限提速配置叠加风险放大器：" + "；".join(sec["riskAmplifiers"]),
        })
    elif sec["turboComboActive"]:
        p0.append({
            "kind": "turbo_combo_notice",
            "level": "neutral_info",
            "target": "userSettings",
            "summary": "已知提速配置组合敞口（中性提示，不默认改动）：" + ", ".join(sec["turboComboFlags"]),
        })
    for finding in sec["plaintextSecretFindings"]:
        keys = finding["envKeys"] + finding["wrapperKeys"]
        parts = []
        if keys:
            parts.append(f"疑似明文凭据键 {keys}")
        if finding["wrapperBroadPerm"]:
            parts.append("脚本权限过宽（建议 chmod 700）")
        p0.append({
            "kind": "mcp_secret_or_perm",
            "target": finding["mcp"],
            "summary": f"MCP `{finding['mcp']}` {' 且 '.join(parts)}。",
        })
    for m in global_mcps:
        if m["classification"] == "broken_enabled":
            p0.append({
                "kind": "broken_enabled_mcp",
                "target": m["name"],
                "summary": f"已启用 MCP `{m['name']}` 指向的可执行路径无效，建议修复或 `agy mcp disable {m['name']}`。",
            })

    for plg in plugins:
        cls = plg["classification"]
        if cls == "downgrade_to_temp":
            p1.append({
                "kind": "plugin_disable",
                "target": plg["dirName"],
                "action": f"agy plugin disable {plg['dirName']}",
                "evidence": f"近窗口使用 {plg['sessionsUsed']} 会话；常驻载荷：隐式技能 {len(plg['implicitSkills'])} 个（{plg['implicitDescBytes']}B）、规则 {plg['rulesBytes']}B、MCP工具 {plg['mcpToolCount']} 个。",
            })
        elif cls in ("keep_core", "keep_active"):
            keep.append({"kind": "plugin", "target": plg["dirName"], "classification": cls, "sessionsUsed": plg["sessionsUsed"]})
        elif cls == "opaque_runtime_review":
            active_hooks_cnt = sum(1 for h in plg["hooks"] if h.get("enabled", True))
            total_hooks_cnt = len(plg["hooks"])
            keep.append({
                "kind": "plugin_opaque_runtime",
                "target": plg["dirName"],
                "classification": cls,
                "note": f"含运行态 Hook({active_hooks_cnt} 启用/{total_hooks_cnt} 定义) / Sidecar({len(plg['sidecars'])})，日志无法观测频次，人工核对去留。",
            })
        elif cls == "zero_load_explicit":
            keep.append({"kind": "plugin_zero_load", "target": plg["dirName"], "classification": cls, "note": "纯显式插件，每轮常驻开销为 0。"})

    for m in global_mcps:
        if m["classification"] == "downgrade_to_temp":
            p1.append({
                "kind": "mcp_disable",
                "target": m["name"],
                "action": f"agy mcp disable {m['name']}",
                "evidence": f"近窗口调用 {m['sessionsUsed']} 会话 / {m['callCount']} 次，暴露工具 {m['toolCount']} 个。",
            })
        elif m["classification"] == "keep_active":
            keep.append({"kind": "mcp", "target": m["name"], "classification": m["classification"], "sessionsUsed": m["sessionsUsed"], "callCount": m["callCount"]})

    gem = global_rules["geminiMd"]
    if gem["exists"] and (gem["bytes"] > 2000 or gem["inlineIncludeCount"] > 0 or gem["over24kbCap"] or gem["privateFactHints"]):
        p2.append({
            "kind": "gemini_md_refactor",
            "target": gem["path"],
            "summary": f"GEMINI.md 占 {gem['bytes']}B（约 {gem['estTokens']} tokens），内联展开 {gem['inlineIncludeCount']} 处，私人事实线索 {len(gem['privateFactHints'])} 处；建议语义精简并将细则下沉至 `~/.agents/rules/`。",
        })
    if global_rules["personalAndGeminiExport"]["geminiExportStale"]:
        p2.append({
            "kind": "gemini_export_stale",
            "target": "~/.agents/letsgo/generated/gemini/",
            "summary": "Gemini 导出包滞后于最新私人资料或插件版本，建议在开发副本执行 `python3 scripts/export_gemini.py`。",
        })
    if risk_health["storage"]["storageBloatWarning"]:
        gb = round(risk_health["storage"]["totalBytes"] / (1024**3), 2)
        p2.append({
            "kind": "storage_bloat",
            "target": risk_health["storage"]["appDataDir"],
            "summary": f"本地会话与脑图目录已占 {gb} GB（超 5 GB 阈值），可执行标准项 `agy conversations compact` 或按需高危项 `agy conversations clean`。",
        })

    for plg in plugins:
        if plg["classification"] == "cleanup_candidate":
            reasons = []
            if plg["hasBrokenMcp"]:
                reasons.append("失效 MCP 命令")
            if plg.get("staleDays") == ">90":
                reasons.append("超 90 天零使用")
            p2.append({
                "kind": "plugin_cleanup_candidate",
                "target": plg["dirName"],
                "summary": f"已禁用插件 `{plg['dirName']}`（{'、'.join(reasons) or '闲置'}），可按需卸载（高危）。",
            })
    for m in global_mcps:
        if m["classification"] == "cleanup_candidate":
            reasons = []
            if not m["binaryExists"]:
                reasons.append("可执行路径无效")
            if m.get("staleDays") == ">90":
                reasons.append("超 90 天零使用")
            p2.append({
                "kind": "mcp_cleanup_candidate",
                "target": m["name"],
                "summary": f"已禁用 MCP `{m['name']}`（{'、'.join(reasons) or '闲置'}），可按需移除（高危）。",
            })

    for r in repos:
        if not r.get("exists"):
            continue
        p2.append({
            "kind": "repo_ai_audit",
            "target": r["displayPath"],
            "summary": f"已扫白名单 AI 文件 {len(r['files'])} 份，合计 {r['totalAiBytes']}B（约 {r['totalAiEstTokens']} tokens）。",
        })

    return {"p0": p0, "p1": p1, "p2": p2, "keep": keep}


def run_scan(argv: list[str] | None = None) -> dict[str, Any]:
    parser = argparse.ArgumentParser(description="只读扫描 Antigravity 客户端配置、遥测与可选仓库 AI 规则层")
    parser.add_argument("--days", type=int, default=DEFAULT_WINDOW_DAYS, help="统计最近 N 天的会话遥测（默认 30）")
    parser.add_argument("--repo", "--repos", nargs="*", action="append", default=None, dest="repo_groups", help="纳入指定仓库 AI 规则层（零参取当前仓）")
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出结构化 JSON")
    parser.add_argument("--home", help="覆盖用户家目录（仅测试或隔离分析用）")
    parser.add_argument("--config-dir", help="覆盖 ~/.gemini/config 目录")
    parser.add_argument("--app-data-dir", help="覆盖 ~/.gemini/antigravity 目录")
    parser.add_argument("--cli-data-dir", help="覆盖 ~/.gemini/antigravity-cli 目录")
    parser.add_argument("--gemini-md", help="覆盖 ~/.gemini/GEMINI.md 路径")
    parser.add_argument("--agents-dir", help="覆盖 ~/.agents 目录")
    parser.add_argument("--now", type=float, default=None, help="覆盖当前时间戳（epoch 秒）")
    parser.add_argument("--skip-process-check", action="store_true", help="跳过 ps 进程检查")
    args = parser.parse_args(argv)

    if args.days < 1:
        raise ValueError("--days 必须 >= 1")

    home = Path(args.home).expanduser().resolve() if args.home else Path.home().resolve()
    config_dir = Path(args.config_dir).expanduser().resolve() if args.config_dir else home / ".gemini" / "config"
    if args.app_data_dir:
        app_data_dir = Path(args.app_data_dir).expanduser().resolve()
    elif not args.home and os.environ.get("ANTIGRAVITY_APP_DATA_DIR"):
        app_data_dir = Path(os.environ["ANTIGRAVITY_APP_DATA_DIR"]).expanduser().resolve()
    else:
        app_data_dir = home / ".gemini" / "antigravity"
    cli_data_dir = Path(args.cli_data_dir).expanduser().resolve() if args.cli_data_dir else home / ".gemini" / "antigravity-cli"
    gemini_md_path = Path(args.gemini_md).expanduser().resolve() if args.gemini_md else home / ".gemini" / "GEMINI.md"
    agents_dir = Path(args.agents_dir).expanduser().resolve() if args.agents_dir else home / ".agents"
    now_ts = args.now if args.now is not None else time.time()

    cfg = _safe_read_json(config_dir / "config.json")
    plugins, letsgo_mtime = _scan_plugins(config_dir, app_data_dir, cfg)
    global_rules = _scan_global_rules(
        home=home, config_dir=config_dir, agents_dir=agents_dir,
        gemini_md_path=gemini_md_path, letsgo_plugin_mtime=letsgo_mtime,
    )
    global_mcps, mcp_broad_perm, mcp_writable_perm = _scan_global_mcps(config_dir, app_data_dir)
    sessions = _collect_sessions([app_data_dir, cli_data_dir])

    storage_box: dict[str, dict[str, int]] = {}

    def _calc_storage() -> None:
        storage_box["sizes"] = _measure_storage_sizes(app_data_dir, cli_data_dir, len(sessions))

    storage_thread = threading.Thread(target=_calc_storage, daemon=True)
    storage_thread.start()

    telemetry = _analyze_telemetry(
        sessions=sessions, now_ts=now_ts, days=args.days, home=home, config_dir=config_dir,
        plugins=plugins, standalone_skills=global_rules["standaloneSkills"], global_mcps=global_mcps,
    )
    _classify_items(plugins, global_mcps)

    include_repos, repo_paths = _resolve_repo_targets(args.repo_groups)
    global_headings = {h["title"].strip().lower() for h in global_rules["geminiMd"].get("headings", [])}
    repos = _scan_repos(repo_paths, home, global_headings) if include_repos else []

    storage_thread.join()
    storage_sizes = storage_box.get("sizes") or _measure_storage_sizes(app_data_dir, cli_data_dir, len(sessions))

    risk_health = _audit_risk_and_health(
        home=home, cfg=cfg, plugins=plugins, global_mcps=global_mcps,
        mcp_broad_perm=mcp_broad_perm, mcp_writable_perm=mcp_writable_perm, telemetry=telemetry,
        app_data_dir=app_data_dir, storage_sizes=storage_sizes,
        repos=repos, skip_process_check=args.skip_process_check,
    )

    enabled_plugins = [p for p in plugins if p["enabled"]]
    enabled_mcps = [m for m in global_mcps if m["enabled"]]
    implicit_plugins = [p for p in enabled_plugins if p["implicitSkills"]]
    plugin_rules_bytes = sum(p["rulesBytes"] for p in enabled_plugins)
    plugin_rules_tokens = sum(p["rulesEstTokens"] for p in enabled_plugins)
    auto_rules_bytes = global_rules["geminiMd"]["bytes"] + plugin_rules_bytes
    auto_rules_tokens = global_rules["geminiMd"]["estTokens"] + plugin_rules_tokens
    standalone_implicit = [s for s in global_rules["standaloneSkills"] if not s["explicitOnly"]]

    resident_load = {
        "implicitPluginsCount": len(implicit_plugins),
        "implicitSkillsCount": sum(len(p["implicitSkills"]) for p in enabled_plugins),
        "implicitSkillDescBytes": sum(p["implicitDescBytes"] for p in enabled_plugins),
        "standaloneImplicitSkillsCount": len(standalone_implicit),
        "standaloneImplicitDescBytes": sum(s["implicitDescBytes"] for s in standalone_implicit),
        "geminiMdBytes": global_rules["geminiMd"]["bytes"],
        "geminiMdEstTokens": global_rules["geminiMd"]["estTokens"],
        "pluginRulesBytes": plugin_rules_bytes,
        "pluginRulesEstTokens": plugin_rules_tokens,
        "autoLoadedRulesBytes": auto_rules_bytes,
        "autoLoadedRulesEstTokens": auto_rules_tokens,
        "rulesBudgetTokens": RULES_BUDGET_TOKENS,
        "rulesBudgetPercent": round(auto_rules_tokens / RULES_BUDGET_TOKENS * 100, 1),
        "onDemandAgentsRulesBytes": global_rules["agentsRules"]["totalBytes"],
        "enabledMcpCount": len(enabled_mcps) + sum(len(p["mcpServers"]) for p in enabled_plugins),
        "enabledMcpToolCount": sum(m["toolCount"] for m in enabled_mcps) + sum(p["mcpToolCount"] for p in enabled_plugins),
        "enabledHooksCount": sum(1 for p in enabled_plugins for h in p["hooks"] if h.get("enabled", True)),
        "customAgentsCount": sum(len(p["agents"]) for p in enabled_plugins),
    }

    for m in global_mcps:
        m.pop("args", None)

    recommendations = _build_recommendations(
        plugins=plugins, global_mcps=global_mcps, global_rules=global_rules,
        risk_health=risk_health, repos=repos,
    )

    return {
        "generatedAt": datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat(),
        "scope": {
            "days": args.days,
            "includeRepos": include_repos,
            "repoPaths": [str(p) for p in repo_paths],
            "home": _display_path(home, home),
            "configDir": _display_path(config_dir, home),
            "appDataDir": _display_path(app_data_dir, home),
        },
        "residentLoad": resident_load,
        "globalRules": global_rules,
        "plugins": plugins,
        "mcpServers": global_mcps,
        "telemetry": telemetry,
        "riskAndHealth": risk_health,
        "repos": repos,
        "recommendations": recommendations,
    }


def _fmt_bytes(num: int) -> str:
    if num >= 1024**3:
        return f"{num / (1024**3):.2f} GB"
    if num >= 1024**2:
        return f"{num / (1024**2):.1f} MB"
    if num >= 1024:
        return f"{num / 1024:.1f} KB"
    return f"{num} B"


def format_report(payload: dict[str, Any]) -> str:
    """格式化紧凑的只读体检概览报告。"""
    rl = payload["residentLoad"]
    tel = payload["telemetry"]
    ew = tel["effectiveWindow"]
    cs = tel["contextStats"]
    st = payload["riskAndHealth"]["storage"]
    recs = payload["recommendations"]

    win_note = f"近 {ew['requestedDays']} 天（自动回溯 {ew['sessionsAnalyzed']} 会话）" if ew["widenedToLatest"] else f"近 {ew['requestedDays']} 天（{ew['sessionsAnalyzed']} 会话）"
    top_ws = ", ".join(f"{w['path']}({w['sessions']})" for w in tel["topWorkspaces"][:3]) or "无"
    top_sk = ", ".join(f"{s['name']}({s['sessions']})" for s in tel["topSkills"][:4]) or "无"
    init_tok = f"{cs['medianInitialTokens'] / 1000:.1f}k" if cs["medianInitialTokens"] else "-"
    hit_pct = f"{cs['avgSessionCacheHitPercent']:.1f}%" if cs["avgSessionCacheHitPercent"] is not None else "-"

    lines = [
        "🩺 Antigravity 客户端只读体检概览",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"1. 常驻载荷：隐式技能 {rl['implicitSkillsCount']} 个（{rl['implicitSkillDescBytes']}B）· 常驻规则 {rl['autoLoadedRulesEstTokens']}/{rl['rulesBudgetTokens']} tokens（{rl['rulesBudgetPercent']}%）· 启用 MCP {rl['enabledMcpCount']} 个（{rl['enabledMcpToolCount']} 工具）· 同步 Hook {rl['enabledHooksCount']} 个",
        f"2. 使用画像：{win_note} · 高频仓库：{top_ws} · 常用技能：{top_sk}",
        f"3. 效率与配额：首轮基线中位 {init_tok} · 累计压缩 {cs['totalCompactions']} 次 · 平均缓存命中 {hit_pct} · 自定义 Agents {rl['customAgentsCount']} 个",
        f"4. 本地存储：{st['appDataDir']} 共 {_fmt_bytes(st['totalBytes'])}（brain {_fmt_bytes(st['brainBytes'])} / conversations {_fmt_bytes(st['conversationsBytes'])}，{st['sessionDbCount']} DB）",
    ]

    for section, title in (("p0", "【P0 风险与敞口】"), ("p1", "【P1 省流提速（推荐转临时能力）】"), ("p2", "【P2 规则按需化与存储】")):
        items = recs[section]
        if items:
            lines.append("")
            lines.append(title)
            for idx, item in enumerate(items, start=1):
                msg = item.get("summary") or f"{item.get('action', '')} — {item.get('evidence', '')}".strip(" —")
                lines.append(f"  {idx}. {msg}")

    if recs["keep"]:
        lines.append("")
        lines.append("【保留项与盲区提示】")
        for item in recs["keep"]:
            desc = item.get("note") or f"使用 {item.get('sessionsUsed', 0)} 会话"
            lines.append(f"  • {item['target']} [{item['classification']}]: {desc}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    try:
        payload = run_scan(argv)
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    if "--json" in (argv if argv is not None else sys.argv[1:]):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_report(payload))
    return 0


if __name__ == "__main__":
    sys.exit(main())
