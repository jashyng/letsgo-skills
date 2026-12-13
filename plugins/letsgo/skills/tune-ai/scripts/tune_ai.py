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
    backup_powertools_telemetry,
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
    _scan_standalone_skills,
    parse_frontmatter,
)
from _telemetry_scan import (  # noqa: E402
    DEFAULT_WINDOW_DAYS,
    _analyze_telemetry,
    _classify_items,
    _collect_sessions,
)

__all__ = ["backup_powertools_telemetry", "format_report", "main", "parse_frontmatter", "run_scan"]


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="只读扫描 Antigravity 客户端运行面、全局规则面与仓库规则面，输出调优诊断数据")
    parser.add_argument("--days", type=int, default=DEFAULT_WINDOW_DAYS, help="统计最近 N 天的会话遥测（默认 30）")
    parser.add_argument("--repo", "--repos", nargs="*", action="append", default=None, dest="repo_groups", help="在默认当前仓库基础上追加指定仓库规则面（零参取当前仓）")
    parser.add_argument("--no-repo", action="store_true", help="跳过默认当前项目仓库（单独使用仅扫客户端运行面与全局规则面，配合 --repo 仅扫指定仓库）")
    parser.add_argument("--json", action="store_true", dest="as_json", help="输出结构化 JSON")
    parser.add_argument("--backup-powertools", action="store_true", help="仅备份 Powertools 核心统计缓存与历史账本至 ~/backups/，不运行完整体检")
    parser.add_argument("--backup-dir", help="覆盖 --backup-powertools 输出目录")
    parser.add_argument("--home", help="覆盖用户家目录（仅测试或隔离分析用）")
    parser.add_argument("--config-dir", help="覆盖 ~/.gemini/config 目录")
    parser.add_argument("--app-data-dir", help="覆盖 ~/.gemini/antigravity 目录")
    parser.add_argument("--cli-data-dir", help="覆盖 ~/.gemini/antigravity-cli 目录")
    parser.add_argument("--gemini-md", help="覆盖 ~/.gemini/GEMINI.md 路径")
    parser.add_argument("--agents-dir", help="覆盖 ~/.agents 目录")
    parser.add_argument("--now", type=float, default=None, help="覆盖当前时间戳（epoch 秒）")
    parser.add_argument("--skip-process-check", action="store_true", help="跳过 ps 进程检查")
    return parser


def _resolve_base_dirs(args: argparse.Namespace) -> dict[str, Path]:
    home = Path(args.home).expanduser().resolve() if args.home else Path.home().resolve()
    config_dir = Path(args.config_dir).expanduser().resolve() if args.config_dir else home / ".gemini" / "config"
    if args.app_data_dir:
        app_data_dir = Path(args.app_data_dir).expanduser().resolve()
    elif not args.home and os.environ.get("ANTIGRAVITY_APP_DATA_DIR"):
        app_data_dir = Path(os.environ["ANTIGRAVITY_APP_DATA_DIR"]).expanduser().resolve()
    else:
        app_data_dir = home / ".gemini" / "antigravity"
    return {
        "home": home,
        "config_dir": config_dir,
        "app_data_dir": app_data_dir,
        "cli_data_dir": Path(args.cli_data_dir).expanduser().resolve() if args.cli_data_dir else home / ".gemini" / "antigravity-cli",
        "gemini_md_path": Path(args.gemini_md).expanduser().resolve() if args.gemini_md else home / ".gemini" / "GEMINI.md",
        "agents_dir": Path(args.agents_dir).expanduser().resolve() if args.agents_dir else home / ".agents",
    }


def _run_scan_args(args: argparse.Namespace) -> dict[str, Any]:
    if args.days < 1:
        raise ValueError("--days 必须 >= 1")

    dirs = _resolve_base_dirs(args)
    home = dirs["home"]
    config_dir = dirs["config_dir"]
    app_data_dir = dirs["app_data_dir"]
    cli_data_dir = dirs["cli_data_dir"]
    gemini_md_path = dirs["gemini_md_path"]
    agents_dir = dirs["agents_dir"]
    now_ts = args.now if args.now is not None else time.time()

    cfg = _safe_read_json(config_dir / "config.json")
    plugins, letsgo_mtime = _scan_plugins(config_dir, app_data_dir, cfg)
    standalone_skills = _scan_standalone_skills(config_dir)
    global_rules = _scan_global_rules(
        home=home, agents_dir=agents_dir,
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
        plugins=plugins, standalone_skills=standalone_skills, global_mcps=global_mcps,
    )
    _classify_items(plugins, global_mcps)

    repo_target_info = _resolve_repo_targets(args.repo_groups, no_repo=args.no_repo, home=home)
    repo_paths = repo_target_info["repoPaths"]
    global_headings = {h["title"].strip().lower() for h in global_rules["geminiMd"].get("headings", [])}
    repos = (_scan_repos(repo_paths, home, global_headings) if repo_paths else []) + repo_target_info["rejectedRepos"]

    storage_thread.join()
    storage_sizes = storage_box.get("sizes") or _measure_storage_sizes(app_data_dir, cli_data_dir, len(sessions))

    risk_health = _audit_risk_and_health(
        home=home, cfg=cfg, plugins=plugins, global_mcps=global_mcps,
        mcp_broad_perm=mcp_broad_perm, mcp_writable_perm=mcp_writable_perm, telemetry=telemetry,
        app_data_dir=app_data_dir, cli_data_dir=cli_data_dir, storage_sizes=storage_sizes,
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
    standalone_implicit = [s for s in standalone_skills if not s["explicitOnly"]]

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

    surfaces = ["客户端运行面", "全局规则面"]
    if repo_paths:
        surfaces.append("仓库规则面")
    cur_root_raw = repo_target_info["currentRepoRoot"]
    cur_root_disp = _display_path(Path(cur_root_raw), home) if cur_root_raw else None

    return {
        "generatedAt": datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat(),
        "scope": {
            "days": args.days,
            "surfaces": surfaces,
            "includeRepos": repo_target_info["includeRepos"],
            "defaultRepoIncluded": repo_target_info["defaultRepoIncluded"],
            "noRepoFlag": repo_target_info["noRepoFlag"],
            "currentRepoRoot": cur_root_disp,
            "nonGitCwdSkipped": repo_target_info["nonGitCwdSkipped"],
            "repoPaths": [str(p) for p in repo_paths],
            "repoDisplayPaths": [_display_path(p, home) for p in repo_paths],
            "home": _display_path(home, home),
            "configDir": _display_path(config_dir, home),
            "appDataDir": _display_path(app_data_dir, home),
        },
        "residentLoad": resident_load,
        "globalRules": global_rules,
        "plugins": plugins,
        "standaloneSkills": standalone_skills,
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

    scope = payload["scope"]
    surfaces_str = " / ".join(scope.get("surfaces") or ["客户端运行面", "全局规则面"])
    repos = payload.get("repos") or []
    if scope.get("repoDisplayPaths") or repos:
        repo_notes = []
        for r in repos:
            disp = r.get("displayPath") or r.get("path", "")
            if r.get("rejected"):
                repo_notes.append(f"{disp}(已拒绝)")
            elif not r.get("exists"):
                repo_notes.append(f"{disp}(不存在)")
            else:
                repo_notes.append(disp)
        repo_desc = ", ".join(repo_notes) if repo_notes else ", ".join(scope.get("repoDisplayPaths") or [])
    elif scope.get("noRepoFlag"):
        repo_desc = "已按 --no-repo 跳过"
    elif scope.get("nonGitCwdSkipped"):
        repo_desc = "当前目录非 Git 仓库，未自动纳入仓库规则面"
    else:
        repo_desc = "未纳入"

    pt = st.get("powertoolsTelemetry") or {}
    pt_note = (
        f" · Powertools {pt['estimatedRequests']} 条（超 2 万归档上限，删库前须备份）"
        if pt.get("overArchiveCap")
        else ""
    )
    lines = [
        "🩺 Antigravity 客户端只读体检概览",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"范围：{surfaces_str} · 仓库规则面：{repo_desc}",
        f"1. 常驻载荷：隐式技能 {rl['implicitSkillsCount']} 个（{rl['implicitSkillDescBytes']}B）· 常驻规则 {rl['autoLoadedRulesEstTokens']}/{rl['rulesBudgetTokens']} tokens（{rl['rulesBudgetPercent']}%）· 启用 MCP {rl['enabledMcpCount']} 个（{rl['enabledMcpToolCount']} 工具）· 同步 Hook {rl['enabledHooksCount']} 个",
        f"2. 使用画像：{win_note} · 高频仓库：{top_ws} · 常用技能：{top_sk}",
        f"3. 效率与配额：首轮基线中位 {init_tok} · 累计压缩 {cs['totalCompactions']} 次 · 平均缓存命中 {hit_pct} · 自定义 Agents {rl['customAgentsCount']} 个",
        f"4. 本地存储：{st['appDataDir']} 共 {_fmt_bytes(st['totalBytes'])}（brain {_fmt_bytes(st['brainBytes'])} / conversations {_fmt_bytes(st['conversationsBytes'])}，{st['sessionDbCount']} DB）{pt_note}",
    ]

    for section, title in (("p0", "【P0 风险与敞口】"), ("p1", "【P1 省流提速（推荐转临时能力）】"), ("p2", "【P2 规则按需化与存储】")):
        items = recs[section]
        if items:
            lines.append("")
            lines.append(title)
            for idx, item in enumerate(items, start=1):
                msg = item.get("summary") or f"{item.get('action', '')} — {item.get('evidence', '')}".strip(" —")
                prefix = f"{item['surfaceLabel']} " if item.get("surfaceLabel") else ""
                lines.append(f"  {idx}. {prefix}{msg}")

    if recs["keep"]:
        lines.append("")
        lines.append("【保留项与盲区提示】")
        for item in recs["keep"]:
            desc = item.get("note") or f"使用 {item.get('sessionsUsed', 0)} 会话"
            prefix = f"{item['surfaceLabel']} " if item.get("surfaceLabel") else ""
            lines.append(f"  • {prefix}{item['target']} [{item['classification']}]: {desc}")
    return "\n".join(lines)


def run_scan(argv: list[str] | None = None) -> dict[str, Any]:
    """执行只读扫描并返回完整调优诊断 JSON 数据。"""
    return _run_scan_args(_build_arg_parser().parse_args(argv))


def main(argv: list[str] | None = None) -> int:
    raw_argv = argv if argv is not None else sys.argv[1:]
    try:
        args = _build_arg_parser().parse_args(raw_argv)
        if args.backup_powertools:
            dirs = _resolve_base_dirs(args)
            backup_root = Path(args.backup_dir) if args.backup_dir else None
            res = backup_powertools_telemetry(
                home=dirs["home"],
                app_data_dir=dirs["app_data_dir"],
                cli_data_dir=dirs["cli_data_dir"],
                backup_root=backup_root,
                now_ts=args.now,
            )
            if args.as_json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            elif res["backedUp"]:
                print(f"Powertools 统计已备份至：{res['backupDir']}（{res['fileCount']} 份，{_fmt_bytes(res['totalBytes'])}）")
            else:
                print("未发现 Powertools 统计或历史账本文件，已跳过备份。")
            return 0
        payload = _run_scan_args(args)
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    if args.as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_report(payload))
    return 0


if __name__ == "__main__":
    sys.exit(main())
