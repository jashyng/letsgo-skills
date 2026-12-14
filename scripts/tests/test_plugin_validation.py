"""在隔离副本中验证 letsgo Antigravity 插件校验门。"""

from __future__ import annotations

import json
import os
import re
import shutil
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

SKILLS = "plugins/letsgo/skills"
MANIFEST = "plugins/letsgo/plugin.json"


class PluginValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="letsgo-validator-test-")
        self.addCleanup(self.temp.cleanup)
        self.fixture = Path(self.temp.name)
        for name in ("plugins", "scripts", "docs", ".githooks"):
            shutil.copytree(
                ROOT / name,
                self.fixture / name,
                symlinks=True,
                ignore=shutil.ignore_patterns("__pycache__", ".DS_Store", "*.pyc"),
            )
        for name in ("GLOSSARY.md", "README.md", "AGENTS.md", "CHANGELOG.md"):
            shutil.copy2(ROOT / name, self.fixture / name)

    def run_validation(self, *, include_shellcheck: bool = False) -> list[str]:
        return validate.validate_repo(self.fixture, include_shellcheck=include_shellcheck)

    def run_cli_validate(self, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "scripts/validate.py"],
            cwd=self.fixture,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

    def make_fake_shellcheck_dir(self, exit_code: int, message: str = "") -> Path:
        bin_dir = Path(self.temp.name) / f"fake-bin-{exit_code}"
        bin_dir.mkdir(parents=True, exist_ok=True)
        script = bin_dir / "shellcheck"
        body = f"#!/bin/sh\nprintf '%s\\n' {message!r} >&2\nexit {exit_code}\n" if message else f"#!/bin/sh\nexit {exit_code}\n"
        script.write_text(body, encoding="utf-8")
        script.chmod(0o755)
        return bin_dir

    def assertRejected(self, message: str) -> None:
        errors = self.run_validation()
        self.assertTrue(errors, f"expected validation error containing {message!r}, but passed")
        self.assertIn(message, "\n".join(errors))

    def edit(self, relative: str, old: str, new: str) -> None:
        path = self.fixture / relative
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def replace_all(self, relative: str, old: str, new: str) -> None:
        path = self.fixture / relative
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def append(self, relative: str, text: str) -> None:
        with (self.fixture / relative).open("a", encoding="utf-8") as stream:
            stream.write(text)

    def test_valid_plugin_passes(self) -> None:
        self.assertEqual(self.run_validation(include_shellcheck=True), [])

    def test_cli_entrypoint_reports_ok_and_errors(self) -> None:
        ok_res = self.run_cli_validate()
        self.assertEqual(ok_res.returncode, 0, ok_res.stdout + ok_res.stderr)
        self.assertEqual(ok_res.stdout.strip(), "VALIDATION_OK")

        self.append(f"{SKILLS}/letsgo/SKILL.md", "\n[缺失](references/missing.md)\n")
        err_res = self.run_cli_validate()
        self.assertNotEqual(err_res.returncode, 0)
        self.assertIn("ERROR: broken link", err_res.stdout)

    def test_unexpected_skill_is_rejected(self) -> None:
        shutil.copytree(self.fixture / SKILLS / "stepping-doit", self.fixture / SKILLS / "tell-me")
        self.assertRejected("skills must be exactly")

    def test_codex_copy_directory_is_rejected(self) -> None:
        shutil.copytree(self.fixture / SKILLS, self.fixture / "plugins/letsgo/skills-codex")
        self.assertRejected("retired directory must not exist: plugins/letsgo/skills-codex")

    def test_plugin_agents_and_openai_yaml_are_rejected(self) -> None:
        agents_dir = self.fixture / "plugins/letsgo/agents"
        agents_dir.mkdir()
        (agents_dir / "custom.md").write_text("---\nname: custom\n---\n", encoding="utf-8")
        self.assertRejected("plugin must not contain agents/: custom agents trigger 4x quota billing")
        shutil.rmtree(agents_dir)

        skill_agents = self.fixture / SKILLS / "guide-me" / "agents"
        skill_agents.mkdir()
        (skill_agents / "openai.yaml").write_text("interface:\n  display_name: x\n", encoding="utf-8")
        self.assertRejected("retired Codex metadata or custom agent dir must not exist")

    def test_retired_multihost_and_marketplace_artifacts_are_rejected(self) -> None:
        for rel in (
            "CLAUDE.md",
            ".claude-plugin/marketplace.json",
            ".agents/plugins/marketplace.json",
            "plugins/letsgo/.claude-plugin/plugin.json",
            "plugins/letsgo/.codex-plugin/plugin.json",
            "plugins/letsgo/.antigravity-plugin/plugin.json",
        ):
            with self.subTest(artifact=rel):
                target = self.fixture / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("{}", encoding="utf-8")
                top_rel = rel.split("/")[0] if rel in {"CLAUDE.md"} else "/".join(rel.split("/")[:3]) if rel.startswith("plugins/") else rel.split("/")[0]
                try:
                    self.assertRejected(f"retired multi-host/marketplace artifact must not exist: {top_rel}")
                finally:
                    if target.parent == self.fixture:
                        target.unlink()
                    else:
                        remove_root = self.fixture / top_rel
                        if remove_root.is_dir():
                            shutil.rmtree(remove_root)
                        elif remove_root.exists():
                            remove_root.unlink()

    def test_skill_name_prefix_is_checked(self) -> None:
        self.edit(f"{SKILLS}/stepping-begin/SKILL.md", 'name: "letsgo:stepping-begin"', "name: stepping-begin")
        self.assertRejected("name must be 'letsgo:stepping-begin'")

    def test_rules_skill_must_stay_hidden_from_slash_menu(self) -> None:
        rel = f"{SKILLS}/letsgo/SKILL.md"
        path = self.fixture / rel
        original = path.read_text(encoding="utf-8")
        try:
            self.edit(rel, "disable-slash-command: true\n", "")
            self.assertRejected("must be implicit and hidden")
        finally:
            path.write_text(original, encoding="utf-8")

        for extra in (
            "disable-model-invocation: true\n",
            "user-invocable: false\n",
            'metadata:\n  short-description: "x"\n',
        ):
            with self.subTest(extra=extra):
                try:
                    self.edit(rel, "disable-slash-command: true\n", f"disable-slash-command: true\n{extra}")
                    expected = (
                        "retired Claude Code field user-invocable"
                        if "user-invocable" in extra
                        else "must be implicit and hidden"
                    )
                    self.assertRejected(expected)
                finally:
                    path.write_text(original, encoding="utf-8")

        explicit_rel = f"{SKILLS}/stepping-begin/SKILL.md"
        explicit_path = self.fixture / explicit_rel
        explicit_orig = explicit_path.read_text(encoding="utf-8")
        try:
            self.edit(explicit_rel, "disable-model-invocation: true\n", "disable-model-invocation: true\nuser-invocable: false\n")
            self.assertRejected("retired Claude Code field user-invocable")
        finally:
            explicit_path.write_text(explicit_orig, encoding="utf-8")

    def test_letsgo_skill_must_link_temp_capabilities(self) -> None:
        self.replace_all(f"{SKILLS}/letsgo/SKILL.md", "(references/temp-capabilities.md)", "(references/language.md)")
        self.assertRejected("letsgo: missing route references/temp-capabilities.md")

    def test_letsgo_skill_must_link_orchestration(self) -> None:
        self.replace_all(f"{SKILLS}/letsgo/SKILL.md", "(references/orchestration.md)", "(references/language.md)")
        self.assertRejected("letsgo: missing route references/orchestration.md")

    def test_letsgo_skill_must_link_swarm_ops(self) -> None:
        self.replace_all(f"{SKILLS}/letsgo/SKILL.md", "(references/swarm-ops.md)", "(references/language.md)")
        self.assertRejected("letsgo: missing route references/swarm-ops.md")

    def test_explicit_skill_must_disable_model_invocation(self) -> None:
        self.edit(f"{SKILLS}/stepping-doit/SKILL.md", "disable-model-invocation: true\n", "")
        self.assertRejected("stepping-doit: must be explicit-only")

    def test_nested_skill_cannot_appear_in_menu(self) -> None:
        (self.fixture / SKILLS / "letsgo/references/SKILL.md").write_text("---\nname: hidden\ndescription: hidden\n---\n")
        self.assertRejected("nested discoverable metadata")

    def test_stepping_must_link_workflow(self) -> None:
        self.replace_all(f"{SKILLS}/stepping-begin/SKILL.md", "(../letsgo/references/stepping/workflow.md)", "(../letsgo/SKILL.md)")
        self.assertRejected("missing route ../letsgo/references/stepping/workflow.md")

    def test_take_notes_skill_must_link_language(self) -> None:
        self.replace_all(f"{SKILLS}/take-notes/SKILL.md", "(../letsgo/references/language.md)", "(../letsgo/SKILL.md)")
        self.assertRejected("take-notes: missing route ../letsgo/references/language.md")

    def test_take_notes_skill_must_be_explicit(self) -> None:
        self.edit(f"{SKILLS}/take-notes/SKILL.md", "disable-model-invocation: true\n", "")
        self.assertRejected("take-notes: must be explicit-only")

    def test_cad_qto_skill_must_link_language(self) -> None:
        self.replace_all(f"{SKILLS}/cad-qto/SKILL.md", "(../letsgo/references/language.md)", "(../letsgo/SKILL.md)")
        self.assertRejected("cad-qto: missing route ../letsgo/references/language.md")

    def test_cad_qto_skill_must_be_explicit(self) -> None:
        self.edit(f"{SKILLS}/cad-qto/SKILL.md", "disable-model-invocation: true\n", "")
        self.assertRejected("cad-qto: must be explicit-only")

    def test_advance_skills_must_be_explicit(self) -> None:
        for skill in ("guide-me",):
            with self.subTest(skill=skill):
                rel = f"{SKILLS}/{skill}/SKILL.md"
                path = self.fixture / rel
                original = path.read_text(encoding="utf-8")
                try:
                    self.edit(rel, "disable-model-invocation: true\n", "")
                    self.assertRejected(f"{skill}: must be explicit-only")
                finally:
                    path.write_text(original, encoding="utf-8")

    def test_advance_skills_must_link_required_routes(self) -> None:
        cases = (
            ("(../letsgo/references/language.md)", "../letsgo/references/language.md"),
            ("(../letsgo/references/advance/core.md)", "../letsgo/references/advance/core.md"),
            ("(../letsgo/references/advance/kickoff.md)", "../letsgo/references/advance/kickoff.md"),
            ("(../letsgo/references/orchestration.md)", "../letsgo/references/orchestration.md"),
        )
        for skill in ("guide-me",):
            rel = f"{SKILLS}/{skill}/SKILL.md"
            path = self.fixture / rel
            original = path.read_text(encoding="utf-8")
            for target, route in cases:
                with self.subTest(skill=skill, route=route):
                    try:
                        self.replace_all(rel, target, "(../letsgo/SKILL.md)")
                        self.assertRejected(f"{skill}: missing route {route}")
                    finally:
                        path.write_text(original, encoding="utf-8")

    def test_prove_it_skill_must_link_language(self) -> None:
        self.replace_all(f"{SKILLS}/prove-it/SKILL.md", "(../letsgo/references/language.md)", "(../letsgo/SKILL.md)")
        self.assertRejected("prove-it: missing route ../letsgo/references/language.md")

    def test_prove_it_skill_must_be_explicit(self) -> None:
        self.edit(f"{SKILLS}/prove-it/SKILL.md", "disable-model-invocation: true\n", "")
        self.assertRejected("prove-it: must be explicit-only")

    def test_try_swarm_skill_must_link_language(self) -> None:
        self.replace_all(f"{SKILLS}/try-swarm/SKILL.md", "(../letsgo/references/language.md)", "(../letsgo/SKILL.md)")
        self.assertRejected("try-swarm: missing route ../letsgo/references/language.md")

    def test_try_swarm_skill_must_link_orchestration(self) -> None:
        self.replace_all(f"{SKILLS}/try-swarm/SKILL.md", "(../letsgo/references/orchestration.md)", "(../letsgo/SKILL.md)")
        self.assertRejected("try-swarm: missing route ../letsgo/references/orchestration.md")

    def test_try_swarm_skill_must_link_swarm_ops(self) -> None:
        self.replace_all(f"{SKILLS}/try-swarm/SKILL.md", "(../letsgo/references/swarm-ops.md)", "(../letsgo/SKILL.md)")
        self.assertRejected("try-swarm: missing route ../letsgo/references/swarm-ops.md")

    def test_try_swarm_skill_must_be_explicit(self) -> None:
        self.edit(f"{SKILLS}/try-swarm/SKILL.md", "disable-model-invocation: true\n", "")
        self.assertRejected("try-swarm: must be explicit-only")

    def test_git_wrap_skill_must_link_language(self) -> None:
        self.replace_all(f"{SKILLS}/git-wrap/SKILL.md", "(../letsgo/references/language.md)", "(../letsgo/SKILL.md)")
        self.assertRejected("git-wrap: missing route ../letsgo/references/language.md")

    def test_git_wrap_skill_must_link_change_safety(self) -> None:
        self.replace_all(f"{SKILLS}/git-wrap/SKILL.md", "(../letsgo/references/change-safety.md)", "(../letsgo/SKILL.md)")
        self.assertRejected("git-wrap: missing route ../letsgo/references/change-safety.md")

    def test_git_wrap_skill_must_be_explicit(self) -> None:
        self.edit(f"{SKILLS}/git-wrap/SKILL.md", "disable-model-invocation: true\n", "")
        self.assertRejected("git-wrap: must be explicit-only")

    def test_new_skills_must_be_explicit_and_link_required_routes(self) -> None:
        for skill in ("context-viewer", "script-it", "help", "tune-ai", "work-mode"):
            with self.subTest(explicit=skill):
                rel = f"{SKILLS}/{skill}/SKILL.md"
                path = self.fixture / rel
                original = path.read_text(encoding="utf-8")
                try:
                    self.edit(rel, "disable-model-invocation: true\n", "")
                    self.assertRejected(f"{skill}: must be explicit-only")
                finally:
                    path.write_text(original, encoding="utf-8")

        route_cases = (
            ("context-viewer", "(../letsgo/references/language.md)", "../letsgo/references/language.md"),
            ("script-it", "(../letsgo/references/language.md)", "../letsgo/references/language.md"),
            ("script-it", "(../letsgo/references/output.md)", "../letsgo/references/output.md"),
            ("script-it", "(../letsgo/references/file-paths.md)", "../letsgo/references/file-paths.md"),
            ("script-it", "(../letsgo/references/change-safety.md)", "../letsgo/references/change-safety.md"),
            ("script-it", "(../letsgo/references/personal-context.md)", "../letsgo/references/personal-context.md"),
            ("help", "(../letsgo/references/language.md)", "../letsgo/references/language.md"),
            ("help", "(../letsgo/SKILL.md)", "../letsgo/SKILL.md"),
            ("tune-ai", "(../letsgo/references/language.md)", "../letsgo/references/language.md"),
            ("tune-ai", "(../letsgo/references/temp-capabilities.md)", "../letsgo/references/temp-capabilities.md"),
            ("tune-ai", "(../letsgo/references/change-safety.md)", "../letsgo/references/change-safety.md"),
            ("tune-ai", "(../letsgo/references/file-paths.md)", "../letsgo/references/file-paths.md"),
            ("tune-ai", "(../letsgo/references/personal-context.md)", "../letsgo/references/personal-context.md"),
            ("tune-ai", "(../letsgo/SKILL.md)", "../letsgo/SKILL.md"),
            ("work-mode", "(../letsgo/references/language.md)", "../letsgo/references/language.md"),
            ("work-mode", "(../letsgo/references/temp-capabilities.md)", "../letsgo/references/temp-capabilities.md"),
            ("work-mode", "(../letsgo/references/work-modes.md)", "../letsgo/references/work-modes.md"),
            ("work-mode", "(../letsgo/references/personal-context.md)", "../letsgo/references/personal-context.md"),
            ("work-mode", "(../letsgo/SKILL.md)", "../letsgo/SKILL.md"),
        )
        for skill, target, route in route_cases:
            with self.subTest(skill=skill, route=route):
                rel = f"{SKILLS}/{skill}/SKILL.md"
                path = self.fixture / rel
                original = path.read_text(encoding="utf-8")
                try:
                    replacement = "(../letsgo/references/output.md)" if target == "(../letsgo/SKILL.md)" else "(../letsgo/SKILL.md)"
                    self.replace_all(rel, target, replacement)
                    self.assertRejected(f"{skill}: missing route {route}")
                finally:
                    path.write_text(original, encoding="utf-8")

    def test_broken_link_is_rejected(self) -> None:
        self.append(f"{SKILLS}/letsgo/SKILL.md", "\n[缺失](references/missing.md)\n")
        self.assertRejected("broken link")

    def test_retired_process_term_is_rejected(self) -> None:
        rel = f"{SKILLS}/letsgo/references/output.md"
        path = self.fixture / rel
        original = path.read_text(encoding="utf-8")
        for term in ("任务流程", "环境画像", "技能包"):
            with self.subTest(term=term):
                try:
                    self.append(rel, f"\n按{term}处理。\n")
                    self.assertRejected(f"retired process term in {rel}: {term}")
                finally:
                    path.write_text(original, encoding="utf-8")

    def test_old_skill_reference_is_rejected(self) -> None:
        self.append(f"{SKILLS}/letsgo/references/personal-context.md", "\n请调用 letsgo:personal。\n")
        self.assertRejected("legacy reference")

    def test_legacy_skill_walk_reference_is_rejected(self) -> None:
        self.append(f"{SKILLS}/letsgo/references/personal-context.md", "\n请调用 letsgo:skill-walk。\n")
        self.assertRejected(f"legacy reference in {SKILLS}/letsgo/references/personal-context.md: letsgo:skill-walk")

    def test_legacy_grill_gate_reference_is_rejected(self) -> None:
        self.append(f"{SKILLS}/letsgo/references/output.md", "\n详见 grill-gate.md。\n")
        self.assertRejected(f"legacy reference in {SKILLS}/letsgo/references/output.md: grill-gate.md")

    def test_legacy_retired_skills_and_routes_are_rejected(self) -> None:
        rel = f"{SKILLS}/letsgo/references/output.md"
        path = self.fixture / rel
        original = path.read_text(encoding="utf-8")
        try:
            self.append(rel, "\n推进方式可参见 /letsgo:guide-me。\n")
            self.assertEqual(self.run_validation(), [])
        finally:
            path.write_text(original, encoding="utf-8")

        cases = (
            "letsgo:guide",
            "letsgo:hint-me",
            "letsgo:handle-it",
            "letsgo:matt-flow",
            "letsgo:ui-design",
            "letsgo:write-an-article",
            "hint-me",
            "handle-it",
            "matt-flow",
            "ui-design",
            "write-an-article",
            "matt-route.md",
            "ui-route.md",
            "product/articles",
            "仅隐式",
            "长程托管",
            "引导式",
            "托管式",
            "提示词回顾",
            "后续路线",
            "🎓引导",
            "⌨️需你发送",
            "🙋需你发送",
        )
        for token in cases:
            with self.subTest(token=token):
                try:
                    self.append(rel, f"\n旧引用：{token}。\n")
                    self.assertRejected(f"legacy reference in {rel}: {token}")
                finally:
                    path.write_text(original, encoding="utf-8")

        for snippet, matched in (
            ("使用hint-me技能", "hint-me"),
            ("使用/letsgo:hint-me技能", "letsgo:hint-me"),
            ("使用/letsgo:guide技能", "letsgo:guide"),
        ):
            with self.subTest(snippet=snippet):
                try:
                    self.append(rel, f"\n{snippet}\n")
                    self.assertRejected(f"legacy reference in {rel}: {matched}")
                finally:
                    path.write_text(original, encoding="utf-8")

    def test_private_absolute_home_path_is_rejected(self) -> None:
        self.append(f"{SKILLS}/letsgo/SKILL.md", "\n/Users/example/private-context\n")
        self.assertRejected("private or retired runtime reference")

    def test_plugin_hooks_are_rejected(self) -> None:
        hooks = self.fixture / "plugins/letsgo/hooks"
        hooks.mkdir()
        (hooks / "hooks.json").write_text('{"hooks": {}}', encoding="utf-8")
        self.assertRejected("plugin must not contain hooks/")

    def test_manifest_and_skill_hooks_are_rejected(self) -> None:
        manifest = self.fixture / MANIFEST
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["hooks"] = "./hooks.json"
        manifest.write_text(json.dumps(data), encoding="utf-8")
        self.edit(f"{SKILLS}/stepping-doit/SKILL.md", "---\n", "---\nhooks: {}\n")
        errors = "\n".join(self.run_validation())
        self.assertIn("plugin.json must not declare hooks", errors)
        self.assertIn("SKILL.md must not declare hooks", errors)

    def test_missing_resident_rule_is_rejected(self) -> None:
        rule = self.fixture / "plugins/letsgo/rules/AGENTS.md"
        original = rule.read_text(encoding="utf-8")
        rule.unlink()
        self.assertRejected("missing plugin resident rule: plugins/letsgo/rules/AGENTS.md")

        shutil.rmtree(rule.parent)
        self.assertRejected("missing plugin resident rule: plugins/letsgo/rules/AGENTS.md")

        rule.parent.mkdir()
        rule.write_text(original, encoding="utf-8")
        self.assertEqual(self.run_validation(), [])

    def test_resident_rules_reject_extra_entries_and_symlinks(self) -> None:
        rules_dir = self.fixture / "plugins/letsgo/rules"
        rule = rules_dir / "AGENTS.md"
        original = rule.read_text(encoding="utf-8")

        for rel in ("extra.md", "extra.mdc", "sub/a.md"):
            with self.subTest(extra=rel):
                extra = rules_dir / rel
                extra.parent.mkdir(parents=True, exist_ok=True)
                extra.write_text("# 额外规则\n", encoding="utf-8")
                try:
                    self.assertRejected(f"unexpected entry in plugins/letsgo/rules/: plugins/letsgo/rules/{rel} (only AGENTS.md is allowed)")
                finally:
                    if extra.parent != rules_dir:
                        shutil.rmtree(extra.parent)
                    else:
                        extra.unlink()

        target = self.fixture / "README.md"
        rule.unlink()
        rule.symlink_to(target)
        try:
            self.assertRejected("symlink in plugin payload: plugins/letsgo/rules/AGENTS.md")
        finally:
            rule.unlink()
            rule.write_text(original, encoding="utf-8")

        shutil.rmtree(rules_dir)
        ext_dir = Path(self.temp.name) / "ext-rules"
        ext_dir.mkdir()
        (ext_dir / "AGENTS.md").write_text(original, encoding="utf-8")
        rules_dir.symlink_to(ext_dir)
        try:
            self.assertRejected("symlink in plugin payload: plugins/letsgo/rules")
        finally:
            rules_dir.unlink()
            rules_dir.mkdir()
            rule.write_text(original, encoding="utf-8")

    def test_resident_rule_rejects_frontmatter_and_empty_content(self) -> None:
        rule = self.fixture / "plugins/letsgo/rules/AGENTS.md"
        original = rule.read_text(encoding="utf-8")
        try:
            for content in (
                "---\ntrigger: always_on\n---\n\n# 规则\n",
                "\ufeff---\ntrigger: always_on\n---\n\n# 规则\n",
                "---\n---\n",
            ):
                with self.subTest(content=content):
                    rule.write_text(content, encoding="utf-8")
                    self.assertRejected("must not contain YAML frontmatter")

            for empty in ("", "   \n\n\t\n"):
                with self.subTest(empty=empty):
                    rule.write_text(empty, encoding="utf-8")
                    self.assertRejected("must not be empty")
        finally:
            rule.write_text(original, encoding="utf-8")

    def test_resident_rule_budget_and_soft_warning_are_enforced(self) -> None:
        rel = "plugins/letsgo/rules/AGENTS.md"
        rule = self.fixture / rel
        original = rule.read_text(encoding="utf-8")
        try:
            cur_size = rule.stat().st_size
            pad_warn = int(validate.RESIDENT_RULE_MAX_BYTES * 0.94) - cur_size
            self.assertGreater(pad_warn, 0)
            self.append(rel, "\n" + ("a" * pad_warn))
            warnings = validate.check_budget_warnings(self.fixture)
            self.assertTrue(any(f"{rel} is approaching budget" in w for w in warnings))

            res = self.run_cli_validate(env={"PATH": ""})
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertEqual(res.stdout.strip(), "VALIDATION_OK")
            self.assertIn(f"{rel} is approaching budget", res.stderr)

            rule.write_text(original + "\n" + ("b" * (validate.RESIDENT_RULE_MAX_BYTES + 1)), encoding="utf-8")
            self.assertRejected(f"{rel} exceeds {validate.RESIDENT_RULE_MAX_BYTES} bytes limit")
        finally:
            rule.write_text(original, encoding="utf-8")

    def test_resident_rule_runs_text_link_and_private_checks(self) -> None:
        rel = "plugins/letsgo/rules/AGENTS.md"
        rule = self.fixture / rel
        original = rule.read_text(encoding="utf-8")
        cases = (
            ("\n涉及环境画像。\n", f"retired process term in {rel}: 环境画像"),
            ("\n使用 hint-me 技能。\n", f"legacy reference in {rel}: hint-me"),
            ("\n参见 [缺失](missing.md)。\n", f"broken link in {rel}: missing.md"),
            ("\n参见 [断锚](#not-here)。\n", f"broken anchor in {rel}: #not-here"),
            ("\n/Users/example/secret\n", f"private or retired runtime reference in {rel}"),
        )
        for snippet, expected in cases:
            with self.subTest(expected=expected):
                try:
                    self.append(rel, snippet)
                    self.assertRejected(expected)
                finally:
                    rule.write_text(original, encoding="utf-8")

    def test_system_metadata_cannot_enter_plugin_payload(self) -> None:
        (self.fixture / SKILLS / "letsgo/.DS_Store").write_bytes(b"junk")
        self.assertRejected("unwanted file in plugin payload")

    def test_antigravity_manifest_name_and_fields_are_checked(self) -> None:
        manifest = self.fixture / MANIFEST
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["name"] = "other"
        data["skills"] = "./skills/"
        manifest.write_text(json.dumps(data), encoding="utf-8")
        errors = "\n".join(self.run_validation())
        self.assertIn("plugin name must be letsgo", errors)
        self.assertIn("unsupported fields", errors)

    def test_manifest_version_rejects_v_prefix(self) -> None:
        manifest = self.fixture / MANIFEST
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["version"] = "v0.0.15"
        manifest.write_text(json.dumps(data), encoding="utf-8")
        self.assertRejected("plugin version must be bare x.y.z")

    def test_missing_changelog_is_rejected(self) -> None:
        (self.fixture / "CHANGELOG.md").unlink()
        self.assertRejected("CHANGELOG.md")

    def test_changelog_missing_unreleased_is_rejected(self) -> None:
        self.edit("CHANGELOG.md", "## [Unreleased]\n", "")
        self.assertRejected("## [Unreleased]")

    def test_changelog_missing_current_version_is_rejected(self) -> None:
        version = json.loads((self.fixture / MANIFEST).read_text(encoding="utf-8"))["version"]
        self.edit("CHANGELOG.md", f"## [{version}]", "## [0.0.0]")
        self.assertRejected(f"## [{version}]")

    def test_missing_or_empty_compatibility_doc_is_rejected(self) -> None:
        compat = self.fixture / "docs" / "compatibility.md"
        compat.unlink()
        self.assertRejected("docs/compatibility.md")

        compat.write_text("   \n\n", encoding="utf-8")
        self.assertRejected("docs/compatibility.md")

    def test_changelog_ignores_fenced_code_block_headings(self) -> None:
        version = json.loads((self.fixture / MANIFEST).read_text(encoding="utf-8"))["version"]
        self.append(
            "CHANGELOG.md",
            "\n### 示例说明\n\n"
            "```markdown\n"
            "## [Unreleased]\n\n"
            "## [0.0.11]\n"
            "```\n\n"
            "~~~\n"
            "## [Unreleased]\n"
            f"## [{version}]\n"
            "~~~\n",
        )
        self.assertEqual(self.run_validation(), [])

    def test_changelog_fenced_version_heading_does_not_satisfy_required_version(self) -> None:
        version = json.loads((self.fixture / MANIFEST).read_text(encoding="utf-8"))["version"]
        (self.fixture / "CHANGELOG.md").write_text(
            "# 变更日志（Changelog）\n\n"
            "## [Unreleased]\n\n"
            "```markdown\n"
            f"## [{version}]\n"
            "```\n",
            encoding="utf-8",
        )
        self.assertRejected(f"## [{version}]")

    def test_repo_doc_broken_link_is_rejected(self) -> None:
        targets = (
            ("README.md", "missing-readme.md"),
            ("AGENTS.md", "missing-agents.md"),
            ("GLOSSARY.md", "missing-glossary.md"),
            ("CHANGELOG.md", "missing-changelog.md"),
            ("docs/authoring.md", "missing-authoring.md"),
            ("docs/adr/0028-guide-skill-and-rules-update.md", "missing-adr.md"),
        )
        for rel, missing in targets:
            with self.subTest(doc=rel):
                path = self.fixture / rel
                original = path.read_text(encoding="utf-8")
                try:
                    path.write_text(f"{original}\n[断链]({missing})\n", encoding="utf-8")
                    self.assertRejected(f"broken link in {rel}: {missing}")
                finally:
                    path.write_text(original, encoding="utf-8")

    def test_repo_doc_ignores_links_in_fenced_and_inline_code(self) -> None:
        snippet = (
            "\n```markdown\n"
            "[围栏断链1](missing-fenced-1.md)\n"
            "```\n\n"
            "~~~\n"
            "[围栏断链2](missing-fenced-2.md)\n"
            "~~~\n\n"
            "行内示例 `[示例](missing.md)` 与 ``[双反引号示例](missing-inline.md)``。\n"
        )
        self.append("README.md", snippet)
        self.append("docs/authoring.md", snippet)
        self.assertEqual(self.run_validation(), [])

    def test_missing_required_repo_doc_is_rejected(self) -> None:
        for rel in ("AGENTS.md", "GLOSSARY.md"):
            with self.subTest(missing=rel):
                path = self.fixture / rel
                original = path.read_text(encoding="utf-8")
                try:
                    path.unlink()
                    self.assertRejected(f"missing repo doc: {rel}")
                finally:
                    path.write_text(original, encoding="utf-8")

    def test_skill_docs_must_mention_all_expected_skills(self) -> None:
        for rel in ("README.md", "docs/authoring.md", "docs/compatibility.md", "GLOSSARY.md"):
            with self.subTest(doc=rel):
                path = self.fixture / rel
                original = path.read_text(encoding="utf-8")
                updated = re.sub(r"(?<![A-Za-z0-9_:-])guide-me(?![A-Za-z0-9_:-])", "removed-item", original)
                self.assertNotEqual(updated, original)
                try:
                    path.write_text(updated, encoding="utf-8")
                    errors = "\n".join(self.run_validation())
                    self.assertIn(f"{rel} is missing expected skills:", errors)
                    self.assertIn("'guide-me'", errors)
                finally:
                    path.write_text(original, encoding="utf-8")

    def test_skill_doc_letsgo_check_ignores_repo_name_and_prefixed_commands(self) -> None:
        path = self.fixture / "GLOSSARY.md"
        original = path.read_text(encoding="utf-8")
        updated = re.sub(r"(?<![A-Za-z0-9_:-])letsgo(?![A-Za-z0-9_:-])", "other", original)
        updated += "\n示例命令：/letsgo:guide-me\n"
        self.assertIn("letsgo-skills", updated)
        self.assertIn("/letsgo:guide-me", updated)
        path.write_text(updated, encoding="utf-8")
        self.assertRejected("GLOSSARY.md is missing expected skills: ['letsgo']")

    def test_adr_must_start_with_h1_heading(self) -> None:
        adr = self.fixture / "docs/adr/0020-matt-flow-skill.md"
        original = adr.read_text(encoding="utf-8")
        adr.write_text(f"> 状态：前置注记。\n\n{original}", encoding="utf-8")
        self.assertRejected("ADR must start with '# ' heading: docs/adr/0020-matt-flow-skill.md")

    def test_orphan_reference_doc_is_rejected(self) -> None:
        orphan = self.fixture / SKILLS / "letsgo/references/orphan.md"
        orphan.write_text("# 孤儿规则\n\n未被引用的内容。\n", encoding="utf-8")
        self.assertRejected(f"orphan reference doc (unreachable from any SKILL.md): {SKILLS}/letsgo/references/orphan.md")

    def test_mutually_linked_unreachable_references_are_rejected(self) -> None:
        refs = self.fixture / SKILLS / "letsgo/references"
        (refs / "island-a.md").write_text("# 孤岛 A\n\n参见 [B](island-b.md)。\n", encoding="utf-8")
        (refs / "island-b.md").write_text("# 孤岛 B\n\n参见 [A](island-a.md)。\n", encoding="utf-8")
        errors = "\n".join(self.run_validation())
        self.assertIn(f"orphan reference doc (unreachable from any SKILL.md): {SKILLS}/letsgo/references/island-a.md", errors)
        self.assertIn(f"orphan reference doc (unreachable from any SKILL.md): {SKILLS}/letsgo/references/island-b.md", errors)

    def test_shellcheck_violation_in_scripts_is_rejected_via_cli(self) -> None:
        fake_bin = self.make_fake_shellcheck_dir(1, "scripts/bad.sh:2:6: note: Double quote [SC2086]")
        bad_script = self.fixture / "scripts" / "bad.sh"
        bad_script.write_text("#!/bin/sh\necho $1\n", encoding="utf-8")

        stub_env = {"PATH": str(fake_bin)}
        stub_res = self.run_cli_validate(env=stub_env)
        self.assertNotEqual(stub_res.returncode, 0)
        self.assertIn("shellcheck failed", stub_res.stdout)
        self.assertIn("bad.sh", stub_res.stdout)

        if shutil.which("shellcheck"):
            real_res = self.run_cli_validate()
            self.assertNotEqual(real_res.returncode, 0)
            self.assertIn("shellcheck failed", real_res.stdout)
            self.assertIn("bad.sh", real_res.stdout)

    def test_missing_shellcheck_in_ci_is_rejected_via_cli(self) -> None:
        res = self.run_cli_validate(env={"PATH": "", "CI": "true"})
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("shellcheck is not installed in CI", res.stdout)

    def test_missing_shellcheck_outside_ci_warns_without_failing_via_cli(self) -> None:
        res = self.run_cli_validate(env={"PATH": ""})
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(res.stdout.strip(), "VALIDATION_OK")
        self.assertIn("shellcheck", res.stderr)

    def test_no_shell_scripts_skips_shellcheck_even_in_ci_via_cli(self) -> None:
        for script in (self.fixture / "scripts").glob("*.sh"):
            script.unlink()
        res = self.run_cli_validate(env={"PATH": "", "CI": "true"})
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(res.stdout.strip(), "VALIDATION_OK")

    def test_broken_markdown_anchors_are_rejected(self) -> None:
        self.append(f"{SKILLS}/letsgo/references/output.md", "\n[跨文件断锚](language.md#不存在章节)\n")
        self.assertRejected(f"broken anchor in {SKILLS}/letsgo/references/output.md: language.md#不存在章节")

        self.append("README.md", "\n[同文件断锚](#does-not-exist)\n")
        self.assertRejected("broken anchor in README.md: #does-not-exist")

    def test_telemetry_ssot_rejects_duplicate_definitions_or_missing_module(self) -> None:
        pb_path = self.fixture / SKILLS / "letsgo/scripts/telemetry_pb.py"
        pb_orig = pb_path.read_text(encoding="utf-8")
        pb_path.unlink()
        self.assertRejected(f"missing shared telemetry module: {SKILLS}/letsgo/scripts/telemetry_pb.py")
        pb_path.write_text(pb_orig, encoding="utf-8")

        self.append(f"{SKILLS}/context-viewer/scripts/context_viewer.py", "\nKNOWN_MODEL_ENUMS = {}\n")
        self.assertRejected(f"duplicate telemetry definition in {SKILLS}/context-viewer/scripts/context_viewer.py")

    def test_skill_count_drift_in_docs_is_rejected(self) -> None:
        self.edit("docs/compatibility.md", "不导出 14 个显式子技能", "不导出 12 个显式子技能")
        self.assertRejected("docs/compatibility.md: explicit skill count 12 does not match 14")

        self.edit("GLOSSARY.md", "只含 15 个技能", "只含 12 个技能")
        self.assertRejected("GLOSSARY.md: total skill count 12 does not match 15")

    def test_payload_budgets_and_script_line_limits_are_enforced(self) -> None:
        self.append(f"{SKILLS}/help/SKILL.md", "\n" + ("a" * 9000))
        self.assertRejected(f"{SKILLS}/help/SKILL.md exceeds {validate.SKILL_MD_MAX_BYTES} bytes limit")

        self.append(f"{SKILLS}/letsgo/references/language.md", "\n" + ("b" * 13000))
        self.assertRejected(f"{SKILLS}/letsgo/references/language.md exceeds {validate.REFERENCE_MD_MAX_BYTES} bytes limit")

        self.append(f"{SKILLS}/cad-qto/scripts/cad_qto.py", "\n" + ("\n".join("# pad" for _ in range(500))))
        self.assertRejected(f"{SKILLS}/cad-qto/scripts/cad_qto.py exceeds {validate.PLUGIN_PY_MAX_LINES} lines limit")

    def test_budget_soft_warnings_are_emitted_without_failing(self) -> None:
        help_path = self.fixture / f"{SKILLS}/help/SKILL.md"
        cur_size = help_path.stat().st_size
        pad_needed = int(validate.SKILL_MD_MAX_BYTES * 0.94) - cur_size
        self.assertGreater(pad_needed, 0)
        self.append(f"{SKILLS}/help/SKILL.md", "\n" + ("a" * pad_needed))
        warnings = validate.check_budget_warnings(self.fixture)
        self.assertTrue(any(f"{SKILLS}/help/SKILL.md is approaching budget" in w for w in warnings))

        res = self.run_cli_validate(env={"PATH": ""})
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(res.stdout.strip(), "VALIDATION_OK")
        self.assertIn(f"{SKILLS}/help/SKILL.md is approaching budget", res.stderr)


class SimpleYamlParserTests(unittest.TestCase):
    def test_top_level_scalars_and_inline_comments(self) -> None:
        raw = (
            "# leading comment\n"
            "plain: letsgo\n"
            "tag: foo#bar\n"
            "commented: value # inline comment\n"
            'double_colon: "letsgo:guide"\n'
            'double_escaped: "a\\"b\\\\c\\nd # keep" # trailing comment\n'
            "single_escaped: 'it''s # ok' # trailing comment\n"
            "bool_true: true\n"
            "bool_false: false\n"
            'quoted_bool: "true"\n'
            "null_word: null\n"
            "null_tilde: ~\n"
            "null_blank:\n"
            "empty_map: {}\n"
            "empty_list: []\n"
        )
        parsed = validate.parse_simple_yaml(raw)
        self.assertEqual(
            parsed,
            {
                "plain": "letsgo",
                "tag": "foo#bar",
                "commented": "value",
                "double_colon": "letsgo:guide",
                "double_escaped": 'a"b\\c\nd # keep',
                "single_escaped": "it's # ok",
                "bool_true": True,
                "bool_false": False,
                "quoted_bool": "true",
                "null_word": None,
                "null_tilde": None,
                "null_blank": None,
                "empty_map": {},
                "empty_list": [],
            },
        )

    def test_nested_mappings_and_dedent(self) -> None:
        raw = (
            "metadata:\n"
            '  short-description: "letsgo 基础规则、共用规则与私人资料"\n'
            "interface:\n"
            '  display_name: "letsgo: guide"\n'
            "  details:\n"
            "    enabled: true\n"
            "policy:\n"
            "  allow_implicit_invocation: false\n"
            "empty_section:\n"
            "top: done\n"
        )
        parsed = validate.parse_simple_yaml(raw)
        self.assertEqual(
            parsed,
            {
                "metadata": {"short-description": "letsgo 基础规则、共用规则与私人资料"},
                "interface": {
                    "display_name": "letsgo: guide",
                    "details": {"enabled": True},
                },
                "policy": {"allow_implicit_invocation": False},
                "empty_section": None,
                "top": "done",
            },
        )

    def test_block_scalars_and_crlf(self) -> None:
        raw = (
            "literal: |\r\n"
            "  line 1\r\n"
            "\r\n"
            "  line 2\r\n"
            "literal_strip: |-\r\n"
            "  line a\r\n"
            "  line b\r\n"
            "folded: >\r\n"
            "  hello\r\n"
            "  world\r\n"
            "\r\n"
            "  next para\r\n"
            "folded_strip: >-\r\n"
            "  one\r\n"
            "  two\r\n"
            "after: ok\r\n"
        )
        parsed = validate.parse_simple_yaml(raw)
        self.assertEqual(
            parsed,
            {
                "literal": "line 1\n\nline 2\n",
                "literal_strip": "line a\nline b",
                "folded": "hello world\nnext para\n",
                "folded_strip": "one two",
                "after": "ok",
            },
        )

    def test_malformed_inputs_raise_value_error(self) -> None:
        cases = (
            "a:\n\tb: 1\n",
            "a:\n    b: 1\n  c: 2\n",
            "  leading: bad\n",
            'name: "unclosed\n',
            "name: 'unclosed\n",
            'name: "closed" trailing\n',
            "name: letsgo\n  nested: bad\n",
            "empty: {}\n  nested: bad\n",
        )
        for bad in cases:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate.parse_simple_yaml(bad)


if __name__ == "__main__":
    unittest.main()
