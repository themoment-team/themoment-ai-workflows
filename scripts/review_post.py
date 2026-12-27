"""AI가 쓴 리뷰를 GitHub 리뷰 요청 형식으로 바꾼다.

diff에 없는 줄에 단 코멘트가 하나라도 있으면 GitHub이 리뷰 전체를 거절한다. 그런 코멘트는 같은 파일의
가장 가까운 diff 줄로 옮긴다. 반영 단계는 인라인 코멘트만 읽으므로 본문으로 빼면 지적이 사라진다.
"""

import re

HUNK = re.compile(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
HEADER = "**AI 2차 리뷰**"
# 리뷰는 쓰기 권한이 있는 사람의 계정으로 올라가므로, 속은 AI가 쓴 봇 명령이 그 사람의 명령으로 실행될 수 있다.
# 이슈를 닫는 문구는 PR 본문과 커밋 메시지에서만 동작해서 리뷰에서는 막지 않는다
SLASH_COMMAND = re.compile(r"(^|[\r\n])((?:[^\S\r\n]|[>*+-])*)/(?=[A-Za-z])")
BOT_MENTION = re.compile(r"@+(?=(?:dependabot|renovate|claude|codex|copilot|coderabbitai|gemini)\b)", re.I)
# GitHub의 본문 제한은 65536자다
MAX_BODY = 60000


def right_lines(patch):
    """patch에서 코멘트를 달 수 있는, 바뀐 뒤 파일의 줄 번호."""
    lines, number = set(), 0
    for text in (patch or "").split("\n"):
        if hunk := HUNK.match(text):
            number = int(hunk.group(1))
        elif text.startswith(("+", " ")) and number:
            lines.add(number)
            number += 1
    return lines


def build(ai_review, files, commit):
    """files는 GitHub의 pulls/{번호}/files 응답이다."""
    if not isinstance(ai_review, dict) or not isinstance(ai_review.get("summary"), str):
        raise ValueError("리뷰에 summary가 없습니다")
    comments = ai_review.get("comments", [])
    if not isinstance(comments, list):
        raise ValueError("comments는 목록이어야 합니다")
    if not all(isinstance(comment, dict) and isinstance(comment.get("path"), str) for comment in comments):
        raise ValueError("comments에 path가 없는 항목이 있습니다")
    valid = {f["filename"]: lines for f in files if (lines := right_lines(f.get("patch")))}
    placed = [_place(comment, valid) for comment in comments]
    return {
        "commit_id": commit,
        "event": "COMMENT",
        "body": _harmless(f"{HEADER}\n\n{ai_review['summary']}"),
        "comments": [comment for comment in placed if comment],
    }


def _harmless(text):
    """봇이 명령으로 읽는 줄을 보통 글로 바꾼다. 마크다운에서 \\/는 /로 보인다."""
    return SLASH_COMMAND.sub(r"\1\2\\/", BOT_MENTION.sub("", text))[:MAX_BODY]


def _place(comment, valid):
    path, line, body = comment.get("path"), comment.get("line"), comment.get("body")
    if not isinstance(body, str) or not body.strip() or not valid:
        return None
    line = line if isinstance(line, int) else 0
    if line not in valid.get(path, ()):
        body = f"(원래 위치 `{path}:{line}`)\n\n{body}"
        path = path if path in valid else next(iter(valid))
        line = min(valid[path], key=lambda candidate: (abs(candidate - line), candidate))
    return {"path": path, "line": line, "side": "RIGHT", "body": _harmless(body)}
