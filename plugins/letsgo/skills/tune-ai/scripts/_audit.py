"""风险敞口巡检、4× 配额触发项识别、存储测量与 P0/P1/P2 分级建议生成。"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from _config_scan import _display_path


STORAGE_BLOAT_THRESHOLD_BYTES = 5 * 1024 * 1024 * 1024  # 5 GiB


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
    storage_bloat_threshold_bytes: int = STORAGE_BLOAT_THRESHOLD_BYTES,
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
        {"path": r["displayPath"], "repoName": Path(r["path"]).name or r["displayPath"], "agents": r["customAgents"]}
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
            "storageBloatThresholdBytes": storage_bloat_threshold_bytes,
            "storageBloatWarning": app_total > storage_bloat_threshold_bytes,
        },
    }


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
            "surface": "client_runtime",
            "surfaceLabel": "[客户端运行面]",
            "summary": f"已启用插件 `{plg['dirName']}` 含自定义 agents（{len(plg['agents'])} 个），严禁委派以免触发 4× 配额扣费。",
        })
    for r in quota["customAgentRepos"]:
        p0.append({
            "kind": "repo_custom_agents",
            "target": r["path"],
            "surface": "repo_rules",
            "surfaceLabel": f"[仓库规则面:{r['repoName']}]",
            "summary": f"仓库 `{r['path']}` 含自定义 agents（{len(r['agents'])} 个），存在 4× 扣费风险。",
        })
    if quota["customSubagentCallsInHistory"] > 0:
        p0.append({
            "kind": "custom_subagent_history",
            "target": "transcripts",
            "surface": "client_runtime",
            "surfaceLabel": "[客户端运行面]",
            "summary": f"历史窗口发现 {quota['customSubagentCallsInHistory']} 次非内置子智能体调用（4× 扣费风险）。",
        })
    if sec["level"] == "high_risk":
        p0.append({
            "kind": "security_exposure_upgraded",
            "target": "config",
            "surface": "client_runtime",
            "surfaceLabel": "[客户端运行面]",
            "summary": "高权限提速配置叠加风险放大器：" + "；".join(sec["riskAmplifiers"]),
        })
    elif sec["turboComboActive"]:
        p0.append({
            "kind": "turbo_combo_notice",
            "level": "neutral_info",
            "target": "userSettings",
            "surface": "client_runtime",
            "surfaceLabel": "[客户端运行面]",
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
            "surface": "client_runtime",
            "surfaceLabel": "[客户端运行面]",
            "summary": f"MCP `{finding['mcp']}` {' 且 '.join(parts)}。",
        })
    for m in global_mcps:
        if m["classification"] == "broken_enabled":
            p0.append({
                "kind": "broken_enabled_mcp",
                "target": m["name"],
                "surface": "client_runtime",
                "surfaceLabel": "[客户端运行面]",
                "summary": f"已启用 MCP `{m['name']}` 指向的可执行路径无效，建议修复或 `agy mcp disable {m['name']}`。",
            })

    for plg in plugins:
        cls = plg["classification"]
        if cls == "downgrade_to_temp":
            p1.append({
                "kind": "plugin_disable",
                "target": plg["dirName"],
                "surface": "client_runtime",
                "surfaceLabel": "[客户端运行面]",
                "action": f"agy plugin disable {plg['dirName']}",
                "evidence": f"近窗口使用 {plg['sessionsUsed']} 会话；常驻载荷：隐式技能 {len(plg['implicitSkills'])} 个（{plg['implicitDescBytes']}B）、规则 {plg['rulesBytes']}B、MCP工具 {plg['mcpToolCount']} 个。",
            })
        elif cls in ("keep_core", "keep_active"):
            keep.append({
                "kind": "plugin",
                "target": plg["dirName"],
                "surface": "client_runtime",
                "surfaceLabel": "[客户端运行面]",
                "classification": cls,
                "sessionsUsed": plg["sessionsUsed"],
            })
        elif cls == "opaque_runtime_review":
            active_hooks_cnt = sum(1 for h in plg["hooks"] if h.get("enabled", True))
            total_hooks_cnt = len(plg["hooks"])
            keep.append({
                "kind": "plugin_opaque_runtime",
                "target": plg["dirName"],
                "surface": "client_runtime",
                "surfaceLabel": "[客户端运行面]",
                "classification": cls,
                "note": f"含运行态 Hook({active_hooks_cnt} 启用/{total_hooks_cnt} 定义) / Sidecar({len(plg['sidecars'])})，日志无法观测频次，人工核对去留。",
            })
        elif cls == "zero_load_explicit":
            keep.append({
                "kind": "plugin_zero_load",
                "target": plg["dirName"],
                "surface": "client_runtime",
                "surfaceLabel": "[客户端运行面]",
                "classification": cls,
                "note": "纯显式插件，每轮常驻开销为 0。",
            })

    for m in global_mcps:
        if m["classification"] == "downgrade_to_temp":
            p1.append({
                "kind": "mcp_disable",
                "target": m["name"],
                "surface": "client_runtime",
                "surfaceLabel": "[客户端运行面]",
                "action": f"agy mcp disable {m['name']}",
                "evidence": f"近窗口调用 {m['sessionsUsed']} 会话 / {m['callCount']} 次，暴露工具 {m['toolCount']} 个。",
            })
        elif m["classification"] == "keep_active":
            keep.append({
                "kind": "mcp",
                "target": m["name"],
                "surface": "client_runtime",
                "surfaceLabel": "[客户端运行面]",
                "classification": m["classification"],
                "sessionsUsed": m["sessionsUsed"],
                "callCount": m["callCount"],
            })

    gem = global_rules["geminiMd"]
    if gem["exists"] and (gem["bytes"] > 2000 or gem["inlineIncludeCount"] > 0 or gem["over24kbCap"] or gem["privateFactHints"]):
        p2.append({
            "kind": "gemini_md_refactor",
            "target": gem["path"],
            "surface": "global_rules",
            "surfaceLabel": "[全局规则面]",
            "summary": f"GEMINI.md 占 {gem['bytes']}B（约 {gem['estTokens']} tokens），内联展开 {gem['inlineIncludeCount']} 处，私人事实线索 {len(gem['privateFactHints'])} 处；建议语义精简并将细则下沉至 `~/.agents/rules/`。",
        })
    if global_rules["personalAndGeminiExport"]["geminiExportStale"]:
        p2.append({
            "kind": "gemini_export_stale",
            "target": "~/.agents/letsgo/generated/gemini/",
            "surface": "global_rules",
            "surfaceLabel": "[全局规则面]",
            "summary": "Gemini 导出包滞后于最新私人资料或插件版本，建议在开发副本执行 `python3 scripts/export_gemini.py`。",
        })
    if risk_health["storage"]["storageBloatWarning"]:
        gb = round(risk_health["storage"]["totalBytes"] / (1024**3), 2)
        p2.append({
            "kind": "storage_bloat",
            "target": risk_health["storage"]["appDataDir"],
            "surface": "client_runtime",
            "surfaceLabel": "[客户端运行面]",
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
                "surface": "client_runtime",
                "surfaceLabel": "[客户端运行面]",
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
                "surface": "client_runtime",
                "surfaceLabel": "[客户端运行面]",
                "summary": f"已禁用 MCP `{m['name']}`（{'、'.join(reasons) or '闲置'}），可按需移除（高危）。",
            })

    for r in repos:
        if r.get("rejected"):
            p2.append({
                "kind": "repo_rejected",
                "target": r["displayPath"],
                "surface": "repo_rules",
                "surfaceLabel": f"[仓库规则面:{r['displayPath']}]",
                "summary": f"已跳过仓库路径 `{r['displayPath']}`：{r['error']}。",
            })
            continue
        if not r.get("exists"):
            continue
        repo_name = Path(r["path"]).name or r["displayPath"]
        p2.append({
            "kind": "repo_ai_audit",
            "target": r["displayPath"],
            "surface": "repo_rules",
            "surfaceLabel": f"[仓库规则面:{repo_name}]",
            "summary": f"已扫白名单 AI 文件 {len(r['files'])} 份，合计 {r['totalAiBytes']}B（约 {r['totalAiEstTokens']} tokens）。",
        })

    return {"p0": p0, "p1": p1, "p2": p2, "keep": keep}
