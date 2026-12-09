#!/usr/bin/env python3
"""只读扫描 Antigravity 客户端配置、近期会话遥测与可选仓库 AI 规则层，输出调优诊断数据。"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

_TUNE_AI_SCRIPTS = Path(__file__).resolve().parent
_SHARED_SCRIPTS = Path(__file__).resolve().parents[2] / "letsgo" / "scripts"
for _path in (_TUNE_AI_SCRIPTS, _SHARED_SCRIPTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from _audit import (  # noqa: E402
    STORAGE_BLOAT_THRESHOLD_BYTES,
    _audit_risk_and_health,
    _build_recommendations,
    _measure_storage_sizes,
)
from _config_scan import (  # noqa: E402
    RULES_BUDGET_TOKENS,
    _display_path,
    _resolve_repo_targets,
    _safe_read_json,
    _scan_global_mcps,
    _scan_global_rules,
    _scan_plugins,
    _scan_repos,
    parse_frontmatter,
)
from _telemetry_scan import (  # noqa: E402
    DEFAULT_WINDOW_DAYS,
    _analyze_telemetry,
    _classify_items,
    _collect_sessions,
)

__all__ = ["format_report", "main", "parse_frontmatter", "run_scan"]


def run_scan(argv: list[str] | None = None) -> dict[str, Any]:
    """执行只读扫描并返回完整调优诊断 JSON 数据。"""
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
        storage_bloat_threshold_bytes=STORAGE_BLOAT_THRESHOLD_BYTES,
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
