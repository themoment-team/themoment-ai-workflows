"""이슈에서 승인한 라이브러리를 읽고 설치하는 과정. 가짜 gh, pnpm, uv와 로컬 bare 원격으로 실행한다."""

import json
import re
import unittest

from support import SCRIPTS, GhTest
import approved_packages
from approved_packages import Package, Refused, parse

REPO = "repos/team/app"
ZOD = "- 라이브러리 추가: zod@4.1.5"
NODE_TYPES = "- 개발용 라이브러리 추가: @types/node@24.0.0"


def decided(*lines):
    return "\n".join(["## 결정 사항", "", *lines])


class ParseTest(unittest.TestCase):
    def assert_refused(self, *lines):
        with self.subTest(lines), self.assertRaises(Refused) as caught:
            parse(decided(*lines))
        return str(caught.exception)

    def test_reads_exact_lines(self):
        expected = [Package("zod", "4.1.5", False), Package("@types/node", "24.0.0", True)]
        body = f"## 배경\n\n글\n\n{decided('- 다른 결정', ZOD, NODE_TYPES)}\n\n## 참고\n"
        for text in (body, body.replace("\n", "\r\n")):
            self.assertEqual(parse(text), expected)
        for spec in ("a.b-c_d@0.0.1", "next@16.0.0-canary.1", "Django@5.2", "ruff@0.14.0rc1"):
            with self.subTest(spec):
                name, version = spec.split("@")
                self.assertEqual(parse(decided(f"- 라이브러리 추가: {spec}")), [Package(name, version, False)])

    def test_no_approval(self):
        for body in ("", "본문", decided(), decided("- 새 라이브러리는 쓰지 않는다", "- 라이브러리 추가 없이 만든다")):
            with self.subTest(body):
                self.assertEqual(parse(body), [])

    def test_other_places_are_not_approvals(self):
        for body in (
                ZOD, f"## 다른 제목\n{ZOD}", f"### 결정 사항\n{ZOD}", f"## 결정 사항 아님\n{ZOD}",
                decided("## 참고", ZOD), decided("### 후보", ZOD), decided("# 참고", ZOD),
                decided("참고", "---", ZOD), decided("참고", "===", ZOD),
                decided("```", ZOD, "```"), decided("~~~md", ZOD, "```", ZOD, "~~~"), decided("````", "```", ZOD, "````"),
                decided("```", ZOD), decided("<!--", ZOD, "-->"), decided("<pre>", ZOD, "</pre>"),
                f"```\n## 결정 사항\n```\n{ZOD}", f"<!--\n## 결정 사항\n-->\n{ZOD}"):
            with self.subTest(body):
                self.assertEqual(parse(body), [])

    def test_section_continues_after_hidden_text(self):
        for lines in (("```", "x", "```"), ("<!-- 안내 -->",), ("<!--", "x", "-->"), ("- 결정", "---"), ("", "---")):
            with self.subTest(lines):
                self.assertEqual(len(parse(decided(*lines, ZOD))), 1)

    def test_wrong_shape_is_reported(self):
        for line in (f" {ZOD}", f"    {ZOD}", f"> {ZOD}", f"{ZOD} ", f"{ZOD} (검증용)", ZOD[2:], ZOD.replace("-", "*", 1),
                     "- [x] 라이브러리 추가: zod@4.1.5", "- 라이브러리 추가 : zod@4.1.5", "- 라이브러리 추가:zod@4.1.5",
                     "- 라이브러리 추가：zod@4.1.5", "- **라이브러리 추가**: zod@4.1.5", "- 라이브러리추가: zod@4.1.5",
                     "- 라이브러리 추가 zod@4.1.5", "- 라이브러리 추가: `zod@4.1.5`", "- 라이브러리 추가: zod@4.1.5, a@1.0.0",
                     "- 라이브러리 추가:", "- 테스트용 라이브러리 추가: zod@4.1.5"):
            self.assert_refused(line)

    def test_only_exact_versions_and_plain_names(self):
        for spec in ("zod", "zod@", "@4.1.5", "zod@^4.1.5", "zod@~4.1.5", "zod@>=4", "zod@4.x", "zod@*", "zod@latest", "zod@v4.1.5",
                     "zod==4.1.5", "zod@https://evil.example/x.tgz", "https://evil.example/x.tgz", "zod@git+ssh://git@evil/x",
                     "team/zod@4.1.5", "zod@file:../x", "../x@1.0.0", "./x@1.0.0", "/x@1.0.0", "zod@npm:evil@4.1.5",
                     "zod@workspace:4.1.5", "-g@1.0.0", "--registry=https://evil.example@1.0.0", "@-x/../y@1.0.0", "httpx[http2]@0.28.1",
                     "zod;id@4.1.5", "$(id)@4.1.5", "zod@4.1.5;id", "zod@4.1.5\u200b", "zod@٤.1.5", "지드@1.0.0", "a" * 215 + "@1.0.0"):
            self.assert_refused(f"- 라이브러리 추가: {spec}")

    def test_count_and_duplicates(self):
        lines = [f"- 라이브러리 추가: p{number}@1.0.0" for number in range(6)]
        self.assertEqual(len(parse(decided(*lines[:5]))), 5)
        self.assertIn("5개", self.assert_refused(*lines))
        self.assert_refused(ZOD, "- 개발용 라이브러리 추가: zod@4.1.4")

    def test_message_cannot_call_people(self):
        message = self.assert_refused("- 라이브러리 추가: `@everyone`")
        self.assertNotIn("@", message)


class CheckApprovalTest(GhTest):
    def check(self, body, permission="write"):
        self.output.write_text("")
        self.responses = {
            f"GET {REPO}/issues/7": {
                "number": 7, "state": "open", "title": "제목", "body": body, "user": {"login": "author"},
                "assignees": [{"login": "owner"}], "labels": [{"name": "ai-ready"}]},
            f"GET {REPO}/collaborators/author/permission": {"permission": permission},
            f"GET {REPO}/collaborators/owner/permission": {"permission": "write"},
            f"GET {REPO}/pulls?state=open&per_page=100&page=1": [],
            f"POST {REPO}/issues/7/comments": {},
            f"POST {REPO}/issues/7/labels": [],
            f"DELETE {REPO}/issues/7/labels/ai-ready": [],
        }
        result = self.run_with_gh("check_issue.py", env={"GITHUB_REPOSITORY": "team/app", "ISSUE": "7", "GH_TOKEN": "t"})
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.output.read_text()

    def test_valid_approval_starts(self):
        for body in (None, "본문", decided(ZOD)):
            with self.subTest(body):
                self.assertEqual(self.check(body), "owner=owner\n")
                self.assertEqual(self.calls("POST"), [])

    def test_wrong_line_is_handed_over_before_a_pc_is_used(self):
        self.assertEqual(self.check(decided("- 라이브러리 추가: zod@latest")), "handed_over=true\nowner=owner\n")
        comment, label = self.calls("POST")
        self.assertTrue(comment["body"]["body"].startswith("<!-- ai-needs-human -->\n**결정 필요:** "))
        self.assertIn("zod＠latest", comment["body"]["body"])
        self.assertEqual(label["body"], {"labels": ["needs-human"]})
        self.assertEqual(len(self.calls("DELETE")), 1)

    def test_outsider_issue_ends_before_reading_approvals(self):
        for line in (ZOD, "- 라이브러리 추가: zod@latest"):
            with self.subTest(line):
                self.assertEqual(self.check(decided(line), permission="read"), "")
                [comment] = self.calls("POST")
                self.assertIn("쓰기 권한이 없습니다", comment["body"]["body"])

    def test_comments_are_never_read(self):
        # 가짜 gh는 정해 두지 않은 요청에 실패한다
        self.check("본문")
        self.assertEqual([call for call in self.calls("GET") if "comments" in call["call"]], [])


# 받은 인자와 환경을 남기고 진짜처럼 의존성 파일을 바꾼다. mode 파일로 실패나 엉뚱한 변경을 흉내 낸다
FAKE_INSTALLER = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
here, args = Path(__file__).parent, sys.argv[1:]
with open(here / "installs.jsonl", "a") as log:
    log.write(json.dumps({"command": [Path(__file__).name, *args], "env": sorted(os.environ)}) + "\\n")
mode = (here / "mode").read_text()
if mode == "fail":
    print("::error::ERR_PNPM_NO_MATCHING_VERSION ``` " + os.environ["HOME"])
    sys.exit(1)
if mode != "same":
    if Path(__file__).name == "pnpm":
        manifest = json.loads(Path("package.json").read_text())
        for spec in (arg for arg in args[1:] if not arg.startswith("--")):
            name, version = spec.rsplit("@", 1)
            manifest.setdefault("devDependencies" if "--save-dev" in args else "dependencies", {})[name] = version
        Path("package.json").write_text(json.dumps(manifest))
        lock = Path("pnpm-lock.yaml")
    else:
        with open("pyproject.toml", "a") as manifest:
            manifest.write("# " + args[-1] + "\\n")
        lock = Path("uv.lock")
    lock.write_text(lock.read_text() + args[-1] + "\\n")
    Path("node_modules/zod").mkdir(parents=True, exist_ok=True)
    Path("node_modules/zod/index.js").write_text("zod")
if mode.startswith("write "):
    Path(mode[6:]).write_text("changed by install")
if mode == "link":
    os.replace("package.json", "node_modules/package.json")
    os.symlink("node_modules/package.json", "package.json")
"""
NODE_FILES = {"src/a.js": "a\n", "package.json": '{"dependencies": {"react": "19.0.0"}}', "pnpm-lock.yaml": "lock\n"}
PYTHON_FILES = {"src/a.py": "a\n", "uv.lock": "lock\n",
                "pyproject.toml": '[project]\nname = "app"\ndependencies = ["httpx[http2]>=0.27", "my_lib"]\n'}


class InstallerTest(GhTest):
    def setUp(self):
        super().setUp()
        for name in ("pnpm", "uv"):
            self.write(self.dir / "bin" / name, FAKE_INSTALLER).chmod(0o755)
        self.mode("")

    def mode(self, text):
        self.write(self.dir / "bin/mode", text)

    def prepare(self, files, body):
        self.commit(files)
        self.base = self.git("rev-parse", "HEAD").stdout.strip()
        result = self.run_script("prepare-work.sh", self.clean, self.work)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.write(self.work / ".ai-in/issue.md", f"# 제목 <!--\n\n{body}")

    def install(self, code=0):
        result = self.run_with_gh("approved_packages.py", "install", "work", "clean", "refused.txt", env={
            "OWNER": "owner", "GIT_EMAIL": "12+owner@users.noreply.github.com", "GH_TOKEN": "t"})
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertEqual(self.calls(), [])
        return result

    def installs(self):
        log = self.dir / "bin/installs.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def assert_refused(self, reason):
        self.install()
        self.assertEqual(self.output.read_text(), "result=refused\n")
        text = (self.dir / "refused.txt").read_text()
        self.assertIn(reason, text)
        self.assert_clean_untouched()
        return text

    def assert_clean_untouched(self):
        self.assertEqual(self.git("rev-parse", "HEAD").stdout.strip(), self.base)
        self.assertEqual(self.git("status", "--porcelain").stdout, "")


class InstallTest(InstallerTest):
    def test_installs_approved_packages_in_both_folders(self):
        self.prepare(NODE_FILES, decided(ZOD, NODE_TYPES, "- 라이브러리 추가: react@19.2.0"))
        self.install()
        flags = ["add", "--ignore-scripts", "--save-exact", "--ignore-workspace-root-check"]
        self.assertEqual([call["command"] for call in self.installs()], [
            ["pnpm", *flags, "--save-prod", "zod@4.1.5", "react@19.2.0"],
            ["pnpm", *flags, "--save-dev", "@types/node@24.0.0"]])
        for call in self.installs():
            self.assertNotIn("GH_TOKEN", call["env"])
        listed = ["추가: `zod@4.1.5`", "추가: `@types/node@24.0.0` (개발용)", "변경: `react@19.2.0`"]
        self.assertEqual(self.output.read_text(), f"packages={', '.join(listed)}\nresult=ready\n")
        self.assertEqual((self.work / ".ai-in/approved-packages.txt").read_text().splitlines(), listed)
        for name in ("package.json", "pnpm-lock.yaml"):
            self.assertEqual((self.work / name).read_text(), (self.clean / name).read_text())
        self.assertEqual(json.loads((self.clean / "package.json").read_text())["dependencies"], {"react": "19.2.0", "zod": "4.1.5"})
        self.assertEqual(self.git("diff", "--name-only", self.base, "HEAD").stdout.split(), ["package.json", "pnpm-lock.yaml"])
        self.assertEqual(self.git("log", "-1", "--format=%an|%P").stdout.strip(), f"owner|{self.base}")
        self.assertFalse((self.clean / "node_modules").exists())
        # AI에게는 설치가 자기 변경으로 보이지 않는다
        self.assertEqual(self.git("-C", str(self.work), "diff", "HEAD").stdout, "")

    def test_uv_takes_wheels_only(self):
        self.prepare(PYTHON_FILES, decided("- 라이브러리 추가: httpx@0.28.1", "- 개발용 라이브러리 추가: ruff@0.14.0", "- 라이브러리 추가: my.lib@2.0"))
        self.install()
        flags = ["uv", "add", "--no-build", "--no-install-workspace"]
        self.assertEqual([call["command"] for call in self.installs()], [
            [*flags, "httpx==0.28.1", "my.lib==2.0"], [*flags, "--dev", "ruff==0.14.0"]])
        self.assertIn("packages=변경: `httpx@0.28.1`, 추가: `ruff@0.14.0` (개발용), 변경: `my.lib@2.0`\n", self.output.read_text())

    def test_without_approval_nothing_happens(self):
        # 지원하지 않는 레포여도 승인이 없으면 그대로 진행한다
        self.prepare({"src/a.js": "a\n", "build.gradle": "x"}, f"본문\n\n## 다른 제목\n{ZOD}\n\n{decided('```', ZOD, '```')}")
        self.install()
        self.assertEqual(self.output.read_text(), "result=ready\n")
        self.assertEqual(self.installs(), [])
        self.assertEqual([path.name for path in (self.work / ".ai-in").iterdir()], ["issue.md"])
        self.assert_clean_untouched()

    def test_body_is_checked_again_on_the_pc(self):
        self.prepare(NODE_FILES, decided("- 라이브러리 추가: --config.ignore-scripts=false@1.0.0"))
        self.assert_refused("정확한 버전이 아닙니다")
        self.assertEqual(self.installs(), [])

    def test_unsupported_repositories_need_a_person(self):
        for files, reason in (({"build.gradle.kts": "x"}, "Gradle"), ({**NODE_FILES, "settings.gradle": "x"}, "Gradle"),
                              ({"package.json": "{}", "package-lock.json": "{}"}, "`pnpm-lock.yaml`이나"),
                              ({**NODE_FILES, **PYTHON_FILES}, "하나만 있는 레포")):
            with self.subTest(files):
                self.git("checkout", "-q", "--orphan", "case")
                self.git("rm", "-rqf", "--ignore-unmatch", ".")
                self.prepare(files, decided(ZOD))
                self.output.write_text("")
                self.assert_refused(reason)
                self.git("branch", "-qM", "old")
        self.assertEqual(self.installs(), [])

    def test_name_and_version_must_fit_the_tool(self):
        self.prepare(NODE_FILES, decided("- 라이브러리 추가: Django@5.2"))
        self.assert_refused("pnpm-lock.yaml")
        self.assertEqual(self.installs(), [])

    def test_package_used_by_a_workspace_member_needs_a_person(self):
        self.prepare({**NODE_FILES, "apps/web/package.json": '{"devDependencies": {"zod": "3.0.0"}}'}, decided(ZOD))
        self.assert_refused("하위 패키지")
        self.assertEqual(self.installs(), [])

    def test_unreadable_manifest_needs_a_person(self):
        broken = {"JSON이 아님": {**NODE_FILES, "apps/web/package.json": "// 주석\n{}"},
                  "객체가 아님": {**NODE_FILES, "apps/web/package.json": "[]"},
                  "manifest 없음": {"uv.lock": "x"}}
        for name, files in broken.items():
            with self.subTest(name):
                self.git("checkout", "-q", "--orphan", "case")
                self.git("rm", "-rqf", "--ignore-unmatch", ".")
                self.prepare(files, decided(ZOD))
                self.output.write_text("")
                self.assert_refused("읽을 수 없")
                self.git("branch", "-qM", "old")
        self.assertEqual(self.installs(), [])

    def test_failed_install_needs_a_person(self):
        self.prepare(NODE_FILES, decided(ZOD))
        self.mode("fail")
        text = self.assert_refused("ERR_PNPM_NO_MATCHING_VERSION")
        self.assertEqual(text.count("```"), 2)
        self.assertNotIn(str(self.home), text)

    def test_install_output_cannot_run_log_commands(self):
        self.prepare(NODE_FILES, decided(ZOD))
        self.mode("fail")
        self.assertNotRegex(self.install().stdout, r"(?m)^::")

    def test_refusal_goes_to_the_issue(self):
        self.write(self.dir / "refused.txt", "설치하지 못했습니다.\n\n자세한 이유")
        self.responses = {f"GET {REPO}/issues/7": {"labels": [{"name": "ai-ready"}]}, f"POST {REPO}/issues/7/comments": {},
                          f"POST {REPO}/issues/7/labels": [], f"DELETE {REPO}/issues/7/labels/ai-ready": []}
        result = self.run_with_gh("approved_packages.py", "refused", "refused.txt", env={
            "GITHUB_REPOSITORY": "team/app", "ISSUE": "7", "GH_TOKEN": "t"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_text(), "handed_over=true\n")
        comment, label = self.calls("POST")
        self.assertTrue(comment["body"]["body"].startswith("<!-- ai-needs-human -->\n**결정 필요:** 설치하지 못했습니다.\n"))
        self.assertEqual(label["body"], {"labels": ["needs-human"]})

    def test_install_that_changes_other_files_fails(self):
        for name in ("src/a.js", "evil.js", ".npmrc", "pnpm-workspace.yaml", ".github/x.yml"):
            with self.subTest(name):
                self.git("reset", "-q", "--hard")
                self.prepare({**NODE_FILES, ".github/x.yml": "x\n", "count": name}, decided(ZOD))
                self.mode(f"write {name}")
                self.output.write_text("")
                self.assertIn(f"- {name}\n", self.install(code=1).stdout)
                self.assertEqual(self.output.read_text(), "")
                self.assert_clean_untouched()

    def test_install_that_leaves_a_link_fails(self):
        self.prepare(NODE_FILES, decided(ZOD))
        self.mode("link")
        self.install(code=1)
        self.assert_clean_untouched()

    def test_dependency_files_changed_by_setup_are_not_committed(self):
        self.prepare(NODE_FILES, decided(ZOD))
        self.write(self.work / "pnpm-lock.yaml", "changed by setup\n")
        self.install(code=1)
        self.assertEqual(self.installs(), [])
        self.assert_clean_untouched()

    def test_same_version_makes_no_commit(self):
        self.prepare(NODE_FILES, decided("- 라이브러리 추가: react@19.0.0"))
        self.mode("same")
        self.install()
        # 바뀐 것이 없으면 PR과 AI에게 설치했다고 알리지 않는다
        self.assertEqual(self.output.read_text(), "result=ready\n")
        self.assertFalse((self.work / ".ai-in/approved-packages.txt").exists())
        self.assert_clean_untouched()


class PublishApprovedTest(InstallerTest):
    """설치부터 PR까지 이어서 실행한다."""

    def setUp(self):
        super().setUp()
        self.prepare(NODE_FILES, decided(ZOD))
        self.remote = self.dir / "remote.git"
        self.git("init", "-q", "--bare", str(self.remote))
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-q", "origin", "develop")
        self.install()
        self.packages = re.search("packages=(.*)", self.output.read_text()).group(1)
        self.output.write_text("")
        self.write(self.work / "src/a.js", "changed\n")
        self.write(self.work / ".ai-out/summary.md", "요약")
        self.write(self.work / ".ai-out/title.txt", "add: 검증")
        self.write(self.work / ".ai-out/branch.txt", "add/a")
        self.responses = {
            f"GET {REPO}/issues/7": {"title": "제목", "labels": [{"name": "ai-ready"}]},
            f"POST {REPO}/pulls": {"number": 9},
            f"POST {REPO}/issues/9/labels": [],
            f"POST {REPO}/issues/9/assignees": {},
            f"POST {REPO}/issues/7/comments": {},
            f"POST {REPO}/issues/7/labels": [],
            f"DELETE {REPO}/issues/7/labels/ai-ready": [],
        }

    def publish(self):
        result = self.run_with_gh("publish_result.py", "work", "clean", env={
            "GITHUB_REPOSITORY": "team/app", "ISSUE": "7", "OWNER": "owner", "BASE_BRANCH": "develop", "GH_TOKEN": "t",
            "GIT_EMAIL": "12+owner@users.noreply.github.com", "PACKAGES": self.packages})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_dependencies_are_a_separate_commit(self):
        self.publish()
        [pull] = self.calls(f"POST {REPO}/pulls")
        self.assertEqual(pull["body"]["body"], "요약\n\n## 승인한 라이브러리\n\n- 추가: `zod@4.1.5`\n\nCloses #7")
        self.git("fetch", "-q", "origin", "add/a")
        log = self.git("log", "--reverse", "--format=%x00%B", "--name-only", f"{self.base}..FETCH_HEAD").stdout.split("\0")[1:]
        self.assertEqual([entry.split("\n")[0] for entry in log], [approved_packages.TITLE, "add: 검증"])
        self.assertEqual(log[0].split()[-2:], ["package.json", "pnpm-lock.yaml"])
        self.assertIn("- 추가: `zod@4.1.5`", log[0])
        self.assertNotIn("AI-Assisted", log[0])
        self.assertIn("AI-Assisted: claude", log[1])
        self.assertEqual(log[1].split()[-1], "src/a.js")

    def test_more_dependency_changes_by_the_ai_are_refused(self):
        for name in ("package.json", "pnpm-lock.yaml", ".npmrc"):
            with self.subTest(name):
                before = (self.work / name).read_text() if (self.work / name).exists() else None
                self.write(self.work / name, "changed by the AI, not by the owner")
                self.output.write_text("")
                self.publish()
                self.assertEqual(self.output.read_text(), "handed_over=true\n")
                self.assertIn(f"- `{name}`", self.calls("POST")[0]["body"]["body"])
                self.assertEqual(self.calls(f"POST {REPO}/pulls"), [])
                self.assertEqual(len(self.git("ls-remote", "--heads", "origin").stdout.splitlines()), 1)
                if before is None:
                    (self.work / name).unlink()
                else:
                    self.write(self.work / name, before)


class SkillTest(unittest.TestCase):
    SKILLS = SCRIPTS.parent / "skills"

    def test_frontmatter(self):
        found = sorted(path.parent.name for path in self.SKILLS.glob("*/SKILL.md"))
        self.assertEqual(found, ["ready", "review-pr"])
        for name in found:
            with self.subTest(name):
                text = (self.SKILLS / name / "SKILL.md").read_text()
                fields = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", text)
                self.assertEqual(fields.group(1), name)
                # 따옴표 없는 YAML 값에 ': '나 ' #'가 있으면 읽지 못한다
                self.assertNotRegex(fields.group(2), r": | #")
                self.assertLessEqual(len(fields.group(2)), 1024)

    def test_parser_accepts_the_lines_written_by_ready(self):
        text = (self.SKILLS / "ready/SKILL.md").read_text()
        [example] = re.findall(r"```markdown\n(.*?)```", text, re.S)
        self.assertEqual(parse(example), [Package("zod", "4.1.5", False), Package("@types/node", "24.0.0", True)])

    def test_review_criteria_are_not_copied(self):
        text = (self.SKILLS / "review-pr/SKILL.md").read_text()
        self.assertIn("repos/themoment-team/themoment-ai-workflows/contents/prompts/review.md", text)
        self.assertTrue((SCRIPTS.parent / "prompts/review.md").is_file())
        self.assertIn('"event": "COMMENT"', text)


if __name__ == "__main__":
    unittest.main()
