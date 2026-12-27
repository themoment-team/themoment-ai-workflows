"""워크플로우의 스크립트가 언제 누구에게 Discord 알림을 보내는지. 가짜 gh와 로컬 웹훅으로 실행한다."""

import json
import re
import subprocess
import sys
import textwrap
import threading
import unittest
from http.server import HTTPServer

from support import SCRIPTS
from test_notify import Handler
from test_resolve import HANDED_OVER, MARK, PIPELINE, ResolveTest, check_run, finding
from test_review import DISPATCH, LATER, NOW, REPO, labeled, page, skip_mark

PULL = "https://github.com/team/app/pull/7"
RUN = "https://github.com/team/app/actions/runs/50"
IDS = {"a": "111111111111111111", "b": "222222222222222222", "author": "333333333333333333"}
# 스크립트를 고치지 않고 웹훅 주소와 ID 파일만 바꾼다. 가짜 gh에는 물려주지 않는다
PATCH = """
import os, pathlib, sys
del os.environ["PYTHONPATH"]
sys.path.insert(0, {scripts!r})
import notify_discord
notify_discord.WEBHOOK_PREFIX = {prefix!r}
notify_discord.IDS_FILE = pathlib.Path({ids!r})
"""
# 워크플로우의 step이 부르는 python3. notify_discord.py도 위에서 바꾼 모듈로 실행한다
PYTHON = """#!/bin/sh
case "$1" in
  *notify_discord.py) shift; exec {python} -c 'import sys, notify_discord; notify_discord.main(*sys.argv[1:])' "$@" ;;
esac
exec {python} "$@"
"""


class WiringTest(ResolveTest):
    webhook = ""

    def setUp(self):
        super().setUp()
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.server.requests, self.server.replies = [], []
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        prefix = f"http://127.0.0.1:{self.server.server_port}/api/webhooks/"
        self.webhook = f"{prefix}1/secret-token"
        ids = self.write(self.dir / "ids.json", json.dumps(IDS))
        self.write(self.dir / "site/sitecustomize.py", PATCH.format(scripts=str(SCRIPTS), prefix=prefix, ids=str(ids)))
        self.write(self.dir / "bin/python3", PYTHON.format(python=sys.executable)).chmod(0o755)
        (self.dir / ".ai-workflows").symlink_to(SCRIPTS.parent)
        self.responses[f"GET {REPO}/issues/7"] = {"labels": []}

    def env(self):
        return {**super().env(), "PYTHONPATH": str(self.dir / "site"), "DISCORD_WEBHOOK_URL": self.webhook, "no_proxy": "*"}

    def assert_sent(self, *expected):
        """보낸 알림은 (제목, 링크, 받을 사람들)과 순서까지 같아야 한다."""
        sent = []
        for _, _, body in self.server.requests:
            message, link = body["content"].split("\n")
            title = re.search(r"\*\*(.+?):\*\*", message).group(1)
            sent.append((title, link, body["allowed_mentions"]["users"]))
        self.assertEqual(sent, [(title, link, [IDS[login] for login in logins]) for title, link, logins in expected])
        self.server.requests.clear()

    def watchdog(self, title, *comments):
        self.set_pull(self.pull, events=[labeled()], comments=comments)
        self.responses.update({
            f"GET {REPO}/actions/workflows/ai.yml/runs?event=workflow_dispatch&status={status}&per_page=100":
                {"workflow_runs": runs} for status, runs in (
                    ("queued", [{"id": 50, "display_title": title, "html_url": RUN}]), ("in_progress", []))})
        self.responses[f"GET {REPO}/actions/runs/50/jobs?per_page=100"] = {"jobs": [
            {"status": "queued", "labels": ["self-hosted", "x"], "created_at": "2026-12-28T11:00:00Z"}]}
        self.responses[page("pulls?state=open")] = []
        self.responses[f"POST {REPO}/actions/runs/50/cancel"] = {}
        self.ok("watchdog", NOW)

    def test_finished_resolve_asks_the_mentioned_reviewers(self):
        self.ci([check_run()])
        self.comments(finding(1, "a"), finding(2, "b"))
        self.resolve("finish", "0")
        self.assert_sent(("머지 승인 요청", PULL, ["a", "b"]))
        self.resolve("finish", "0", AI_REVIEWERS="")
        self.assert_sent(("머지 승인 요청", PULL, ["author"]))

    def test_failed_ci_goes_to_the_author_once(self):
        self.ci([check_run(conclusion="failure")])
        self.resolve("finish", "0")
        self.assert_sent(("작업 실패", PULL, ["author"]))

    def test_failed_resolve_goes_to_the_author(self):
        self.resolve("fail", RUN_URL=RUN)
        self.assert_sent(("작업 실패", RUN, ["author"]))

    def test_skipped_reviewer(self):
        self.set_pull(self.pull, events=[labeled()])
        self.ok("next", RESULT="failure")
        self.assert_sent(("리뷰어 건너뜀", PULL, ["a"]))
        self.watchdog("review #7 a")
        self.assert_sent(("리뷰어 건너뜀", PULL, ["a"]))

    def test_watchdog_does_not_repeat_itself(self):
        self.watchdog("review #7 a", skip_mark("a"))
        self.assert_sent()
        self.watchdog("resolve #7 ")
        self.assert_sent(("응답 없음", PULL, ["author"]))
        [body] = self.posted()
        self.watchdog("resolve #7 ", {"user": {"login": PIPELINE}, "created_at": LATER, "body": body})
        self.assert_sent()

    def test_failed_notification_is_not_repeated_by_the_watchdog(self):
        self.server.replies = [(500, {})]
        self.watchdog("resolve #7 ")
        self.assert_sent(("응답 없음", PULL, ["author"]))
        [body] = self.posted()
        self.watchdog("resolve #7 ", {"user": {"login": PIPELINE}, "created_at": LATER, "body": body})
        self.assert_sent()

    def test_progress_is_not_sent(self):
        self.set_pull(self.pull)
        self.ok("start")
        self.set_pull(self.pull, events=[labeled()])
        self.ok("check")
        self.ok("next")
        self.finished_chain()
        self.resolve("check")
        self.finished_chain(pull={**self.pull, "state": "closed"})
        self.resolve("finish", "0")
        self.resolve("fail")
        self.assert_sent()

    def test_result_is_the_same_without_a_working_webhook(self):
        self.ci([check_run()])
        working, results = self.webhook, []
        for webhook, replies in ((working, []), ("", []), (working, [(500, {})]), ("https://evil.example/secret-token", [])):
            self.webhook, self.server.replies = webhook, replies
            result = self.resolve("finish", "0")
            self.assertNotIn("secret-token", result.stdout + result.stderr)
            results.append(self.calls())
            self.watchdog("review #7 a")
            results[-1] += self.calls()
            self.assertEqual(len(self.calls(DISPATCH)), 1)
            self.finished_chain()
        for other in results[1:]:
            self.assertEqual(other, results[0])

    def step(self, workflow, name, **env):
        """워크플로우 파일에 적힌 명령을 그대로 실행한다."""
        text = (SCRIPTS.parent / ".github/workflows" / workflow).read_text()
        [step] = [step for step in re.split(r"\n      - ", text) if step.startswith(f"name: {name}\n")]
        command = textwrap.dedent(re.search(r"\n        run: (?:\|\n)?(.*?)(?=\n\n|\Z)", step, re.S).group(1))
        (self.dir / "bin/responses.json").write_text(json.dumps(self.responses))
        result = subprocess.run(["bash", "-e", "-c", command], cwd=self.dir, capture_output=True, text=True, env={
            **self.env(), "GITHUB_REPOSITORY": "team/app", "GH_TOKEN": "t", **env})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_question_is_read_from_github(self):
        def comment(login, body):
            return {"user": {"login": login}, "created_at": LATER, "body": body}
        issue = "https://github.com/team/app/issues/7"
        for workflow, name, env, link, mark in (
                ("implement.yml", "이슈에 남긴 질문을 Discord로 알리기", {"ISSUE": "7", "OWNER": "a", "URL": issue}, issue, ""),
                ("resolve.yml", "PR에 남긴 질문을 Discord로 알리기", {"PR": "7", "OWNER": "a", "URL": PULL}, PULL, f"{MARK}\n")):
            with self.subTest(workflow):
                self.set_pull(self.pull, comments=[
                    comment(PIPELINE, f"{HANDED_OVER}\n**결정 필요:** 예전 질문"),
                    comment(PIPELINE, f"{mark}{HANDED_OVER}\n**결정 필요:** 어느 쪽인가요?\n\n- 선택지"),
                    comment("stranger", f"{HANDED_OVER}\n**결정 필요:** 가짜 질문"), comment(PIPELINE, "다른 글")])
                self.step(workflow, name, **env)
                self.assertIn(" 어느 쪽인가요?\n", self.server.requests[0][2]["content"])
                self.assert_sent(("결정 필요", link, ["a"]))

    def test_unreadable_question_is_still_sent(self):
        del self.responses[page("issues/7/comments?")]
        self.step("resolve.yml", "PR에 남긴 질문을 Discord로 알리기", PR="7", OWNER="author", URL=PULL)
        self.assertIn("링크를 확인해 주세요", self.server.requests[0][2]["content"])
        self.assert_sent(("결정 필요", PULL, ["author"]))

    def test_failed_implementation_goes_to_the_owner(self):
        self.step("implement.yml", "Discord로 실패 알리기", OWNER="a", RUN_URL=RUN)
        self.assert_sent(("작업 실패", RUN, ["a"]))


if __name__ == "__main__":
    unittest.main()
