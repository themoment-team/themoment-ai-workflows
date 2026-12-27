"""ai-ready 이슈를 구현하는 워크플로우의 스크립트. 가짜 gh와 로컬 bare 원격으로 실행한다."""

import re
import subprocess
import unittest

from support import SCRIPTS, GhTest, ScriptTest

REPO = "repos/team/app"
TOKEN = "ghp" + "_" + "a" * 36


def labels(*names):
    return [{"name": name} for name in names]


class CheckIssueTest(GhTest):
    LIST = f"GET {REPO}/pulls?state=open&per_page=100&page="

    def setUp(self):
        super().setUp()
        self.issue = {"number": 7, "state": "open", "title": "제목", "user": {"login": "author"}, "assignees": [{"login": "owner"}],
                      "labels": labels("ai-ready")}
        self.responses = {
            f"GET {REPO}/issues/7": self.issue,
            f"GET {REPO}/collaborators/author/permission": {"permission": "write"},
            f"GET {REPO}/collaborators/owner/permission": {"permission": "admin"},
            f"{self.LIST}1": [],
            f"POST {REPO}/issues/7/comments": {},
        }

    def check(self):
        return self.run_with_gh("check_issue.py", env={"GITHUB_REPOSITORY": "team/app", "ISSUE": "7", "GH_TOKEN": "t"})

    def assert_refused(self, reason):
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_text(), "")
        [comment] = self.calls("POST")
        self.assertIn(reason, comment["body"]["body"])

    def test_passes_the_assignee(self):
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_text(), "owner=owner\n")
        self.assertEqual(self.calls("POST") + self.calls("DELETE"), [])

    def test_removes_the_previous_needs_human(self):
        self.issue["labels"] = labels("ai-ready", "needs-human")
        self.responses[f"DELETE {REPO}/issues/7/labels/needs-human"] = []
        self.assertEqual(self.check().returncode, 0)
        self.assertEqual(len(self.calls("DELETE")), 1)

    def test_refuses_without_write_permission(self):
        for login, role in (("author", "작성자"), ("owner", "담당자")):
            path = f"GET {REPO}/collaborators/{login}/permission"
            allowed = self.responses[path]
            for permission in ("read", "none", ""):
                with self.subTest(login=login, permission=permission):
                    self.responses[path] = {"permission": permission}
                    self.assert_refused(role)
            self.responses[path] = allowed

    def test_refuses_when_permission_is_unknown(self):
        for login in ("author", "owner"):
            path = f"GET {REPO}/collaborators/{login}/permission"
            allowed = self.responses.pop(path)
            with self.subTest(login):
                self.assert_refused("확인하지 못했습니다")
            for broken in ("not json", {}, []):
                with self.subTest(login=login, broken=broken):
                    self.responses[path] = broken
                    self.assert_refused("확인하지 못했습니다")
            self.responses[path] = allowed

    def test_refuses_closed_issue(self):
        self.issue["state"] = "closed"
        self.assert_refused("닫혀")

    def test_refuses_deleted_author(self):
        self.issue["user"] = None
        self.assert_refused("작성자")

    def test_needs_exactly_one_assignee(self):
        for assignees in ([], [{"login": "owner"}, {"login": "author"}]):
            with self.subTest(len(assignees)):
                self.issue["assignees"] = assignees
                self.assert_refused("담당자가 정확히 한 명")

    def test_refuses_duplicate_pull_request_on_any_page(self):
        self.responses[f"{self.LIST}1"] = [{"number": 1, "body": "Closes #70"}] * 100
        self.responses[f"{self.LIST}2"] = [{"number": 9, "body": "요약\n\nCloses #7"}]
        self.assert_refused("PR #9")

    def test_does_not_start_when_duplicates_are_unknown(self):
        del self.responses[f"{self.LIST}1"]
        self.assertNotEqual(self.check().returncode, 0)
        self.assertEqual(self.output.read_text(), "")


class CheckLoginTest(GhTest):
    def login(self, account, owner="owner"):
        self.responses = {"GET user": account} if account else {}
        return self.run_with_gh("check-login.sh", owner, env={"GH_TOKEN": "t"})

    def test_uses_the_pc_login_and_noreply_email(self):
        self.assertEqual(self.login("12 owner").returncode, 0)
        self.assertEqual(self.output.read_text(), "email=12+owner@users.noreply.github.com\n")
        self.assertEqual([call["token"] for call in self.calls()], [None])

    def test_refuses_other_or_missing_login(self):
        for account, owner in (("12 other", "owner"), ("12 owner2", "owner"), (None, "owner"), (None, "")):
            with self.subTest(account=account, owner=owner):
                result = self.login(account, owner)
                self.assertEqual(result.returncode, 1)
                self.assertNotIn("other", result.stdout)
                self.assertEqual(self.output.read_text(), "")


class RunLoggedTest(ScriptTest):
    def test_output_stays_on_the_pc(self):
        result = self.run_script("run-logged.sh", "log.txt", "sh", "-c", "echo ::error::out; echo err >&2; exit 5")
        self.assertEqual(result.returncode, 5)
        self.assertEqual((self.dir / "log.txt").read_text(), "::error::out\nerr\n")
        self.assertNotIn("err", result.stdout + result.stderr)
        self.assertIn(f"종료 코드 5. 전체 출력은 이 PC의 파일에 있습니다: {self.dir}/log.txt", result.stdout)


class PublishTest(GhTest):
    ISSUE_TITLE = '제목 $(touch pwned) `id` "; exit'

    def setUp(self):
        super().setUp()
        self.commit({"src/a.js": "a\n", "package.json": "{}\n"})
        self.remote = self.dir / "remote.git"
        self.git("init", "-q", "--bare", str(self.remote))
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-q", "origin", "develop")
        self.base = self.git("rev-parse", "HEAD").stdout.strip()
        self.assertEqual(self.run_script("prepare-work.sh", self.clean, self.work).returncode, 0)
        # rsync는 크기와 수정 시각(초)이 같은 파일을 건너뛰므로 길이를 다르게 한다
        self.write(self.work / "src/a.js", "changed\n")
        self.ai(summary="요약", title="fix: 고침\n", branch="fix/a\n")
        self.responses = {
            f"GET {REPO}/issues/7": {"title": self.ISSUE_TITLE, "labels": labels("ai-ready")},
            f"POST {REPO}/pulls": {"number": 9},
            f"POST {REPO}/issues/9/labels": [],
            f"POST {REPO}/issues/9/assignees": {},
            f"POST {REPO}/issues/7/comments": {},
            f"POST {REPO}/issues/7/labels": [],
            f"DELETE {REPO}/issues/7/labels/ai-ready": [],
        }

    def ai(self, **outputs):
        files = {"summary": "summary.md", "title": "title.txt", "branch": "branch.txt", "question": "needs-human.md"}
        for name, text in outputs.items():
            self.write(self.work / ".ai-out" / files[name], text)

    def publish(self, **env):
        return self.run_with_gh("publish_result.py", "work", "clean", env={
            "GITHUB_REPOSITORY": "team/app", "ISSUE": "7", "OWNER": "owner", "BASE_BRANCH": "develop", "GH_TOKEN": "t",
            "GIT_EMAIL": "12+owner@users.noreply.github.com", **env})

    def branches(self):
        lines = self.git("ls-remote", "--heads", "origin").stdout.splitlines()
        return {line.split("\trefs/heads/")[1]: line.split("\t")[0] for line in lines}

    def published(self, **env):
        result = self.publish(**env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        [pull] = self.calls(f"POST {REPO}/pulls")
        return pull["body"]

    def assert_nothing_pushed(self):
        self.assertEqual(self.branches(), {"develop": self.base})
        self.assertEqual(self.calls(f"POST {REPO}/pulls"), [])

    def assert_failed(self):
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(TOKEN, result.stdout + result.stderr)
        self.assert_nothing_pushed()
        self.assertEqual(self.calls("POST"), [])
        return result

    def assert_handed_over(self, text):
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assert_nothing_pushed()
        [comment, label] = self.calls("POST")
        self.assertTrue(comment["body"]["body"].startswith("<!-- ai-needs-human -->\n**결정 필요:**"))
        self.assertEqual(self.output.read_text(), "handed_over=true\n")
        self.assertIn(text, comment["body"]["body"])
        self.assertEqual(label["body"], {"labels": ["needs-human"]})
        self.assertEqual([call["call"] for call in self.calls("DELETE")], [f"DELETE {REPO}/issues/7/labels/ai-ready"])

    def test_opens_a_pull_request_as_the_owner(self):
        self.assertEqual(self.published(), {
            "title": "fix: 고침", "head": "fix/a", "base": "develop", "body": "요약\n\nCloses #7"})
        log = self.git("log", "-1", "--format=%an|%ae|%cn|%ce|%P|%B", self.branches()["fix/a"]).stdout.strip()
        email = "12+owner@users.noreply.github.com"
        self.assertEqual(log, f"owner|{email}|owner|{email}|{self.base}|fix: 고침\n\nAI-Assisted: claude")
        self.assertEqual([(call["call"], call["token"], call["body"]) for call in self.calls("POST")[1:]], [
            (f"POST {REPO}/issues/9/labels", "t", {"labels": ["ai-generated"]}),
            (f"POST {REPO}/issues/9/assignees", None, {"assignees": ["owner"]})])
        self.assertIsNone(self.calls(f"POST {REPO}/pulls")[0]["token"])

    def test_trailer_names_the_agent(self):
        self.published(AI_AGENT="codex")
        self.assertIn("AI-Assisted: codex", self.git("log", "-1", "--format=%B", self.branches()["fix/a"]).stdout)

    def test_bad_title_falls_back_to_the_issue_title_as_plain_text(self):
        self.ai(title="fix: a\nAI-Assisted: nobody")
        self.assertEqual(self.published()["title"], self.ISSUE_TITLE)
        subject = self.git("log", "-1", "--format=%s", self.branches()["fix/a"]).stdout.strip()
        self.assertEqual(subject, self.ISSUE_TITLE)
        self.assertEqual(list(self.dir.rglob("pwned")), [])

    def test_missing_outputs_have_defaults(self):
        for name in ("summary.md", "title.txt", "branch.txt"):
            (self.work / ".ai-out" / name).unlink()
        pull = self.published()
        self.assertEqual((pull["title"], pull["head"]), (self.ISSUE_TITLE, "add/issue-7"))

    def test_never_touches_an_existing_branch(self):
        self.git("push", "-q", "origin", "develop:refs/heads/fix/a")
        self.assertEqual(self.published()["head"], "fix/a-2")
        self.assertEqual(self.branches()["fix/a"], self.base)

    def test_check_results_are_written_in_the_body(self):
        for checks, text in (("success", "통과"), ("ci", "CI에 맡김"), ("failure", "실패"), ("cancelled", "실패")):
            with self.subTest(checks):
                body = self.published(CHECKS=checks)["body"]
                self.assertIn("## 별도 sandbox 검사\n\n", body)
                self.assertIn(text, body)
                self.assertTrue(body.endswith("\n\nCloses #7"))
                self.git("reset", "-q", "--hard", self.base)
        self.assertNotIn("sandbox", self.published(CHECKS="skipped")["body"])

    def test_opened_pull_request_is_not_a_failure(self):
        for step in ("labels", "assignees"):
            with self.subTest(step):
                response = self.responses.pop(f"POST {REPO}/issues/9/{step}")
                self.published()
                self.responses[f"POST {REPO}/issues/9/{step}"] = response
                self.git("reset", "-q", "--hard", self.base)

    def test_ai_cannot_close_other_issues(self):
        self.ai(summary="Closes #42\nfixes: team/other#3, Resolved https://github.com/team/app/issues/5", title="fix #42 고침")
        pull = self.published()
        self.assertEqual(pull["body"], "#42\nteam/other#3, https://github.com/team/app/issues/5\n\nCloses #7")
        self.assertEqual(pull["title"], "#42 고침")

    def test_question_goes_to_the_issue(self):
        self.ai(question="**결정 필요:** 어느 쪽인가요?\n")
        self.assert_handed_over("어느 쪽인가요?")

    def test_dependency_change_goes_to_the_issue(self):
        self.write(self.work / "package.json", "changed")
        self.assert_handed_over("- `package.json`")

    def test_no_change_goes_to_the_issue(self):
        self.write(self.work / "src/a.js", "a\n")
        self.assert_handed_over("요약")

    def test_refuses_protected_change_without_running_log_commands(self):
        self.write(self.work / "::error::x/.claude/settings.json", "evil")
        result = self.assert_failed()
        self.assertIn("- ::error::x/.claude/settings.json", result.stdout)

    def test_refuses_secrets_in_changes(self):
        self.write(self.work / "src/a.js", TOKEN)
        self.assert_failed()

    def test_refuses_secrets_in_outputs_and_file_names(self):
        for name in ("summary", "title", "branch", "question"):
            with self.subTest(name):
                self.ai(**{name: TOKEN})
                self.assert_failed()
                self.ai(summary="요약", title="t", branch="fix/a")
        (self.work / ".ai-out/needs-human.md").unlink()
        self.write(self.work / TOKEN / "package.json", "{}")
        self.assert_failed()

    def test_refuses_linked_outputs(self):
        for name in ("needs-human.md", "summary.md", "title.txt", "branch.txt"):
            with self.subTest(name):
                file = self.work / ".ai-out" / name
                file.unlink(missing_ok=True)
                file.symlink_to(self.secret)
                self.assert_failed()
                file.unlink()

    def test_hooks_do_not_run(self):
        for name in ("pre-commit", "commit-msg", "pre-push"):
            self.write(self.clean / ".git/hooks" / name, f"#!/bin/sh\ntouch '{self.dir}/ran'\n").chmod(0o755)
        self.published()
        self.assertFalse((self.dir / "ran").exists())


class WorkflowFileTest(unittest.TestCase):
    ROOT = SCRIPTS.parent
    # 이 레포의 코드를 내려받는 횟수와 토큰을 쓰는 step
    WORKFLOWS = {
        "implement.yml": (4, {"담당자, 권한, 중복 PR, 라이브러리 승인 줄 확인", "이슈의 제목과 본문, 검사 목록 넣기",
                              "설치할 수 없는 승인을 사람에게 넘기기", "PR을 열거나 사람에게 넘기기",
                              "이슈에 남긴 질문을 Discord로 알리기", "이슈에 실패 알리기"}),
        "start-review.yml": (1, {"대상 PR이면 라벨을 붙이고 첫 리뷰어 부르기"}),
        "review.yml": (4, {"대상 PR과 리뷰어의 차례 확인", "PC가 30분 넘게 받지 않으면 watchdog 부르기", "대상 PR과 차례를 다시 확인하고 커밋 정하기",
                           "PR 내용, diff, 이미 나온 지적 넣기", "실패했으면 건너뛰었다고 표시하고 다음 리뷰어 부르기"}),
        "request-fix.yml": (1, {"작성자의 /fix인지 확인하고 반영 작업 부르기"}),
        "resolve.yml": (6, {"대상 PR, 작성자의 권한, 반영할 것이 있는지 확인", "PC가 30분 넘게 받지 않으면 watchdog 부르기", "대상 PR을 다시 확인하고 커밋 정하기",
                            "AI가 다룰 수 없는 PR을 사람에게 넘기기", "PR 내용, 리뷰 코멘트, CI 실패, 검사 목록 넣기",
                            "push하고 답글을 달거나 사람에게 넘기기", "CI를 기다린 뒤 리뷰어나 작성자에게 넘기기",
                            "PR에 남긴 질문을 Discord로 알리기", "PR에 실패 알리기"}),
        "watchdog.yml": (1, {"멈춘 리뷰어를 건너뛰고 봇이 리뷰하지 않은 PR 시작하기"}),
        "summarize.yml": (1, {"머지된 PR의 처리 결과를 코멘트로 요약하기"}),
    }
    # Discord 웹훅을 쓰는 step
    WEBHOOK_STEPS = {
        "implement.yml": {"이슈에 남긴 질문을 Discord로 알리기", "Discord로 실패 알리기"},
        "review.yml": {"실패했으면 건너뛰었다고 표시하고 다음 리뷰어 부르기"},
        "resolve.yml": {"PR에 남긴 질문을 Discord로 알리기", "CI를 기다린 뒤 리뷰어나 작성자에게 넘기기", "PR에 실패 알리기"},
        "watchdog.yml": {"멈춘 리뷰어를 건너뛰고 봇이 리뷰하지 않은 PR 시작하기"},
    }

    def workflow(self, name):
        return (self.ROOT / ".github/workflows" / name).read_text()

    def test_every_workflow_is_checked(self):
        names = {path.name for path in (self.ROOT / ".github/workflows").glob("*.yml")}
        self.assertEqual(names - {"ci.yml"}, set(self.WORKFLOWS))

    def test_expressions_never_reach_the_shell(self):
        for path in (*(self.ROOT / ".github/workflows" / name for name in self.WORKFLOWS), self.ROOT / "templates/ai.yml"):
            for line in path.read_text().splitlines():
                if "${{" in line:
                    with self.subTest(line):
                        self.assertRegex(line, r"^\s*[\w-]+: ")
                        self.assertNotRegex(line, r"^\s+(- )?run:")

    def test_missing_workflow_commit_does_not_fall_back_to_main(self):
        for name, (count, _) in self.WORKFLOWS.items():
            with self.subTest(name):
                text = self.workflow(name)
                self.assertEqual(text.count("ref: ${{ job.workflow_sha || 'workflow-sha-missing' }}"), count)
                self.assertEqual(text.count("job.workflow_sha"), count)

    def test_tokens_only_in_steps_that_need_them(self):
        for name, (_, expected) in self.WORKFLOWS.items():
            with self.subTest(name):
                steps = re.split(r"\n      - ", self.workflow(name))
                with_token = {step.split("\n")[0] for step in steps if "github.token" in step}
                self.assertEqual(with_token, {f"name: {step}" for step in expected})

    def jobs(self, text):
        """(jobs: 앞부분, {job 이름: 내용})"""
        head, body = text.split("\njobs:\n")
        return head, dict(re.findall(r"^  ([\w-]+):\n(.*?)(?=^  [\w-]+:\n|\Z)", body, re.M | re.S))

    def test_webhook_only_in_steps_that_need_it_and_never_on_a_pc(self):
        pc_jobs = 0
        for name in self.WORKFLOWS:
            with self.subTest(name):
                head, jobs = self.jobs(self.workflow(name))
                self.assertNotIn("secrets.", head)
                found = set()
                for job in jobs.values():
                    if "self-hosted" in job:
                        pc_jobs += 1
                        self.assertNotIn("DISCORD_WEBHOOK_URL", job)
                        self.assertNotIn("secrets", job)
                    # job 전체의 env에 두면 모든 step에 넘어간다
                    before, *steps = re.split(r"\n      - ", job)
                    self.assertNotIn("secrets", before)
                    found |= {step.split("\n")[0] for step in steps if "secrets" in step}
                self.assertEqual(found, {f"name: {step}" for step in self.WEBHOOK_STEPS.get(name, ())})
        self.assertEqual(pc_jobs, 3)

    def test_template_passes_only_the_webhook_and_only_where_it_is_used(self):
        text = (self.ROOT / "templates/ai.yml").read_text()
        head, jobs = self.jobs(text)
        self.assertNotIn("secrets", head)
        passed = "    secrets:\n      DISCORD_WEBHOOK_URL: ${{ secrets.DISCORD_WEBHOOK_URL }}\n"
        for name, job in jobs.items():
            with self.subTest(name):
                self.assertEqual(passed in job, f"{name}.yml" in self.WEBHOOK_STEPS)
                self.assertNotIn("secrets", job.replace(passed, ""))

    def test_only_pinned_checkout_is_used(self):
        for name in self.WORKFLOWS:
            for action in re.findall(r"\buses: (.*)", self.workflow(name)):
                with self.subTest(name):
                    self.assertRegex(action, r"^actions/checkout@[0-9a-f]{40} # v")

    def test_only_three_jobs_run_on_a_pc(self):
        found = [name for name in self.WORKFLOWS for _ in re.findall(r"runs-on: \[self-hosted", self.workflow(name))]
        self.assertEqual(found, ["implement.yml", "review.yml", "resolve.yml"])

    def test_no_job_can_write_contents(self):
        # push는 PC의 gh 로그인으로만 한다
        for name in self.WORKFLOWS:
            with self.subTest(name):
                self.assertNotIn("contents: write", self.workflow(name))


if __name__ == "__main__":
    unittest.main()
