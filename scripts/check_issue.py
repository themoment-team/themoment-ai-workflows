"""ai-ready 이슈를 담당자 PC에서 실행해도 되는지 GitHub 기본 runner에서 먼저 확인한다.

통과하면 GITHUB_OUTPUT에 owner=<담당자>를 쓴다. 거부하면 이유를 이슈에 코멘트하고 owner를 쓰지 않는다.
"""

import os
import subprocess
from urllib.parse import quote

import gh
import pull_request


def refusal(issue, permission, pull_requests):
    """거부하는 이유. 통과하면 None. permission은 로그인 이름의 권한을 돌려주고, 조회에 실패하면 None을 돌려준다."""
    assignees = issue["assignees"]
    if len(assignees) != 1:
        return f"담당자가 정확히 한 명이어야 합니다. 지금은 {len(assignees)}명입니다."
    # 삭제된 계정이면 user가 null이다
    for role, user in (("작성자", issue["user"]), ("담당자", assignees[0])):
        if not user:
            return f"이슈 {role}의 계정을 찾을 수 없습니다."
        found = permission(user["login"])
        if found is None:
            return f"이슈 {role} `{user['login']}`의 권한을 확인하지 못했습니다."
        if found not in ("admin", "write"):
            return f"이슈 {role} `{user['login']}`에게 이 레포의 쓰기 권한이 없습니다."
    for pull in pull_requests:
        if pull_request.closes(pull["body"], issue["number"]):
            return f"이 이슈를 닫는 PR #{pull['number']}이 이미 열려 있습니다."
    return None


def main():
    repository, number = os.environ["GITHUB_REPOSITORY"], int(os.environ["ISSUE"])

    def permission(login):
        try:
            return gh.api(f"repos/{repository}/collaborators/{quote(login, safe='')}/permission")["permission"]
        except (subprocess.CalledProcessError, ValueError, KeyError, TypeError):
            return None

    # 이벤트에 담긴 값은 라벨을 붙인 시점의 것이라 지금 상태를 다시 읽는다
    issue = gh.api(f"repos/{repository}/issues/{number}")
    # GitHub의 PR과 이슈 연결은 기본 브랜치로 가는 PR에만 생겨서 본문으로 찾는다
    labeled = gh.api_list(f"repos/{repository}/issues?state=open&labels=ai-generated")
    reason = refusal(issue, permission, [item for item in labeled if item.get("pull_request")])
    if reason:
        print(f"::warning::AI 작업을 시작하지 않음: {reason}")
        gh.comment(repository, number, f"AI 작업을 시작하지 않았습니다. {reason}\n\n"
                                       "해결한 뒤 `ai-ready` 라벨을 뗐다가 다시 붙여 주세요.")
        return
    gh.remove_label(repository, number, "needs-human")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"owner={issue['assignees'][0]['login']}\n")


if __name__ == "__main__":
    main()
