"""PR의 AI 리뷰 체인을 움직인다. 판단에 쓰는 상태는 매번 GitHub에서 다시 읽는다.

사용법: run_review_chain.py start                  체인을 시작하고 첫 리뷰어를 부른다
        run_review_chain.py check                  REVIEWER의 차례면 GITHUB_OUTPUT에 sha와 base를 쓴다. 아니면 쓰지 않는다
        run_review_chain.py next                   REVIEWER의 작업이 끝난 뒤 다음 리뷰어를 부른다
        run_review_chain.py watchdog [현재 시각]    멈춘 리뷰어를 건너뛰고, 봇이 리뷰하지 않은 PR의 체인을 시작한다.
                                                   작성자 PC를 오래 기다리는 반영 작업은 PR에 알린다
        run_review_chain.py wait-for-pc            이 실행의 작업을 PC가 받을 때까지 기다리고, 늦으면 watchdog을 부른다

check는 리뷰어 PC에서도 한 번 더 돈다. 같은 리뷰어를 두 번 불러도 이미 끝난 차례는 여기서 걸러진다.
"""

import base64
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta

import gh
import notify_discord
import pull_request
import repo_config
import review_chain

REPOSITORY = os.environ["GITHUB_REPOSITORY"]
TIME = "%Y-%m-%dT%H:%M:%SZ"
# templates/ai.yml의 run-name과 같아야 한다
RUN_NAME = re.compile(r"review #(\d+) ([A-Za-z0-9-]+)")
# 리뷰어가 없어서 끝에 빈칸이 남을 수 있다
RESOLVE_RUN_NAME = re.compile(r"(?:resolve|fix) #(\d+) ?")
PC_WAIT = timedelta(minutes=30)
BOT_WAIT = timedelta(minutes=20)
MAX_AGE = timedelta(hours=24)
PC_CHECK_INTERVAL = 30


def base_branch():
    # ref를 주지 않으면 기본 브랜치의 파일이다
    file = gh.api(f"repos/{REPOSITORY}/contents/.github/ai-workflows.json")
    return repo_config.parse(base64.b64decode(file["content"]).decode())["base_branch"]


def get_pull(number):
    return gh.api(f"repos/{REPOSITORY}/pulls/{number}")


def skip_reason(pull, base):
    return pull_request.skip_reason(pull, REPOSITORY, base) or ("draft PR" if pull["draft"] else None)


def is_generated(pull):
    return any(label["name"] == "ai-generated" for label in pull["labels"])


def get_events(pull):
    return gh.api_list(f"repos/{REPOSITORY}/issues/{pull['number']}/events?")


def get_comments(pull):
    return gh.api_list(f"repos/{REPOSITORY}/issues/{pull['number']}/comments?")


def waiting_reviewers(pull, since):
    """아직 리뷰하지 않은 리뷰어를 순서대로. 삭제된 계정이 만든 PR은 user가 null이다."""
    author = (pull["user"] or {}).get("login", "")
    return review_chain.pending(
        os.environ["AI_REVIEWERS"].split(","), author, since,
        gh.api_list(f"repos/{REPOSITORY}/pulls/{pull['number']}/reviews?"), get_comments(pull))


def run_workflow(branch, inputs):
    gh.api(f"repos/{REPOSITORY}/actions/workflows/ai.yml/dispatches", "POST", {"ref": branch, "inputs": inputs})


def dispatch(pull, **inputs):
    run_workflow(pull["base"]["repo"]["default_branch"], {"pr": str(pull["number"]), **inputs})


def call_next(pull, waiting):
    """체인이 이어질지 끝날지는 여기에서만 정한다."""
    if not waiting:
        print(f"PR #{pull['number']}: 남은 리뷰어가 없어 체인이 끝났습니다.")
        # 사람이 만든 PR은 작성자가 /fix를 적을 때만 반영한다
        if is_generated(pull):
            dispatch(pull, job="resolve")
        return
    dispatch(pull, job="review", reviewer=waiting[0])
    print(f"PR #{pull['number']}: {waiting[0]}의 리뷰를 불렀습니다.")


def finish_turn(pull, reviewer, skipped_because=None):
    """reviewer의 차례를 끝내고 다음으로 간다. 이유가 있으면 건너뛰었다고 표시한다."""
    since = review_chain.started_at(get_events(pull))
    if since is None:
        print(f"PR #{pull['number']}: 시작하지 않은 체인입니다.")
        return
    waiting = waiting_reviewers(pull, since)
    if skipped_because and waiting[:1] == [reviewer]:
        gh.comment(REPOSITORY, pull["number"], review_chain.skip_comment(reviewer, skipped_because))
        notify_discord.main("reviewer-skipped", pull["html_url"], reviewer)
    # 방금 올린 리뷰나 표시가 아직 조회되지 않아도 같은 사람을 다시 부르지 않는다
    call_next(pull, [login for login in waiting if login != reviewer])


def start(number):
    pull = get_pull(number)
    reason = skip_reason(pull, base_branch())
    if not reason and review_chain.started_at(get_events(pull)):
        reason = "이미 시작한 체인"
    if reason:
        print(f"체인을 시작하지 않음: {reason}")
        return
    gh.add_label(REPOSITORY, number, review_chain.LABEL)
    # 라벨을 붙이기 전의 리뷰와 표시는 세지 않으므로 작성자만 빼면 된다
    call_next(pull, review_chain.pending(
        os.environ["AI_REVIEWERS"].split(","), (pull["user"] or {}).get("login", ""), "", [], []))


def check(number, reviewer):
    pull, base = get_pull(number), base_branch()
    reason = skip_reason(pull, base)
    if not reason:
        since = review_chain.started_at(get_events(pull))
        if since is None:
            reason = "시작하지 않은 체인"
        elif waiting_reviewers(pull, since)[:1] != [reviewer]:
            reason = "AI_REVIEWERS에서 지금 차례인 리뷰어가 아님"
    if reason:
        print(f"::warning::리뷰하지 않음: {reason}")
        return
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"sha={pull['head']['sha']}\nbase={base}\n")


def next_reviewer(number, reviewer):
    pull = get_pull(number)
    reason = skip_reason(pull, base_branch())
    if reason:
        print(f"체인을 멈춤: {reason}")
        return
    failed = os.environ["RESULT"] != "success"
    finish_turn(pull, reviewer, f"[리뷰 작업]({os.environ['RUN_URL']})이 끝나지 못해" if failed else None)


def pc_jobs(run_id):
    jobs = gh.api(f"repos/{REPOSITORY}/actions/runs/{run_id}/jobs?per_page=100")["jobs"]
    return [job for job in jobs if "self-hosted" in job["labels"]]


def is_late(jobs, now):
    # 실행 중인 작업은 건드리지 않는다
    return any(job["status"] == "queued" and now - parse_time(job["created_at"]) > PC_WAIT for job in jobs)


def pc_is_late(run, now):
    return is_late(pc_jobs(run["id"]), now)


def wait_for_pc(read, now, sleep):
    """PC가 작업을 받으면 False, PC_WAIT가 지나도록 받지 않으면 True. 끝까지 조회하지 못해도 True다."""
    give_up = now() + PC_WAIT + timedelta(minutes=5)
    while True:
        try:
            jobs = read()
        except subprocess.CalledProcessError:
            # 잠깐 조회하지 못한 것은 다음에 다시 본다
            jobs = []
        if jobs and all(job["status"] != "queued" for job in jobs):
            return False
        if is_late(jobs, now()) or now() >= give_up:
            return True
        sleep()


def call_watchdog_if_pc_is_late():
    """GitHub의 예약 실행은 몇 시간씩 늦거나 빠질 수 있어서, 기다리는 작업이 직접 watchdog을 부른다."""
    if not wait_for_pc(lambda: pc_jobs(os.environ["GITHUB_RUN_ID"]), current_time,
                       lambda: time.sleep(PC_CHECK_INTERVAL)):
        print("PC가 작업을 받았습니다.")
        return
    run_workflow(os.environ["DEFAULT_BRANCH"], {"job": "watchdog"})
    print("PC가 30분 넘게 응답하지 않아 watchdog을 불렀습니다.")


def skip_if_stuck(run, base, now):
    found = RUN_NAME.fullmatch(run["display_title"])
    if not found or not pc_is_late(run, now):
        return
    pull = get_pull(int(found.group(1)))
    # 취소를 마지막에 한다. 중간에 실패해도 작업이 남아 있어 다음 실행이 이어서 처리한다.
    # 새로 부른 작업은 PR마다 묶은 concurrency 때문에 이 작업이 취소된 뒤에 시작된다
    if not skip_reason(pull, base):
        finish_turn(pull, found.group(2), "PC(runner)가 30분 넘게 응답하지 않아")
    gh.api(f"repos/{REPOSITORY}/actions/runs/{run['id']}/cancel", "POST")


def notify_if_resolve_waits(run, base, now):
    """작성자 말고는 반영을 대신할 사람이 없으므로 취소하지 않고 작업마다 한 번만 알린다."""
    found = RESOLVE_RUN_NAME.fullmatch(run["display_title"])
    if not found or not pc_is_late(run, now):
        return
    pull = get_pull(int(found.group(1)))
    mark = f"<!-- ai-resolve-waiting:{run['id']} -->"
    if skip_reason(pull, base) or review_chain.marked(get_comments(pull), mark):
        return
    gh.comment(REPOSITORY, pull["number"], f"{mark}\n@{pull['user']['login']} PC(runner)가 30분 넘게 응답하지 않아 "
                                           f"[리뷰 반영]({run['html_url']})이 기다리고 있습니다. runner를 켜면 이어서 진행합니다.")
    # 위의 표시가 남았으므로 알림에 실패해도 다시 보내지 않는다
    notify_discord.main("no-response", pull["html_url"], pull["user"]["login"])


def start_if_bot_is_late(pull, base, now):
    if skip_reason(pull, base) or now - parse_time(pull["created_at"]) < BOT_WAIT:
        return
    events = get_events(pull)
    if review_chain.started_at(events):
        return
    ready = [event["created_at"] for event in events if event["event"] == "ready_for_review"]
    if BOT_WAIT <= now - parse_time(max([pull["created_at"], *ready])) <= MAX_AGE:
        # 봇 이벤트와 겹치지 않도록 직접 시작하지 않고 PR마다 하나만 도는 시작 작업을 부른다
        dispatch(pull, job="start")
        print(f"PR #{pull['number']}: 봇 리뷰 없이 체인을 시작합니다.")


def watchdog(now):
    base = base_branch()
    runs = []
    for status in ("queued", "in_progress"):
        runs += gh.api(f"repos/{REPOSITORY}/actions/workflows/ai.yml/runs"
                       f"?event=workflow_dispatch&status={status}&per_page=100")["workflow_runs"]
    pulls = gh.api_list(f"repos/{REPOSITORY}/pulls?state=open")
    failed = False
    for step, items in ((skip_if_stuck, runs), (notify_if_resolve_waits, runs), (start_if_bot_is_late, pulls)):
        for item in items:
            # 한 PR의 문제로 다른 PR이 멈추지 않게 한다
            try:
                step(item, base, now)
            except subprocess.CalledProcessError:
                print(f"::error::처리하지 못함: {item['html_url']}")
                failed = True
    sys.exit(1 if failed else 0)


def parse_time(text):
    return datetime.strptime(text, TIME)


def current_time():
    return parse_time(time.strftime(TIME, time.gmtime()))


def main(command, now=None):
    if command == "watchdog":
        watchdog(parse_time(now) if now else current_time())
        return
    if command == "wait-for-pc":
        call_watchdog_if_pc_is_late()
        return
    number = int(os.environ["PR"])
    if command == "start":
        start(number)
    else:
        {"check": check, "next": next_reviewer}[command](number, os.environ["REVIEWER"])


if __name__ == "__main__":
    main(*sys.argv[1:])
