"""사람이 PR을 볼 때 참고할 위험 신호를 정해진 규칙으로 찾는다. 머지를 막거나 허용하는 데 쓰지 않는다.

경로 규칙은 config/risk.json에 있다. 파일 이름은 PR 작성자가 정하므로 믿지 않는 입력이다.
"""

import json
import re
from pathlib import Path

RULES_FILE = Path(__file__).resolve().parent.parent / "config/risk.json"
MAX_CHANGED_LINES = 400
# 사람이 쓰지 않아 줄 수에서 빼는 lockfile과 생성 파일
GENERATED = re.compile(
    r"(^|/)(pnpm-lock\.yaml|package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|bun\.lockb?|uv\.lock|poetry\.lock"
    r"|Pipfile\.lock|gradle\.lockfile|gradlew(\.bat)?)$"
    r"|(^|/)(generated|__generated__|__snapshots__)/|\.(gen|generated)\.[a-z]+$|\.min\.(js|css)$")
# 리뷰 가이드의 [security]와 리뷰 봇의 **medium/security**
SECURITY = re.compile(r"\[security\b[^\]\n]*\]|\*\*\w+/security\*\*", re.I)
MAX_EXAMPLES = 3
MAX_NAME = 120


def load_rules():
    return json.loads(RULES_FILE.read_text(encoding="utf-8"))


def signals(files, left, rules):
    """위험 신호마다 한 줄. files는 GitHub의 pulls/{번호}/files 응답, left는 반영하지 않은 지적이다."""
    result = []
    for rule in rules:
        # 다른 곳으로 옮긴 파일은 원래 위치도 본다
        names = [file["filename"] for file in files
                 if any(re.search(rule["pattern"], name) for name in (file["filename"], file.get("previous_filename", "")))]
        if names:
            examples = ", ".join(quote(name) for name in names[:MAX_EXAMPLES])
            more = f" 외 {len(names) - MAX_EXAMPLES}개" if len(names) > MAX_EXAMPLES else ""
            result.append(f"**{rule['name']}**: {rule['description']} ({examples}{more})")
    lines = sum(file["changes"] for file in files if not GENERATED.search(file["filename"]))
    if lines > MAX_CHANGED_LINES:
        result.append(f"**큰 변경**: {lines}줄이 바뀌었습니다. lockfile과 생성 파일은 뺀 수입니다.")
    security = sum(1 for found in left if SECURITY.search(found["body"]))
    if security:
        result.append(f"**남은 보안 지적**: 반영하지 않았거나 답이 없는 `security` 지적이 {security}개 있습니다.")
    return result


def report(found):
    return "**위험도 참고**\n\n" + ("\n".join(f"- {line}" for line in found) or "눈에 띄는 위험 신호 없음")


def quote(name):
    """파일 이름을 코드로 표시한다. 줄바꿈, 백틱, @로 코멘트 모양을 바꾸거나 사람과 봇을 부르지 못하게 한다."""
    text = "".join(char if char.isprintable() else " " for char in name).replace("`", "'").replace("@", "＠")
    return f"`{text if len(text) <= MAX_NAME else text[:MAX_NAME - 1] + '…'}`"
