"""run-agent.sh가 Codex에 읽기를 허용하는 폴더. 가짜 codex로 설정 파일만 확인한다."""

import re
import shutil
import tempfile
import unittest
from pathlib import Path

from support import ScriptTest


class CodexReadablePathsTest(ScriptTest):
    def readable(self, **env):
        # 홈이 작업 폴더의 상위 폴더에 있으면 홈 보호에 가려지므로 홈을 따로 둔다
        home = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, home)
        self.write(home / "tools/codex/a/b/bin/codex", "#!/bin/sh\nexit 0\n").chmod(0o755)
        self.write(self.work / "a.txt", "a")
        prompt, config = self.write(self.dir / "prompt.md", "x"), self.write(self.dir / "config.json", "{}")
        path = f"{home}/tools/codex/a/b/bin:/usr/bin:/bin"
        result = self.run_script("run-agent.sh", self.work, prompt, "edit", config,
                                 env={"PATH": path, "HOME": str(home), "AI_AGENT": "codex", **env})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return re.findall(r'^"(/.*)" = "read"$', (home / ".codex-ci/config.toml").read_text(), re.M)

    def test_never_opens_a_parent_of_work(self):
        # node가 없는 PC, 설치 위치가 잘못 설정된 PC
        for env in ({}, {"JAVA_HOME": str(self.dir)}):
            with self.subTest(env):
                folders = self.readable(**env)
                self.assertTrue(folders)
                for folder in folders:
                    self.assertFalse(self.work.is_relative_to(folder), folder)


if __name__ == "__main__":
    unittest.main()
