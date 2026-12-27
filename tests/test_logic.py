"""GitHub 응답을 보고 판단하는 로직."""

import json
import unittest

import support  # noqa: F401  scripts/를 import 경로에 넣는다
import pull_request
import repo_config
import review_chain
import review_comments
import review_post

BOT = "pr-agent-demo[bot]"


def user(login, kind="User"):
    return {"login": login, "type": kind}


class RepoConfigTest(unittest.TestCase):
    def test_defaults(self):
        config = repo_config.parse("{}")
        self.assertEqual(config["base_branch"], "develop")
        self.assertEqual(config["setup"], [])

    def test_env_cannot_change_what_runs(self):
        for name in ("PATH", "HOME", "BASH_ENV", "NODE_OPTIONS", "LD_PRELOAD", "DYLD_INSERT_LIBRARIES", "GH_TOKEN",
                     "GIT_SSH_COMMAND", "CODEX_HOME", "ANTHROPIC_BASE_URL", "OPENAI_BASE_URL", "PYTHONPATH", "lower", "A=B",
                     "GRADLE_OPTS", "JAVA_OPTS", "MAVEN_OPTS", "GRADLE_USER_HOME", "NODE_PATH", "NODE_EXTRA_CA_CERTS",
                     "HTTPS_PROXY", "SSL_CERT_FILE", "SSH_AUTH_SOCK", "XDG_CONFIG_HOME", "UV_INDEX_URL", "PIP_INDEX_URL"):
            with self.subTest(name), self.assertRaises(repo_config.ConfigError):
                repo_config.parse(json.dumps({"env": {name: "x"}}))

    def test_service_env_is_allowed(self):
        env = {"API_BASE_URL": "http://localhost:8080"}
        self.assertEqual(repo_config.parse(json.dumps({"env": env}))["env"], env)

    def test_rejects_mistakes(self):
        for raw in ("[]", "{", '{"check": []}', '{"setup": "pnpm i"}', '{"checks": ["a\\nb"]}', '{"toolchains": ["ruby"]}',
                    '{"base_branch": "--upload-pack=x"}', '{"env": {"A": 1}}'):
            with self.subTest(raw), self.assertRaises(repo_config.ConfigError):
                repo_config.parse(raw)


class ExamplesTest(unittest.TestCase):
    def test_examples_are_valid(self):
        examples = list((support.SCRIPTS.parent / "examples").glob("*.json"))
        self.assertTrue(examples)
        for path in examples:
            with self.subTest(path.name):
                config = repo_config.parse(path.read_text())
                self.assertTrue(config["checks"] or config["isolated_checks"])


class PullRequestTest(unittest.TestCase):
    def reason(self, head="add/x", base="develop", repo="team/app", state="open"):
        head_repo = {"full_name": repo} if repo else None
        pr = {"head": {"ref": head, "repo": head_repo}, "base": {"ref": base}, "state": state}
        return pull_request.skip_reason(pr, "team/app", "develop")

    def test_targets(self):
        self.assertIsNone(self.reason())
        self.assertIsNotNone(self.reason(repo="stranger/app"))
        self.assertIsNotNone(self.reason(repo=None))
        self.assertIsNotNone(self.reason(head="hotfix/login", base="main"))
        self.assertIsNotNone(self.reason(head="develop", base="main"))
        self.assertIsNotNone(self.reason(state="closed"))

    def test_branch_names(self):
        self.assertEqual(pull_request.branch_name("fix/login-error\n", 7, set()), "fix/login-error")
        for bad in (None, "", "feature/x", "fix/한글", "fix/a b", "fix/../main", "fix/x;rm", "fix/" + "a" * 80, "main"):
            with self.subTest(bad):
                self.assertEqual(pull_request.branch_name(bad, 7, set()), "add/issue-7")
        self.assertEqual(pull_request.branch_name("fix/a", 7, {"fix/a", "fix/a-2"}), "fix/a-3")

    def test_titles(self):
        self.assertEqual(pull_request.title("fix(auth): $(id) `x`\n", "이슈"), "fix(auth): $(id) `x`")
        self.assertEqual(pull_request.title("가" * 100, "이슈"), "가" * 100)
        for bad in (None, "", " \n", "a\nb", "a\rb", "a\u2028b", "a\x00b", "가" * 101):
            with self.subTest(bad):
                self.assertEqual(pull_request.title(bad, "이슈"), "이슈")

    def test_closing_words(self):
        for body in ("요약\n\nCloses #7", "fixes: #7.", "Resolved #7"):
            with self.subTest(body):
                self.assertTrue(pull_request.closes(body, 7))
        for body in (None, "", "Closes #70", "#7 참고", "Closes #17"):
            with self.subTest(body):
                self.assertFalse(pull_request.closes(body, 7))


class ReviewCommentsTest(unittest.TestCase):
    def comment(self, number, author, body="지적", reply_to=None, kind="User"):
        return {"id": number, "user": user(author, kind), "path": "a.js", "line": 1, "body": body, "in_reply_to_id": reply_to}

    def test_only_bot_and_writers_are_trusted(self):
        comments = [self.comment(1, BOT, kind="Bot"), self.comment(2, "member"), self.comment(3, "stranger"),
                    self.comment(4, "other[bot]", kind="Bot")]
        permissions = {"member": "write", "stranger": "read"}
        trusted = review_comments.trusted_authors(comments, BOT, permissions.get)
        self.assertEqual(trusted, {BOT, "member"})
        self.assertEqual([f["id"] for f in review_comments.findings(comments, trusted)], [1, 2])

    def test_status_comes_from_trusted_replies_only(self):
        comments = [self.comment(1, "member"), self.comment(2, "member"), self.comment(3, "member"),
                    self.comment(4, "github-actions[bot]", "반영함. 고침", 1, "Bot"),
                    self.comment(5, "member", "반영하지 않음", 2),
                    self.comment(6, "stranger", "반영함", 3)]
        found = review_comments.findings(comments, {"member"})
        self.assertEqual([f["status"] for f in found], ["applied", "declined", "open"])

    def test_deleted_account_is_ignored(self):
        comment = {**self.comment(1, "x"), "user": None}
        self.assertEqual(review_comments.trusted_authors([comment], BOT, {}.get), {BOT})
        self.assertEqual(review_comments.findings([comment], {BOT}), [])

    def test_replies_only_to_asked_comments(self):
        replies = [{"id": 1, "reply": "반영함"}, {"id": 1, "reply": "again"}, {"id": 9, "reply": "x"}, {"id": 2, "reply": 3}, "x"]
        self.assertEqual(review_comments.valid_replies(replies, [{"id": 1}, {"id": 2}]), {1: "반영함"})
        self.assertEqual(review_comments.valid_replies({"id": 1}, [{"id": 1}]), {})


class ReviewChainTest(unittest.TestCase):
    SINCE = "2026-12-27T00:00:00Z"
    LATER = "2026-12-27T00:10:00Z"

    def pending(self, reviews=(), comments=()):
        return review_chain.pending(["owner", "a", " b ", "", "A"], "Owner", self.SINCE, reviews, comments)

    def skip_mark(self, author):
        return {"user": user(author), "created_at": self.LATER, "body": review_chain.skip_comment("a", "실패해")}

    def test_order_without_author_and_duplicates(self):
        self.assertEqual(self.pending(), ["a", "b"])

    def test_only_reviews_after_start_count(self):
        old = {"user": user("a"), "submitted_at": "2026-12-26T23:59:59Z"}
        new = {"user": user("A"), "submitted_at": self.LATER}
        self.assertEqual(self.pending(reviews=[old]), ["a", "b"])
        self.assertEqual(self.pending(reviews=[old, new]), ["b"])

    def test_stranger_cannot_fake_a_skip(self):
        self.assertEqual(self.pending(comments=[self.skip_mark("stranger")]), ["a", "b"])
        self.assertEqual(self.pending(comments=[self.skip_mark("github-actions[bot]")]), ["b"])

    def test_marks_count_only_at_the_start_of_a_pipeline_comment(self):
        quoted = {**self.skip_mark("github-actions[bot]"), "body": "**결정 필요:** " + review_chain.skip_comment("a", "x")}
        self.assertEqual(self.pending(comments=[quoted]), ["a", "b"])
        mark = review_chain.RESOLVED_MARK
        for author, body, expected in (("github-actions[bot]", f"{mark}\n끝", True), ("stranger", f"{mark}\n끝", False),
                                       ("github-actions[bot]", f"질문 {mark}", False)):
            with self.subTest(author=author, body=body):
                self.assertEqual(review_chain.marked([{"user": user(author), "body": body}], mark), expected)
        self.assertFalse(review_chain.marked([{"user": None, "body": mark}], mark))

    def test_started_at_uses_the_last_label(self):
        def event(time, name="review:team", kind="labeled"):
            return {"event": kind, "label": {"name": name}, "created_at": time}
        self.assertIsNone(review_chain.started_at([event("1", "bug"), {"event": "closed"}]))
        self.assertEqual(review_chain.started_at([event("1"), event("2"), event("3", kind="unlabeled")]), "2")


class ReviewPostTest(unittest.TestCase):
    PATCH = "@@ -1,2 +1,3 @@\n a\n-b\n+c\n+++ d\n@@ -10 +11 @@ f\n-x\n+y\n\\ No newline at end of file"

    def build(self, *comments):
        files = [{"filename": "a.js", "patch": self.PATCH}, {"filename": "image.png"}]
        return review_post.build({"summary": "요약", "comments": list(comments)}, files, "sha")["comments"]

    def test_right_lines(self):
        self.assertEqual(review_post.right_lines(self.PATCH), {1, 2, 3, 11})
        self.assertEqual(review_post.right_lines(None), set())

    def test_comment_outside_diff_moves_to_nearest_line(self):
        self.assertEqual(self.build({"path": "a.js", "line": 2, "body": "x"})[0]["body"], "x")
        moved = self.build({"path": "a.js", "line": 9, "body": "x"}, {"path": "b.js", "line": 5, "body": "x"})
        self.assertEqual([(c["path"], c["line"]) for c in moved], [("a.js", 11), ("a.js", 3)])
        self.assertIn("`b.js:5`", moved[1]["body"])

    def test_rejects_wrong_shape(self):
        for bad in ([], {}, {"summary": 1}, {"summary": "x", "comments": {}}, {"summary": "x", "comments": ["x"]},
                    {"summary": "x", "comments": [{"path": ["a.js"], "line": 1, "body": "x"}]}):
            with self.subTest(bad), self.assertRaises(ValueError):
                review_post.build(bad, [], "sha")
        self.assertEqual(self.build({"path": "a.js", "line": 1}), [])

    def test_bot_commands_become_plain_text(self):
        for text, expected in (("/review", "\\/review"), ("a\n  /fix now", "a\n  \\/fix now"), ("a\r> - /ask", "a\r> - \\/ask"),
                               ("\u00a0/review", "\u00a0\\/review"), ("@dependabot merge", "dependabot merge"),
                               ("@@Claude fix", "Claude fix"), ("@claude/x", "claude/x"),
                               ("src/a.js // 주석 @Override", "src/a.js // 주석 @Override")):
            with self.subTest(text):
                self.assertEqual(self.build({"path": "a.js", "line": 1, "body": text})[0]["body"], expected)
                body = review_post.build({"summary": text}, [], "sha")["body"]
                self.assertEqual(body, f"{review_post.HEADER}\n\n{expected}")

    def test_command_in_a_moved_path_becomes_plain_text(self):
        self.assertIn("\n\\/review", self.build({"path": "x\n/review", "line": 1, "body": "x"})[0]["body"])

    def test_long_text_is_cut(self):
        self.assertEqual(len(review_post.build({"summary": "\n" * 200_000}, [], "sha")["body"]), review_post.MAX_BODY)


if __name__ == "__main__":
    unittest.main()
