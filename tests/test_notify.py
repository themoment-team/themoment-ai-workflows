"""Discord 알림. 웹훅 자리에 로컬 HTTP 서버를 두고 실제 요청을 확인한다."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import support
import notify_discord

LINK = "https://github.com/themoment-team/demo/issues/7"
SECRET = "123/secret-token"
ALICE, BOB = "111111111111111111", "222222222222222222"


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.requests.append((self.path, dict(self.headers), json.loads(body)))
        status, headers = self.server.replies.pop(0) if self.server.replies else (204, {})
        if status is None:  # 테스트가 끝날 때까지 답하지 않는다
            self.server.release.wait(5)
            return
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()

    def do_GET(self):
        self.server.requests.append((self.path, dict(self.headers), None))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


class NotifyTest(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.server.requests, self.server.replies, self.server.release = [], [], threading.Event()
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.release.set)

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ids = Path(folder.name) / "ids.json"
        ids.write_text(json.dumps({"Alice": ALICE, "bob": BOB}))
        prefix = f"http://127.0.0.1:{self.server.server_port}/api/webhooks/"
        self.webhook = prefix + SECRET
        self.sleep = mock.Mock()
        for patch in (mock.patch.object(notify_discord, "WEBHOOK_PREFIX", prefix),
                      mock.patch.object(notify_discord, "IDS_FILE", ids),
                      mock.patch.object(notify_discord.time, "sleep", self.sleep)):
            patch.start()
            self.addCleanup(patch.stop)

    def notify(self, *args, text="", webhook=None):
        """main을 실행하고 로그를 돌려준다. 예외나 종료 코드가 나오면 테스트가 실패한다."""
        log = io.StringIO()
        env = {"DISCORD_WEBHOOK_URL": self.webhook if webhook is None else webhook, "no_proxy": "*"}
        stdin = mock.Mock(buffer=io.BytesIO(text.encode()))
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sys, "stdin", stdin), \
                contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            notify_discord.main(*args)
        self.assertNotIn("secret-token", log.getvalue())
        self.assertNotIn("Traceback", log.getvalue())
        return log.getvalue()

    def payload(self, *args, text=""):
        self.server.requests.clear()
        self.assertNotIn("::warning::", self.notify(*args, text=text))
        [(path, headers, body)] = self.server.requests
        self.assertEqual(path, f"/api/webhooks/{SECRET}")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertNotIn("urllib", headers["User-Agent"])
        self.assertEqual(body["allowed_mentions"]["parse"], [])
        return body

    def question(self, text):
        return self.payload("needs-human", LINK, text=text)["content"]

    def assert_not_sent(self, log):
        self.assertTrue(log.startswith("::warning::"), log)
        self.assertEqual(len(log.splitlines()), 1)

    def test_each_kind(self):
        titles = {"merge-approval": "머지 승인 요청", "no-response": "응답 없음", "reviewer-skipped": "리뷰어 건너뜀",
                  "job-failed": "작업 실패", "dev-check-failed": "dev 검증 실패"}
        self.assertEqual({"needs-human", *titles}, set(notify_discord.MESSAGES))
        for kind, title in titles.items():
            with self.subTest(kind):
                message, link = self.payload(kind, LINK, "alice")["content"].split("\n")
                self.assertTrue(message.startswith(f"<@{ALICE}> **{title}:** "), message)
                self.assertEqual(link, LINK)

    def test_decision_relays_only_the_first_line(self):
        content = self.question("**결정 필요:** 어느 쪽인가요?\n\n- 선택지 A\n")
        self.assertEqual(content, f"**결정 필요:** 어느 쪽인가요?\n{LINK}")

    def test_decision_without_the_expected_format(self):
        self.assertEqual(self.question("어느 쪽인가요?"), f"**결정 필요:** 어느 쪽인가요?\n{LINK}")
        for text in ("", "\n", "**결정 필요:**"):
            with self.subTest(text):
                self.assertEqual(self.question(text), f"**결정 필요:** 내용이 없습니다. 링크를 확인해 주세요.\n{LINK}")

    def test_mentions_ignore_case_and_duplicates(self):
        body = self.payload("job-failed", LINK, "ALICE", "Bob", "alice", "")
        self.assertTrue(body["content"].startswith(f"<@{ALICE}> <@{BOB}> **"))
        self.assertEqual(body["allowed_mentions"]["users"], [ALICE, BOB])

    def test_unknown_login_is_plain_text(self):
        body = self.payload("job-failed", LINK, "everyone")
        self.assertTrue(body["content"].startswith("everyone **"))
        self.assertEqual(body["allowed_mentions"], {"parse": [], "users": []})

    def test_text_cannot_mention_others(self):
        text = f"**결정 필요:** @everyone @here <@{BOB}> <@&333333333333333333> <#444444444444444444>"
        body = self.payload("needs-human", LINK, "alice", text=text)
        self.assertEqual(body["allowed_mentions"], {"parse": [], "users": [ALICE]})
        self.assertIn(r"\@everyone \@here", body["content"])
        self.assertNotIn(f"<@{BOB}>", body["content"])
        self.assertNotIn("<@&3", body["content"])
        self.assertNotIn("<#4", body["content"].replace(r"\<#4", ""))

    def test_text_cannot_change_the_message_shape(self):
        content = self.question("**결정 필요:** [승인](https://evil.example) **굵게** `코드` \\[x](y)")
        self.assertEqual(content, "**결정 필요:** \\[승인\\](https\\://evil.example) \\*\\*굵게\\*\\* \\`코드\\` "
                                  f"\\\\\\[x\\](y)\n{LINK}")
        for newline in ("\r", "\r\n", "\v", "\u2028", "\u0085"):
            with self.subTest(repr(newline)):
                self.assertEqual(self.question(f"질문{newline}가짜 줄"), f"**결정 필요:** 질문\n{LINK}")
        self.assertEqual(self.question("가\u202e나\0다"), f"**결정 필요:** 가 나 다\n{LINK}")

    def test_long_text_fits_the_limit(self):
        for char in ("가", "*", "😀"):
            with self.subTest(char):
                content = self.question(char * 5000)
                # Discord가 UTF-16 단위로 세더라도 넘지 않는다
                self.assertLessEqual(len(content.encode("utf-16-le")) // 2, 2000)
                self.assertTrue(content.endswith(f"…\n{LINK}"))

    def test_many_receivers_do_not_break_the_limit(self):
        body = self.payload("needs-human", LINK, *(f"login-{number:03}" for number in range(170)), text="가" * 5000)
        self.assertLessEqual(len(body["content"]), 2000)

    def test_secret_in_the_question_is_not_sent(self):
        token = "ghp" + "_" + "a" * 36
        content = self.question(f"**결정 필요:** {token} 를 쓸까요?")
        self.assertNotIn("aaaa", content)
        self.assertIn("링크를 확인해 주세요", content)

    def test_missing_webhook(self):
        self.assert_not_sent(self.notify("job-failed", LINK, webhook=""))
        self.assertEqual(self.server.requests, [])

    def test_invalid_webhook(self):
        with mock.patch.object(notify_discord, "WEBHOOK_PREFIX", "https://discord.com/api/webhooks/"), \
                mock.patch.object(notify_discord, "send") as send:
            for url in (self.webhook, "http://discord.com/api/webhooks/1/secret-token",
                        "https://discord.com.evil.example/api/webhooks/1/secret-token",
                        "https://discord.com@evil.example/api/webhooks/1/secret-token"):
                with self.subTest(url):
                    self.assert_not_sent(self.notify("job-failed", LINK, webhook=url))
            send.assert_not_called()

    def test_error_containing_the_url_is_not_logged(self):
        self.assert_not_sent(self.notify("job-failed", LINK, webhook=self.webhook + " a\nb"))
        self.assertEqual(self.server.requests, [])

    def test_wrong_arguments_do_not_fail_the_job(self):
        for args in (("job-failed",), ("unknown", LINK), ("job-failed", "https://evil.example/"),
                     ("job-failed", f"{LINK}\n@everyone")):
            with self.subTest(args):
                self.assert_not_sent(self.notify(*args))
        self.assertEqual(self.server.requests, [])

    def test_rate_limit_retries_once(self):
        for header, wait in ((("Retry-After", "2.5"), 2.5), (("Retry-After", "600"), 10), (("X-None", ""), 1)):
            with self.subTest(header):
                self.server.requests.clear()
                self.sleep.reset_mock()
                self.server.replies = [(429, dict([header]))]
                self.assertNotIn("::warning::", self.notify("job-failed", LINK))
                self.sleep.assert_called_once_with(wait)
                self.assertEqual(len(self.server.requests), 2)
                self.assertEqual(self.server.requests[0][2], self.server.requests[1][2])

    def test_rate_limit_twice_gives_up(self):
        self.server.replies = [(429, {"Retry-After": "1"})] * 3
        log = self.notify("job-failed", LINK)
        self.assert_not_sent(log)
        self.assertIn("429", log)
        self.assertEqual(len(self.server.requests), 2)

    def test_http_errors_are_not_retried(self):
        for status in (400, 404, 500):
            with self.subTest(status):
                self.server.requests.clear()
                self.server.replies = [(status, {})]
                log = self.notify("job-failed", LINK)
                self.assert_not_sent(log)
                self.assertIn(str(status), log)
                self.assertEqual(len(self.server.requests), 1)

    def test_redirect_is_not_followed(self):
        for status in (301, 302, 303, 307, 308):
            with self.subTest(status):
                self.server.requests.clear()
                self.server.replies = [(status, {"Location": "/elsewhere"})]
                self.assert_not_sent(self.notify("job-failed", LINK))
                self.assertEqual(len(self.server.requests), 1)

    def test_timeout(self):
        self.server.replies = [(None, {})]
        with mock.patch.object(notify_discord, "TIMEOUT", 0.1):
            self.assert_not_sent(self.notify("job-failed", LINK))
        self.assertEqual(len(self.server.requests), 1)


class CommandTest(unittest.TestCase):
    def test_exit_code_is_zero_without_a_usable_webhook(self):
        for env in ({}, {"DISCORD_WEBHOOK_URL": "https://evil.example/secret-token"}):
            with self.subTest(env):
                command = [sys.executable, str(support.SCRIPTS / "notify_discord.py"), "job-failed", LINK, "alice"]
                result = subprocess.run(command, capture_output=True, encoding="utf-8",
                                        env={"PATH": os.environ["PATH"], "LANG": "C.UTF-8", **env})
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                self.assertTrue(result.stdout.startswith("::warning::"))
                self.assertNotIn("secret-token", result.stdout)

    def test_ids_file_format(self):
        ids = json.loads(notify_discord.IDS_FILE.read_text(encoding="utf-8"))
        self.assertIsInstance(ids, dict)
        for login, user in ids.items():
            self.assertRegex(login, r"\A[A-Za-z0-9-]+\Z")
            self.assertIsInstance(user, str)
            self.assertRegex(user, r"\A[0-9]{17,20}\Z")


if __name__ == "__main__":
    unittest.main()
