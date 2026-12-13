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

    def _git(self, repo: Path, *args: str) -> None:
        env = {
            k: v for k, v in os.environ.items()
            if k not in {
                "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX",
            }
        }
        subprocess.run(["git", "-C", str(repo), *args], check=True, env=env)

    def _assert_recommendation_surfaces(self, res: dict) -> None:
        for sec in ("p0", "p1", "p2", "keep"):
            for item in res["recommendations"][sec]:
                self.assertIn(item.get("surface"), {"client_runtime", "global_rules", "repo_rules"})
                self.assertTrue(str(item.get("surfaceLabel", "")).startswith("["))

    def test_default_includes_current_repo_subdir_and_aliases(self) -> None:
        self.gemini_md.write_text("# 全局规则\n\n## 重复章节\n\n内容。\n", encoding="utf-8")
        self._write_config({"plugins": {}, "sidecars": {}, "userSettings": {}})
        self._write_mcp({})

        repo_a = self.root / "repo_a"
        repo_b = self.root / "repo_b"
        for r in (repo_a, repo_b):
            r.mkdir()
            self._git(r, "init", "-q")
        (repo_a / "AGENTS.md").write_text(
            "## 重复章节\n\n[断链](missing.md)\n" + ("x" * 24500),
            encoding="utf-8",
        )
        (repo_a / ".agents" / "agents").mkdir(parents=True)
        (repo_a / ".agents" / "agents" / "expensive.md").write_text("---\nname: exp\n---\n", encoding="utf-8")
        (repo_a / "_agents" / "rules").mkdir(parents=True)
        (repo_a / "_agents" / "rules" / "style.md").write_text("# 仓库样式\n", encoding="utf-8")
        (repo_a / "_agent" / "skills" / "local").mkdir(parents=True)
        (repo_a / "_agent" / "skills" / "local" / "SKILL.md").write_text("---\nname: local\n---\n", encoding="utf-8")
        (repo_a / "src").mkdir()
        (repo_a / "src" / "app.py").write_text("SECRET_BUSINESS = 1\n", encoding="utf-8")
        (repo_a / "GLOSSARY.md").write_text("# 业务术语\n", encoding="utf-8")
        (repo_b / "GEMINI.md").write_text("# Repo B AI\n\n@[inline](sub.md)\n", encoding="utf-8")

        orig_cwd = Path.cwd()
        os.chdir(repo_a / "src")
        try:
            default_res = tune_ai.run_scan(self._base_args())
            self.assertTrue(default_res["scope"]["includeRepos"])
            self.assertTrue(default_res["scope"]["defaultRepoIncluded"])
            self.assertFalse(default_res["scope"]["nonGitCwdSkipped"])
            self.assertEqual(default_res["scope"]["surfaces"], ["客户端运行面", "全局规则面", "仓库规则面"])
            self.assertEqual(len(default_res["repos"]), 1)
            ra = default_res["repos"][0]
            self.assertEqual(Path(ra["path"]), repo_a.resolve())
            rel_files = {f["relPath"] for f in ra["files"]}
            self.assertIn("AGENTS.md", rel_files)
            self.assertIn("_agents/rules/style.md", rel_files)
            self.assertIn("_agent/skills/local/SKILL.md", rel_files)
            self.assertNotIn("src/app.py", rel_files)
            self.assertNotIn("GLOSSARY.md", rel_files)
            agents_doc = next(f for f in ra["files"] if f["relPath"] == "AGENTS.md")
            self.assertTrue(agents_doc["over24kbCap"])
            self.assertEqual(agents_doc["brokenLinks"], ["missing.md"])
            self.assertEqual(agents_doc["duplicateGlobalHeadings"], ["重复章节"])
            self.assertEqual(ra["customAgents"], [".agents/agents/expensive.md"])
            self.assertTrue(any(item["kind"] == "repo_custom_agents" for item in default_res["recommendations"]["p0"]))
            self._assert_recommendation_surfaces(default_res)
            report_text = tune_ai.format_report(default_res)
            self.assertIn("范围：客户端运行面 / 全局规则面 / 仓库规则面", report_text)
            self.assertIn("[仓库规则面:repo_a]", report_text)

            # --repo / --repos 在默认当前仓基础上追加并归一化子目录去重
            append_res = tune_ai.run_scan(
                self._base_args("--repos", f"{repo_a / 'src'},{repo_b}", "--repo", str(self.root / "missing"))
            )
            self.assertEqual(len(append_res["repos"]), 3)
            self.assertEqual(Path(append_res["repos"][0]["path"]), repo_a.resolve())
            self.assertEqual(Path(append_res["repos"][1]["path"]), repo_b.resolve())
            self.assertFalse(append_res["repos"][2]["exists"])

            # --no-repo 跳过所有仓库；--no-repo + --repo 仅扫指定其他仓
            no_repo_res = tune_ai.run_scan(self._base_args("--no-repo"))
            self.assertFalse(no_repo_res["scope"]["includeRepos"])
            self.assertTrue(no_repo_res["scope"]["noRepoFlag"])
            self.assertEqual(no_repo_res["scope"]["surfaces"], ["客户端运行面", "全局规则面"])
            self.assertEqual(no_repo_res["repos"], [])
            self.assertIn("已按 --no-repo 跳过", tune_ai.format_report(no_repo_res))

            only_b_res = tune_ai.run_scan(self._base_args("--no-repo", "--repo", str(repo_b)))
            self.assertEqual([Path(r["path"]) for r in only_b_res["repos"]], [repo_b.resolve()])
            self.assertFalse(only_b_res["scope"]["defaultRepoIncluded"])
        finally:
            os.chdir(orig_cwd)

    def test_git_worktree_non_git_cwd_and_home_rejection(self) -> None:
        self._write_config({"plugins": {}, "sidecars": {}, "userSettings": {}})
        self._write_mcp({})

        # 1. 非 Git 目录安全退回，且拒绝扫描家目录
        non_git_dir = self.root / "plain_workspace"
        non_git_dir.mkdir()
        (non_git_dir / "AGENTS.md").write_text("# should not scan\n", encoding="utf-8")
        (self.home / "AGENTS.md").write_text("# home should not scan\n", encoding="utf-8")

        orig_cwd = Path.cwd()
        os.chdir(non_git_dir)
        try:
            non_git_res = tune_ai.run_scan(self._base_args())
            self.assertFalse(non_git_res["scope"]["includeRepos"])
            self.assertTrue(non_git_res["scope"]["nonGitCwdSkipped"])
            self.assertEqual(non_git_res["repos"], [])
            self.assertIn("当前目录非 Git 仓库，未自动纳入仓库规则面", tune_ai.format_report(non_git_res))

            home_res = tune_ai.run_scan(self._base_args("--no-repo", "--repo", str(self.home)))
            self.assertEqual(len(home_res["repos"]), 1)
            self.assertTrue(home_res["repos"][0]["rejected"])
            self.assertFalse(home_res["repos"][0]["exists"])
            self.assertTrue(
                any(item["kind"] == "repo_rejected" and item["surface"] == "repo_rules" for item in home_res["recommendations"]["p2"])
            )
            self.assertFalse(any(item["kind"] == "repo_ai_audit" for item in home_res["recommendations"]["p2"]))
            self.assertIn("(已拒绝)", tune_ai.format_report(home_res))
        finally:
            os.chdir(orig_cwd)

        # 2. Git worktree 默认只定位当前 worktree，不越界到主仓
        main_repo = self.root / "main_repo"
        main_repo.mkdir()
        self._git(main_repo, "init", "-q")
        self._git(main_repo, "config", "user.email", "test@example.com")
        self._git(main_repo, "config", "user.name", "Test")
        (main_repo / "README.md").write_text("main\n", encoding="utf-8")
        self._git(main_repo, "add", "README.md")
        self._git(main_repo, "commit", "-q", "-m", "init")
        (main_repo / "CLAUDE.md").write_text("# main only untracked\n", encoding="utf-8")

        wt_repo = self.root / "wt_repo"
        self._git(main_repo, "worktree", "add", "-q", str(wt_repo), "-b", "wt-branch")
        (wt_repo / "AGENTS.md").write_text("# worktree only\n", encoding="utf-8")

        os.chdir(wt_repo)
        try:
            wt_res = tune_ai.run_scan(self._base_args())
            self.assertEqual([Path(r["path"]) for r in wt_res["repos"]], [wt_repo.resolve()])
            wt_files = {f["relPath"] for f in wt_res["repos"][0]["files"]}
            self.assertIn("AGENTS.md", wt_files)
            self.assertNotIn("CLAUDE.md", wt_files)
        finally:
            os.chdir(orig_cwd)

    def test_standalone_skills_belong_to_client_runtime_surface(self) -> None:
        self._write_config({"plugins": {}, "sidecars": {}, "userSettings": {}})
        self._write_mcp({})
        _write_skill(self.config / "skills" / "solo-implicit" / "SKILL.md", "solo-implicit", "独立隐式描述")
        _write_skill(self.config / "skills" / "solo-explicit" / "SKILL.md", "solo-explicit", "独立显式", explicit=True)

        res = tune_ai.run_scan(self._base_args("--no-repo"))
        self.assertNotIn("standaloneSkills", res["globalRules"])
        self.assertEqual(len(res["standaloneSkills"]), 2)
        self.assertEqual(res["residentLoad"]["standaloneImplicitSkillsCount"], 1)
        self.assertGreater(res["residentLoad"]["standaloneImplicitDescBytes"], 0)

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

        res = tune_ai.run_scan(self._base_args("--no-repo"))
        self._assert_recommendation_surfaces(res)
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
        neutral_res = tune_ai.run_scan(self._base_args("--no-repo"))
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

        res = tune_ai.run_scan(self._base_args("--no-repo"))
        self._assert_recommendation_surfaces(res)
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
            res = tune_ai.run_scan(self._base_args("--no-repo", "--days", "30"))
        self._assert_recommendation_surfaces(res)
        report_text = tune_ai.format_report(res)
        self.assertIn("[全局规则面]", report_text)
        self.assertIn("[客户端运行面]", report_text)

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

    def test_powertools_over_archive_cap_warns_while_keeping_clean_option(self) -> None:
        self._write_config({"plugins": {}, "sidecars": {}, "userSettings": {}})
        self._write_mcp({})

        pt_dir = self.app_data / "plugin_data" / "agy-powertools"
        pt_dir.mkdir(parents=True)
        (pt_dir / "account-timeline.json").write_text('[{"email":"a@example.com","sinceMs":1700000000000}]', encoding="utf-8")
        # Create > 20,000 events across db-events-cache.json to trigger Powertools archive cap warning
        events = [{"id": f"evt-{i}", "timestampMs": 1700000000000 + i} for i in range(20005)]
        (pt_dir / "db-events-cache.json").write_text(
            json.dumps({"version": 4, "files": {"s1.db": {"stamp": "1", "events": events}}}),
            encoding="utf-8",
        )

        with mock.patch.object(tune_ai, "STORAGE_BLOAT_THRESHOLD_BYTES", 100):
            res = tune_ai.run_scan(self._base_args("--no-repo"))
        self._assert_recommendation_surfaces(res)

        pt_info = res["riskAndHealth"]["storage"]["powertoolsTelemetry"]
        self.assertTrue(pt_info["present"])
        self.assertEqual(pt_info["archiveCap"], 20000)
        self.assertGreaterEqual(pt_info["estimatedRequests"], 20005)
        self.assertTrue(pt_info["overArchiveCap"])

        p2_items = res["recommendations"]["p2"]
        bloat = next(i for i in p2_items if i["kind"] == "storage_bloat")
        self.assertIn("agy conversations clean", bloat["summary"])
        self.assertIn("--backup-powertools", bloat["summary"])
        self.assertIn("20000", bloat["summary"].replace(",", ""))
        self.assertTrue(any(i["kind"] == "powertools_telemetry_guard" for i in p2_items))

        report_text = tune_ai.format_report(res)
        self.assertIn("2 万归档上限", report_text)
        self.assertIn("agy conversations clean", report_text)

    def test_backup_powertools_telemetry_copies_core_and_legacy_with_private_perms(self) -> None:
        # 1. 无 Powertools 文件时不创建空备份目录
        empty_res = tune_ai.backup_powertools_telemetry(
            home=self.home,
            app_data_dir=self.app_data,
            cli_data_dir=self.cli_data,
            now_ts=self.now,
        )
        self.assertFalse(empty_res["backedUp"])
        self.assertIsNone(empty_res["backupDir"])
        self.assertFalse((self.home / "backups").exists())

        # 2. 构造 app/cli 核心文件与旧版账本文件，通过 CLI --backup-powertools --json 触发
        app_pt = self.app_data / "plugin_data" / "agy-powertools"
        cli_pt = self.cli_data / "plugin_data" / "agy-powertools"
        app_pt.mkdir(parents=True)
        cli_pt.mkdir(parents=True)
        (app_pt / "account-timeline.json").write_text('[{"email":"user@example.com","sinceMs":1}]', encoding="utf-8")
        (app_pt / "usage-history-cache.json").write_text('[{"id":"r1"}]', encoding="utf-8")
        (cli_pt / "db-events-cache.json").write_text('{"version":4,"files":{}}', encoding="utf-8")
        (self.app_data / "token_usage_archive_v2.json").write_text('{"version":2}', encoding="utf-8")
        (self.app_data / "token_usage_archive_legacy.json").write_text('{"legacy":1}', encoding="utf-8")
        (self.app_data / "pricing_ledger_v1.json").write_text('{"version":1}', encoding="utf-8")
        ledgers = self.app_data / "account_ledgers"
        ledgers.mkdir()
        (ledgers / "u1.json").write_text('{"cost":12}', encoding="utf-8")

        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = tune_ai.main(self._base_args("--backup-powertools", "--json"))
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertTrue(out["backedUp"])
        bdir = Path(out["backupAbsPath"])
        self.assertTrue(bdir.is_dir())
        self.assertEqual(bdir.stat().st_mode & 0o777, 0o700)
        for rel in (
            "app/account-timeline.json",
            "app/usage-history-cache.json",
            "cli/db-events-cache.json",
            "legacy/token_usage_archive_v2.json",
            "legacy/token_usage_archive_legacy.json",
            "legacy/pricing_ledger_v1.json",
            "legacy/account_ledgers/u1.json",
            "manifest.json",
        ):
            target = bdir / rel
            self.assertTrue(target.is_file(), f"missing backup file: {rel}")
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        manifest = json.loads((bdir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["fileCount"], 7)


if __name__ == "__main__":
    unittest.main()
