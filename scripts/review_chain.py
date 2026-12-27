"""팀원 AI 리뷰 순서. 상태는 PR에만 저장한다.

review:team 라벨이 붙은 때부터 체인이 시작되고, 그 뒤에 리뷰를 올린 사람은 끝난 것으로 본다.
건너뛴 사람은 github-actions가 남긴 <!-- ai-review-skipped:아이디 --> 코멘트로 표시한다.
"""

import re

LABEL = "review:team"
PIPELINE_LOGIN = "github-actions[bot]"
SKIP_MARK = re.compile(r"<!-- ai-review-skipped:([A-Za-z0-9-]+) -->")
# 자동 반영이 끝난 PR의 표시
RESOLVED_MARK = "<!-- ai-resolved -->"
# 사람에게 넘긴 코멘트의 표시. 반영을 끝낸 표시가 있으면 그 뒤에 온다
HANDED_OVER_MARK = "<!-- ai-needs-human -->"
HANDED_OVER = re.compile(rf"(?:{RESOLVED_MARK}\n)?{HANDED_OVER_MARK}\n")


def skip_comment(reviewer, reason):
    return (
        f"<!-- ai-review-skipped:{reviewer} -->\n"
        f"@{reviewer} {reason} AI 리뷰 순서를 건너뛰었습니다. 직접 리뷰는 언제든 가능합니다."
    )


def finished_mark(job):
    """반영을 끝내는 코멘트의 맨 앞에 넣을 표시. 작성자가 부른 반영(fix)은 세지 않는다."""
    return f"{RESOLVED_MARK}\n" if job == "resolve" else ""


def by_pipeline(comments):
    """github-actions가 쓴 코멘트. 글 중간의 표시는 AI나 외부인의 글을 옮긴 것일 수 있어, 표시는 이 코멘트들의 맨 앞만 본다."""
    return [c for c in comments if (c.get("user") or {}).get("login") == PIPELINE_LOGIN]


def marked(comments, mark):
    """github-actions가 이 표시로 시작하는 코멘트를 남겼는지."""
    return any(c["body"].startswith(mark) for c in by_pipeline(comments))


def handed_over(comments):
    """사람에게 넘긴 코멘트들의 글. 표시는 뺀다."""
    return [c["body"][found.end():] for c in by_pipeline(comments) if (found := HANDED_OVER.match(c["body"]))]


def skipped(comments, since=""):
    """since부터 건너뛴 리뷰어."""
    return [mark.group(1) for c in by_pipeline(comments)
            if c["created_at"] >= since and (mark := SKIP_MARK.match(c["body"]))]


def started_at(events):
    """마지막으로 라벨이 붙은 시각. 아직 시작하지 않았으면 None."""
    times = [e["created_at"] for e in events if e["event"] == "labeled" and e["label"]["name"] == LABEL]
    return max(times, default=None)


def pending(reviewers, author, since, reviews, comments):
    """아직 리뷰하지 않은 리뷰어를 순서대로 돌려준다. GitHub 아이디는 대소문자를 구분하지 않는다."""
    done = {author.lower()}
    for review in reviews:
        if review.get("user") and (review.get("submitted_at") or "") >= since:
            done.add(review["user"]["login"].lower())
    done.update(login.lower() for login in skipped(comments, since))
    result = []
    for reviewer in (r.strip() for r in reviewers):
        if reviewer and reviewer.lower() not in done:
            result.append(reviewer)
            done.add(reviewer.lower())
    return result
