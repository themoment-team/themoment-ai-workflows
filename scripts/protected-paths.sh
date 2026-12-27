#!/usr/bin/env bash
# AI가 바꿀 수 없는 경로. prepare-work.sh와 apply-ai-changes.sh가 같은 목록을 쓴다.
# 맥은 대소문자를 구분하지 않아 .Claude/가 .claude/로 동작하므로 항상 grep -i로 비교한다.
# shellcheck disable=SC2034

# CI, 에이전트 설정과 hook, git 동작: sandbox 밖에서 실행되거나 규칙을 바꾼다
PROTECTED_RE='^(\.github|\.review|\.husky|\.harness)(/|$)|(^|/)(\.claude|\.codex|\.agents|\.gemini)(/|$)|(^|/)(\.gitattributes|\.gitmodules|\.mcp\.json|((AGENTS|CLAUDE|GEMINI)(\.local|\.override)?\.md))$'

# 의존성과 빌드 설정: sandbox 밖의 의존성 설치 단계에서 코드를 실행시킬 수 있다
DEPENDENCY_RE='(^|/)(package\.json|pnpm-lock\.yaml|pnpm-workspace\.yaml|\.?pnpmfile\.[cm]?js|package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|bun\.lockb?|\.npmrc|\.yarnrc(\.yml)?|\.yarn/.*|[^/]*\.gradle(\.kts)?|gradle\.properties|gradle/(wrapper/.*|[^/]*\.(toml|xml|lockfile))|gradlew(\.bat)?|buildSrc/.*|pom\.xml|mvnw(\.cmd)?|\.mvn/.*|pyproject\.toml|setup\.(py|cfg)|requirements[^/]*\.(txt|in)|uv\.(lock|toml)|poetry\.lock|Pipfile(\.lock)?)$'
