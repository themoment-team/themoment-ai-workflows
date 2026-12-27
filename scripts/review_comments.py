"""PR의 인라인 리뷰 코멘트 중 AI에게 줄 것을 고른다.

공개 레포의 PR에는 누구나 코멘트를 달 수 있다. 리뷰 봇과 쓰기 권한이 있는 사람의 코멘트만 쓴다.
"""

APPLIED_PREFIX = "반영함"
DECLINED_PREFIX = "반영 안 함"
WRITE_PERMISSIONS = {"admin", "maintain", "write"}


def trusted_authors(comments, bot_login, permission_of):
    """permission_of(login)은 레포 권한 이름을 돌려준다. 사람마다 한 번만 부른다."""
    logins = {c["user"]["login"] for c in comments if c.get("user") and c["user"]["type"] == "User"}
    trusted = {login for login in logins if permission_of(login) in WRITE_PERMISSIONS}
    return trusted | {bot_login}


def findings(comments, trusted):
    """신뢰하는 사람이 단 최상위 코멘트와 처리 상태(open, applied, declined).

    답글은 지적이 아니라 상태로만 쓴다. 외부인의 답글로 상태가 바뀌지 않게 답글도 작성자를 확인한다.
    """
    replies = {reply["in_reply_to_id"]: reply["body"] for reply in _replies(comments, trusted)}
    return [
        {
            "id": comment["id"],
            "user": _login(comment),
            "path": comment["path"],
            "line": comment.get("line") or comment.get("original_line"),
            "body": comment["body"],
            "status": _status(replies.get(comment["id"])),
        }
        for comment in comments
        if not comment.get("in_reply_to_id") and _login(comment) in trusted
    ]


def outcomes(comments, trusted):
    """지적 번호마다 applied, declined, unanswered. 처리 결과로 시작하는 마지막 답글로 정하고, 그 밖의 답글은 세지 않는다."""
    result = {found["id"]: "unanswered" for found in findings(comments, trusted)}
    for reply in _replies(comments, trusted):
        for prefix, outcome in ((APPLIED_PREFIX, "applied"), (DECLINED_PREFIX, "declined")):
            if reply["in_reply_to_id"] in result and reply["body"].startswith(prefix):
                result[reply["in_reply_to_id"]] = outcome
    return result


def valid_replies(replies, asked):
    """AI가 쓴 답글 중 실제로 물어본 코멘트에 대한 것만, 코멘트마다 하나씩 남긴다."""
    ids = {finding["id"] for finding in asked}
    result = {}
    for reply in replies if isinstance(replies, list) else []:
        if not isinstance(reply, dict):
            continue
        key, text = reply.get("id"), reply.get("reply")
        if isinstance(key, int) and key in ids and isinstance(text, str) and text.strip():
            result.setdefault(key, text)
    return result


def _replies(comments, trusted):
    # 답글은 github-actions가 단다
    repliers = trusted | {"github-actions[bot]"}
    return [c for c in comments if c.get("in_reply_to_id") and _login(c) in repliers]


def _login(comment):
    # 탈퇴한 계정은 user가 null이다
    return (comment.get("user") or {}).get("login")


def _status(reply):
    if reply is None:
        return "open"
    return "applied" if reply.startswith(APPLIED_PREFIX) else "declined"
