import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))


class ScriptTest(unittest.TestCase):
    """임시 폴더에서 셸 스크립트를 실행한다. HOME도 임시 폴더라 실제 로그인 파일을 건드리지 않는다."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.home = self.dir / "home"
        self.secret = self.write(self.home / ".codex/auth.json", '{"login": "secret"}')
        self.clean = self.dir / "clean"
        self.work = self.dir / "work"
        self.clean.mkdir()
        self.git("init", "-q", "-b", "develop")

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def git(self, *args):
        command = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args]
        return subprocess.run(command, cwd=self.clean, check=True, capture_output=True, text=True, env=self.env())

    def commit(self, files, message="commit"):
        for name, text in files.items():
            self.write(self.clean / name, text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def env(self):
        return {"PATH": os.environ["PATH"], "HOME": str(self.home), "GIT_CONFIG_GLOBAL": "/dev/null", "LANG": "C.UTF-8"}

    def run_script(self, name, *args, cwd=None, env=None):
        command = ["bash", str(SCRIPTS / name), *map(str, args)]
        return subprocess.run(command, cwd=cwd or self.dir, capture_output=True, text=True, env={**self.env(), **(env or {})})
