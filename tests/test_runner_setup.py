"""runner/setup.sh와 doctor.sh. 가짜 curl, gh, config.sh, uname으로 임시 폴더에서 실행한다."""

import hashlib
import io
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parent.parent / "runner"
TOKEN = "SECRET-REGISTRATION-TOKEN"
SYSTEM_TOOLS = ("bash", "cat", "chmod", "cp", "dirname", "env", "find", "grep", "gzip", "ls", "mkdir", "mktemp", "mv",
                "rm", "sed", "tail", "tar")
# 등록하는 순간의 상태를 남긴다
FAKE_CONFIG = """#!/bin/bash
echo "$*" >> "$FAKE/config-args"
cp .env "$FAKE/env-at-registration"
cat hook/job-started.sh > "$FAKE/job-started.sh"
cat hook/allowed-owner > "$FAKE/allowed-owner"
[ "$ACTIONS_RUNNER_INPUT_TOKEN" = "$(cat "$FAKE/token")" ] || exit 1
: > .runner
"""
FAKES = {
    "uname": 'case "$1" in -m) echo "${FAKE_ARCH:-arm64}" ;; *) echo "${FAKE_OS:-Darwin}" ;; esac',
    "id": 'case "$1" in -u) echo "${FAKE_UID:-501}" ;; *) echo tester ;; esac',
    "hostname": "echo my-pc",
    "curl": 'echo "$*" >> "$FAKE/curl-args"\nwhile [ "$1" != -o ]; do shift; done\ncp "$FAKE/runner.tar.gz" "$2"',
    "gh": 'case "$1" in\n--version) echo "gh version 2.0" ;;\n'
          '*) [ -z "${GH_TOKEN:-}${GITHUB_TOKEN:-}" ] && [ -f "$FAKE/login" ] || { echo "{}"; exit 1; }; cat "$FAKE/login" ;;\nesac',
    "claude": 'case "$1" in --version) echo 2.0 ;; *) [ ! -f "$HOME/logged-out" ] ;; esac',
    "codex": 'case "$1" in --version) echo codex 1.0 ;; *) [ ! -f "$HOME/logged-out" ] ;; esac',
    "bwrap": 'case "$1" in --version) echo bubblewrap 0.9 ;; *) [ ! -f "$HOME/no-userns" ] ;; esac',
    "git": "echo git version 2.0",
    "rsync": "echo rsync version 3.0",
    "socat": "echo socat by someone; echo socat version 1.8",
    "python3": "echo Python 3.9",
}


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        # 모든 테스트를 공백이 있는 경로에서 돌린다
        self.fake, self.bin, self.home = self.root / "fake", self.root / "bin", self.root / "my home"
        self.repo = self.root / "my repo"
        for folder in (self.fake, self.bin, self.home):
            folder.mkdir()
        shutil.copytree(RUNNER, self.repo / "runner")
        for name in SYSTEM_TOOLS:
            (self.bin / name).symlink_to(shutil.which(name))
        for name, body in FAKES.items():
            (self.bin / name).write_text(f"#!/bin/bash\n{body}\n")
            (self.bin / name).chmod(0o755)
        (self.fake / "token").write_text(TOKEN)
        (self.fake / "login").write_text("octocat\n")
        with tarfile.open(self.fake / "runner.tar.gz", "w:gz") as tar:
            for name, text in (("config.sh", FAKE_CONFIG), ("run.sh", "#!/bin/bash\n")):
                info = tarfile.TarInfo(name)
                info.size, info.mode = len(text), 0o755
                tar.addfile(info, io.BytesIO(text.encode()))
        self.set_checksum(hashlib.sha256((self.fake / "runner.tar.gz").read_bytes()).hexdigest())
        self.dir = self.home / "actions-runner"

    def set_checksum(self, value):
        script = self.repo / "runner/setup.sh"
        text, count = re.subn(r'sha256="[0-9a-f]*" ;;', f'sha256="{value}" ;;', script.read_text())
        self.assertEqual(count, 4)
        script.write_text(text)

    def run_script(self, name, *args, stdin="", **env):
        # macOS에서는 기본 bash 3.2로 돌린다
        return subprocess.run(
            ["/bin/bash", str(self.repo / "runner" / name), *args], input=stdin, capture_output=True, text=True, cwd=self.root,
            env={"PATH": str(self.bin), "HOME": str(self.home), "FAKE": str(self.fake), "LANG": "C.UTF-8", **env})

    def setup_runner(self, *args, stdin=TOKEN + "\n", **env):
        return self.run_script("setup.sh", *(args or ("--agent", "claude")), stdin=stdin, **env)

    def install(self, *args, **env):
        result = self.setup_runner(*args, **env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def assert_stopped(self, result, message):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(message, result.stderr)
        self.assertFalse((self.fake / "config-args").exists(), "등록하면 안 된다")

    def dotenv(self):
        return (self.dir / ".env").read_text().splitlines()


class SetupTest(RunnerTest):
    def test_hook_is_ready_before_registration(self):
        self.install()
        self.assertIn(f"ACTIONS_RUNNER_HOOK_JOB_STARTED={self.dir}/hook/job-started.sh",
                      (self.fake / "env-at-registration").read_text().splitlines())
        for name in ("job-started.sh", "allowed-owner"):
            self.assertEqual((self.fake / name).read_text(), (RUNNER / name).read_text())
        args = (self.fake / "config-args").read_text()
        for expected in ("--url https://github.com/themoment-team ", "--runnergroup ai-workflows ", "--labels octocat "):
            self.assertIn(expected, args)

    def test_does_not_register_when_the_hook_cannot_be_installed(self):
        (self.repo / "runner/job-started.sh").unlink()
        self.assertNotEqual(self.setup_runner().returncode, 0)
        self.assertFalse((self.fake / "config-args").exists())

    def test_downloads_the_file_for_this_pc(self):
        for system, machine, expected in (("Darwin", "arm64", "osx-arm64"), ("Darwin", "x86_64", "osx-x64"),
                                          ("Linux", "x86_64", "linux-x64"), ("Linux", "aarch64", "linux-arm64")):
            with self.subTest(expected):
                self.install("--agent", "claude", "--dir", str(self.home / expected), FAKE_OS=system, FAKE_ARCH=machine)
                self.assertTrue((self.fake / "curl-args").read_text().endswith(
                    f"https://github.com/actions/runner/releases/download/v2.339.1/actions-runner-{expected}-2.339.1.tar.gz\n"))

    def test_stops_without_a_matching_checksum(self):
        self.set_checksum("")
        self.assert_stopped(self.setup_runner(), "SHA256이 runner/setup.sh에 없어")
        self.assertFalse((self.fake / "curl-args").exists())
        self.set_checksum("0" * 64)
        self.assert_stopped(self.setup_runner(), "SHA256이 달라")
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_token_is_never_shown_or_saved(self):
        for token in (TOKEN, "WRONG-" + TOKEN):
            with self.subTest(token):
                result = self.setup_runner("--agent", "claude", "--dir", str(self.home / token[:5]), stdin=token + "\n")
                self.assertEqual(result.returncode, 0 if token == TOKEN else 1)
                self.assertNotIn(TOKEN, result.stdout + result.stderr + (self.fake / "config-args").read_text())
        for path in [*self.home.rglob("*"), *self.repo.rglob("*")]:
            if path.is_file():
                self.assertNotIn(TOKEN.encode(), path.read_bytes(), path)

    def test_failed_registration_can_be_retried_without_downloading_again(self):
        result = self.setup_runner(stdin="expired\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("새 토큰", result.stderr)
        self.install()
        self.assertEqual(len((self.fake / "curl-args").read_text().splitlines()), 1)

    def test_stops_without_a_token(self):
        self.assert_stopped(self.setup_runner(stdin=""), "등록 토큰이 없습니다")

    def test_stops_as_root_and_on_native_windows(self):
        self.assert_stopped(self.setup_runner(FAKE_UID="0"), "root")
        for system in ("MINGW64_NT-10.0", "MSYS_NT-10.0", "CYGWIN_NT-10.0"):
            with self.subTest(system):
                self.assert_stopped(self.setup_runner(FAKE_OS=system), "WSL2")
        self.assertFalse(self.dir.exists())

    def test_lists_every_missing_program_at_once(self):
        for name in ("gh", "rsync", "claude", "bwrap", "socat"):
            (self.bin / name).unlink()
        self.assert_stopped(self.setup_runner(), "brew install gh rsync\n  curl -fsSL https://claude.ai/install.sh")
        self.assert_stopped(self.setup_runner(FAKE_OS="Linux"), "apt install -y gh rsync bubblewrap socat\n")
        self.assertFalse(self.dir.exists())

    def test_stops_without_gh_login_even_if_a_token_is_in_the_environment(self):
        (self.fake / "login").unlink()
        self.assert_stopped(self.setup_runner(GH_TOKEN="x"), "gh auth login")

    def test_ignores_tokens_in_the_environment(self):
        self.install(GH_TOKEN="x", GITHUB_TOKEN="x")

    def test_second_run_only_refreshes_hook_and_settings(self):
        java = self.home / "my java"
        java.mkdir()
        self.install(JAVA_HOME=str(java))
        hook = self.dir / "hook/job-started.sh"
        hook.chmod(0o700)
        hook.write_text("exit 0\n")
        with open(self.dir / ".env", "a") as env:
            env.write("MINE=1\n")
        # 옵션과 토큰 없이도 전에 고른 AI를 유지한다
        result = self.run_script("setup.sh")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(hook.read_text(), (RUNNER / "job-started.sh").read_text())
        self.assertEqual(len((self.fake / "config-args").read_text().splitlines()), 1)
        self.assertEqual(len((self.fake / "curl-args").read_text().splitlines()), 1)
        self.assertEqual(sorted(self.dotenv()), sorted([
            f"ACTIONS_RUNNER_HOOK_JOB_STARTED={hook}", "AI_AGENT=claude", f"JAVA_HOME={java}",
            "AI_RUNNER_LABEL=octocat", "MINE=1"]))

    def test_second_run_does_not_hide_a_changed_login(self):
        self.install()
        (self.fake / "login").write_text("other\n")
        result = self.run_script("setup.sh")
        self.assertEqual(result.returncode, 1)
        self.assertIn("AI_RUNNER_LABEL=octocat", self.dotenv())

    def test_agent_can_be_chosen_by_prompt_but_must_be_known(self):
        self.assert_stopped(self.setup_runner("--agent", "gemini"), "claude나 codex")
        self.assert_stopped(self.setup_runner("--dir", str(self.dir), stdin="gemini\n"), "claude나 codex")
        (self.home / ".codex").mkdir()
        (self.home / ".codex/auth.json").write_text("{}")
        self.install("--dir", str(self.dir), stdin=f"codex\n{TOKEN}\n")
        self.assertIn("AI_AGENT=codex", self.dotenv())

    def test_stops_when_the_ai_is_logged_out(self):
        (self.home / "logged-out").touch()
        for agent in ("claude", "codex"):
            with self.subTest(agent):
                self.assert_stopped(self.setup_runner("--agent", agent), f"{agent}에 로그인되어 있지 않습니다")

    def test_ignores_finder_metadata(self):
        self.dir.mkdir()
        (self.dir / ".DS_Store").touch()
        self.install()

    def test_does_not_install_over_other_files(self):
        self.dir.mkdir()
        (self.dir / "config.txt").write_text("mine")
        self.assert_stopped(self.setup_runner(), "다른 파일이 있는 폴더")
        self.assertEqual([path.name for path in self.dir.iterdir()], ["config.txt"])


class DoctorTest(RunnerTest):
    def setUp(self):
        super().setUp()
        self.install()

    def snapshot(self):
        return {path: path.read_bytes() for path in self.dir.rglob("*") if path.is_file()}

    def assert_problem(self, message, **env):
        before = self.snapshot()
        result = self.run_script("doctor.sh", **env)
        self.assertEqual(result.returncode, 1, result.stdout)
        problems = [line for line in result.stdout.splitlines() if line.startswith("실패")]
        self.assertEqual(len(problems), 1, result.stdout)
        self.assertIn(message, problems[0])
        self.assertIn(" → ", problems[0])
        self.assertEqual(self.snapshot(), before)

    def replace_env(self, old, new):
        path = self.dir / ".env"
        self.assertIn(old, path.read_text())
        path.write_text(path.read_text().replace(old, new))

    def test_passes_after_setup(self):
        for system in ("Darwin", "Linux"):
            with self.subTest(system):
                result = self.run_script("doctor.sh", FAKE_OS=system)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn("실패", result.stdout)

    def test_finds_a_changed_hook_without_running_it(self):
        for name in ("job-started.sh", "allowed-owner"):
            with self.subTest(name):
                path = self.dir / "hook" / name
                original = path.read_text()
                path.chmod(0o700)
                path.write_text(f"touch '{self.home}/ran'\n")
                self.assert_problem("다름")
                self.assertFalse((self.home / "ran").exists())
                path.write_text(original)

    def test_finds_a_hook_that_is_missing_from_env(self):
        self.replace_env("/hook/job-started.sh", "/other.sh")
        self.assert_problem(".env에 설정되지 않음")

    def test_finds_a_hook_that_allows_other_branches(self):
        # 레포와 설치된 파일이 같아도 실제로 거부하는지 본다
        for path in (self.dir / "hook/job-started.sh", self.repo / "runner/job-started.sh"):
            path.chmod(0o700)
            path.write_text("exit 0\n")
        self.assert_problem("다른 브랜치의 작업을 통과시킴")

    def test_finds_label_mismatch(self):
        (self.fake / "login").write_text("other\n")
        self.assert_problem("runner 라벨(octocat)이 다름")

    def test_finds_missing_logins(self):
        (self.home / "logged-out").touch()
        self.assert_problem("claude 로그인 안 됨")
        self.replace_env("AI_AGENT=claude", "AI_AGENT=codex")
        self.assert_problem("codex 로그인 안 됨")
        (self.home / "logged-out").unlink()
        self.replace_env("AI_AGENT=codex", "AI_AGENT=claude")
        (self.fake / "login").unlink()
        self.assert_problem("gh 로그인을 확인할 수 없음")

    def test_finds_wrong_agent(self):
        self.replace_env("AI_AGENT=claude", "AI_AGENT=gemini")
        self.assert_problem("AI_AGENT 값이 잘못됨")

    def test_finds_unusable_bwrap_on_linux(self):
        (self.home / "no-userns").touch()
        self.assert_problem("sandbox를 만들 수 없음", FAKE_OS="Linux")

    def test_finds_a_java_home_that_no_longer_exists(self):
        with open(self.dir / ".env", "a") as env:
            env.write(f"JAVA_HOME={self.home}\n")
        self.assertEqual(self.run_script("doctor.sh").returncode, 0)
        self.replace_env(f"JAVA_HOME={self.home}", f"JAVA_HOME={self.home}/removed")
        self.assert_problem("JAVA_HOME")

    def test_checks_the_python_that_the_hook_uses(self):
        # PATH 앞쪽의 python3가 아니라 시스템 폴더의 것을 본다
        self.assertRegex(self.run_script("doctor.sh").stdout, r"통과  Python 3\.[0-9.]+ \(hook용\)")

    def test_finds_missing_program(self):
        (self.bin / "rsync").unlink()
        self.assert_problem("rsync 없음")


if __name__ == "__main__":
    unittest.main()
