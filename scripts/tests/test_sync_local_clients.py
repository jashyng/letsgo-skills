"""使用隔离桩命令测试本机 Antigravity 同步与核验脚本 sync-local-clients.sh。"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "sync-local-clients.sh"


class SyncLocalClientsTests(unittest.TestCase):
    def _create_fixture(self, version: str = "0.0.15") -> tuple[Path, Path, Path]:
        temp = tempfile.TemporaryDirectory(prefix="letsgo-sync-test-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)

        repo = base / "repo"
        plugin_dir = repo / "plugins" / "letsgo"
        plugin_dir.mkdir(parents=True)
        (plugin_dir / "plugin.json").write_text(
            json.dumps({"name": "letsgo", "version": version}),
            encoding="utf-8",
        )

        bin_dir = base / "bin"
        bin_dir.mkdir()
        log_file = base / "calls.log"
        log_file.write_text("", encoding="utf-8")
        return repo, bin_dir, log_file

    def _write_stub(self, bin_dir: Path, name: str, body: str) -> Path:
        path = bin_dir / name
        path.write_text(f"#!/bin/sh\nset -eu\n{body}\n", encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

    def _run_sync(
        self,
        repo: Path,
        agy_bin: Path | str,
        *args: str,
        extra_env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["LETSGO_REPO_ROOT"] = str(repo)
        env["AGY_BIN"] = str(agy_bin)
        env.setdefault("LETSGO_GEMINI_OUT_DIR", "")
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ["sh", str(SCRIPT), *args],
            cwd=repo,
            text=True,
            capture_output=True,
            check=False,
            env=env,
        )

    def test_sync_updates_and_verifies_antigravity(self) -> None:
        repo, bin_dir, log_file = self._create_fixture("0.0.15")
        state_file = repo.parent / "agy_ver"
        state_file.write_text("0.0.14", encoding="utf-8")

        agy = self._write_stub(
            bin_dir,
            "agy",
            f'''printf 'agy %s\\n' "$*" >> {str(log_file)!r}
ver=$(cat {str(state_file)!r})
if [ "$1" = "plugin" ] && [ "$2" = "install" ]; then
  printf '0.0.15' > {str(state_file)!r}
  exit 0
fi
if [ "$1" = "plugin" ] && [ "$2" = "list" ]; then
  printf -- '- letsgo (enabled, %s)\\n' "$ver"
  exit 0
fi''',
        )

        res = self._run_sync(repo, agy)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("0.0.15", res.stdout)
        self.assertIn("新会话", res.stdout)
        calls = log_file.read_text(encoding="utf-8")
        self.assertIn(f"agy plugin install {repo / 'plugins' / 'letsgo'}", calls)

    def test_sync_skips_missing_cli_and_uninstalled_plugin(self) -> None:
        repo, bin_dir, log_file = self._create_fixture("0.0.15")
        agy = self._write_stub(
            bin_dir,
            "agy",
            f'''printf 'agy %s\\n' "$*" >> {str(log_file)!r}
if [ "$1" = "plugin" ] && [ "$2" = "list" ]; then
  echo "- other (enabled, 1.0.0)"
fi''',
        )

        res = self._run_sync(repo, agy)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("跳过", res.stdout)
        self.assertNotIn("plugin install", log_file.read_text(encoding="utf-8"))

        res_no_bin = self._run_sync(repo, "")
        self.assertEqual(res_no_bin.returncode, 0, res_no_bin.stdout + res_no_bin.stderr)
        self.assertIn("跳过（未安装 CLI）", res_no_bin.stdout)

    def test_sync_fails_when_verified_version_mismatches(self) -> None:
        repo, bin_dir, _ = self._create_fixture("0.0.15")
        agy = self._write_stub(
            bin_dir,
            "agy",
            '''if [ "$1" = "plugin" ] && [ "$2" = "list" ]; then
  echo "- letsgo (enabled, 0.0.14)"
fi''',
        )
        res = self._run_sync(repo, agy)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("Antigravity", res.stdout + res.stderr)

    def test_check_only_verifies_without_running_updates(self) -> None:
        repo, bin_dir, log_file = self._create_fixture("0.0.15")
        agy = self._write_stub(
            bin_dir,
            "agy",
            f'''printf 'agy %s\\n' "$*" >> {str(log_file)!r}
echo "- letsgo (enabled, 0.0.15)"''',
        )

        res = self._run_sync(repo, agy, "--check-only")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        calls = log_file.read_text(encoding="utf-8")
        self.assertNotIn("install", calls)

    def test_sync_refreshes_gemini_export_and_skips_in_check_only(self) -> None:
        repo, bin_dir, _ = self._create_fixture("0.0.22")
        (repo / "scripts").mkdir(parents=True)
        for script_name in ("export_gemini.py", "validate.py", "changelog_guard.py"):
            shutil.copy2(ROOT / "scripts" / script_name, repo / "scripts" / script_name)
        shutil.copytree(
            ROOT / "plugins" / "letsgo" / "skills" / "letsgo",
            repo / "plugins" / "letsgo" / "skills" / "letsgo",
        )

        personal_dir = repo.parent / "personal"
        personal_dir.mkdir()
        (personal_dir / "index.md").write_text("- 主机：hosts.md\n", encoding="utf-8")
        (personal_dir / "hosts.md").write_text("## stub-node\n- SSH 别名：stub-node\n", encoding="utf-8")
        gemini_out = repo.parent / "gemini-out"

        agy = self._write_stub(
            bin_dir,
            "agy",
            '''if [ "$1" = "plugin" ] && [ "$2" = "list" ]; then
  echo "- letsgo (enabled, 0.0.22)"
fi''',
        )
        extra_env = {
            "LETSGO_PERSONAL_DIR": str(personal_dir),
            "LETSGO_GEMINI_OUT_DIR": str(gemini_out),
        }

        check_res = self._run_sync(repo, agy, "--check-only", extra_env=extra_env)
        self.assertEqual(check_res.returncode, 0, check_res.stdout + check_res.stderr)
        self.assertFalse(gemini_out.exists())

        sync_res = self._run_sync(repo, agy, extra_env=extra_env)
        self.assertEqual(sync_res.returncode, 0, sync_res.stdout + sync_res.stderr)
        self.assertIn("Gemini 导出包", sync_res.stdout)
        self.assertTrue((gemini_out / "letsgo.zip").is_file())
        self.assertTrue((gemini_out / "GEMINI-INSTRUCTIONS.md").is_file())


if __name__ == "__main__":
    unittest.main()
