"""run-checks.sh의 격리. bubblewrap이 있는 Linux에서만 실제로 실행한다."""

import json
import os
import shutil
import socket
import sys
import unittest

from support import ScriptTest


class RunChecksTest(ScriptTest):
    def run_checks(self, *commands, env=None):
        self.write(self.work / "src/a.txt", "a")
        config = self.write(self.dir / "config.json", json.dumps({"isolated_checks": list(commands)}))
        return self.run_script("run-checks.sh", self.work, config, env=env)

    @unittest.skipIf(sys.platform == "linux", "Linux가 아닌 PC의 동작")
    def test_not_supported_elsewhere(self):
        self.assertEqual(self.run_checks("touch ran").returncode, 3)
        self.assertFalse((self.work / "ran").exists())

    def test_failure_with_code_3_is_not_unsupported(self):
        # 격리 확인(true)은 통과하고 검사는 3으로 끝나는 가짜 bwrap
        self.write(self.dir / "bin/uname", "#!/bin/sh\necho Linux\n").chmod(0o755)
        self.write(self.dir / "bin/bwrap", '#!/bin/sh\ncase "$*" in *" / / true") exit 0 ;; esac\nexit 3\n').chmod(0o755)
        self.assertEqual(self.run_checks("x", env={"PATH": f"{self.dir}/bin:{os.environ['PATH']}"}).returncode, 1)

    @unittest.skipUnless(sys.platform == "linux", "Linux PC의 동작")
    def test_not_supported_without_bubblewrap(self):
        tools = self.dir / "tools"
        tools.mkdir()
        for name in ("bash", "dirname", "uname", "python3"):
            (tools / name).symlink_to(shutil.which(name))
        self.assertEqual(self.run_checks("touch ran", env={"PATH": str(tools)}).returncode, 3)
        self.assertFalse((self.work / "ran").exists())


@unittest.skipUnless(sys.platform == "linux", "Linux에서만 지원함")
class IsolationTest(ScriptTest):
    run_checks = RunChecksTest.run_checks

    def setUp(self):
        super().setUp()
        self.work.mkdir()
        # CI에서는 격리를 확인하지 못한 채 통과하지 않게 한다
        if self.run_checks("true").returncode == 3 and "REQUIRE_SANDBOX_TESTS" not in os.environ:
            self.skipTest("이 환경은 bubblewrap 실행을 허용하지 않음")

    def test_can_write_in_work_and_reports_failure(self):
        self.assertEqual(self.run_checks("echo ok > src/b.txt").returncode, 0)
        self.assertEqual((self.work / "src/b.txt").read_text(), "ok\n")
        self.assertNotEqual(self.run_checks("false", "touch later").returncode, 0)
        self.assertFalse((self.work / "later").exists())

    def test_login_files_are_invisible(self):
        self.assertNotEqual(self.run_checks(f"cat '{self.secret}'").returncode, 0)

    def test_repository_settings_are_read_only(self):
        for name in (".github/workflows/ci.yml", ".husky/pre-commit", ".Claude/settings.json", ".mcp.json", "AGENTS.md"):
            with self.subTest(name):
                self.write(self.work / name, "a")
                self.assertNotEqual(self.run_checks(f"echo evil > {name}").returncode, 0)

    def test_settings_replaced_by_a_link_do_not_open_the_home(self):
        (self.work / ".agents").symlink_to(self.secret.parent)
        result = self.run_checks("cp .agents/auth.json stolen")
        self.assertEqual(result.returncode, 1)
        self.assertIn("링크", result.stdout)
        self.assertFalse((self.work / "stolen").exists())

    def test_own_localhost_works_but_not_the_pc_or_internet(self):
        listen = "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); s.listen(); socket.create_connection(s.getsockname(),3)"
        self.assertEqual(self.run_checks(f'python3 -c "{listen}"').returncode, 0)
        with socket.create_server(("127.0.0.1", 0)) as server:
            for host, port in (server.getsockname(), ("140.82.121.3", 443)):
                connect = f"import socket; socket.create_connection(('{host}',{port}),3)"
                self.assertNotEqual(self.run_checks(f'python3 -c "{connect}"').returncode, 0, host)


if __name__ == "__main__":
    unittest.main()
