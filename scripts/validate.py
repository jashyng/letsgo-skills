#!/usr/bin/env python3
"""Structural validation for the letsgo Antigravity plugin; release.sh refuses to publish when it fails."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

try:
    import changelog_guard
except ImportError:  # pragma: no cover
    from scripts import changelog_guard

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "letsgo"
SKILLS = PLUGIN / "skills"

# 唯一的隐式技能，承载基础规则、共用规则、用户级规则与私人资料流程。
RULES_SKILL = "letsgo"
EXPECTED_SKILLS = {
    RULES_SKILL,
    "stepping-begin",
    "stepping-doit",
    "stepping-finish",
    "take-notes",
    "cad-qto",
    "guide-me",
    "prove-it",
    "try-swarm",
    "git-wrap",
    "context-viewer",
    "script-it",
    "help",
    "tune-ai",
    "work-mode",
}
BASE_ROUTE = "../letsgo/references/language.md"
EXPLICIT_ROUTES = (BASE_ROUTE,)
ADVANCE_ROUTES = (
    BASE_ROUTE,
    "../letsgo/references/advance/core.md",
    "../letsgo/references/advance/kickoff.md",
    "../letsgo/references/orchestration.md",
)
GIT_WRAP_ROUTES = (
    BASE_ROUTE,
    "../letsgo/references/change-safety.md",
)
TRY_SWARM_ROUTES = (
    BASE_ROUTE,
    "../letsgo/references/orchestration.md",
    "../letsgo/references/swarm-ops.md",
)
STEPPING_ROUTES = (
    BASE_ROUTE,
    "../letsgo/references/stepping/workflow.md",
    "../letsgo/references/stepping/instruction-format.md",
)
SCRIPT_IT_ROUTES = (
    BASE_ROUTE,
    "../letsgo/references/output.md",
    "../letsgo/references/file-paths.md",
    "../letsgo/references/change-safety.md",
    "../letsgo/references/personal-context.md",
)
HELP_ROUTES = (
    BASE_ROUTE,
    "../letsgo/SKILL.md",
)
TUNE_AI_ROUTES = (
    BASE_ROUTE,
    "../letsgo/references/temp-capabilities.md",
    "../letsgo/references/change-safety.md",
    "../letsgo/references/file-paths.md",
    "../letsgo/references/personal-context.md",
    "../letsgo/SKILL.md",
)
WORK_MODE_ROUTES = (
    BASE_ROUTE,
    "../letsgo/references/temp-capabilities.md",
    "../letsgo/references/work-modes.md",
    "../letsgo/references/personal-context.md",
    "../letsgo/SKILL.md",
)
SKILL_ROUTE_MAP = {
    RULES_SKILL: (
        "references/language.md",
        "references/temp-capabilities.md",
        "references/orchestration.md",
        "references/swarm-ops.md",
    ),
    "guide-me": ADVANCE_ROUTES,
    "try-swarm": TRY_SWARM_ROUTES,
    "git-wrap": GIT_WRAP_ROUTES,
    "stepping-begin": STEPPING_ROUTES,
    "stepping-doit": STEPPING_ROUTES,
    "stepping-finish": STEPPING_ROUTES,
    "script-it": SCRIPT_IT_ROUTES,
    "help": HELP_ROUTES,
    "tune-ai": TUNE_AI_ROUTES,
    "work-mode": WORK_MODE_ROUTES,
}
# Paths and names that existed before the Antigravity-only consolidation and must not come back.
LEGACY_PATTERNS = (
    re.compile(r"~/\.agents/contexts"),
    re.compile(r"\.agents/datum|\"datum\""),
    re.compile(r"\bletsgo-(?!skills\b)[a-z]+(?:-[a-z]+)*"),
    re.compile(r"tool-parity|routing-contract|common-rules\.md|terminology\.md"),
    re.compile(r"_rules/|skills-codex|letsgo:personal|letsgo:conventions"),
    re.compile(r"letsgo:skill-walk|grill-gate\.md"),
    re.compile(
        r"letsgo:(?:guide|hint-me|handle-it|matt-flow|ui-design|write-an-article)(?![A-Za-z0-9_-])"
        r"|(?<![A-Za-z0-9_-])(?:hint-me|handle-it|matt-flow|ui-design|write-an-article)(?![A-Za-z0-9_-])"
        r"|matt-route\.md|ui-route\.md|product/articles|仅隐式|长程托管|引导式|托管式"
        r"|提示词回顾|后续路线|🎓引导|⌨️需你发送|🙋需你发送"
    ),
)
RETIRED_MULTIHOST_PATHS = (
    "CLAUDE.md",
    ".claude-plugin",
    ".agents",
    "plugins/letsgo/.claude-plugin",
    "plugins/letsgo/.codex-plugin",
    "plugins/letsgo/.antigravity-plugin",
)
# ADR-0017 废除的流程概念，不得重新进入插件包。
RETIRED_TERMS = (
    "任务流程", "流程阶段", "流程环节", "需求类型", "类型分组", "交付方式", "分类行", "技能登记表",
    "验证深度", "验证选定", "开始实施", "实施申请", "开工清障", "目标定位", "需求审议", "方案共定",
    "方案先行", "插件设计原则", "环境画像", "技能包",
)
LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
ANCHOR_LINK = re.compile(r"\]\(([^)\s]+)\)")
ATX_HEADING = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)(?:[ \t]+#+[ \t]*)?$", re.MULTILINE)
HTML_ANCHOR = re.compile(r'<a\s+(?:id|name)=["\']([^"\']+)["\']', re.I)
INLINE_CODE = re.compile(r"(`+)(?!`)(.*?)(?<!`)\1(?!`)")
REQUIRED_REPO_DOCS = ("README.md", "AGENTS.md", "GLOSSARY.md", "CHANGELOG.md")
SKILL_DOC_FILES = ("README.md", "docs/authoring.md", "docs/compatibility.md", "GLOSSARY.md")
TOTAL_SKILL_COUNT_RE = re.compile(r"(?:只含|共)\s*(\d+)\s*个技能")
EXPLICIT_SKILL_COUNT_RE = re.compile(
    r"(?:(?:其余|不导出)\s*(\d+)\s*个(?:显式(?:子)?)?技能|显式技能[（(]共\s*(\d+)\s*个)"
)
DUPLICATE_ENUM_RE = re.compile(r"^KNOWN_MODEL_ENUMS\s*(?::[^=]+)?=", re.MULTILINE)
DUPLICATE_VARINT_RE = re.compile(r"^def\s+_?read_varint\s*\(", re.MULTILINE)
SKILL_MD_MAX_BYTES = 8192
REFERENCE_MD_MAX_BYTES = 12288
RESIDENT_RULE_REL = "rules/AGENTS.md"
RESIDENT_RULE_MAX_BYTES = 4096
FRONTMATTER_START = re.compile(r"^\ufeff?---[ \t]*(?:\r?\n|$)")
PLUGIN_PY_MAX_LINES = 800
BUDGET_WARN_RATIO = 0.92
SKILL_MENTION_PATTERNS = tuple(
    (skill, re.compile(rf"(?<![A-Za-z0-9_:-]){re.escape(skill)}(?![A-Za-z0-9_:-])"))
    for skill in sorted(EXPECTED_SKILLS)
)
ANTIGRAVITY_FIELDS = {
    "name", "displayName", "description", "version", "author",
    "homepage", "repository", "logo", "suggestedPrompts", "disabled",
}
BARE_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


def load_json(path: Path, errors: list[str]) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"invalid JSON {path}: {exc}")
        return {}


def _parse_double_quoted(raw: str, lineno: int) -> tuple[str, int]:
    idx = 1
    while idx < len(raw):
        ch = raw[idx]
        if ch == "\\":
            if idx + 1 >= len(raw):
                raise ValueError(f"line {lineno}: unterminated escape in double-quoted string")
            idx += 2
            continue
        if ch == '"':
            literal = raw[: idx + 1]
            try:
                value = json.loads(literal)
            except json.JSONDecodeError as exc:
                raise ValueError(f"line {lineno}: invalid double-quoted string: {exc}") from exc
            return value, idx
        idx += 1
    raise ValueError(f"line {lineno}: unterminated double-quoted string")


def _parse_single_quoted(raw: str, lineno: int) -> tuple[str, int]:
    chars: list[str] = []
    idx = 1
    while idx < len(raw):
        ch = raw[idx]
        if ch == "'":
            if idx + 1 < len(raw) and raw[idx + 1] == "'":
                chars.append("'")
                idx += 2
                continue
            return "".join(chars), idx
        chars.append(ch)
        idx += 1
    raise ValueError(f"line {lineno}: unterminated single-quoted string")


def _check_trailing_comment(trailing: str, lineno: int) -> None:
    if trailing.strip(" \t") == "":
        return
    if re.match(r"^[ \t]+#", trailing):
        return
    raise ValueError(f"line {lineno}: unexpected trailing characters after quoted string")


def _split_key_value(content: str, lineno: int) -> tuple[str, str]:
    if content[0] in ('"', "'"):
        parser = _parse_double_quoted if content[0] == '"' else _parse_single_quoted
        key, end_idx = parser(content, lineno)
        rest = content[end_idx + 1 :].lstrip(" \t")
        if not rest.startswith(":") or (len(rest) > 1 and rest[1] not in (" ", "\t")):
            raise ValueError(f"line {lineno}: expected ':' after quoted key")
        return key, rest[1:].lstrip(" \t")

    colon_idx = -1
    for idx, ch in enumerate(content):
        if ch == "#" and idx > 0 and content[idx - 1] in (" ", "\t"):
            break
        if ch == ":" and (idx + 1 == len(content) or content[idx + 1] in (" ", "\t")):
            colon_idx = idx
            break
    if colon_idx <= 0:
        raise ValueError(f"line {lineno}: expected 'key: value' mapping entry")
    key = content[:colon_idx].rstrip(" \t")
    raw_val = content[colon_idx + 1 :].lstrip(" \t")
    return key, raw_val


def _parse_block_scalar(lines: list[str], start_idx: int, key_indent: int, header: str) -> tuple[str, int]:
    match = re.match(r"^([|>])(-?)(?:[ \t]+(?:#.*)?)?$", header)
    if not match:
        raise ValueError(f"line {start_idx}: invalid block scalar header {header!r}")
    style, chomp = match.group(1), match.group(2)

    block_indent: int | None = None
    raw_lines: list[str] = []
    idx = start_idx

    while idx < len(lines):
        line = lines[idx]
        if line.strip(" \t") == "":
            if "\t" in (line if block_indent is None else line[:block_indent]):
                raise ValueError(f"line {idx + 1}: tab indentation is not allowed")
            if block_indent is not None and len(line) > block_indent:
                raw_lines.append(line[block_indent:])
            else:
                raw_lines.append("")
            idx += 1
            continue

        leading = line[: len(line) - len(line.lstrip(" \t"))]
        indent = len(leading)
        if block_indent is None:
            if "\t" in leading:
                raise ValueError(f"line {idx + 1}: tab indentation is not allowed")
            if indent <= key_indent:
                break
            block_indent = indent
        else:
            if indent < block_indent:
                if "\t" in leading:
                    raise ValueError(f"line {idx + 1}: tab indentation is not allowed")
                if indent <= key_indent:
                    break
                raise ValueError(f"line {idx + 1}: misaligned indentation inside block scalar")
            if "\t" in line[:block_indent]:
                raise ValueError(f"line {idx + 1}: tab indentation is not allowed")

        raw_lines.append(line[block_indent:])
        idx += 1

    while raw_lines and raw_lines[-1] == "":
        raw_lines.pop()
    if not raw_lines:
        return "", idx

    if style == "|":
        body = "\n".join(raw_lines)
    else:
        parts: list[str] = []
        for pos, rline in enumerate(raw_lines):
            if rline == "":
                parts.append("\n")
                continue
            parts.append(rline)
            if pos + 1 < len(raw_lines):
                nxt = raw_lines[pos + 1]
                if nxt == "":
                    if rline.startswith(" "):
                        parts.append("\n")
                elif rline.startswith(" ") or nxt.startswith(" "):
                    parts.append("\n")
                else:
                    parts.append(" ")
        body = "".join(parts)

    return (body if chomp == "-" else body + "\n"), idx


def _parse_inline_scalar(raw_val: str, lineno: int) -> object:
    if raw_val.startswith('"'):
        value, end_idx = _parse_double_quoted(raw_val, lineno)
        _check_trailing_comment(raw_val[end_idx + 1 :], lineno)
        return value
    if raw_val.startswith("'"):
        value, end_idx = _parse_single_quoted(raw_val, lineno)
        _check_trailing_comment(raw_val[end_idx + 1 :], lineno)
        return value

    comment_match = re.search(r"[ \t]+#", raw_val)
    scalar = (raw_val[: comment_match.start()] if comment_match else raw_val).rstrip(" \t")
    if scalar == "true":
        return True
    if scalar == "false":
        return False
    if scalar in {"null", "~"}:
        return None
    if scalar == "{}":
        return {}
    if scalar == "[]":
        return []
    return scalar


def _pop_stack_to(stack: list[tuple[int, dict]], indent: int, lineno: int) -> None:
    while len(stack) > 1 and stack[-1][0] > indent:
        stack.pop()
    if stack[-1][0] != indent:
        raise ValueError(f"line {lineno}: misaligned indentation")


def parse_simple_yaml(text: str) -> dict:
    """Parse the restricted YAML subset used by SKILL.md frontmatter."""
    normalized = text.replace("\r\n", "\n")
    lines = normalized.split("\n")
    root: dict = {}
    stack: list[tuple[int, dict]] = [(0, root)]
    pending: tuple[dict, str, int] | None = None

    idx = 0
    while idx < len(lines):
        line = lines[idx]
        lineno = idx + 1
        leading = line[: len(line) - len(line.lstrip(" \t"))]
        if "\t" in leading:
            raise ValueError(f"line {lineno}: tab indentation is not allowed")

        stripped = line.lstrip(" ")
        if stripped == "" or stripped.startswith("#"):
            idx += 1
            continue

        indent = len(leading)
        if pending is not None:
            parent_dict, pending_key, key_indent = pending
            pending = None
            if indent > key_indent:
                child: dict = {}
                parent_dict[pending_key] = child
                stack.append((indent, child))
            else:
                _pop_stack_to(stack, indent, lineno)
        elif indent > stack[-1][0]:
            raise ValueError(f"line {lineno}: unexpected indentation")
        elif indent < stack[-1][0]:
            _pop_stack_to(stack, indent, lineno)

        current_map = stack[-1][1]
        key, raw_val = _split_key_value(stripped, lineno)
        idx += 1

        if raw_val == "" or raw_val.startswith("#"):
            current_map[key] = None
            pending = (current_map, key, indent)
            continue

        if raw_val.startswith(("|", ">")):
            block_value, idx = _parse_block_scalar(lines, idx, indent, raw_val)
            current_map[key] = block_value
            continue

        current_map[key] = _parse_inline_scalar(raw_val, lineno)

    return root


def parse_frontmatter_text(text: str, source_label: str = "<text>", errors: list[str] | None = None) -> tuple[dict, str]:
    """Extract and parse leading YAML frontmatter, returning (metadata, body)."""
    normalized = text.replace("\r\n", "\n")
    match = re.match(r"^---[ \t]*\n(.*?)\n---[ \t]*(?:\n(.*))?$", normalized, re.S)
    if not match:
        return {}, normalized
    try:
        return parse_simple_yaml(match.group(1)), match.group(2) or ""
    except ValueError as exc:
        if errors is not None:
            errors.append(f"invalid YAML frontmatter in {source_label}: {exc}")
        return {}, match.group(2) or ""


def frontmatter(path: Path, errors: list[str] | None = None) -> dict:
    text = path.read_text(encoding="utf-8")
    data, _ = parse_frontmatter_text(text, source_label=str(path), errors=errors)
    return data


def expected_name(skill: str) -> str:
    # Antigravity 不在 name 前加插件名；显式技能带 letsgo: 前缀以保留 /letsgo:<名称> 调用。
    return RULES_SKILL if skill == RULES_SKILL else f"letsgo:{skill}"


def _plugin_paths(root: Path) -> tuple[Path, Path]:
    """Return the letsgo plugin directory and its skills directory under root."""
    plugin = root / "plugins" / "letsgo"
    return plugin, plugin / "skills"


def _existing_resident_rule(plugin: Path) -> Path | None:
    """Return rules/AGENTS.md when neither rules/ nor AGENTS.md is a symlink and it is a regular file."""
    rules_dir = plugin / "rules"
    rule_path = plugin / RESIDENT_RULE_REL
    if rules_dir.is_symlink() or rule_path.is_symlink() or not rule_path.is_file():
        return None
    return rule_path


def check_manifests(errors: list[str], root: Path = ROOT) -> None:
    plugin, _ = _plugin_paths(root)
    for retired_rel in RETIRED_MULTIHOST_PATHS:
        if (root / retired_rel).exists():
            errors.append(f"retired multi-host/marketplace artifact must not exist: {retired_rel}")
    antigravity = load_json(plugin / "plugin.json", errors)
    version = antigravity.get("version")
    if not isinstance(version, str) or not BARE_VERSION.match(version):
        errors.append(f"plugin version must be bare x.y.z (no 'v' prefix), found {version!r}")
    if antigravity.get("name") != "letsgo":
        errors.append("plugin name must be letsgo")
    unknown = sorted(set(antigravity) - ANTIGRAVITY_FIELDS)
    if unknown:
        errors.append(f"plugin.json has unsupported fields: {unknown}")


def check_skills(errors: list[str], root: Path = ROOT) -> None:
    plugin, skills = _plugin_paths(root)
    for retired in ("skills-codex", "skills/_rules"):
        if (plugin / retired).exists():
            errors.append(f"retired directory must not exist: plugins/letsgo/{retired}")
    if (plugin / "agents").exists():
        errors.append("plugin must not contain agents/: custom agents trigger 4x quota billing")
    dirs = {p.name for p in skills.iterdir() if p.is_dir()}
    if dirs != EXPECTED_SKILLS:
        errors.append(f"skills must be exactly {sorted(EXPECTED_SKILLS)}, found {sorted(dirs)}")
    for path in skills.rglob("*"):
        rel = path.relative_to(skills).parts
        if path.name == "openai.yaml" or "agents" in rel:
            errors.append(f"retired Codex metadata or custom agent dir must not exist: {path.relative_to(root)}")
        if path.name == "SKILL.md" and len(rel) != 2:
            errors.append(f"nested discoverable metadata: {path.relative_to(root)}")
    for skill_md in sorted(skills.glob("*/SKILL.md")):
        skill = skill_md.parent.name
        fm = frontmatter(skill_md, errors)
        if fm.get("name") != expected_name(skill):
            errors.append(f"{skill}: name must be {expected_name(skill)!r}, found {fm.get('name')!r}")
        if not fm.get("description"):
            errors.append(f"{skill}: missing description")
        if "user-invocable" in fm:
            errors.append(
                f"{skill}: retired Claude Code field user-invocable is not supported; use disable-slash-command: true"
            )
        if skill == RULES_SKILL:
            if (
                fm.get("disable-slash-command") is not True
                or "disable-model-invocation" in fm
                or "metadata" in fm
            ):
                errors.append(
                    f"{skill}: must be implicit and hidden "
                    "(disable-slash-command: true, no disable-model-invocation or metadata)"
                )
        elif fm.get("disable-model-invocation") is not True:
            errors.append(f"{skill}: must be explicit-only (disable-model-invocation: true)")
        links = set(LINK.findall(skill_md.read_text(encoding="utf-8")))
        for route in SKILL_ROUTE_MAP.get(skill, EXPLICIT_ROUTES):
            if route not in links:
                errors.append(f"{skill}: missing route {route}")
    _check_reference_reachability(skills, errors, root)


def extract_local_link_targets(text: str) -> list[str]:
    """Extract relative local markdown link targets outside fenced and inline code."""
    masked = changelog_guard.mask_fenced_code_blocks(text)
    masked = INLINE_CODE.sub("", masked)
    targets: list[str] = []
    for target in LINK.findall(masked):
        if "://" in target or target.startswith(("mailto:", "tel:", "~", "#")):
            continue
        targets.append(target)
    return targets


def _extract_local_markdown_links(path: Path, text: str | None = None) -> list[tuple[str, Path]]:
    """Extract relative local markdown links outside fenced and inline code."""
    content = path.read_text(encoding="utf-8") if text is None else text
    return [(target, (path.parent / target).resolve()) for target in extract_local_link_targets(content)]


def _check_reference_reachability(skills: Path, errors: list[str], root: Path) -> None:
    """Verify every markdown doc under letsgo/references/ is reachable from at least one SKILL.md."""
    skills_resolved = skills.resolve()
    queue = [p.resolve() for p in sorted(skills.glob("*/SKILL.md"))]
    reachable: set[Path] = set(queue)
    while queue:
        current = queue.pop(0)
        if not current.is_file() or current.suffix != ".md":
            continue
        for _, resolved_target in _extract_local_markdown_links(current):
            try:
                resolved_target.relative_to(skills_resolved)
            except ValueError:
                continue
            if resolved_target.is_file() and resolved_target.suffix == ".md" and resolved_target not in reachable:
                reachable.add(resolved_target)
                queue.append(resolved_target)
    references_dir = skills / RULES_SKILL / "references"
    if references_dir.is_dir():
        for ref in sorted(references_dir.rglob("*.md")):
            if ref.resolve() not in reachable:
                errors.append(f"orphan reference doc (unreachable from any SKILL.md): {ref.relative_to(root)}")


def _extract_local_anchor_refs(text: str) -> list[tuple[str, str, str | None]]:
    """Extract (raw_target, target_path, optional_anchor) for local markdown links outside code."""
    masked = changelog_guard.mask_fenced_code_blocks(text)
    masked = INLINE_CODE.sub("", masked)
    refs: list[tuple[str, str, str | None]] = []
    for raw_target in ANCHOR_LINK.findall(masked):
        if "://" in raw_target or raw_target.startswith(("mailto:", "tel:", "~")):
            continue
        if raw_target.startswith("#"):
            frag = raw_target[1:]
            if frag:
                refs.append((raw_target, "", frag))
            continue
        if "#" in raw_target:
            target_path, frag = raw_target.split("#", 1)
            refs.append((raw_target, target_path, frag or None))
        else:
            refs.append((raw_target, raw_target, None))
    return refs


def _slugify_heading(raw_title: str) -> str:
    title = raw_title.strip()
    title = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", title)
    title = re.sub(r"<[^>]+>", "", title)
    title = title.replace("`", "").replace("*", "").replace("~", "")
    title = title.lower()
    cleaned = re.sub(r"[^\w\s-]", "", title)
    return re.sub(r"[ ]", "-", cleaned.strip())


def _extract_heading_slugs(md_path: Path) -> set[str]:
    text = md_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    masked = changelog_guard.mask_fenced_code_blocks(text)
    slugs: set[str] = set()
    counts: dict[str, int] = {}
    for match in ATX_HEADING.finditer(masked):
        base = _slugify_heading(match.group(1))
        if not base:
            continue
        occ = counts.get(base, 0)
        counts[base] = occ + 1
        slugs.add(base if occ == 0 else f"{base}-{occ}")
    for anchor_id in HTML_ANCHOR.findall(masked):
        slugs.add(anchor_id.strip().lower())
    return slugs


def check_markdown_links(path: Path, errors: list[str], text: str | None = None, root: Path = ROOT) -> None:
    content = path.read_text(encoding="utf-8") if text is None else text
    slug_cache: dict[Path, set[str]] = {}
    for raw_target, target_path, anchor in _extract_local_anchor_refs(content):
        resolved = path.resolve() if target_path == "" else (path.parent / target_path).resolve()
        if not resolved.exists():
            errors.append(f"broken link in {path.relative_to(root)}: {raw_target}")
            continue
        if anchor and resolved.is_file() and resolved.suffix == ".md":
            slugs = slug_cache.get(resolved)
            if slugs is None:
                slugs = _extract_heading_slugs(resolved)
                slug_cache[resolved] = slugs
            if unquote(anchor).lower() not in slugs:
                errors.append(f"broken anchor in {path.relative_to(root)}: {raw_target}")


def check_text(errors: list[str], root: Path = ROOT) -> None:
    plugin, skills = _plugin_paths(root)
    paths = sorted(skills.rglob("*"))
    rule_path = _existing_resident_rule(plugin)
    if rule_path is not None:
        paths.append(rule_path)
    for path in paths:
        if path.is_symlink():
            errors.append(f"symlink in plugin payload: {path.relative_to(root)}")
            continue
        if not path.is_file() or path.suffix not in {".md", ".yaml", ".py", ".sh"}:
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in LEGACY_PATTERNS:
            for match in pattern.finditer(text):
                errors.append(f"legacy reference in {path.relative_to(root)}: {match.group(0)}")
        for term in RETIRED_TERMS:
            if term in text:
                errors.append(f"retired process term in {path.relative_to(root)}: {term}")
        if path.suffix == ".md":
            check_markdown_links(path, errors, text=text, root=root)


def check_repo_docs(errors: list[str], root: Path = ROOT) -> None:
    hook_path = root / ".githooks" / "pre-commit"
    if not hook_path.is_file() or not os.access(hook_path, os.X_OK):
        errors.append("missing or non-executable repo hook: .githooks/pre-commit")
    for rel in REQUIRED_REPO_DOCS:
        doc_path = root / rel
        if not doc_path.is_file():
            errors.append(f"missing repo doc: {rel}")
        else:
            check_markdown_links(doc_path, errors, root=root)
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        for doc_path in sorted(docs_dir.rglob("*.md")):
            check_markdown_links(doc_path, errors, root=root)
        adr_dir = docs_dir / "adr"
        if adr_dir.is_dir():
            for adr_path in sorted(adr_dir.glob("*.md")):
                first_line = next(
                    (line for line in adr_path.read_text(encoding="utf-8").splitlines() if line.strip()),
                    "",
                )
                if not first_line.startswith("# "):
                    errors.append(f"ADR must start with '# ' heading: {adr_path.relative_to(root)}")
    for rel in SKILL_DOC_FILES:
        doc_path = root / rel
        if not doc_path.is_file():
            continue
        text = doc_path.read_text(encoding="utf-8")
        missing = [skill for skill, pattern in SKILL_MENTION_PATTERNS if not pattern.search(text)]
        if missing:
            errors.append(f"{rel} is missing expected skills: {missing}")
        _check_skill_counts_in_doc(rel, text, errors)


def _check_skill_counts_in_doc(rel: str, text: str, errors: list[str]) -> None:
    masked = changelog_guard.mask_fenced_code_blocks(text.replace("\r\n", "\n"))
    if rel == "docs/compatibility.md" and "\n### 历史迁移记录" in masked:
        masked = masked.split("\n### 历史迁移记录", 1)[0]
    expected_total = len(EXPECTED_SKILLS)
    expected_explicit = expected_total - 1
    for m in TOTAL_SKILL_COUNT_RE.finditer(masked):
        found = int(m.group(1))
        if found != expected_total:
            errors.append(f"{rel}: total skill count {found} does not match {expected_total}")
    for m in EXPLICIT_SKILL_COUNT_RE.finditer(masked):
        found = int(m.group(1) or m.group(2))
        if found != expected_explicit:
            errors.append(f"{rel}: explicit skill count {found} does not match {expected_explicit}")


def check_no_hooks(errors: list[str], root: Path = ROOT) -> None:
    """项目硬性规定：插件任何功能都不得用事件钩子或自定义智能体实现。"""
    plugin, skills = _plugin_paths(root)
    if (plugin / "hooks").exists():
        errors.append("plugin must not contain hooks/: implement behaviour with skills")
    for path in plugin.rglob("*.json"):
        if path.name.startswith("hooks") or path.name.endswith("hooks.json"):
            errors.append(f"plugin must not ship hook configuration: {path.relative_to(root)}")
    manifest = plugin / "plugin.json"
    if manifest.is_file() and "hooks" in load_json(manifest, errors):
        errors.append(f"{manifest.relative_to(root)} must not declare hooks")
    for skill_md in skills.glob("*/SKILL.md"):
        if "hooks" in frontmatter(skill_md):
            errors.append(f"{skill_md.relative_to(root)} must not declare hooks")


def check_resident_rules(errors: list[str], root: Path = ROOT) -> None:
    """插件常驻规则仅允许单一无 frontmatter 的 rules/AGENTS.md。"""
    plugin, _ = _plugin_paths(root)
    rules_dir = plugin / "rules"
    rule_path = plugin / RESIDENT_RULE_REL
    rule_rel = rule_path.relative_to(root).as_posix()
    if rules_dir.is_symlink():
        errors.append(f"symlink in plugin payload: {rules_dir.relative_to(root).as_posix()}")
        return
    if not rules_dir.is_dir():
        errors.append(f"missing plugin resident rule: {rule_rel}")
        return
    rules_rel = rules_dir.relative_to(root).as_posix()
    for entry in sorted(rules_dir.rglob("*")):
        rel = entry.relative_to(root).as_posix()
        if entry.is_symlink():
            errors.append(f"symlink in plugin payload: {rel}")
            continue
        if entry != rule_path:
            errors.append(f"unexpected entry in {rules_rel}/: {rel} (only AGENTS.md is allowed)")
    safe_rule = _existing_resident_rule(plugin)
    if safe_rule is None:
        if not rule_path.is_symlink():
            errors.append(f"missing plugin resident rule: {rule_rel}")
        return
    text = safe_rule.read_text(encoding="utf-8")
    if not text.strip():
        errors.append(f"plugin resident rule must not be empty: {rule_rel}")
    elif FRONTMATTER_START.match(text):
        errors.append(f"plugin resident rule must not contain YAML frontmatter: {rule_rel}")


def check_private_payload(errors: list[str], root: Path = ROOT) -> None:
    plugin, _ = _plugin_paths(root)
    forbidden = (
        "/Users/", "~/.agents/generated", "~/project/letsgo-skills", "本机快照", "候选快照",
        "generated/backups", "generated/tmp", "~/data/", "letsgo:setup",
    )
    for path in plugin.rglob("*"):
        if path.name in {".DS_Store", "__pycache__"} or path.suffix == ".pyc":
            errors.append(f"unwanted file in plugin payload: {path.relative_to(root)}")
            continue
        if not path.is_file() or path.suffix not in {".md", ".sh", ".py", ".json", ".yaml"}:
            continue
        content = path.read_text(encoding="utf-8")
        for needle in forbidden:
            if needle in content:
                errors.append(f"private or retired runtime reference in {path.relative_to(root)}")
                break


def check_governance_docs(errors: list[str], root: Path = ROOT) -> None:
    version: str | None = None
    plugin, _ = _plugin_paths(root)
    manifest_path = plugin / "plugin.json"
    if manifest_path.is_file():
        try:
            raw_version = json.loads(manifest_path.read_text(encoding="utf-8")).get("version")
        except (OSError, json.JSONDecodeError):
            raw_version = None
        if isinstance(raw_version, str) and BARE_VERSION.match(raw_version):
            version = raw_version
    errors.extend(changelog_guard.validate_governance_docs(root, version))


def _run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None


def _is_ci_env() -> bool:
    return os.environ.get("CI", "").strip().lower() not in {"", "0", "false"}


def check_shell_scripts(errors: list[str], root: Path = ROOT) -> None:
    """Validate scripts/*.sh with shellcheck; require shellcheck in CI."""
    scripts_dir = root / "scripts"
    shell_scripts = sorted(scripts_dir.glob("*.sh")) if scripts_dir.is_dir() else []
    if not shell_scripts:
        return
    shellcheck_bin = shutil.which("shellcheck")
    if not shellcheck_bin:
        if _is_ci_env():
            errors.append("shellcheck is not installed in CI (required to lint scripts/*.sh)")
        else:
            print(
                "[WARN] shellcheck not found on PATH; skipping scripts/*.sh check.",
                file=sys.stderr,
            )
        return
    rel_scripts = [str(path.relative_to(root)) for path in shell_scripts]
    try:
        res = subprocess.run(
            [shellcheck_bin, *rel_scripts],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        errors.append(f"failed to run shellcheck: {exc}")
        return
    if res.returncode != 0:
        detail = "\n".join(part.strip() for part in (res.stderr, res.stdout) if part and part.strip())
        if detail:
            errors.append(f"shellcheck failed:\n{detail}")
        else:
            errors.append(f"shellcheck failed with exit code {res.returncode}")


def check_git_hooks_warning(root: Path = ROOT) -> str | None:
    """Warn in non-CI Git work trees when .githooks exists but core.hooksPath is not '.githooks'."""
    if _is_ci_env() or not (root / ".githooks").is_dir():
        return None
    worktree_res = _run_git(root, "rev-parse", "--is-inside-work-tree")
    if worktree_res is None or worktree_res.returncode != 0 or worktree_res.stdout.strip() != "true":
        return None
    hooks_res = _run_git(root, "config", "--get", "core.hooksPath")
    if hooks_res is not None and hooks_res.returncode == 0 and hooks_res.stdout.strip() == ".githooks":
        return None
    return (
        "[WARN] .githooks is not activated (core.hooksPath != '.githooks'); "
        "run `git config core.hooksPath .githooks` to enable pre-commit checks."
    )


def check_telemetry_ssot(errors: list[str], root: Path = ROOT) -> None:
    """Enforce single source of truth for Antigravity protobuf telemetry decoding."""
    _, skills = _plugin_paths(root)
    shared_pb = skills / RULES_SKILL / "scripts" / "telemetry_pb.py"
    if not shared_pb.is_file():
        errors.append(f"missing shared telemetry module: {shared_pb.relative_to(root)}")
    else:
        shared_text = shared_pb.read_text(encoding="utf-8")
        if "KNOWN_MODEL_ENUMS" not in shared_text or "def decode_generation(" not in shared_text:
            errors.append(f"invalid shared telemetry module (missing KNOWN_MODEL_ENUMS or decode_generation): {shared_pb.relative_to(root)}")

    for skill_name in ("tune-ai", "context-viewer"):
        scripts_dir = skills / skill_name / "scripts"
        if not scripts_dir.is_dir():
            continue
        for py_path in sorted(scripts_dir.glob("*.py")):
            text = py_path.read_text(encoding="utf-8")
            if DUPLICATE_ENUM_RE.search(text) or DUPLICATE_VARINT_RE.search(text):
                errors.append(
                    f"duplicate telemetry definition in {py_path.relative_to(root)}: use letsgo/scripts/telemetry_pb.py instead"
                )


def _collect_budget_metrics(root: Path = ROOT) -> list[tuple[str, int, int, str]]:
    """Collect (relative_path, current_value, hard_limit, unit) for budgeted files."""
    plugin, skills = _plugin_paths(root)
    metrics: list[tuple[str, int, int, str]] = []
    rule_path = _existing_resident_rule(plugin)
    if rule_path is not None:
        metrics.append((rule_path.relative_to(root).as_posix(), rule_path.stat().st_size, RESIDENT_RULE_MAX_BYTES, "bytes"))
    for skill_md in sorted(skills.glob("*/SKILL.md")):
        metrics.append((str(skill_md.relative_to(root)), skill_md.stat().st_size, SKILL_MD_MAX_BYTES, "bytes"))
    refs_dir = skills / RULES_SKILL / "references"
    if refs_dir.is_dir():
        for ref_md in sorted(refs_dir.rglob("*.md")):
            metrics.append((str(ref_md.relative_to(root)), ref_md.stat().st_size, REFERENCE_MD_MAX_BYTES, "bytes"))
    for py_path in sorted(skills.glob("*/scripts/*.py")):
        line_count = len(py_path.read_text(encoding="utf-8").splitlines())
        metrics.append((str(py_path.relative_to(root)), line_count, PLUGIN_PY_MAX_LINES, "lines"))
    return metrics


def check_payload_budgets(errors: list[str], root: Path = ROOT) -> None:
    """Enforce rules/AGENTS.md, SKILL.md, references/*.md byte budgets and plugin Python script line caps."""
    for rel, value, limit, unit in _collect_budget_metrics(root):
        if value > limit:
            errors.append(f"{rel} exceeds {limit} {unit} limit ({value} {unit})")


def check_budget_warnings(root: Path = ROOT) -> list[str]:
    """Warn when budgeted plugin or governance docs reach >= 92% of their hard limits."""
    metrics = _collect_budget_metrics(root)
    for rel, limit in (
        ("CHANGELOG.md", changelog_guard.CHANGELOG_MAX_BYTES),
        ("docs/compatibility.md", changelog_guard.COMPATIBILITY_MAX_BYTES),
    ):
        path = root / rel
        if path.is_file():
            metrics.append((rel, path.stat().st_size, limit, "bytes"))

    warnings: list[str] = []
    for rel, value, limit, unit in metrics:
        warn_at = int(limit * BUDGET_WARN_RATIO)
        if warn_at <= value <= limit:
            warnings.append(f"[WARN] {rel} is approaching budget ({value}/{limit} {unit})")
    return warnings


def validate_repo(root: Path = ROOT, *, include_shellcheck: bool = True) -> list[str]:
    """Run all structural and governance checks against the given repository root."""
    errors: list[str] = []
    check_manifests(errors, root)
    check_skills(errors, root)
    check_text(errors, root)
    check_no_hooks(errors, root)
    check_resident_rules(errors, root)
    check_private_payload(errors, root)
    check_telemetry_ssot(errors, root)
    check_payload_budgets(errors, root)
    check_governance_docs(errors, root)
    check_repo_docs(errors, root)
    if include_shellcheck:
        check_shell_scripts(errors, root)
    return errors


def main(root: Path = ROOT) -> int:
    warnings: list[str] = []
    hook_warning = check_git_hooks_warning(root)
    if hook_warning:
        warnings.append(hook_warning)
    warnings.extend(check_budget_warnings(root))
    for warn in warnings:
        print(warn, file=sys.stderr)
    errors = validate_repo(root)
    if errors:
        print("\n".join(f"ERROR: {e}" for e in errors))
        return 1
    print("VALIDATION_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
