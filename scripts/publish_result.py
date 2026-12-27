"""AI의 결과로 PR을 열거나, 사람이 정해야 하면 이슈에 넘긴다. <work>의 어떤 것도 실행하지 않는다.

사용법: publish_result.py <work> <clean>
코멘트와 라벨은 GH_TOKEN(워크플로우 토큰)으로 하고, push와 PR 생성은 PC의 gh 로그인으로 한다.
워크플로우 토큰으로 PR을 만들면 CI가 시작되지 않는다.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import gh
import pull_request

SCRIPTS = Path(__file__).resolve().parent
CHECKS = {"success": "통과", "ci": "담당자 PC에서 지원하지 않아 CI에 맡김"}


def script(name, *args, **options):
    command = ["bash", str(SCRIPTS / name), *map(str, args)]
    return subprocess.run(command, env=gh.login_env(), encoding="utf-8", errors="replace", **options)


def read_output(work, name):
    result = script("read-ai-output.sh", work, name, stdout=subprocess.PIPE)
    if result.returncode == 3:
        return None
    if result.returncode != 0:
        sys.exit(1)
    return result.stdout


def refuse_secrets(text):
    """GitHub에 올릴 글에 비밀값이 있으면 끝낸다."""
    with tempfile.NamedTemporaryFile("w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        if script("guard-secrets.sh", file.name).returncode != 0:
            sys.exit(1)


def hand_over(repository, issue, text):
    """이슈에 남기고 사람을 기다린다. AI가 정한 파일 이름도 들어가므로 올리기 전에 검사한다."""
    refuse_secrets(text)
    gh.comment(repository, issue, text)
    gh.add_label(repository, issue, "needs-human")
    gh.remove_label(repository, issue, "ai-ready")
    print("사람의 결정이 필요해 이슈에 남겼습니다.")


def pr_body(summary, checks, issue):
    parts = [pull_request.without_closing(summary.strip())[:60000]]
    if checks not in ("", "skipped"):
        parts.append(f"## 별도 sandbox 검사\n\n{CHECKS.get(checks, '실패')}")
    return "\n\n".join([*parts, f"Closes #{issue}"])


def main(work, clean):
    repository, issue = os.environ["GITHUB_REPOSITORY"], int(os.environ["ISSUE"])
    owner, email = os.environ["OWNER"], os.environ["GIT_EMAIL"]
    login = gh.login_env()

    def git(*args, **options):
        # 개인 설정(커밋 서명, 주소 바꾸기 등)과 hook을 쓰지 않는다
        command = ["git", "-C", clean, "-c", "core.hooksPath=/dev/null", "-c", "credential.helper=",
                   "-c", "credential.helper=!gh auth git-credential", *args]
        env = {**login, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"}
        return subprocess.run(command, env=env, encoding="utf-8", **{"check": True, **options})

    question = read_output(work, "needs-human.md")
    if question is not None:
        hand_over(repository, issue, question.strip() or "**결정 필요:** AI가 이유를 적지 않고 멈췄습니다. 이슈를 확인해 주시겠어요?")
        return
    summary = read_output(work, "summary.md") or "(AI가 요약을 쓰지 않았습니다)"
    proposed_title, proposed_branch = read_output(work, "title.txt"), read_output(work, "branch.txt")

    applied = script("apply-ai-changes.sh", work, clean, stdout=subprocess.PIPE)
    lines = applied.stdout.rstrip("\n").split("\n")
    if applied.returncode == 4:
        files = "\n".join(f"- `{name}`" for name in lines[1:])
        hand_over(repository, issue, "**결정 필요:** 이 이슈에는 의존성이나 빌드 설정 변경이 필요합니다. 직접 바꿔 주시겠어요?\n\n"
                                     f"AI가 바꾸려고 한 파일입니다. 변경은 반영하지 않았습니다.\n\n{files}")
        return
    if applied.returncode != 0:
        # AI가 정한 파일 이름이 runner의 명령(::로 시작하는 줄)으로 읽히지 않게 앞에 글자를 붙인다
        print("\n".join(f"- {line}" for line in lines))
        sys.exit("::error::AI의 변경을 반영하지 않았습니다.")
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        hand_over(repository, issue, f"**결정 필요:** AI가 바꾼 파일이 없습니다. 이슈를 확인해 주시겠어요?\n\n{summary}")
        return

    if script("guard-secrets.sh", cwd=clean).returncode != 0:
        sys.exit(1)
    title = pull_request.title(pull_request.without_closing(proposed_title or ""), gh.api(f"repos/{repository}/issues/{issue}")["title"])
    git("-c", f"user.name={owner}", "-c", f"user.email={email}", "commit", "-q", "-m", title,
        "-m", f"AI-Assisted: {os.environ.get('AI_AGENT') or 'claude'}")

    remote = git("ls-remote", "--heads", "origin", stdout=subprocess.PIPE).stdout.splitlines()
    existing = {line.split("\t")[1][len("refs/heads/"):] for line in remote}
    branch = pull_request.branch_name(proposed_branch, issue, existing)
    git("push", "-q", "origin", f"HEAD:refs/heads/{branch}")

    number = gh.api(f"repos/{repository}/pulls", "POST", {
        "title": title, "head": branch, "base": os.environ["BASE_BRANCH"],
        "body": pr_body(summary, os.environ.get("CHECKS", ""), issue),
    }, env=login)["number"]
    print(f"PR #{number}을 열었습니다.")
    # PR은 이미 열렸으므로 여기서 실패해도 작업 실패로 알리지 않는다
    try:
        gh.add_label(repository, number, "ai-generated")
        gh.api(f"repos/{repository}/issues/{number}/assignees", "POST", {"assignees": [owner]}, env=login)
    except subprocess.CalledProcessError:
        print(f"::warning::PR #{number}에 ai-generated 라벨이나 담당자를 붙이지 못했습니다. 직접 붙여 주세요.")


if __name__ == "__main__":
    main(*sys.argv[1:])
