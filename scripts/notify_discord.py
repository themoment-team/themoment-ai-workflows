"""Discord 채널에 알림을 보낸다. 알림에 실패해도 경고만 남기고 항상 0으로 끝난다.

사용법: notify_discord.py <종류> <GitHub 링크> [받을 사람의 GitHub 아이디...]
웹훅은 DISCORD_WEBHOOK_URL로 받는다. needs-human은 이슈에 남긴 글을 stdin으로 받아 첫 줄을 전달한다.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

IDS_FILE = Path(__file__).resolve().parent.parent / "config/discord-ids.json"
WEBHOOK_PREFIX = "https://discord.com/api/webhooks/"
GITHUB_LINK = re.compile(r"https://github\.com/[A-Za-z0-9_./#?=&%-]+")
TIMEOUT = 10
MAX_WAIT = 10
MAX_LENGTH = 2000
SUPPRESS_EMBEDS = 4

DECISION = "**결정 필요:**"
MESSAGES = {
    "needs-human": DECISION,
    "merge-approval": "**머지 승인 요청:** PR을 확인하고 머지를 승인해 주세요.",
    "no-response": "**응답 없음:** 봇이 응답하지 않거나 대기 시간을 넘겼습니다. 상태를 확인해 주세요.",
    "reviewer-skipped": "**리뷰어 건너뜀:** PC(runner)가 응답하지 않거나 리뷰 작업이 실패해 AI 리뷰 순서를 건너뛰었습니다. 직접 리뷰는 언제든 가능합니다.",
    "job-failed": "**작업 실패:** AI 작업이나 CI가 실패했습니다. 링크를 확인해 주세요.",
    "dev-check-failed": "**dev 검증 실패:** dev 검증을 통과하지 못했습니다. 결과를 확인해 주세요.",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def warn(text):
    print(f"::warning::{text}")


def escape(text):
    """마크다운, 멘션, 자동 링크로 읽히지 않게 한다. Discord에서 보이는 글자는 그대로다."""
    return re.sub(r"([\\`*_~|\[\]<>@:])", r"\\\1", text)


def decision(text):
    """AI가 쓴 글의 첫 줄에서 머리말을 뺀 한 문장."""
    line = (text.strip().splitlines() or [""])[0]
    if line.startswith(DECISION):
        line = line[len(DECISION):]
    # 글자 방향을 바꾸는 문자처럼 보이지 않는 문자도 지운다
    line = "".join(char if char.isprintable() else " " for char in line).strip()
    return line or "내용이 없습니다. 링크를 확인해 주세요."


def has_secret(text):
    """AI가 쓴 글을 PC 밖으로 보내기 전에 GitHub에 올릴 때와 같은 검사를 한다. 검사하지 못하면 있는 것으로 본다."""
    with tempfile.NamedTemporaryFile("w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        guard = Path(__file__).with_name("guard-secrets.sh")
        return subprocess.run(["bash", str(guard), file.name], stdout=subprocess.DEVNULL).returncode != 0


def build(kind, link, logins, ids, text=""):
    ids = {login.lower(): user for login, user in ids.items()}
    logins = list(dict.fromkeys(login.lower() for login in logins if login))
    # allowed_mentions에 같은 ID가 두 번 있으면 Discord가 거부한다
    users = list(dict.fromkeys(ids[login] for login in logins if login in ids))
    names = [f"<@{user}>" for user in users] + [escape(login) for login in logins if login not in ids]
    head, tail = " ".join([*names, MESSAGES[kind]]), f"\n{link}"
    if kind == "needs-human":
        sentence = decision(text)
        # escape하면 길이가 최대 두 배가 된다
        room = max(1, (MAX_LENGTH - len(head) - len(tail)) // 2 - 1)
        if len(sentence) > room:
            sentence = sentence[:room - 1] + "…"
        head += f" {escape(sentence)}"
    return {
        "content": head + tail,
        "allowed_mentions": {"parse": [], "users": users},
        "flags": SUPPRESS_EMBEDS,
    }


def send(webhook, payload):
    # Discord는 urllib의 기본 User-Agent를 막는다
    headers = {"Content-Type": "application/json", "User-Agent": "ai-workflows-notify/1.0"}
    request = urllib.request.Request(webhook, json.dumps(payload).encode(), headers)
    opener = urllib.request.build_opener(NoRedirect)
    try:
        opener.open(request, timeout=TIMEOUT).close()
    except urllib.error.HTTPError as error:
        error.close()
        if error.code != 429:
            raise
        time.sleep(min(float(error.headers.get("Retry-After") or 1), MAX_WAIT))
        opener.open(request, timeout=TIMEOUT).close()


def notify(kind, link, *logins):
    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook:
        return warn("DISCORD_WEBHOOK_URL이 없어 Discord 알림을 보내지 않았습니다.")
    if not webhook.startswith(WEBHOOK_PREFIX):
        return warn("DISCORD_WEBHOOK_URL이 Discord 웹훅 주소가 아니어서 알림을 보내지 않았습니다.")
    if not GITHUB_LINK.fullmatch(link):
        return warn("GitHub 링크가 아니어서 Discord 알림을 보내지 않았습니다.")
    text = sys.stdin.buffer.read().decode("utf-8", "replace") if kind == "needs-human" else ""
    if has_secret(text):
        text = ""
    ids = json.loads(IDS_FILE.read_text(encoding="utf-8"))
    send(webhook, build(kind, link, logins, ids, text))
    print("Discord에 알렸습니다.")


def main(*args):
    try:
        notify(*args)
    except urllib.error.HTTPError as error:
        error.close()
        warn(f"Discord 알림을 보내지 못했습니다. (HTTP {error.code})")
    except Exception as error:
        # 예외 메시지에는 웹훅 URL이 들어갈 수 있어 종류만 남긴다
        warn(f"Discord 알림을 보내지 못했습니다. ({type(error).__name__})")


if __name__ == "__main__":
    main(*sys.argv[1:])
