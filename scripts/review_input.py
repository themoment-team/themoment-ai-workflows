"""리뷰할 AI에게 줄 PR 내용을 <work>/.ai-in에 쓴다.

사용법: review_input.py <work> <clean> <기준 ref> <files.json>
<files.json>은 AI에게 주지 않는다. post_review.py가 코멘트를 달 수 있는 줄을 찾을 때 쓴다.
"""

import json
import os
import subprocess
import sys
from functools import partial
from pathlib import Path
from urllib.parse import quote

import gh
import review_comments


def trusted_logins(repository, comments):
    """글을 믿어도 되는 작성자: 리뷰 봇, 쓰기 권한이 있는 사람, AI_REVIEWERS의 사람."""
    reviewers = {login.strip().lower() for login in os.environ["AI_REVIEWERS"].split(",")}
    trusted = review_comments.trusted_authors(comments, os.environ["REVIEW_BOT_LOGIN"], partial(gh.permission, repository))
    return trusted | {c["user"]["login"] for c in comments if c.get("user") and c["user"]["login"].lower() in reviewers}


def read_comments(repository, number):
    """PR의 인라인 코멘트와 그중 믿어도 되는 작성자."""
    comments = gh.api_list(f"repos/{repository}/pulls/{number}/comments?")
    return comments, trusted_logins(repository, comments)


def read_findings(repository, number):
    """AI에게 줘도 되는 인라인 코멘트."""
    return review_comments.findings(*read_comments(repository, number))


def write_pull(inputs, pull):
    (inputs / "pull-request.md").write_text(f"# {pull['title']}\n\n{pull['body'] or ''}\n", encoding="utf-8")


def main(work, clean, base, files):
    repository, number = os.environ["GITHUB_REPOSITORY"], int(os.environ["PR"])
    inputs = Path(work, ".ai-in")
    path = f"repos/{repository}/pulls/{number}"
    # 코멘트를 달 줄은 checkout한 커밋과 맞아야 한다. PR의 파일 목록은 그 사이 올라온 새 커밋의 것일 수 있다
    compared = f"{quote(os.environ['BASE_BRANCH'], safe='')}...{os.environ['COMMIT']}"
    write_json(files, gh.api(f"repos/{repository}/compare/{compared}")["files"])
    write_pull(inputs, gh.api(path))

    with open(inputs / "diff.patch", "wb") as output:
        subprocess.run(["git", "-C", clean, "diff", "--no-ext-diff", "--no-textconv", f"{base}...HEAD"],
                       stdout=output, check=True, env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"})

    write_json(inputs / "existing-comments.json", read_findings(repository, number))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
