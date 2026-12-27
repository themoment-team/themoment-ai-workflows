"""자동화할 PR인지 판단하고 브랜치 이름을 정한다."""

import re

BRANCH = re.compile(r"(add|update|fix|refactor|docs|test|cicd)/[a-z0-9]+(-[a-z0-9]+)*")
MAX_BRANCH_LENGTH = 60


def skip_reason(pull_request, repository, base_branch):
    """자동화하지 않을 이유. 자동화 대상이면 None. pull_request는 GitHub REST API의 PR 객체다."""
    head = pull_request["head"]
    # 삭제된 fork는 head.repo가 null이다
    if (head["repo"] or {}).get("full_name") != repository:
        return "다른 레포(fork)에서 온 PR"
    if head["ref"].startswith("hotfix/"):
        return "핫픽스 PR"
    if pull_request["base"]["ref"] != base_branch:
        return f"대상 브랜치가 {base_branch}가 아닌 PR"
    if pull_request["state"] != "open":
        return "닫힌 PR"
    return None


def branch_name(proposed, issue, existing):
    """AI가 제안한 이름을 팀 규칙으로 검사한다. 규칙에 안 맞으면 이슈 번호로 만들고, 겹치면 번호를 붙인다."""
    name = (proposed or "").strip()
    if len(name) > MAX_BRANCH_LENGTH or not BRANCH.fullmatch(name):
        name = f"add/issue-{int(issue)}"
    candidate, number = name, 2
    while candidate in existing:
        candidate, number = f"{name}-{number}", number + 1
    return candidate
