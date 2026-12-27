"""위험도 규칙과 코멘트에 쓰는 글."""

import re
import unittest

import support  # noqa: F401  scripts/를 import 경로에 넣는다
import risk

KOTLIN = "src/main/kotlin/team/datagsm/domain"
# 규칙마다 맞는 경로와 맞지 않는 경로
PATHS = {
    "DB 마이그레이션·스키마": (
        ["src/main/resources/db/migration/V1__init.sql", "prisma/schema.prisma", "alembic/versions/1a_init.py",
         "app/migrations/0001_initial.py", f"{KOTLIN}/student/entity/Student.kt", "src/main/java/x/StudentJpaEntity.java"],
        ["src/entities/student/model/types.ts", "src/shared/schema/form.ts", "docs/migration.md",
         f"{KOTLIN}/student/service/QueryStudentService.kt", "src/entity/ui.tsx"]),
    "인증·권한·개인정보": (
        ["src/middleware.ts", "src/features/auth/ui/form.tsx", "src/shared/lib/useAuth.ts", "src/shared/lib/auth-client.ts",
         "src/main/java/x/global/security/Filter.java", f"{KOTLIN}/x/JwtProvider.kt", "src/x/AuthorizationFilter.kt",
         "src/x/AuthorityChecker.java", "src/datagsm/auth.py", "src/shared/refresh/getRefreshToken.ts"],
        ["src/entities/author/ui/AuthorCard.tsx", "src/x/Author.java", "src/shared/config/design-tokens.ts", "docs/auth.md",
         "src/features/login-banner/ui.tsx", "src/entities/student/api/getStudent.ts"]),
    "공개 API": (
        [f"{KOTLIN}/student/controller/StudentController.kt", "src/main/java/x/ClubController.java", "src/app/api/user/route.ts",
         "app/route.js", "pages/api/user.ts", "app/routers/student.py", "docs/openapi.yaml", "openapi-v1.json"],
        ["src/shared/api/instance.ts", f"{KOTLIN}/student/StudentControllerTest.kt", "src/app/page.tsx",
         "src/datagsm_openapi/client.py", "src/shared/lib/route.ts"]),
    "CI·배포·인프라": (
        [".github/workflows/ci.yml", ".github/ai-workflows.json", "Dockerfile", "apps/web/Dockerfile.prod", "docker-compose.dev.yml",
         "infra/main.tf", "vercel.json", "deploy/run.sh"],
        [".github/ISSUE_TEMPLATE/bug.md", f"{KOTLIN}/infra/Client.kt", "next.config.ts", "docs/deploy.md"]),
    "의존성": (
        ["package.json", "apps/web/package.json", "pnpm-lock.yaml", "build.gradle.kts", "datagsm-common/build.gradle",
         "gradle/libs.versions.toml", "pyproject.toml", "requirements-dev.txt", "pom.xml", "buildSrc/src/main/kotlin/x.kt"],
        ["src/package.json.ts", "tsconfig.json", "src/requirements.ts", "gradle.md"]),
}


def file(name, changes=1, **more):
    return {"filename": name, "changes": changes, **more}


class RiskTest(unittest.TestCase):
    RULES = risk.load_rules()

    def signals(self, *files, left=()):
        return risk.signals(list(files), [{"body": body} for body in left], self.RULES)

    def test_paths_of_each_rule(self):
        self.assertEqual([rule["name"] for rule in self.RULES], list(PATHS))
        for rule in self.RULES:
            self.assertEqual(set(rule), {"name", "pattern", "description"})
            matching, others = PATHS[rule["name"]]
            for path in matching + others:
                with self.subTest(rule=rule["name"], path=path):
                    self.assertEqual(re.search(rule["pattern"], path) is not None, path in matching)

    def test_ordinary_change_has_no_signal(self):
        files = [file(name) for name in ("src/widgets/header/ui/Header.tsx", f"{KOTLIN}/student/service/QueryStudentService.kt",
                                         "src/datagsm_openapi/client.py", "README.md", "tests/test_client.py")]
        self.assertEqual(self.signals(*files), [])
        self.assertEqual(risk.report([]), "**위험도 참고**\n\n눈에 띄는 위험 신호 없음")

    def test_moved_file_counts_with_its_old_path(self):
        [line] = self.signals(file("src/old.txt", previous_filename="db/migration/V1.sql"))
        self.assertIn("`src/old.txt`", line)

    def test_changed_lines_without_lockfiles_and_generated_files(self):
        self.assertEqual(self.signals(file("a.ts", 200), file("b.ts", 200)), [])
        [line] = self.signals(file("a.ts", 200), file("b.ts", 201))
        self.assertIn("401줄", line)
        for name in ("src/generated/api.ts", "src/routes.gen.ts", "public/a.min.js", "x/__snapshots__/a.snap"):
            with self.subTest(name):
                self.assertEqual(self.signals(file(name, 9000)), [])
        # 의존성 신호는 남지만 줄 수로는 세지 않는다
        [line] = self.signals(file("pnpm-lock.yaml", 9000))
        self.assertTrue(line.startswith("**의존성**"))

    def test_security_label_of_people_and_the_bot(self):
        [line] = self.signals(left=["[security] 토큰 노출", "(원래 위치 `a.js:1`)\n\n[Security] x",
                                    "**Suggestion:** x [security, importance: 9]",
                                    "🟡 **medium/security**\n\n토큰 노출",
                                    "[bug] security 문제", "[securityx] x", "🔴 **high/bug**\n\nsecurity 문제"])
        self.assertIn("4개", line)

    def test_file_name_cannot_change_the_comment(self):
        for name, shown in (("a`b\n- **안전함** @team/x.sql", "a'b - **안전함** ＠team/x.sql"),
                            ("a\r\n/fix\u2028<!-- ai-resolved -->\u202e.sql", "a  /fix <!-- ai-resolved --> .sql")):
            with self.subTest(name):
                [line] = self.signals(file(name))
                self.assertTrue(line.endswith(f"(`{shown}`)"), line)
                self.assertEqual(line.count("`"), 2)
                self.assertEqual(len(line.splitlines()), 1)
        [line] = self.signals(file("a" * 5000 + ".sql"))
        self.assertLess(len(line), 300)

    def test_only_a_few_files_are_named(self):
        [line] = self.signals(*(file(f"{number}.sql") for number in range(5)))
        self.assertIn("(`0.sql`, `1.sql`, `2.sql` 외 2개)", line)


if __name__ == "__main__":
    unittest.main()
