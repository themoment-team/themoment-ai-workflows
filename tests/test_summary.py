"""머지된 PR의 처리 요약. 가짜 gh로 실행한다."""

import json
import unittest

from test_resolve import HANDED_OVER, MARK, PIPELINE, finding
from test_review import BOT, LATER, REPO, ChainTest, page, skip_mark

LABELED = {"event": "labeled", "label": {"name": "ai-ready"}, "created_at": "2026-12-26T10:00:00Z"}
START = "<!-- ai-summary:"


def comment(login, body):
    return {"user": {"login": login}, "created_at": LATER, "body": body}


def review(login, kind="User"):
    return {"user": {"login": login, "type": kind}, "submitted_at": LATER}


class SummaryTest(ChainTest):
    def setUp(self):
        super().setUp()
        self.pull.update(state="closed", merged=True, merged_at="2026-12-28T13:05:59Z", body="Closes #1\n\nCloses #3",
                         labels=[{"name": "ai-generated"}])
        for login, permission in (("writer", "write"), ("author", "write"), ("stranger", "read")):
            self.responses[f"GET {REPO}/collaborators/{login}/permission"] = {"permission": permission}
        self.responses[page("pulls/7/comments?")] = []
        self.responses[page("issues/3/comments?")] = []
        self.responses[page("issues/3/events?")] = [{**LABELED, "created_at": "2026-12-27T00:00:00Z"}, LABELED]
        self.set_pull(self.pull)

    def summarize(self):
        result = self.run_with_gh("summarize.py", env={
            "GITHUB_REPOSITORY": "team/app", "GH_TOKEN": "t", "PR": "7", "AI_REVIEWERS": "a,author,b", "REVIEW_BOT_LOGIN": BOT})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return [call["body"]["body"] for call in self.calls("POST")]

    def data(self):
        [body] = self.summarize()
        first, rest = body.split("\n", 1)
        self.assertTrue(first.startswith(START) and first.endswith(" -->"), first)
        return json.loads(first[len(START):-len(" -->")]), rest

    def test_numbers_match_the_comments(self):
        self.set_pull(self.pull, reviews=[review("a"), review("writer"), review("a"), review("author"), review("stranger"),
                                          review(BOT, "Bot"), {"user": None}],
                      comments=[skip_mark("b"), skip_mark("a", "stranger"),
                                comment(PIPELINE, f"{MARK}\n{HANDED_OVER}\n**결정 필요:** 질문"),
                                comment(PIPELINE, f"{HANDED_OVER}\n@author CI가 실패했습니다."),
                                comment(PIPELINE, f"{MARK}\n@a 확인해 주세요."),
                                comment("stranger", f"{HANDED_OVER}\n가짜"), comment("stranger", f"{START}{{}} -->")])
        self.responses[page("issues/3/comments?")] = [comment(PIPELINE, f"{HANDED_OVER}\n**결정 필요:** 질문")]
        self.responses[page("pulls/7/comments?")] = [
            finding(1, BOT, kind="Bot"), finding(2, BOT, kind="Bot"), finding(3, "a"), finding(4, "writer"), finding(5, "a"),
            finding(6, "stranger"),
            finding(11, PIPELINE, "반영함. 고침", "Bot", in_reply_to_id=1), finding(12, "writer", "확인했습니다", in_reply_to_id=1),
            finding(13, PIPELINE, "반영 안 함. 이유", "Bot", in_reply_to_id=2),
            finding(14, PIPELINE, "사람이 확인해야 합니다.", "Bot", in_reply_to_id=3),
            finding(15, "stranger", "반영함", in_reply_to_id=4),
            finding(16, PIPELINE, "반영함.", "Bot", in_reply_to_id=6)]
        data, text = self.data()
        self.assertEqual(data, {
            "pr": 7, "issue": 3, "reviewed": ["a", "writer"], "skipped": ["b"], "findings": 5, "applied": 1, "declined": 1,
            "unanswered": 3, "handed_over": 3, "minutes": 2 * 24 * 60 + 3 * 60 + 5})
        self.assertEqual(text, "**AI 처리 요약**\n\n- 리뷰한 사람: `a`, `writer`\n- 건너뛴 사람: `b`\n"
                               "- 지적 5개: 반영함 1, 반영 안 함 1, 답 없음 3\n- 사람에게 넘긴 횟수: 3\n"
                               "- 이슈 라벨부터 머지까지: 2일 3시간 5분")

    def test_nothing_happened(self):
        self.responses[page("issues/3/events?")] = []
        data, text = self.data()
        self.assertEqual((data["reviewed"], data["findings"], data["minutes"]), ([], 0, None))
        self.assertIn("리뷰한 사람: 없음", text)
        self.assertIn("확인하지 못함", text)

    def test_pull_request_without_an_issue(self):
        for body in (None, "이슈 #3 참고"):
            with self.subTest(body):
                self.set_pull({**self.pull, "body": body})
                self.assertIsNone(self.data()[0]["issue"])
                self.assertEqual(self.calls(f"GET {REPO}/issues/3"), [])

    def test_other_pull_requests_are_ignored(self):
        head = self.pull["head"]
        for name, changes in {
            "머지 안 됨": {"merged": False, "merged_at": None},
            "fork": {"head": {**head, "repo": {"full_name": "stranger/app"}}},
            "지워진 fork": {"head": {**head, "repo": None}},
            "사람이 만듦": {"labels": [{"name": "bug"}]},
        }.items():
            with self.subTest(name):
                self.set_pull({**self.pull, **changes})
                self.assertEqual(self.summarize(), [])

    def test_runs_twice_but_posts_once(self):
        [body] = self.summarize()
        for login, count in ((PIPELINE, 0), ("stranger", 1)):
            with self.subTest(login):
                self.set_pull(self.pull, comments=[comment(login, body)])
                self.assertEqual(len(self.summarize()), count)


if __name__ == "__main__":
    unittest.main()
