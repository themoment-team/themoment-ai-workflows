"""자동화할 PR인지 판단하고 브랜치 이름과 제목을 정한다."""

import re

BRANCH = re.compile(r"(add|update|fix|refactor|docs|test|cicd)/[a-z0-9]+(-[a-z0-9]+)*")
MAX_BRANCH_LENGTH = 60
MAX_TITLE_LENGTH = 100
CLOSING = r"\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?):?\s+"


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


def title(proposed, issue_title):
    """AI가 제안한 제목. 없거나 너무 길거나, 줄바꿈 같은 제어 문자가 있으면 이슈 제목을 쓴다."""
    text = (proposed or "").strip()
    if not text or len(text) > MAX_TITLE_LENGTH or not text.isprintable():
        return issue_title
    return text


def closes(body, issue):
    """PR 본문에 이 이슈를 닫는 문구(Closes #N 등)가 있는지."""
    return re.search(rf"{CLOSING}#{int(issue)}\b", body or "", re.I) is not None


def closed_issue(body):
    """PR 본문에서 마지막으로 닫는 이슈 번호. publish_result.py가 맨 끝에 적는다. 없으면 None."""
    found = re.findall(rf"{CLOSING}#(\d+)\b", body or "", re.I)
    return int(found[-1]) if found else None


def without_closing(text):
    """AI가 쓴 글에서 이슈를 닫는 단어를 지우고 번호만 남긴다. 머지할 때 다른 이슈가 닫히지 않게 한다."""
    return re.sub(rf"{CLOSING}(?=[\w./-]*#\d|https?://)", "", text, flags=re.I)
