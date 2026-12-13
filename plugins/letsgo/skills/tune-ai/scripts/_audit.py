"""风险敞口巡检、4× 配额触发项识别、存储测量与 P0/P1/P2 分级建议生成。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _config_scan import _display_path


STORAGE_BLOAT_THRESHOLD_BYTES = 5 * 1024 * 1024 * 1024  # 5 GiB
POWERTOOLS_ARCHIVE_MAX_REQUESTS = 20000
POWERTOOLS_CORE_FILES = (
    "account-timeline.json",
    "usage-history-cache.json",
    "db-events-cache.json",
    "pricing.json",
    "quota-samples.json",
    "quota-snapshots.json",
    "settings.json",
)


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


def _inspect_powertools_telemetry(app_data_dir: Path, cli_data_dir: Path | None) -> dict[str, Any]:
    """只读检查 Powertools 统计缓存与 2 万条归档上限风险。"""
    roots: list[tuple[str, Path]] = [("app", app_data_dir / "plugin_data" / "agy-powertools")]
    if cli_data_dir is not None and cli_data_dir != app_data_dir:
        roots.append(("cli", cli_data_dir / "plugin_data" / "agy-powertools"))

    existing_files: list[str] = []
    seen_ids: set[str] = set()
    arch_anon = 0
    db_anon = 0

    for scope, pt_dir in roots:
        if not pt_dir.is_dir():
            continue
        for fname in POWERTOOLS_CORE_FILES:
            if (pt_dir / fname).is_file():
                existing_files.append(f"{scope}/{fname}")

        arch_path = pt_dir / "usage-history-cache.json"
        if arch_path.is_file():
            try:
                records = json.loads(arch_path.read_text(encoding="utf-8"))
                if isinstance(records, list):
                    for rec in records:
                        if isinstance(rec, dict) and isinstance(rec.get("id"), str) and rec["id"]:
                            seen_ids.add(rec["id"])
                        else:
                            arch_anon += 1
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                pass

        db_cache_path = pt_dir / "db-events-cache.json"
        if db_cache_path.is_file():
            try:
                payload = json.loads(db_cache_path.read_text(encoding="utf-8"))
                files_map = payload.get("files") if isinstance(payload, dict) else None
                if isinstance(files_map, dict):
                    for entry in files_map.values():
                        events = entry.get("events") if isinstance(entry, dict) else None
                        if isinstance(events, list):
                            for ev in events:
                                if isinstance(ev, dict) and isinstance(ev.get("id"), str) and ev["id"]:
                                    seen_ids.add(ev["id"])
                                else:
                                    db_anon += 1
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                pass

    estimated = len(seen_ids) + max(arch_anon, db_anon)
    return {
        "present": bool(existing_files),
        "existingFiles": existing_files,
        "estimatedRequests": estimated,
        "archiveCap": POWERTOOLS_ARCHIVE_MAX_REQUESTS,
        "overArchiveCap": estimated >= POWERTOOLS_ARCHIVE_MAX_REQUESTS,
    }


def backup_powertools_telemetry(
    home: Path,
    app_data_dir: Path,
    cli_data_dir: Path | None = None,
    backup_root: Path | None = None,
    now_ts: float | None = None,
) -> dict[str, Any]:
    """备份 Powertools 核心统计缓存与历史账本至私有目录（0700/0600）。"""
    sources: list[tuple[Path, str]] = []
    pt_roots: list[tuple[str, Path]] = [("app", app_data_dir / "plugin_data" / "agy-powertools")]
    if cli_data_dir is not None and cli_data_dir != app_data_dir:
        pt_roots.append(("cli", cli_data_dir / "plugin_data" / "agy-powertools"))

    for scope, pt_dir in pt_roots:
        if not pt_dir.is_dir():
            continue
        for fname in POWERTOOLS_CORE_FILES:
            src = pt_dir / fname
            if src.is_file() and not src.is_symlink():
                sources.append((src, f"{scope}/{fname}"))

    for pattern in ("token_usage_archive_v*.json", "pricing_ledger_v*.json"):
        if app_data_dir.is_dir():
            for src in sorted(app_data_dir.glob(pattern)):
                if src.is_file() and not src.is_symlink():
                    sources.append((src, f"legacy/{src.name}"))

    ledgers_dir = app_data_dir / "account_ledgers"
    if ledgers_dir.is_dir() and not ledgers_dir.is_symlink():
        for src in sorted(ledgers_dir.rglob("*")):
            if src.is_file() and not src.is_symlink():
                rel = src.relative_to(ledgers_dir).as_posix()
                sources.append((src, f"legacy/account_ledgers/{rel}"))

    if not sources:
        return {
            "backedUp": False,
            "backupDir": None,
            "backupAbsPath": None,
            "fileCount": 0,
            "totalBytes": 0,
            "files": [],
        }

    ts_val = time.time() if now_ts is None else now_ts
    stamp = datetime.fromtimestamp(ts_val, tz=timezone.utc).astimezone().strftime("%Y%m%d-%H%M%S")
    if backup_root is not None:
        target_dir = backup_root.expanduser().resolve()
    else:
        backups_parent = home / "backups"
        backups_parent.mkdir(parents=True, exist_ok=True)
        os.chmod(backups_parent, 0o700)
        target_dir = backups_parent / f"powertools-telemetry-{stamp}"

    target_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(target_dir, 0o700)

    copied_entries: list[dict[str, Any]] = []
    total_bytes = 0
    for src, rel_dest in sources:
        dest = target_dir / rel_dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(dest.parent, 0o700)
        shutil.copy2(src, dest)
        os.chmod(dest, 0o600)
        size = dest.stat().st_size
        total_bytes += size
        copied_entries.append({"path": rel_dest, "bytes": size})

    manifest = {
        "createdAt": datetime.fromtimestamp(ts_val, tz=timezone.utc).isoformat(),
        "appDataDir": _display_path(app_data_dir, home),
        "cliDataDir": _display_path(cli_data_dir, home) if cli_data_dir else None,
        "fileCount": len(copied_entries),
        "totalBytes": total_bytes,
        "files": copied_entries,
    }
    manifest_path = target_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(manifest_path, 0o600)

    return {
        "backedUp": True,
        "backupDir": _display_path(target_dir, home),
        "backupAbsPath": str(target_dir),
        "fileCount": len(copied_entries),
        "totalBytes": total_bytes,
        "files": [entry["path"] for entry in copied_entries],
    }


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
    cli_data_dir: Path | None = None,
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

    pt_telemetry = _inspect_powertools_telemetry(app_data_dir, cli_data_dir)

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
            "powertoolsTelemetry": pt_telemetry,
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
    pt_tel = risk_health["storage"].get("powertoolsTelemetry") or {}
    if risk_health["storage"]["storageBloatWarning"]:
        gb = round(risk_health["storage"]["totalBytes"] / (1024**3), 2)
        bloat_summary = (
            f"本地会话与脑图目录已占 {gb} GB（超 5 GB 阈值）：优先用无损 `agy conversations compact` 或清理可再生缓存；"
            "执行高危 `agy conversations clean` 前必须先运行 `--backup-powertools` 备份。"
        )
        if pt_tel.get("overArchiveCap"):
            bloat_summary += (
                f" 当前累计约 {pt_tel['estimatedRequests']} 条请求（已超 Powertools "
                f"{POWERTOOLS_ARCHIVE_MAX_REQUESTS} 条归档上限），删旧 `.db` 虽有冷备仍会减少实时面板历史费用。"
            )
        p2.append({
            "kind": "storage_bloat",
            "target": risk_health["storage"]["appDataDir"],
            "surface": "client_runtime",
            "surfaceLabel": "[客户端运行面]",
            "summary": bloat_summary,
        })
    if pt_tel.get("overArchiveCap"):
        p2.append({
            "kind": "powertools_telemetry_guard",
            "target": "agy-powertools",
            "surface": "client_runtime",
            "surfaceLabel": "[客户端运行面]",
            "summary": (
                f"Powertools 统计约 {pt_tel['estimatedRequests']} 条（超 {POWERTOOLS_ARCHIVE_MAX_REQUESTS} 条归档上限）："
                "删除旧 `.db` 或执行 `agy conversations clean` 前必须先运行 `--backup-powertools` 备份，"
                "且超出上限的早期费用在删库后仍会从实时面板消失。"
            ),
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
