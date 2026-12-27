"""run-checks.sh의 격리. bubblewrap이 있는 Linux에서만 실제로 실행한다."""

import json
import shutil
import socket
import sys
import unittest

from support import ScriptTest


class RunChecksTest(ScriptTest):
    def run_checks(self, *commands):
        self.write(self.work / "src/a.txt", "a")
        config = self.write(self.dir / "config.json", json.dumps({"isolated_checks": list(commands)}))
        return self.run_script("run-checks.sh", self.work, config)

    @unittest.skipIf(sys.platform == "linux", "Linux가 아닌 PC의 동작")
    def test_not_supported_elsewhere(self):
        self.assertEqual(self.run_checks("touch ran").returncode, 3)
        self.assertFalse((self.work / "ran").exists())


@unittest.skipUnless(sys.platform == "linux" and shutil.which("bwrap"), "bubblewrap이 필요함")
class IsolationTest(RunChecksTest):
    def setUp(self):
        super().setUp()
        self.work.mkdir()
        if self.run_checks("true").returncode != 0:
            self.skipTest("이 환경은 bubblewrap 실행을 허용하지 않음")

    def test_can_write_in_work_and_reports_failure(self):
        self.assertEqual(self.run_checks("echo ok > src/b.txt").returncode, 0)
        self.assertEqual((self.work / "src/b.txt").read_text(), "ok\n")
        self.assertNotEqual(self.run_checks("false", "touch later").returncode, 0)
        self.assertFalse((self.work / "later").exists())

    def test_login_files_are_invisible(self):
        self.assertNotEqual(self.run_checks(f"cat '{self.secret}'").returncode, 0)

    def test_repository_settings_are_read_only(self):
        self.write(self.work / ".github/workflows/ci.yml", "a")
        self.assertNotEqual(self.run_checks("echo evil > .github/workflows/ci.yml").returncode, 0)

    def test_own_localhost_works_but_not_the_pc_or_internet(self):
        listen = "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); s.listen(); socket.create_connection(s.getsockname(),3)"
        self.assertEqual(self.run_checks(f'python3 -c "{listen}"').returncode, 0)
        with socket.create_server(("127.0.0.1", 0)) as server:
            for host, port in (server.getsockname(), ("140.82.121.3", 443)):
                connect = f"import socket; socket.create_connection(('{host}',{port}),3)"
                self.assertNotEqual(self.run_checks(f'python3 -c "{connect}"').returncode, 0, host)


if __name__ == "__main__":
    unittest.main()
