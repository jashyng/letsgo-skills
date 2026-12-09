"""只读读取 Antigravity 会话 SQLite 与 transcript 遥测指标并归因到插件、MCP 与仓库。"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _config_scan import OFFICIAL_SUBAGENTS, _display_path, _parse_arg_str
from telemetry_pb import decode_fields, decode_generation, pb_nested, pb_str


DEFAULT_WINDOW_DAYS = 30
MIN_WINDOW_SESSIONS = 20
FALLBACK_LATEST_SESSIONS = 50
MAX_DETAILED_SESSIONS = 300
LOW_USAGE_THRESHOLD = 2
STALE_DAYS_THRESHOLD = 90

SLASH_CMD_RE = re.compile(r"(?<![A-Za-z0-9_/-])/([a-zA-Z0-9_-]+(?::[a-zA-Z0-9_-]+)?)")
SKILL_TAG_PATH_RE = re.compile(r"The path to the skill file is:\s*\n([^\n<]+)</SKILL>")
SKILL_MD_PATH_RE = re.compile(r"([^\s\"'<>]+/SKILL\.md)")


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
                dec = decode_generation(blob)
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
                    dec = decode_generation(last_row[0])
                    if dec["modelName"] and dec["modelName"] not in out["models"]:
                        out["models"].append(dec["modelName"])
                except ValueError:
                    pass

        if need_tokens_fallback:
            cnt = conn.execute("SELECT COUNT(*) FROM gen_metadata").fetchone()[0]
            if cnt <= 100:
                for (blob,) in conn.execute("SELECT data FROM gen_metadata ORDER BY idx"):
                    try:
                        dec = decode_generation(blob)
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
                        cp = pb_nested(decode_fields(payload), 30)
                        if cp and pb_str(cp, 5):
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


def _build_skill_lookup(
    plugins: list[dict[str, Any]],
    standalone_skills: list[dict[str, Any]],
    config_dir: Path,
) -> tuple[dict[str, tuple[str, str]], dict[str, tuple[str, str]], dict[str, str]]:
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
