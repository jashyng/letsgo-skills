"""验证 .githooks/pre-commit 门禁存在性校验与真实 git commit 拦截行为。"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import validate  # noqa: E402


class PreCommitHookTests(unittest.TestCase):
    def _copy_repo(self, dest: Path) -> None:
        for name in ("plugins", "scripts", "docs", ".githooks"):
            src = ROOT / name
            if src.exists():
                shutil.copytree(
                    src,
                    dest / name,
                    symlinks=True,
                    ignore=shutil.ignore_patterns("__pycache__", ".DS_Store", "*.pyc"),
                )
        for name in ("GLOSSARY.md", "README.md", "AGENTS.md", "CHANGELOG.md"):
            shutil.copy2(ROOT / name, dest / name)

    def _git(self, cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.pop("LETSGO_RELEASE_SKIP_TESTS", None)
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            text=True,
            capture_output=True,
            check=check,
            env=env,
        )

    def test_validate_rejects_missing_or_non_executable_pre_commit_hook(self) -> None:
        with tempfile.TemporaryDirectory(prefix="letsgo-hook-validate-") as tmp:
            fixture = Path(tmp)
            self._copy_repo(fixture)

            hook = fixture / ".githooks" / "pre-commit"
            if hook.exists():
                hook.unlink()
            errors_missing = "\n".join(validate.validate_repo(fixture))
            self.assertIn(".githooks/pre-commit", errors_missing)

            hook.parent.mkdir(parents=True, exist_ok=True)
            hook.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            hook.chmod(0o644)
            errors_noexec = "\n".join(validate.validate_repo(fixture))
            self.assertIn(".githooks/pre-commit", errors_noexec)

    def test_pre_commit_hook_blocks_invalid_doc_and_allows_valid_commit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="letsgo-hook-git-") as tmp:
            repo = Path(tmp)
            self._copy_repo(repo)
            hook = repo / ".githooks" / "pre-commit"
            self.assertTrue(hook.is_file(), ".githooks/pre-commit must exist in repo")
            self.assertTrue(os.access(hook, os.X_OK), ".githooks/pre-commit must be executable")

            self._git(repo, "init", "-b", "main")
            self._git(repo, "config", "user.name", "Test User")
            self._git(repo, "config", "user.email", "test@example.com")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "initial")
            self._git(repo, "config", "core.hooksPath", ".githooks")

            readme = repo / "README.md"
            original = readme.read_text(encoding="utf-8")
            readme.write_text(original + "\n[断链](missing.md)\n", encoding="utf-8")
            self._git(repo, "add", "README.md")

            blocked = self._git(repo, "commit", "-m", "test: invalid link", check=False)
            self.assertNotEqual(blocked.returncode, 0, "pre-commit must block broken link commit")
            self.assertIn("broken link", blocked.stdout + blocked.stderr)

            readme.write_text(original + "\n<!-- valid comment -->\n", encoding="utf-8")
            self._git(repo, "add", "README.md")
            allowed = self._git(repo, "commit", "-m", "test: valid doc", check=False)
            self.assertEqual(allowed.returncode, 0, allowed.stdout + allowed.stderr)

    def _run_cli_validate(self, cwd: Path, ci: str | None = None) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["GIT_CONFIG_GLOBAL"] = os.devnull
        env["GIT_CONFIG_NOSYSTEM"] = "1"
        if ci is None:
            env.pop("CI", None)
        else:
            env["CI"] = ci
        return subprocess.run(
            [sys.executable, "scripts/validate.py"],
            cwd=cwd,
            text=True,
            capture_output=True,
            check=False,
            env=env,
        )

    def test_validate_warns_when_git_hooks_unactivated_outside_ci(self) -> None:
        with tempfile.TemporaryDirectory(prefix="letsgo-hook-warn-") as tmp:
            repo = Path(tmp)
            self._copy_repo(repo)

            non_git = self._run_cli_validate(repo)
            self.assertEqual(non_git.returncode, 0, non_git.stdout + non_git.stderr)
            self.assertEqual(non_git.stdout.strip(), "VALIDATION_OK")
            self.assertNotIn("core.hooksPath .githooks", non_git.stderr)

            self._git(repo, "init", "-b", "main")
            self._git(repo, "config", "user.name", "Test User")
            self._git(repo, "config", "user.email", "test@example.com")

            unactivated = self._run_cli_validate(repo)
            self.assertEqual(unactivated.returncode, 0, unactivated.stdout + unactivated.stderr)
            self.assertEqual(unactivated.stdout.strip(), "VALIDATION_OK")
            self.assertIn("[WARN]", unactivated.stderr)
            self.assertIn("core.hooksPath .githooks", unactivated.stderr)

            ci_res = self._run_cli_validate(repo, ci="true")
            self.assertEqual(ci_res.returncode, 0, ci_res.stdout + ci_res.stderr)
            self.assertNotIn("core.hooksPath .githooks", ci_res.stderr)

            self._git(repo, "config", "core.hooksPath", ".githooks")
            activated = self._run_cli_validate(repo)
            self.assertEqual(activated.returncode, 0, activated.stdout + activated.stderr)
            self.assertNotIn("core.hooksPath .githooks", activated.stderr)

    def test_pre_commit_hook_runs_tests_on_plugin_script_change(self) -> None:
        with tempfile.TemporaryDirectory(prefix="letsgo-hook-plugin-py-") as tmp:
            repo = Path(tmp)
            self._copy_repo(repo)
            # 防止临时仓库内的 pre-commit 再次调用本测试造成递归
            (repo / "scripts" / "tests" / "test_pre_commit_hook.py").unlink()

            self._git(repo, "init", "-b", "main")
            self._git(repo, "config", "user.name", "Test User")
            self._git(repo, "config", "user.email", "test@example.com")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "initial")
            self._git(repo, "config", "core.hooksPath", ".githooks")

            audit_py = repo / "plugins" / "letsgo" / "skills" / "tune-ai" / "scripts" / "_audit.py"
            orig = audit_py.read_text(encoding="utf-8")
            audit_py.write_text(
                orig.replace("POWERTOOLS_ARCHIVE_MAX_REQUESTS = 20000", "POWERTOOLS_ARCHIVE_MAX_REQUESTS = 999999"),
                encoding="utf-8",
            )
            self._git(repo, "add", str(audit_py.relative_to(repo)))

            blocked = self._git(repo, "commit", "-m", "test: break plugin script threshold", check=False)
            self.assertNotEqual(blocked.returncode, 0, "pre-commit must run unit tests on plugin script changes")
            self.assertIn("FAILED", blocked.stdout + blocked.stderr)


if __name__ == "__main__":
    unittest.main()
