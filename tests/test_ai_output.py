"""AI가 쓴 내용이 PC 밖으로 나가기 전의 검사(read-ai-output, guard-secrets)."""

import os
import unittest

from support import ScriptTest

# 검사에 걸리는 문자열을 이 파일에 그대로 두지 않으려고 나눠 쓴다
TOKENS = ("ghp" + "_" + "a" * 36, "github" + "_pat_" + "a" * 30, "sk" + "-" + "a" * 30,
          '"refresh_token": "' + "a" * 40 + '"', "-----BEGIN " + "OPENSSH PRIVATE KEY-----")


class ReadOutputTest(ScriptTest):
    def setUp(self):
        super().setUp()
        self.out = self.work / ".ai-out"
        self.out.mkdir(parents=True)
        self.file = self.out / "summary.md"

    def read(self, name="summary.md"):
        return self.run_script("read-ai-output.sh", self.work, name)

    def assert_refused(self):
        result = self.read()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")

    def test_prints_a_normal_file(self):
        self.file.write_text("요약\n")
        self.assertEqual(self.read().stdout, "요약\n")

    def test_missing_file_has_its_own_code(self):
        self.assertEqual(self.read().returncode, 3)

    def test_refuses_links_to_login_files(self):
        self.file.symlink_to(self.secret)
        self.assert_refused()
        self.file.unlink()
        os.link(self.secret, self.file)
        self.assert_refused()

    def test_refuses_linked_folder(self):
        self.out.rmdir()
        self.out.symlink_to(self.secret.parent)
        result = self.read("auth.json")
        self.assertEqual((result.returncode, result.stdout), (1, ""))

    def test_refuses_names_outside_the_folder(self):
        for name in ("../../home/.codex/auth.json", "..", ""):
            with self.subTest(name):
                result = self.read(name)
                self.assertEqual((result.returncode, result.stdout), (1, ""))

    def test_refuses_pipe_and_huge_file(self):
        os.mkfifo(self.file)
        self.assert_refused()
        self.file.unlink()
        self.file.write_text("a" * 200_001)
        self.assert_refused()

    def test_refuses_token_text(self):
        for token in TOKENS:
            with self.subTest(token[:12]):
                self.file.write_text(f"결과: {token}\n")
                self.assert_refused()


class GuardStagedTest(ScriptTest):
    def guard(self, text):
        self.write(self.clean / "a.txt", text)
        self.git("add", "-A")
        return self.run_script("guard-secrets.sh", cwd=self.clean).returncode

    def test_blocks_token_in_staged_change(self):
        for token in TOKENS:
            with self.subTest(token[:12]):
                self.assertEqual(self.guard(token), 1)

    def test_oauth_code_is_not_a_secret(self):
        self.assertEqual(self.guard('const body = { "access_token": token, "refresh_token": "test" }\n'), 0)


if __name__ == "__main__":
    unittest.main()
