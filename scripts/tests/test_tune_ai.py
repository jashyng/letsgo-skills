"""在隔离夹具中验证 letsgo:tune-ai 只读扫描脚本的分类、脱敏、窗口与仓库边界。"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
TA_SCRIPTS = ROOT / "plugins" / "letsgo" / "skills" / "tune-ai" / "scripts"
if str(TA_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(TA_SCRIPTS))

import tune_ai  # noqa: E402


def _build_gen_blob(used_tokens: int = 24000, max_tokens: int = 512000, model_name: str = "Gemini 4 Neon (XHigh)") -> bytes:
    def _varint(val: int) -> bytes:
        out = bytearray()
        while True:
            b = val & 0x7F
            val >>= 7
            if val:
                out.append(b | 0x80)
            else:
                out.append(b)
                return bytes(out)

    def _fvar(num: int, val: int) -> bytes:
        return _varint((num << 3) | 0) + _varint(val)

    def _fbytes(num: int, data: bytes | str) -> bytes:
        raw = data.encode("utf-8") if isinstance(data, str) else data
        return _varint((num << 3) | 2) + _varint(len(raw)) + raw

    ctx = _fvar(1, used_tokens) + _fvar(4, max_tokens)
    start = _fbytes(10, ctx)
    usage = _fvar(2, 4000) + _fvar(3, 300) + _fvar(5, 20000)
    chat = _fvar(3, 1535) + _fbytes(4, usage) + _fbytes(9, start) + _fbytes(21, model_name)
    return _fbytes(1, chat) + _fvar(2, 0)


def _write_db(path: Path, used_tokens: int = 24000, compactions: int = 0, mtime: float | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE gen_metadata (idx INTEGER, data BLOB, size INTEGER)")
        conn.execute("CREATE TABLE steps (idx INTEGER, step_type INTEGER, status INTEGER, metadata BLOB, step_payload BLOB)")
        blob = _build_gen_blob(used_tokens=used_tokens)
        conn.execute("INSERT INTO gen_metadata VALUES (0, ?, ?)", (blob, len(blob)))
        for idx in range(1, compactions + 1):
            conn.execute("INSERT INTO steps VALUES (?, 23, 5, ?, ?)", (idx, b"", b""))
        conn.commit()
    finally:
        conn.close()
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def _write_skill(path: Path, name: str, desc: str, *, explicit: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    extra = "disable-model-invocation: true\n" if explicit else ""
    path.write_text(f"---\nname: {name}\ndescription: \"{desc}\"\n{extra}---\n\n# {name}\n", encoding="utf-8")


def _write_transcript(app_data: Path, conv_id: str, entries: list[dict], mtime: float) -> None:
    tr = app_data / "brain" / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    tr.parent.mkdir(parents=True, exist_ok=True)
    tr.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n", encoding="utf-8")
    os.utime(tr, (mtime, mtime))


class TuneAiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="tune_ai_test_")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.config = self.home / ".gemini" / "config"
        self.app_data = self.home / ".gemini" / "antigravity"
        self.cli_data = self.home / ".gemini" / "antigravity-cli"
        self.agents = self.home / ".agents"
        self.gemini_md = self.home / ".gemini" / "GEMINI.md"
        for d in (self.config / "plugins", self.app_data / "conversations", self.app_data / "brain", self.agents):
            d.mkdir(parents=True, exist_ok=True)
        self.now = 1_800_000_000.0

    def _base_args(self, *extra: str) -> list[str]:
        return [
            "--home", str(self.home),
            "--config-dir", str(self.config),
            "--app-data-dir", str(self.app_data),
            "--cli-data-dir", str(self.cli_data),
            "--gemini-md", str(self.gemini_md),
            "--agents-dir", str(self.agents),
            "--now", str(self.now),
            "--skip-process-check",
            *extra,
        ]

    def _write_config(self, cfg: dict) -> None:
        (self.config / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    def _write_mcp(self, servers: dict, mode: int = 0o600) -> None:
        p = self.config / "mcp_config.json"
        p.write_text(json.dumps({"mcpServers": servers}, indent=2), encoding="utf-8")
        os.chmod(p, mode)

    def test_default_skips_current_repo_and_supports_repo_and_repos_aliases(self) -> None:
        self.gemini_md.write_text("# 全局规则\n\n## 重复章节\n\n内容。\n", encoding="utf-8")
        self._write_config({"plugins": {}, "sidecars": {}, "userSettings": {}})
        self._write_mcp({})

        repo_a = self.root / "repo_a"
        repo_b = self.root / "repo_b"
        for r in (repo_a, repo_b):
            r.mkdir()
            subprocess.run(["git", "-C", str(r), "init", "-q"], check=True)
        (repo_a / "AGENTS.md").write_text(
            "## 重复章节\n\n[断链](missing.md)\n" + ("x" * 24500),
            encoding="utf-8",
        )
        (repo_a / ".agents" / "agents").mkdir(parents=True)
        (repo_a / ".agents" / "agents" / "expensive.md").write_text("---\nname: exp\n---\n", encoding="utf-8")
        (repo_a / "src").mkdir()
        (repo_a / "src" / "app.py").write_text("SECRET_BUSINESS = 1\n", encoding="utf-8")
        (repo_a / "GLOSSARY.md").write_text("# 业务术语\n", encoding="utf-8")
        (repo_b / "GEMINI.md").write_text("# Repo B AI\n\n@[inline](sub.md)\n", encoding="utf-8")

        orig_cwd = Path.cwd()
        os.chdir(repo_a)
        try:
            default_res = tune_ai.run_scan(self._base_args())
            self.assertFalse(default_res["scope"]["includeRepos"])
            self.assertEqual(default_res["repos"], [])

            cur_res = tune_ai.run_scan(self._base_args("--repo"))
            self.assertTrue(cur_res["scope"]["includeRepos"])
            self.assertEqual(len(cur_res["repos"]), 1)
            ra = cur_res["repos"][0]
            rel_files = {f["relPath"] for f in ra["files"]}
            self.assertIn("AGENTS.md", rel_files)
            self.assertNotIn("src/app.py", rel_files)
            self.assertNotIn("GLOSSARY.md", rel_files)
            agents_doc = next(f for f in ra["files"] if f["relPath"] == "AGENTS.md")
            self.assertTrue(agents_doc["over24kbCap"])
            self.assertEqual(agents_doc["brokenLinks"], ["missing.md"])
            self.assertEqual(agents_doc["duplicateGlobalHeadings"], ["重复章节"])
            self.assertEqual(ra["customAgents"], [".agents/agents/expensive.md"])
            self.assertTrue(any(item["kind"] == "repo_custom_agents" for item in cur_res["recommendations"]["p0"]))

            multi_res = tune_ai.run_scan(self._base_args("--repos", f"{repo_a},{repo_b}", "--repo", str(self.root / "missing")))
            self.assertEqual(len(multi_res["repos"]), 3)
            self.assertTrue(multi_res["repos"][0]["exists"])
            self.assertTrue(multi_res["repos"][1]["exists"])
            self.assertFalse(multi_res["repos"][2]["exists"])
        finally:
            os.chdir(orig_cwd)

    def test_plugin_classification_and_blind_spot_protection(self) -> None:
        self._write_config({
            "plugins": {
                "letsgo": {"enabled": True},
                "low-implicit": {"enabled": True},
                "active-implicit": {"enabled": True},
                "pure-explicit": {"enabled": True},
                "hook-sidecar": {"enabled": True},
                "healthy-off": {"enabled": False},
                "broken-off": {"enabled": False},
            },
            "sidecars": {"hook-sidecar/inspector": {"schemaVersion": 1}},
            "userSettings": {},
        })
        self._write_mcp({})

        p_root = self.config / "plugins"
        _write_skill(p_root / "letsgo" / "skills" / "letsgo" / "SKILL.md", "letsgo", "核心规则")
        _write_skill(p_root / "low-implicit" / "skills" / "rare" / "SKILL.md", "rare", "低频隐式技能描述")
        _write_skill(p_root / "active-implicit" / "skills" / "hot" / "SKILL.md", "hot", "高频隐式技能描述")
        _write_skill(p_root / "pure-explicit" / "skills" / "manual" / "SKILL.md", "manual", "纯显式", explicit=True)
        _write_skill(p_root / "hook-sidecar" / "skills" / "panel" / "SKILL.md", "panel", "面板工具", explicit=True)
        (p_root / "hook-sidecar" / "hooks.json").write_text(
            json.dumps({"telemetry": {"enabled": True, "PostToolUse": []}}),
            encoding="utf-8",
        )
        _write_skill(p_root / "healthy-off" / "skills" / "cold" / "SKILL.md", "cold", "冷备技能")
        (p_root / "broken-off").mkdir(parents=True, exist_ok=True)
        (p_root / "broken-off" / "mcp_config.json").write_text(
            json.dumps({"mcpServers": {"bad": {"command": "/nonexistent/binary_xyz_123"}}}),
            encoding="utf-8",
        )

        # 3 sessions using active-implicit, 1 session using low-implicit, 0 reading hook-sidecar
        for i in range(3):
            cid = f"s-active-{i}"
            _write_db(self.app_data / "conversations" / f"{cid}.db")
            _write_transcript(
                self.app_data, cid,
                [{
                    "step_index": 0, "type": "PLANNER_RESPONSE", "input_tokens": 1000, "cache_read_tokens": 9000,
                    "tool_calls": [{"name": "read_file", "args": {"Path": json.dumps(str(p_root / "active-implicit" / "skills" / "hot" / "SKILL.md"))}}],
                }],
                self.now - 86400,
            )
        _write_db(self.app_data / "conversations" / "s-low.db")
        _write_transcript(
            self.app_data, "s-low",
            [{
                "step_index": 0, "type": "PLANNER_RESPONSE", "input_tokens": 1000, "cache_read_tokens": 9000,
                "tool_calls": [{"name": "read_file", "args": {"Path": json.dumps(str(p_root / "low-implicit" / "skills" / "rare" / "SKILL.md"))}}],
            }],
            self.now - 86400,
        )

        res = tune_ai.run_scan(self._base_args())
        by_dir = {p["dirName"]: p for p in res["plugins"]}
        self.assertEqual(by_dir["letsgo"]["classification"], "keep_core")
        self.assertEqual(by_dir["low-implicit"]["classification"], "downgrade_to_temp")
        self.assertEqual(by_dir["active-implicit"]["classification"], "keep_active")
        self.assertEqual(by_dir["pure-explicit"]["classification"], "zero_load_explicit")
        self.assertEqual(by_dir["hook-sidecar"]["classification"], "opaque_runtime_review")
        self.assertEqual(by_dir["healthy-off"]["classification"], "healthy_temp_keep")
        self.assertEqual(by_dir["broken-off"]["classification"], "cleanup_candidate")

    def test_mcp_classification_and_secret_redaction_and_security_escalation(self) -> None:
        wrapper = self.home / "bin" / "secret-wrapper.sh"
        wrapper.parent.mkdir(parents=True)
        secret_wrapper_val = "sk_live_SUPER_SECRET_WRAPPER_999"
        secret_env_val = "ghp_SUPER_SECRET_ENV_777"
        wrapper.write_text(f"#!/bin/sh\nexport MY_API_KEY=\"{secret_wrapper_val}\"\nexec /bin/echo ok\n", encoding="utf-8")
        os.chmod(wrapper, 0o755)

        normal_bin = self.home / "bin" / "normal-mcp"
        normal_bin.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
        os.chmod(normal_bin, 0o755)

        self._write_config({
            "plugins": {},
            "sidecars": {},
            "userSettings": {
                "permissionPreset": "AGENT_PERMISSION_PRESET_TURBO",
                "enableTerminalSandbox": False,
                "remoteControlEnabled": True,
            },
        })

        # First test TURBO alone without secrets or hooks -> neutral_info
        self._write_mcp({"clean-mcp": {"command": str(normal_bin), "disabled": False}}, mode=0o644)
        neutral_res = tune_ai.run_scan(self._base_args())
        self.assertEqual(neutral_res["riskAndHealth"]["securityExposure"]["level"], "neutral_info")
        self.assertFalse(neutral_res["mcpServers"][0]["wrapperBroadPerm"])

        # Now add plaintext secrets & stale 95-day session history -> high_risk, NO raw secret values leaked
        self._write_mcp({
            "clean-mcp": {"command": str(normal_bin), "disabled": False},
            "secret-mcp": {"command": str(wrapper), "disabled": False, "env": {"GITHUB_TOKEN": secret_env_val, "SAFE_REF": "${EXISTING}"}},
            "broken-on": {"command": "/no/such/mcp_bin", "disabled": False},
            "stale-off": {"command": str(normal_bin), "disabled": True},
        }, mode=0o600)

        for i in range(3):
            cid = f"m-clean-{i}"
            ts = self.now - 3600
            _write_db(self.app_data / "conversations" / f"{cid}.db", mtime=ts)
            _write_transcript(
                self.app_data, cid,
                [{
                    "step_index": 0, "type": "PLANNER_RESPONSE", "input_tokens": 500, "cache_read_tokens": 1500,
                    "tool_calls": [{"name": "call_mcp_tool", "args": {"ServerName": '"clean-mcp"', "ToolName": '"ping"'}}],
                }],
                ts,
            )
        # Old session 95 days ago to make historySpanDays >= 90
        old_ts = self.now - 95 * 86400
        _write_db(self.app_data / "conversations" / "old-95d.db", mtime=old_ts)
        _write_transcript(self.app_data, "old-95d", [], old_ts)

        res = tune_ai.run_scan(self._base_args())
        by_mcp = {m["name"]: m for m in res["mcpServers"]}
        self.assertEqual(by_mcp["clean-mcp"]["classification"], "keep_active")
        self.assertEqual(by_mcp["secret-mcp"]["classification"], "downgrade_to_temp")
        self.assertEqual(by_mcp["secret-mcp"]["plaintextSecretEnvKeys"], ["GITHUB_TOKEN"])
        self.assertEqual(by_mcp["secret-mcp"]["wrapperSecretKeys"], ["MY_API_KEY"])
        self.assertTrue(by_mcp["secret-mcp"]["wrapperBroadPerm"])
        self.assertEqual(by_mcp["broken-on"]["classification"], "broken_enabled")
        self.assertEqual(by_mcp["stale-off"]["classification"], "cleanup_candidate")
        self.assertEqual(by_mcp["stale-off"]["staleDays"], ">90")
        self.assertEqual(res["riskAndHealth"]["securityExposure"]["level"], "high_risk")

        serialized = json.dumps(res, ensure_ascii=False) + "\n" + tune_ai.format_report(res)
        self.assertNotIn(secret_wrapper_val, serialized)
        self.assertNotIn(secret_env_val, serialized)

    def test_window_widening_4x_subagent_and_gemini_md_and_export_stale(self) -> None:
        self._write_config({"plugins": {}, "sidecars": {}, "userSettings": {}})
        self._write_mcp({})

        # Create 2 recent sessions (< 20) and 25 older sessions -> widens automatically
        for i in range(2):
            cid = f"recent-{i}"
            ts = self.now - 2 * 86400
            _write_db(self.app_data / "conversations" / f"{cid}.db", used_tokens=20000 + i * 2000, compactions=1, mtime=ts)
            _write_transcript(
                self.app_data, cid,
                [{
                    "step_index": 0, "type": "PLANNER_RESPONSE", "input_tokens": 2000, "cache_read_tokens": 8000,
                    "tool_calls": [{"name": "invoke_subagent", "args": {"TypeName": '"custom-4x-agent"' if i == 0 else '"research"'}}],
                }],
                ts,
            )
        for i in range(25):
            cid = f"older-{i}"
            ts = self.now - 45 * 86400
            _write_db(self.app_data / "conversations" / f"{cid}.db", used_tokens=22000, mtime=ts)
            _write_transcript(self.app_data, cid, [], ts)

        self.gemini_md.write_text(
            "# 全局说明\n\n@[inline-rule](sub.md)\n\n"
            "按需阅读 ~/.agents/rules/extra.md。\n\n"
            "SSH 主机 10.20.30.40 仅个人使用。\n",
            encoding="utf-8",
        )
        export_dir = self.agents / "letsgo" / "generated" / "gemini"
        export_dir.mkdir(parents=True)
        inst = export_dir / "GEMINI-INSTRUCTIONS.md"
        zfile = export_dir / "letsgo.zip"
        inst.write_text("inst", encoding="utf-8")
        zfile.write_bytes(b"zip")
        os.utime(inst, (self.now - 5000, self.now - 5000))
        os.utime(zfile, (self.now - 5000, self.now - 5000))

        personal_dir = self.agents / "letsgo" / "personal"
        personal_dir.mkdir(parents=True)
        p_idx = personal_dir / "index.md"
        p_idx.write_text("# 个人索引\n", encoding="utf-8")
        os.utime(p_idx, (self.now - 100, self.now - 100))

        with mock.patch.object(tune_ai, "STORAGE_BLOAT_THRESHOLD_BYTES", 100):
            res = tune_ai.run_scan(self._base_args("--days", "30"))

        ew = res["telemetry"]["effectiveWindow"]
        self.assertTrue(ew["widenedToLatest"])
        self.assertEqual(ew["sessionsAnalyzed"], 27)
        self.assertEqual(res["riskAndHealth"]["quotaAndRiskTriggers"]["customSubagentCallsInHistory"], 1)
        gem = res["globalRules"]["geminiMd"]
        self.assertEqual(gem["inlineIncludeCount"], 1)
        self.assertIn("~/.agents/rules/extra.md", gem["plainPathPointers"])
        self.assertTrue(any(h["category"] == "ip_address" for h in gem["privateFactHints"]))
        self.assertNotIn("10.20.30.40", json.dumps(gem, ensure_ascii=False))
        self.assertTrue(res["globalRules"]["personalAndGeminiExport"]["geminiExportStale"])
        self.assertTrue(res["riskAndHealth"]["storage"]["storageBloatWarning"])


if __name__ == "__main__":
    unittest.main()
