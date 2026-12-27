"""사람에게 넘긴 마지막 코멘트를 GitHub에서 읽어 출력한다. PC가 넘긴 값 대신 실제로 올라간 글을 Discord에 알린다.

사용법: read_question.py <이슈나 PR 번호>
"""

import os
import sys

import gh
import review_chain


def main(number):
    comments = gh.api_list(f"repos/{os.environ['GITHUB_REPOSITORY']}/issues/{int(number)}/comments?")
    print(review_chain.handed_over(comments)[-1])


if __name__ == "__main__":
    main(*sys.argv[1:])
