"""AI가 반영한 변경을 PR 브랜치에 push하고 코멘트에 답글을 단다. <work>의 어떤 것도 실행하지 않는다.

사용법: publish_resolve.py apply <work> <clean> <comments.json>
        publish_resolve.py refused <파일>     prepare-work.sh가 거부한 PR을 사람에게 넘긴다. <파일>은 그 출력이다
push는 PC의 gh 로그인으로 해서 CI가 시작되게 하고, 답글과 코멘트는 GH_TOKEN(워크플로우 토큰)으로 해서
다른 워크플로우가 시작되지 않게 한다. GITHUB_OUTPUT에 commit이나 handed_over를 쓴다.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import gh
import review_chain
import review_comments
import review_post
from publish_result import apply_changes, commit, hand_over, has_changes, read_output, refuse_secrets, run_git

TITLE = "fix(global): 리뷰 의견 반영"
DECLINED_PREFIX = "반영 안 함"
UNANSWERED = "사람이 확인해야 합니다. AI가 이 코멘트에 답하지 않았습니다."
UNCHANGED = "사람이 확인해야 합니다. AI는 반영했다고 답했지만 바뀐 코드가 없습니다."

REPOSITORY = os.environ["GITHUB_REPOSITORY"]


def write_output(name, value):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"{name}={value}\n")


def stop_for_human(question, next_step):
    """질문을 PR에 남기고 끝낸다. 코멘트는 항상 정해진 글로 시작해서 AI가 파이프라인의 표시를 흉내 낼 수 없다."""
    text = review_post.harmless(question.strip())
    if not text.startswith("**결정 필요:**"):
        text = f"**결정 필요:** {text}"
    mark = review_chain.finished_mark(os.environ["JOB"])
    hand_over(REPOSITORY, int(os.environ["PR"]), f"{mark}{text}\n\n@{os.environ['OWNER']} {next_step}")
    write_output("handed_over", "true")


def file_list(names):
    return "\n".join(f"- `{name}`" for name in names)


def refused(output):
    # 첫 줄은 Actions 로그용 메시지다
    files = file_list(Path(output).read_text(encoding="utf-8").splitlines()[1:])
    stop_for_human(f"**결정 필요:** 이 PR은 AI가 다룰 수 없는 파일을 바꾸고 있습니다. 리뷰 의견을 직접 반영해 주시겠어요?\n\n{files}",
                   "AI는 이 PR의 리뷰 의견을 반영하지 않았습니다.")


def build_replies(asked, written, sha):
    """코멘트 번호마다 올릴 답글. 규칙에 맞지 않는 답은 답하지 않은 것으로 본다."""
    replies = {}
    for finding in asked:
        text = written.get(finding["id"], "").strip()
        if text.startswith(review_comments.APPLIED_PREFIX):
            text = f"{review_post.harmless(text)}\n\n커밋: {sha}" if sha else UNCHANGED
        elif text.startswith(DECLINED_PREFIX):
            text = review_post.harmless(text)
        else:
            text = UNANSWERED
        replies[finding["id"]] = text
    return replies


def push(clean):
    """다른 사람이 그 사이 브랜치를 바꾸거나 지웠으면 실패한다. force push는 하지 않는다."""
    branch = f"refs/heads/{os.environ['BRANCH']}"
    before = run_git(clean, "rev-parse", "HEAD^", stdout=subprocess.PIPE).stdout.strip()
    # 지워졌거나 이전 커밋으로 되돌려진 브랜치에는 보통 push도 성공하므로 먼저 확인한다
    remote = run_git(clean, "ls-remote", "origin", branch, stdout=subprocess.PIPE).stdout.split("\t")[0]
    if remote != before:
        sys.exit("::error::AI가 작업하는 동안 PR 브랜치가 바뀌어 반영하지 않았습니다.")
    run_git(clean, "push", "-q", "origin", f"HEAD:{branch}")


def apply(work, clean, comments):
    asked = json.loads(Path(comments).read_text(encoding="utf-8"))
    question = read_output(work, "needs-human.md")
    if question is not None:
        stop_for_human(question.strip() or "AI가 이유를 적지 않고 멈췄습니다. 리뷰 의견을 확인해 주시겠어요?",
                       "변경은 반영하지 않았습니다. PR 본문에 답을 적은 뒤 PR에 `/fix`만 적으면 다시 반영합니다.")
        return
    try:
        written = review_comments.valid_replies(json.loads(read_output(work, "replies.json") or "[]"), asked)
    except ValueError:
        sys.exit("::error::replies.json이 JSON 형식이 아닙니다.")

    dependencies = apply_changes(work, clean)
    if dependencies:
        stop_for_human("**결정 필요:** 리뷰 의견을 반영하려면 의존성이나 빌드 설정 변경이 필요합니다. 직접 바꿔 주시겠어요?\n\n"
                       f"AI가 바꾸려고 한 파일입니다.\n\n{file_list(dependencies)}", "변경은 반영하지 않았습니다.")
        return

    sha = ""
    if has_changes(clean):
        commit(clean, TITLE)
        sha = run_git(clean, "rev-parse", "HEAD", stdout=subprocess.PIPE).stdout.strip()
    replies = build_replies(asked, written, sha)
    # JSON에서는 글자를 \u0067처럼 바꿔 쓸 수 있어 실제로 올라갈 글을 push하기 전에 다시 검사한다
    refuse_secrets("\n".join(replies.values()))
    if sha:
        push(clean)
        write_output("commit", sha)

    failed = 0
    for number, text in replies.items():
        # 그 사이 지워진 코멘트가 있어도 나머지에는 답한다
        try:
            gh.api(f"repos/{REPOSITORY}/pulls/{int(os.environ['PR'])}/comments/{number}/replies", "POST", {"body": text})
        except subprocess.CalledProcessError:
            failed += 1
    if failed:
        sys.exit(f"::error::답글 {failed}개를 달지 못했습니다.")


if __name__ == "__main__":
    {"apply": apply, "refused": refused}[sys.argv[1]](*sys.argv[2:])
