"""AI가 쓴 리뷰를 검사하고 PC의 gh 로그인으로 올린다.

사용법: post_review.py <work> <files.json> <커밋>
"""

import json
import os
import sys
from pathlib import Path

import gh
import review_post
from publish_result import read_output, refuse_secrets


def main(work, files, commit):
    text = read_output(work, "review.json")
    if text is None:
        sys.exit("::error::AI가 review.json을 쓰지 않았습니다.")
    try:
        review = review_post.build(json.loads(text), json.loads(Path(files).read_text(encoding="utf-8")), commit)
    except ValueError as error:
        sys.exit(f"::error::review.json의 형식이 틀렸습니다: {error}")
    # JSON에서는 글자를 \u0067처럼 바꿔 쓸 수 있어 파일 검사만으로는 부족하다. 실제로 올라갈 글을 다시 검사한다
    refuse_secrets("\n".join([review["body"], *(comment["body"] for comment in review["comments"])]))
    repository, number = os.environ["GITHUB_REPOSITORY"], int(os.environ["PR"])
    gh.api(f"repos/{repository}/pulls/{number}/reviews", "POST", review, env=gh.login_env())
    print(f"리뷰를 올렸습니다. 인라인 코멘트 {len(review['comments'])}개")


if __name__ == "__main__":
    main(*sys.argv[1:])
