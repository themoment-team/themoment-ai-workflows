"""머지된 ai-generated PR의 처리 결과를 코멘트 하나로 요약한다. 숫자는 GitHub의 코멘트와 답글에서 센다.

코멘트 맨 앞의 <!-- ai-summary:{...} -->에 같은 값을 JSON으로 넣는다. 누구나 흉내 낼 수 있으므로
읽는 쪽은 github-actions[bot]이 쓴 코멘트의 맨 앞에 있는 것만 믿는다.
"""

import json
import os
from collections import Counter

import gh
import pull_request
import review_chain
import review_comments
import review_input
from run_review_chain import REPOSITORY, get_comments, get_events, get_pull, is_generated, parse_time

MARK = "<!-- ai-summary:"


def skip_reason(pull):
    if not pull["merged"]:
        return "머지되지 않은 PR"
    if (pull["head"]["repo"] or {}).get("full_name") != REPOSITORY:
        return "다른 레포(fork)에서 온 PR"
    if not is_generated(pull):
        return "사람이 만든 PR"
    return None


def minutes_from_label(events, merged_at):
    """이슈에 ai-ready가 처음 붙은 때부터 머지까지 걸린 분. 라벨이 없으면 None."""
    times = [e["created_at"] for e in events if e["event"] == "labeled" and e["label"]["name"] == "ai-ready"]
    return int((parse_time(merged_at) - parse_time(min(times))).total_seconds()) // 60 if times else None


def collect(pull, comments):
    number, issue = pull["number"], pull_request.closed_issue(pull["body"])
    reviews = gh.api_list(f"repos/{REPOSITORY}/pulls/{number}/reviews?")
    # 답글만 달아도 리뷰로 남으므로 작성자는 뺀다
    people = review_input.trusted_logins(REPOSITORY, reviews)
    people -= {(pull["user"] or {}).get("login"), os.environ["REVIEW_BOT_LOGIN"]}
    reviewers = [review["user"]["login"] for review in reviews if review.get("user")]
    counts = Counter(review_comments.outcomes(*review_input.read_comments(REPOSITORY, number)).values())
    # 구현하다 넘긴 질문은 이슈에, 반영하다 넘긴 것은 PR에 있다
    handed_over, minutes = review_chain.handed_over(comments), None
    if issue:
        handed_over += review_chain.handed_over(get_comments({"number": issue}))
        minutes = minutes_from_label(get_events({"number": issue}), pull["merged_at"])
    return {
        "pr": number,
        "issue": issue,
        "reviewed": [login for login in dict.fromkeys(reviewers) if login in people],
        "skipped": list(dict.fromkeys(review_chain.skipped(comments))),
        "findings": sum(counts.values()),
        "applied": counts["applied"],
        "declined": counts["declined"],
        "unanswered": counts["unanswered"],
        "handed_over": len(handed_over),
        "minutes": minutes,
    }


def duration(minutes):
    if minutes is None:
        return "확인하지 못함"
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    parts = [f"{value}{unit}" for value, unit in ((days, "일"), (hours, "시간"), (minutes, "분")) if value]
    return " ".join(parts) or "1분 미만"


def names(logins):
    # 끝난 PR이므로 멘션하지 않는다
    return ", ".join(f"`{login}`" for login in logins) or "없음"


def render(data):
    return "\n".join([
        f"{MARK}{json.dumps(data)} -->",
        "**AI 처리 요약**",
        "",
        f"- 리뷰한 사람: {names(data['reviewed'])}",
        f"- 건너뛴 사람: {names(data['skipped'])}",
        f"- 지적 {data['findings']}개: 반영함 {data['applied']}, 반영 안 함 {data['declined']}, 답 없음 {data['unanswered']}",
        f"- 사람에게 넘긴 횟수: {data['handed_over']}",
        f"- 이슈 라벨부터 머지까지: {duration(data['minutes'])}",
    ])


def main():
    pull = get_pull(int(os.environ["PR"]))
    comments = get_comments(pull)
    reason = skip_reason(pull) or ("이미 요약한 PR" if review_chain.marked(comments, MARK) else None)
    if reason:
        print(f"요약하지 않음: {reason}")
        return
    gh.comment(REPOSITORY, pull["number"], render(collect(pull, comments)))


if __name__ == "__main__":
    main()
