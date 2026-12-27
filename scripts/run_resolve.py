"""PR의 리뷰 의견을 한 번에 반영하는 작업의 앞뒤를 맡는다. 판단에 쓰는 상태는 매번 GitHub에서 다시 읽는다.

사용법: run_resolve.py request                     작성자가 단 /fix 코멘트면 반영 작업(job=fix)을 부른다
        run_resolve.py check                       반영해도 되면 GITHUB_OUTPUT에 owner, sha, ref, base, work를 쓴다. 아니면 쓰지 않는다
        run_resolve.py input <work> <comments.json> AI에게 줄 입력을 쓴다. <comments.json>은 AI가 바꿀 수 없는 사본이다
        run_resolve.py finish [CI 확인 간격(초)]     CI를 기다린 뒤 리뷰어나 작성자에게 넘긴다
        run_resolve.py fail                        작업이 실패했다고 PR에 알린다

job=resolve는 리뷰 체인이 끝났을 때 PR마다 한 번만, job=fix는 작성자가 원할 때마다 돈다. check는 작성자 PC에서도 한 번 더 돈다.
approve와 머지는 하지 않는다.
"""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import ci_status
import gh
import notify_discord
import review_chain
import review_comments
import review_input
import review_post
import risk
from publish_result import CHECKS
from run_review_chain import (REPOSITORY, base_branch, dispatch, get_comments, get_events, get_pull, is_generated,
                              skip_reason, waiting_reviewers)

CI_INTERVAL = 30
CI_POLLS = 40
# push한 직후에는 CI가 아직 조회되지 않는다
CI_GRACE_POLLS = 4
PLAIN_URL = re.compile(r"https://[^\s()<>@\[\]]+")
RESULTS = {
    "passed": "CI를 통과했습니다.",
    "timeout": "CI가 20분 안에 끝나지 않았습니다.",
    "none": "실행된 CI가 없습니다.",
    "moved": "그 사이 새 커밋이 올라와 CI 결과를 확인하지 못했습니다.",
}


def refusal(pull, base, job, requester):
    """반영하지 않을 이유. 반영해도 되면 None."""
    reason = skip_reason(pull, base)
    if reason:
        return reason
    # 삭제된 계정이 만든 PR은 user가 null이다
    author = (pull["user"] or {}).get("login")
    if not author or gh.permission(REPOSITORY, author) not in review_comments.WRITE_PERMISSIONS:
        return "작성자의 쓰기 권한을 확인하지 못한 PR"
    if job == "fix":
        return None if requester == author else "작성자가 아닌 사람의 요청"
    if job != "resolve":
        return "모르는 작업"
    if not is_generated(pull):
        return "사람이 만든 PR"
    since = review_chain.started_at(get_events(pull))
    if since is None or waiting_reviewers(pull, since):
        return "리뷰 체인이 끝나지 않은 PR"
    if review_chain.marked(get_comments(pull), review_chain.RESOLVED_MARK):
        return "이미 자동으로 반영한 PR"
    return None


def request(number):
    comment = gh.api(f"repos/{REPOSITORY}/issues/comments/{int(os.environ['COMMENT'])}")
    if comment["body"].strip() != "/fix" or "pull_request" not in gh.api(f"repos/{REPOSITORY}/issues/{number}"):
        print("/fix만 적은 PR 코멘트가 아닙니다.")
        return
    pull = get_pull(number)
    reason = refusal(pull, base_branch(), "fix", (comment["user"] or {}).get("login"))
    if reason:
        print(f"::warning::반영하지 않음: {reason}")
        return
    # 같은 PR의 작업은 하나만 기다릴 수 있어서, 지금 부르면 기다리던 리뷰 작업이 취소되고 체인이 끊길 수 있다
    runs = gh.api(f"repos/{REPOSITORY}/actions/workflows/ai.yml/runs?event=workflow_dispatch&per_page=100")["workflow_runs"]
    if any(run["status"] != "completed" and re.match(rf"\w+ #{number}\b", run["display_title"]) for run in runs):
        gh.comment(REPOSITORY, number, f"@{pull['user']['login']} 이 PR의 AI 리뷰나 반영이 진행 중이라 시작하지 않았습니다. "
                                       "끝난 뒤 `/fix`를 다시 적어 주세요.")
        return
    dispatch(pull, job="fix")


def open_findings(number):
    return [found for found in review_input.read_findings(REPOSITORY, number) if found["status"] == "open"]


def check(number):
    pull, base = get_pull(number), base_branch()
    # 파이프라인이 부른 job=fix는 request가 이미 작성자를 확인했다. 사람이 직접 실행했으면 작성자여야 한다
    requester = os.environ["REQUESTER"]
    if requester == review_chain.PIPELINE_LOGIN:
        requester = (pull["user"] or {}).get("login")
    reason = refusal(pull, base, os.environ["JOB"], requester)
    if reason:
        print(f"::warning::반영하지 않음: {reason}")
        return
    head = pull["head"]
    work = bool(open_findings(number) or ci_status.read(REPOSITORY, head["sha"])[0])
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"owner={pull['user']['login']}\nsha={head['sha']}\nref={head['ref']}\nbase={base}\n"
                     f"work={str(work).lower()}\n")


def write_input(number, work, comments):
    inputs = Path(work, ".ai-in")
    review_input.write_pull(inputs, get_pull(number))
    findings = open_findings(number)
    for path in (inputs / "comments.json", comments):
        review_input.write_json(path, findings)
    failed = ci_status.read(REPOSITORY, os.environ["SHA"])[0]
    (inputs / "ci-failures.md").write_text(ci_status.report(REPOSITORY, failed), encoding="utf-8")


def wait_for_ci(read, sleep):
    """CI가 끝날 때까지 기다린다. (결과, 실패한 검사 목록)을 돌려준다."""
    for poll in range(CI_POLLS + 1):
        if poll:
            sleep()
        try:
            failed, running, found = read()
        except subprocess.CalledProcessError:
            # 잠깐 조회하지 못한 것은 아직 도는 것으로 본다
            failed, running, found = [], True, True
        if poll >= CI_GRACE_POLLS and not running:
            break
    if failed:
        return "failed", failed
    if running:
        return "timeout", []
    return ("passed" if found else "none"), []


def reviewers_to_mention(findings, author):
    """인라인 코멘트를 남긴 사람. 없으면 AI_REVIEWERS에서 작성자가 아닌 첫 사람."""
    excluded = {author.lower(), os.environ["REVIEW_BOT_LOGIN"].lower()}
    users = [found["user"] for found in findings]
    people = [user for user in dict.fromkeys(users) if user.lower() not in excluded]
    return people or review_chain.pending(os.environ["AI_REVIEWERS"].split(","), author, "", [], [])[:1]


def comment(number, text):
    gh.comment(REPOSITORY, number, review_chain.finished_mark(os.environ["JOB"]) + text)


def check_link(found):
    """검사 이름과 링크. 커밋 상태의 링크는 GitHub이 만든 값이 아니므로 평범한 주소일 때만 건다."""
    name = review_post.harmless(found["name"])
    return f"[{name}]({found['url']})" if PLAIN_URL.fullmatch(found["url"]) else name


def finish(number, interval=CI_INTERVAL):
    sha, commit, checks = os.environ["SHA"], os.environ["COMMIT"], os.environ["CHECKS"]
    state, failed = wait_for_ci(lambda: ci_status.read(REPOSITORY, sha), lambda: time.sleep(float(interval)))
    pull = get_pull(number)
    reason = skip_reason(pull, base_branch())
    if reason:
        print(f"알리지 않음: {reason}")
        return
    if state == "failed" and pull["head"]["sha"] != sha:
        # 새 커밋이 올라오면 이전 커밋의 CI는 취소되어 실패로 보인다
        state = "moved"
    author = pull["user"]["login"]
    done = f"AI가 리뷰 의견을 반영했습니다({commit})." if commit else "AI가 이번에 바꾼 코드는 없습니다."
    if checks not in ("", "skipped"):
        done += f" 별도 sandbox 검사: {CHECKS.get(checks, '실패')}."
    comments, trusted = review_input.read_comments(REPOSITORY, number)
    findings, outcomes = review_comments.findings(comments, trusted), review_comments.outcomes(comments, trusted)
    left = [found for found in findings if outcomes[found["id"]] != "applied"]
    risks = risk.report(risk.signals(gh.api_list(f"repos/{REPOSITORY}/pulls/{number}/files?"), left, risk.load_rules()))
    if state == "failed":
        names = "\n".join(f"- {check_link(found)}" for found in failed)
        comment(number, f"{review_chain.HANDED_OVER_MARK}\n@{author} {done} CI가 실패했습니다. "
                        f"다시 시도하지 않으니 직접 확인해 주세요.\n\n{names}\n\n{risks}")
        gh.add_label(REPOSITORY, number, "needs-human")
        notify_discord.main("job-failed", pull["html_url"], author)
        return
    people = reviewers_to_mention(findings, author)
    ask = "확인하고 문제가 없으면 approve해 주세요." if people else "확인할 리뷰어를 정해 주세요."
    comment(number, f"{' '.join(f'@{login}' for login in people or [author])} {done} {RESULTS[state]} {ask}\n\n{risks}")
    if state == "passed":
        gh.remove_label(REPOSITORY, number, "needs-human")
    notify_discord.main("merge-approval", pull["html_url"], *(people or [author]))


def fail(number):
    pull = get_pull(number)
    reason = skip_reason(pull, base_branch())
    if reason:
        print(f"알리지 않음: {reason}")
        return
    author = (pull["user"] or {}).get("login", "")
    comment(number, f"@{author} 리뷰 의견을 반영하는 작업이 실패했습니다. [실행 기록]({os.environ['RUN_URL']})을 확인한 뒤 "
                    "PR에 `/fix`만 적으면 다시 시도합니다.")
    notify_discord.main("job-failed", os.environ["RUN_URL"], author)


COMMANDS = {"request": request, "check": check, "input": write_input, "finish": finish, "fail": fail}

if __name__ == "__main__":
    COMMANDS[sys.argv[1]](int(os.environ["PR"]), *sys.argv[2:])
