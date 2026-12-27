import json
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


FAKE_GH = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
here, args = Path(__file__).parent, sys.argv[1:]
method = args[args.index("-X") + 1] if "-X" in args else "GET"
path = args[3] if "-X" in args else args[1]
call = {"call": f"{method} {path}", "token": os.environ.get("GH_TOKEN"),
        "body": json.load(sys.stdin) if "--input" in args else None}
with open(here / "calls.jsonl", "a") as log:
    log.write(json.dumps(call) + "\\n")
responses = json.loads((here / "responses.json").read_text())
if call["call"] not in responses:
    print('{"message": "Not Found"}')
    sys.exit(1)
response = responses[call["call"]]
print(response if isinstance(response, str) else json.dumps(response))
"""


class GhTest(ScriptTest):
    """가짜 gh로 스크립트를 실행한다. 응답을 정해 두지 않은 요청은 실패한다."""

    def setUp(self):
        super().setUp()
        self.responses = {}
        self.write(self.dir / "bin/gh", FAKE_GH).chmod(0o755)
        self.output = self.write(self.dir / "github-output", "")

    def env(self):
        env = super().env()
        return {**env, "PATH": f"{self.dir}/bin:{env['PATH']}", "GITHUB_OUTPUT": str(self.dir / "github-output")}

    def run_with_gh(self, name, *args, env=None):
        (self.dir / "bin/responses.json").write_text(json.dumps(self.responses))
        (self.dir / "bin/calls.jsonl").write_text("")
        if name.endswith(".sh"):
            return self.run_script(name, *args, env=env)
        command = [sys.executable, str(SCRIPTS / name), *map(str, args)]
        return subprocess.run(command, cwd=self.dir, capture_output=True, text=True, env={**self.env(), **(env or {})})

    def calls(self, prefix=""):
        calls = map(json.loads, (self.dir / "bin/calls.jsonl").read_text().splitlines())
        return [call for call in calls if call["call"].startswith(prefix)]
