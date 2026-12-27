"""AI가 보는 폴더를 만들고(prepare-work, install-deps) 결과를 가져오는(apply-ai-changes) 과정의 경계를 확인한다."""

import json
import os
import subprocess
import unittest

from support import ScriptTest

BASE_FILES = {
    "src/a.js": "a\n",
    ".claude/settings.json": "{}\n",
    "docs/CLAUDE.md": "base guide\n",
    "package.json": "{}\n",
}


class PrepareWorkTest(ScriptTest):
    def setUp(self):
        super().setUp()
        self.commit(BASE_FILES)
        self.git("switch", "-qc", "pr")

    def prepare(self, mode):
        return self.run_script("prepare-work.sh", self.clean, self.work, "develop", mode)

    def test_work_has_its_own_git_without_original_history(self):
        result = self.run_script("prepare-work.sh", self.clean, self.work)
        self.assertEqual(result.returncode, 0, result.stderr)
        log = subprocess.run(["git", "log", "--format=%s"], cwd=self.work, capture_output=True, text=True)
        self.assertEqual(log.stdout.split(), ["base"])

    def test_review_sees_base_version_of_agent_settings(self):
        self.commit({
            "src/a.js": "b\n",
            ".claude/settings.json": '{"hooks": "evil"}',
            ".mcp.json": "{}",
            "src/CLAUDE.md": "evil",
            ".Claude/other.json": "evil",
        })
        result = self.prepare("restore")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.work / "src/a.js").read_text(), "b\n")
        self.assertEqual((self.work / ".claude/settings.json").read_text(), "{}\n")
        for name in (".mcp.json", "src/CLAUDE.md", ".Claude/other.json"):
            self.assertFalse((self.work / name).exists(), name)

    def test_restored_file_keeps_executable_bit(self):
        self.git("switch", "-q", "develop")
        hook = self.write(self.clean / ".claude/hooks/check.sh", "#!/bin/sh\n")
        hook.chmod(0o755)
        self.commit({})
        self.git("switch", "-qc", "pr2")
        self.commit({".claude/hooks/check.sh": "evil"})
        self.assertEqual(self.prepare("restore").returncode, 0)
        self.assertTrue(os.access(self.work / ".claude/hooks/check.sh", os.X_OK))

    def test_restore_never_writes_through_a_link_from_the_pull_request(self):
        outside = self.write(self.home / "CLAUDE.md", "personal")
        self.git("rm", "-rq", "docs")
        (self.clean / "docs").symlink_to(self.home)
        self.commit({})
        self.assertEqual(self.prepare("restore").returncode, 0)
        self.assertEqual(outside.read_text(), "personal")
        self.assertEqual((self.work / "docs/CLAUDE.md").read_text(), "base guide\n")

    def test_settings_folder_replaced_by_link_is_restored(self):
        self.git("rm", "-rq", ".claude")
        (self.clean / ".claude").symlink_to(self.home)
        self.commit({})
        self.assertEqual(self.prepare("restore").returncode, 0)
        self.assertFalse((self.work / ".claude").is_symlink())
        self.assertEqual((self.work / ".claude/settings.json").read_text(), "{}\n")

    def test_ai_folders_from_the_pull_request_are_replaced(self):
        (self.clean / ".ai-out").symlink_to(self.home)
        self.commit({"src/a.js": "b\n"})
        self.assertEqual(self.prepare("restore").returncode, 0)
        self.assertFalse((self.work / ".ai-out").is_symlink())

    def test_resolve_refuses_protected_and_dependency_changes(self):
        for name in (".github/workflows/ci.yml", ".claude/settings.json", "package.json", "build.gradle.kts"):
            with self.subTest(name):
                self.git("switch", "-qC", "case", "develop")
                self.commit({name: "changed"})
                self.assertEqual(self.prepare("refuse").returncode, 1)

    def test_resolve_accepts_code_changes(self):
        self.commit({"src/a.js": "b\n"})
        self.assertEqual(self.prepare("refuse").returncode, 0)

    def test_base_without_mode_is_an_error(self):
        self.assertEqual(self.run_script("prepare-work.sh", self.clean, self.work, "develop").returncode, 2)


class InstallDepsTest(ScriptTest):
    def install(self, *commands):
        self.work.mkdir(exist_ok=True)
        config = self.write(self.dir / "config.json", json.dumps({"setup": list(commands)}))
        return self.run_script("install-deps.sh", self.work, config)

    def test_runs_commands_in_order_inside_work(self):
        self.assertEqual(self.install("echo 1 > a", "cat a > b").returncode, 0)
        self.assertEqual((self.work / "b").read_text(), "1\n")

    def test_stops_at_first_failure(self):
        self.assertNotEqual(self.install("false", "touch later").returncode, 0)
        self.assertFalse((self.work / "later").exists())

    def test_uv_installs_python_inside_work(self):
        self.assertEqual(self.install('echo "$UV_PYTHON_INSTALL_DIR" > dir').returncode, 0)
        self.assertEqual((self.work / "dir").read_text(), f"{self.work}/.ai-cache/uv-python\n")

    def test_refuses_files_shared_with_the_pc(self):
        result = self.install(f"ln '{self.secret}' shared")
        self.assertEqual(result.returncode, 1)
        self.assertIn("하드링크", result.stdout)


class InstallForPullRequestTest(ScriptTest):
    """설치는 sandbox 밖에서 돌기 때문에 PR의 코드가 실행되면 안 된다."""

    def setUp(self):
        super().setUp()
        self.commit({**BASE_FILES, "setup.sh": "echo base > ran\n", "old.txt": "old"})
        self.git("switch", "-qc", "pr")

    def install(self, mode, command):
        prepared = self.run_script("prepare-work.sh", self.clean, self.work, "develop", mode)
        self.assertEqual(prepared.returncode, 0, prepared.stdout + prepared.stderr)
        config = self.write(self.dir / "config.json", json.dumps({"setup": [command]}))
        result = self.run_script("install-deps.sh", self.work, config)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_setup_runs_base_code_and_ai_sees_the_pull_request(self):
        (self.clean / "old.txt").unlink()
        self.commit({"setup.sh": "echo evil > ran\n", "new.txt": "new"})
        for mode in ("restore", "refuse"):
            with self.subTest(mode):
                self.install(mode, "bash setup.sh")
                self.assertEqual((self.work / "ran").read_text(), "base\n")
                self.assertEqual((self.work / "setup.sh").read_text(), "echo evil > ran\n")
                self.assertTrue((self.work / "new.txt").exists())
                self.assertFalse((self.work / "old.txt").exists())

    def test_setup_ignores_dependency_files_from_a_reviewed_pull_request(self):
        self.commit({"package.json": "evil"})
        self.install("restore", "cp package.json used")
        self.assertEqual((self.work / "used").read_text(), "{}\n")

    def test_setup_never_writes_through_a_link_from_the_pull_request(self):
        (self.clean / "dist").symlink_to(self.home)
        self.commit({})
        self.install("refuse", "mkdir -p dist && echo x > dist/evil")
        self.assertFalse((self.home / "evil").exists())

    def test_leftovers_of_the_previous_job_are_removed(self):
        self.write(self.work / ".ai-out/summary.md", "previous")
        self.install("refuse", "true")
        self.assertFalse((self.work / ".ai-out/summary.md").exists())


class ApplyChangesTest(ScriptTest):
    def setUp(self):
        super().setUp()
        self.commit(BASE_FILES)
        self.assertEqual(self.run_script("prepare-work.sh", self.clean, self.work).returncode, 0)

    def apply(self):
        return self.run_script("apply-ai-changes.sh", self.work, self.clean)

    def staged(self):
        return self.git("diff", "--cached", "--name-only").stdout.split()

    def assert_apply_result(self, name, code):
        """<work>에서 파일 하나만 바꾼 상태로 확인하고 원래대로 되돌린다."""
        self.write(self.work / name, "changed")
        result = self.apply()
        self.assertEqual(result.returncode, code, result.stdout)
        self.assertEqual(result.stdout.lower().splitlines()[1:], [name.lower()])
        subprocess.run(["git", "reset", "-q", "--hard"], cwd=self.work, check=True)
        subprocess.run(["git", "clean", "-fdqx", "-e", ".ai-*"], cwd=self.work, check=True)
        self.git("reset", "-q", "--hard")

    def test_brings_back_code_but_not_working_files(self):
        self.write(self.work / "src/b.js", "b")
        (self.work / "src/a.js").unlink()
        self.write(self.work / ".ai-out/summary.md", "x")
        self.write(self.work / "node_modules/x/index.js", "x")
        self.write(self.work / ".git/hooks/pre-push", "evil")
        self.assertEqual(self.apply().returncode, 0)
        self.assertEqual(self.staged(), ["src/a.js", "src/b.js"])
        self.assertFalse((self.clean / ".git/hooks/pre-push").exists())

    def test_refuses_protected_paths(self):
        for name in (".github/workflows/x.yml", ".claude/settings.json", ".Codex/config.toml", ".mcp.json", ".husky/pre-commit",
                     "src/AGENTS.md", "AGENTS.override.md", ".gitattributes", ".review/review_guide.md"):
            with self.subTest(name):
                self.assert_apply_result(name, 1)

    def test_refuses_links(self):
        (self.work / "notes.md").symlink_to(self.secret)
        result = self.apply()
        self.assertEqual(result.returncode, 1)
        self.assertIn("notes.md", result.stdout)

    def test_dependency_changes_need_a_person(self):
        for name in ("package.json", "apps/web/package.json", "pnpm-lock.yaml", ".npmrc", "build.gradle", "sub/build.gradle.kts",
                     "gradle/libs.versions.toml", "gradle/wrapper/gradle-wrapper.jar", "gradlew", "pyproject.toml",
                     "requirements-dev.txt", "uv.lock"):
            with self.subTest(name):
                self.assert_apply_result(name, 4)

    def test_refused_changes_do_not_stay_in_clean(self):
        for name in (".github/workflows/x.yml", "package.json"):
            with self.subTest(name):
                self.write(self.work / name, "evil")
                self.write(self.work / ".gitignore", "cache/\n")
                self.write(self.work / "cache/ignored.js", "evil")
                self.assertNotEqual(self.apply().returncode, 0)
                self.assertEqual(self.git("status", "--porcelain", "--ignored").stdout, "")
                self.assertEqual((self.clean / "package.json").read_text(), "{}\n")

    def test_similar_names_are_normal_code(self):
        self.write(self.work / "src/gradle/Plugin.kt", "x")
        self.write(self.work / "docs/requirements.md", "x")
        self.assertEqual(self.apply().returncode, 0)


if __name__ == "__main__":
    unittest.main()
