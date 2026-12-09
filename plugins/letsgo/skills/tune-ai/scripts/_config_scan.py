"""只读扫描 Antigravity 全局规则、插件、MCP 与白名单仓库 AI 规则层。"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any


RULES_FILE_BYTE_CAP = 24000
RULES_BUDGET_TOKENS = 20000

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

SKIP_REPO_DIRS = frozenset({
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    "dist", "build", "target", ".next", ".nuxt", ".turbo", ".cache", "vendor", "Pods", ".gradle",
})
REPO_RULE_FILENAMES = frozenset({"AGENTS.md", "GEMINI.md", "CLAUDE.md", ".cursorrules", ".windsurfrules"})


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


def _read_skill_meta(skill_md: Path, fallback_name: str) -> tuple[str, bool, int]:
    fm = parse_frontmatter(skill_md.read_text(encoding="utf-8", errors="replace"))
    sname = str(fm.get("name") or fallback_name)
    desc = str(fm.get("description") or "")
    explicit_only = fm.get("disable-model-invocation") is True
    desc_bytes = 0 if explicit_only else len(f"{sname} {desc}".encode("utf-8"))
    return sname, explicit_only, desc_bytes


def _scan_standalone_skills(config_dir: Path) -> list[dict[str, Any]]:
    standalone_skills: list[dict[str, Any]] = []
    skills_root = config_dir / "skills"
    if not skills_root.is_dir():
        return standalone_skills
    for skill_dir in sorted(skills_root.iterdir()):
        skill_md = skill_dir / "SKILL.md"
        if not (skill_dir.is_dir() and skill_md.is_file()):
            continue
        sname, explicit_only, desc_bytes = _read_skill_meta(skill_md, skill_dir.name)
        standalone_skills.append({
            "dirName": skill_dir.name,
            "name": sname,
            "explicitOnly": explicit_only,
            "implicitDescBytes": desc_bytes,
            "resolvedPath": str(skill_md.resolve()),
        })
    return standalone_skills


def _scan_global_rules(
    *,
    home: Path,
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
                sname, explicit_only, desc_bytes = _read_skill_meta(skill_md, skill_dir.name)
                skill_paths[sname] = str(skill_md.resolve())
                if explicit_only:
                    explicit_skills.append(sname)
                else:
                    implicit_skills.append(sname)
                    implicit_desc_bytes += desc_bytes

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


def _detect_git_toplevel(path: Path) -> Path | None:
    if not path.is_dir():
        return None
    env = {k: v for k, v in os.environ.items() if k not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"}}
    res = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False, env=env)
    if res.returncode == 0 and res.stdout.strip():
        return Path(res.stdout.strip()).resolve()
    return None


def _is_blocked_repo_root(path: Path, home: Path) -> bool:
    return path == home or path == Path(path.anchor)


def _resolve_repo_targets(
    raw_groups: list[list[str]] | None,
    *,
    no_repo: bool,
    home: Path,
) -> dict[str, Any]:
    cwd = Path.cwd().resolve()
    current_repo_root = _detect_git_toplevel(cwd)
    targets: list[Path] = []
    seen_targets: set[str] = set()
    rejected: list[dict[str, Any]] = []
    seen_rejected: set[str] = set()
    default_repo_included = False
    non_git_cwd_skipped = False

    def _add_target(p: Path) -> None:
        key = str(p)
        if key not in seen_targets:
            seen_targets.add(key)
            targets.append(p)

    def _add_rejected(p: Path) -> None:
        key = str(p)
        if key not in seen_rejected:
            seen_rejected.add(key)
            rejected.append({
                "path": key,
                "displayPath": _display_path(p, home),
                "exists": False,
                "rejected": True,
                "error": "拒绝将家目录或系统根目录作为仓库扫描",
            })

    if not no_repo:
        if current_repo_root is not None and not _is_blocked_repo_root(current_repo_root, home):
            _add_target(current_repo_root)
            default_repo_included = True
        else:
            non_git_cwd_skipped = True

    if raw_groups is not None:
        for group in raw_groups:
            if not group:
                if current_repo_root is not None and not _is_blocked_repo_root(current_repo_root, home):
                    _add_target(current_repo_root)
                else:
                    non_git_cwd_skipped = True
                continue
            for token in group:
                for part in token.split(","):
                    item = part.strip()
                    if not item:
                        continue
                    resolved = Path(item).expanduser().resolve()
                    if _is_blocked_repo_root(resolved, home):
                        _add_rejected(resolved)
                        continue
                    if resolved.is_dir():
                        git_root = _detect_git_toplevel(resolved)
                        if git_root is not None and not _is_blocked_repo_root(git_root, home):
                            resolved = git_root
                    _add_target(resolved)

    return {
        "includeRepos": bool(targets or rejected),
        "repoPaths": targets,
        "rejectedRepos": rejected,
        "defaultRepoIncluded": default_repo_included,
        "currentRepoRoot": str(current_repo_root) if current_repo_root else None,
        "nonGitCwdSkipped": non_git_cwd_skipped,
        "noRepoFlag": no_repo,
    }


def _is_repo_ai_whitelist_file(rel_parts: tuple[str, ...]) -> str | None:
    name = rel_parts[-1]
    if name in REPO_RULE_FILENAMES:
        return "rule_doc"
    if len(rel_parts) >= 3 and rel_parts[0] == "docs" and rel_parts[1] == "agents" and name.endswith(".md"):
        return "agent_doc"
    if rel_parts[0] in {".agents", ".agent", "_agents", "_agent"} and len(rel_parts) >= 2:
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
                    dup_headings = [h["title"] for h in info.get("headings", []) if h["title"].strip().lower() in global_headings]
                    doc_entry = {
                        "bytes": info["bytes"], "lines": info["lines"], "estTokens": info["estTokens"],
                        "over24kbCap": info["over24kbCap"], "inlineIncludeCount": info["inlineIncludeCount"],
                        "brokenLinks": info["brokenLinks"], "duplicateGlobalHeadings": dup_headings,
                    }
                else:
                    doc_entry = {
                        "bytes": fpath.stat().st_size, "lines": 0, "estTokens": 0,
                        "over24kbCap": False, "inlineIncludeCount": 0, "brokenLinks": [], "duplicateGlobalHeadings": [],
                    }
                total_bytes += doc_entry["bytes"]
                total_tokens += doc_entry["estTokens"]
                ai_files.append({"relPath": rel_str, "kind": kind, **doc_entry})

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
