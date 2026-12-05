"""测试仓外 Gemini 导出包构建器 export_gemini.py 的打包契约、实体脱敏、降级与凭据阻断。"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import export_gemini  # noqa: E402
import validate  # noqa: E402


class ExportGeminiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="letsgo-gemini-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.personal_dir = self.base / "personal"
        self.out_dir = self.base / "out"
        self.personal_dir.mkdir(parents=True)

    def _write_personal(self, name: str, content: str) -> Path:
        path = self.personal_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_exports_valid_zip_and_instructions_with_private_permissions(self) -> None:
        self._write_personal(
            "index.md",
            "# 私人资料索引\n\n- 主机与 SSH：hosts.md\n- 域名：domains.md\n",
        )
        self._write_personal(
            "hosts.md",
            "## edge-relay（用户声明 2026-12-01）\n\n- SSH 别名：edge-relay\n- 说明：境外中转节点\n",
        )
        self._write_personal(
            "domains.md",
            "## example-lab.org\n\n- 用途：测试域名\n",
        )

        result = export_gemini.export_gemini_bundle(
            repo_root=ROOT,
            personal_dir=self.personal_dir,
            out_dir=self.out_dir,
        )

        self.assertTrue(result.zip_path.is_file())
        self.assertTrue(result.instructions_path.is_file())
        self.assertEqual(stat.S_IMODE(self.out_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(result.zip_path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(result.instructions_path.stat().st_mode), 0o600)

        instructions = result.instructions_path.read_text(encoding="utf-8")
        self.assertIn("简体中文", instructions)
        self.assertIn("sh <<'COMMANDS'", instructions)
        self.assertIn("~/backups/", instructions)
        self.assertLessEqual(len(instructions), 450)

        export_gemini.validate_gemini_zip(result.zip_path)

        with zipfile.ZipFile(result.zip_path) as zf:
            names = set(zf.namelist())
            self.assertIn("SKILL.md", names)
            self.assertIn("references/personal/index.md", names)
            self.assertIn("references/personal/hosts.md", names)
            self.assertIn("references/personal/domains.md", names)
            for member in names:
                self.assertFalse(member.startswith("/"))
                self.assertNotIn("..", Path(member).parts)
                self.assertNotIn("\\", member)

            skill_text = zf.read("SKILL.md").decode("utf-8")
            self.assertNotIn("$ANTIGRAVITY_APP_DATA_DIR", skill_text)
            self.assertNotIn("agy plugin", skill_text)
            self.assertNotIn("agy mcp", skill_text)
            self.assertNotIn("invoke_subagent", skill_text)
            self.assertNotIn("/swarm", skill_text)
            self.assertIn("references/personal/hosts.md", skill_text)
            self.assertIn("references/personal/domains.md", skill_text)

            body = skill_text.split("---\n", 2)[2]
            self.assertLessEqual(len(body.splitlines()), 45)
            fm = validate.parse_simple_yaml(skill_text.split("---\n", 2)[1])
            self.assertEqual(fm.get("name"), "letsgo")
            self.assertLessEqual(len(fm.get("description", "")), 1024)
            for agy_key in ("disable-slash-command", "disable-model-invocation", "user-invocable", "argument-hint", "metadata"):
                self.assertNotIn(agy_key, fm)

    def test_extracts_sanitized_entity_hints_and_respects_no_entity_hints_flag(self) -> None:
        self._write_personal(
            "index.md",
            "- hosts.md\n- domains.md\n- outputs.md\n",
        )
        self._write_personal(
            "hosts.md",
            (
                "# 主机清单\n\n"
                "## `hk-relay`（用户声明 2026-12-01）\n"
                "- SSH 别名：hk-relay-ssh\n"
                "- 地址：203.0.113.42:2222 / [2001:db8::1]\n"
                "- 备用：`ssh ubuntu@backup-node` 192.168.1.10\n"
                "- 探测：`ssh -v probe-box uptime`\n"
                "- 代理：`socks5://socks-gw.internal-only.invalid:1080`\n"
                "- 联系：ops@example-corp.net\n"
                "- 用户：root, admin\n"
                "- 配置路径：/etc/nginx/nginx.conf ~/secrets/key\n"
                "- 服务端口：8443\n"
            ),
        )
        self._write_personal(
            "domains.md",
            (
                "## 概述\n\n"
                "## portal.demo-cloud.org（现场核验 2026-12-02）\n"
                "- 控制台地址：https://panel.internal-only.invalid/login?token=1\n"
                "- 域名：api.demo-cloud.org\n"
            ),
        )
        self._write_personal(
            "outputs.md",
            "## special-notes-vault\n\n- 路径：~/Vault/notes\n",
        )

        res = export_gemini.export_gemini_bundle(
            repo_root=ROOT,
            personal_dir=self.personal_dir,
            out_dir=self.out_dir,
        )
        self.assertIn("hk-relay", res.entity_hints)
        self.assertIn("hk-relay-ssh", res.entity_hints)
        self.assertIn("backup-node", res.entity_hints)
        self.assertIn("probe-box", res.entity_hints)
        self.assertIn("portal.demo-cloud.org", res.entity_hints)
        self.assertIn("api.demo-cloud.org", res.entity_hints)

        hints_joined = " ".join(res.entity_hints)
        for forbidden in (
            "203.0.113.42",
            "2222",
            "2001:db8",
            "192.168.1.10",
            "ops@",
            "ubuntu",
            "root",
            "admin",
            "uptime",
            "socks-gw.internal-only.invalid",
            "/etc/nginx",
            "~/secrets",
            "8443",
            "special-notes-vault",
            "panel.internal-only.invalid",
            "概述",
        ):
            self.assertNotIn(forbidden, hints_joined)

        with zipfile.ZipFile(res.zip_path) as zf:
            fm = validate.parse_simple_yaml(zf.read("SKILL.md").decode("utf-8").split("---\n", 2)[1])
            desc = fm["description"]
            self.assertIn("hk-relay", desc)
            self.assertLessEqual(len(desc), 950)

        # 超多实体时按完整词边界截断，总长严格不超过上限且不出现半截实体。
        many_hosts = "\n".join(f"## long-node-name-item-{i:03d}" for i in range(80))
        self._write_personal("hosts.md", many_hosts + "\n")
        res_many = export_gemini.export_gemini_bundle(
            repo_root=ROOT,
            personal_dir=self.personal_dir,
            out_dir=self.out_dir,
        )
        with zipfile.ZipFile(res_many.zip_path) as zf:
            fm = validate.parse_simple_yaml(zf.read("SKILL.md").decode("utf-8").split("---\n", 2)[1])
            desc = fm["description"]
            self.assertLessEqual(len(desc), 950)
            self.assertFalse(desc.endswith("long-node-name-item-"))

        # CLI --no-entity-hints 开关不注入任何私人实体。
        cli = subprocess.run(
            [
                sys.executable,
                "-B",
                str(SCRIPTS_DIR / "export_gemini.py"),
                "--repo-root",
                str(ROOT),
                "--personal-dir",
                str(self.personal_dir),
                "--out-dir",
                str(self.out_dir),
                "--no-entity-hints",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)
        with zipfile.ZipFile(self.out_dir / "letsgo.zip") as zf:
            fm = validate.parse_simple_yaml(zf.read("SKILL.md").decode("utf-8").split("---\n", 2)[1])
            self.assertNotIn("long-node-name-item-000", fm["description"])
            self.assertNotIn("portal.demo-cloud.org", fm["description"])

    def test_degrades_gracefully_when_personal_dir_missing_or_empty(self) -> None:
        missing_personal = self.base / "not-created-personal"
        cli = subprocess.run(
            [
                sys.executable,
                "-B",
                str(SCRIPTS_DIR / "export_gemini.py"),
                "--repo-root",
                str(ROOT),
                "--personal-dir",
                str(missing_personal),
                "--out-dir",
                str(self.out_dir),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)
        self.assertIn("未检测到本机私人资料", cli.stdout)
        export_gemini.validate_gemini_zip(self.out_dir / "letsgo.zip")
        with zipfile.ZipFile(self.out_dir / "letsgo.zip") as zf:
            self.assertEqual(zf.namelist(), ["SKILL.md"])
            skill_text = zf.read("SKILL.md").decode("utf-8")
            self.assertNotIn("references/personal/", skill_text)

        # index.md 仅引用空白或不存在文件时同样干净降级。
        self._write_personal("index.md", "- 主机：hosts.md\n- 域名：missing.md\n")
        self._write_personal("hosts.md", "   \n\n")
        res = export_gemini.export_gemini_bundle(
            repo_root=ROOT,
            personal_dir=self.personal_dir,
            out_dir=self.out_dir,
        )
        self.assertEqual(res.included_personal_files, ())
        self.assertEqual(res.entity_hints, ())
        export_gemini.validate_gemini_zip(res.zip_path)

    def test_blocks_suspected_credentials_without_echoing_secrets(self) -> None:
        cases = (
            ("private_key", "hosts.md", "## node-a\n-----BEGIN OPENSSH PRIVATE KEY-----\nabcdef\n"),
            ("openai_prefix", "hosts.md", "## node-a\n- key: sk-proj-abcdefghijklmnopqrstuvwxyz123456\n"),
            ("github_pat", "hosts.md", "## node-a\n- pat: github_pat_11ABCDEFG_0123456789abcdefghij\n"),
            ("bearer", "domains.md", "## a.example.com\nAuthorization: Bearer topsecret_token_998877\n"),
            ("password_assign", "hosts.md", "## node-a\npassword: SuperSecretPassword123!\n"),
            ("short_password", "hosts.md", "## node-a\npassword: pass\n"),
            ("bold_password", "hosts.md", "## node-a\n- **password**: BoldSecret99\n"),
            ("cn_password", "hosts.md", "## node-a\n- 密码：MyCnPass88\n"),
        )
        for label, filename, body in cases:
            with self.subTest(case=label):
                # 清理并重置干净的私人资料夹具
                for child in list(self.personal_dir.iterdir()):
                    child.unlink()
                if (self.out_dir / "letsgo.zip").exists():
                    (self.out_dir / "letsgo.zip").unlink()
                self._write_personal("index.md", f"- 资料：{filename}\n")
                self._write_personal(filename, body)

                with self.assertRaises(export_gemini.CredentialLeakError) as ctx:
                    export_gemini.export_gemini_bundle(
                        repo_root=ROOT,
                        personal_dir=self.personal_dir,
                        out_dir=self.out_dir,
                    )
                err_msg = str(ctx.exception)
                self.assertIn(f"{filename}:", err_msg)
                for leak in (
                    "SuperSecretPassword123!",
                    "BoldSecret99",
                    "MyCnPass88",
                    "pass",
                    "topsecret_token_998877",
                    "sk-proj-",
                    "github_pat_",
                    "BEGIN OPENSSH PRIVATE KEY",
                ):
                    self.assertNotIn(leak, err_msg)
                self.assertFalse((self.out_dir / "letsgo.zip").exists())

        # index.md 本身存在疑似凭据时同样阻断。
        for child in list(self.personal_dir.iterdir()):
            child.unlink()
        self._write_personal("index.md", "- 资料：hosts.md\npassword: IndexLeak99\n")
        self._write_personal("hosts.md", "## safe-node\n")
        with self.assertRaises(export_gemini.CredentialLeakError) as idx_ctx:
            export_gemini.export_gemini_bundle(
                repo_root=ROOT,
                personal_dir=self.personal_dir,
                out_dir=self.out_dir,
            )
        self.assertIn("index.md:2", str(idx_ctx.exception))
        self.assertNotIn("IndexLeak99", str(idx_ctx.exception))

        # 安全说明写法（密钥路径 / 无密码 / 禁用口令）不应误报。
        for child in list(self.personal_dir.iterdir()):
            child.unlink()
        self._write_personal("index.md", "- 主机：hosts.md\n")
        self._write_personal(
            "hosts.md",
            (
                "## safe-node\n"
                "- SSH 别名：safe-node\n"
                "- 密钥路径：~/.ssh/id_ed25519\n"
                "- password: 无（仅公钥认证）\n"
                "- token: 禁用\n"
            ),
        )
        safe_res = export_gemini.export_gemini_bundle(
            repo_root=ROOT,
            personal_dir=self.personal_dir,
            out_dir=self.out_dir,
        )
        self.assertTrue(safe_res.zip_path.is_file())

        # CLI 遇到凭据泄露时返回非 0 且 stderr 不输出原文。
        self._write_personal("hosts.md", "## node-a\ntoken: ghp_1234567890abcdefghijklmnop\n")
        (self.out_dir / "letsgo.zip").unlink()
        cli_err = subprocess.run(
            [
                sys.executable,
                "-B",
                str(SCRIPTS_DIR / "export_gemini.py"),
                "--repo-root",
                str(ROOT),
                "--personal-dir",
                str(self.personal_dir),
                "--out-dir",
                str(self.out_dir),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(cli_err.returncode, 0)
        self.assertIn("hosts.md:2", cli_err.stderr)
        self.assertNotIn("ghp_1234567890", cli_err.stderr)
        self.assertFalse((self.out_dir / "letsgo.zip").exists())

    def test_validate_gemini_zip_rejects_bad_archives(self) -> None:
        bad_zip = self.base / "bad.zip"
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("letsgo/SKILL.md", "---\nname: letsgo\ndescription: x\n---\n")
        with self.assertRaisesRegex(ValueError, "root"):
            export_gemini.validate_gemini_zip(bad_zip)

        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("SKILL.md", "---\nname: letsgo\ndescription: x\n---\n[bad](../secret.md)\n")
        with self.assertRaisesRegex(ValueError, "invalid markdown link"):
            export_gemini.validate_gemini_zip(bad_zip)

        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("SKILL.md", "---\nname: letsgo\ndescription: x\n---\n[missing](references/missing.md)\n")
        with self.assertRaisesRegex(ValueError, "broken link"):
            export_gemini.validate_gemini_zip(bad_zip)

        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("SKILL.md", "---\nname: letsgo\ndescription: x\n---\n")
            zf.writestr(".DS_Store", b"junk")
        with self.assertRaisesRegex(ValueError, "forbidden OS/cache"):
            export_gemini.validate_gemini_zip(bad_zip)

        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("SKILL.md", "---\nname: letsgo\ndescription: x\n---\n")
            zf.writestr("../escape.md", "bad")
        with self.assertRaisesRegex(ValueError, "unsafe path"):
            export_gemini.validate_gemini_zip(bad_zip)

        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("SKILL.md", "---\nname: letsgo\ndescription: x\n---\n")
            sym_info = zipfile.ZipInfo("references/personal/link.md")
            sym_info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(sym_info, "/etc/passwd")
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            export_gemini.validate_gemini_zip(bad_zip)

        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("SKILL.md", "---\nname: letsgo\ndescription: x\ndisable-slash-command: true\n---\n")
        with self.assertRaisesRegex(ValueError, "Antigravity-only"):
            export_gemini.validate_gemini_zip(bad_zip)

        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("SKILL.md", "---\nname: letsgo\ndescription: x\n---\nRun agy plugin list\n")
        with self.assertRaisesRegex(ValueError, "Antigravity-specific snippet"):
            export_gemini.validate_gemini_zip(bad_zip)


if __name__ == "__main__":
    unittest.main()
