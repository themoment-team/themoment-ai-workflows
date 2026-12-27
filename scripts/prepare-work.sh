#!/usr/bin/env bash
# 신뢰하는 checkout <clean>에서 AI가 보는 유일한 폴더 <work>를 새로 만든다.
# 사용법: prepare-work.sh <clean> <work> [<기준 ref> <restore|refuse>]
#
# 기준 ref를 주면(PR 작업) checkout에 다른 사람의 PR이 들어 있다. PR에 든 에이전트 설정(hook, .mcp.json 등)은
# sandbox 밖에서 실행될 수 있으므로 PR이 바꾼 보호 경로를 다음과 같이 처리한다.
#   restore  <work>에서만 기준 브랜치 내용으로 되돌린다. 리뷰용이고 결과를 다시 가져오지 않는다.
#   refuse   종료 코드 4로 멈춘다. 반영용이고 사람이 처리해야 한다. 의존성 파일을 바꾼 PR도 멈춘다.
#
# <work>에는 새 로컬 git을 만든다. 에이전트가 프로젝트로 인식하고 git diff를 쓸 수 있게 하기 위해서다.
# 원본 .git은 넣지 않고, 여기서 생긴 .git도 다시 가져오지 않는다.
# PR 작업이면 기준 브랜치의 코드를 base 태그로 남긴다. install-deps.sh가 이 코드로 설치한다.
set -euo pipefail
clean=$(cd "$1" && pwd) work=$2 base=${3:-} mode=${4:-}
# shellcheck source=scripts/protected-paths.sh
. "$(dirname "$0")/protected-paths.sh"
case "$base:$mode" in : | ?*:restore | ?*:refuse) ;; *) echo "사용법: prepare-work.sh <clean> <work> [<기준 ref> <restore|refuse>]" >&2; exit 2 ;; esac

if [ -n "$base" ]; then
  merge_base=$(git -C "$clean" merge-base "$base" HEAD)
  changed=$(git -C "$clean" -c core.quotePath=false diff --no-renames --name-only "$merge_base" HEAD)
  if [ "$mode" = refuse ]; then
    blocked=$(grep -iE "$PROTECTED_RE|$DEPENDENCY_RE" <<<"$changed" || true)
    if [ -n "$blocked" ]; then
      echo "::error::이 PR은 AI가 다룰 수 없는 파일을 바꾸고 있습니다. 사람이 확인해 주세요."
      echo "$blocked"
      exit 4
    fi
  fi
fi

work_git() {
  GIT_CONFIG_GLOBAL=/dev/null git -C "$work" -c core.hooksPath=/dev/null -c user.name=base -c user.email=base@local "$@"
}
commit_all() {
  # 레포가 같은 이름의 폴더나 링크를 갖고 있을 수 있다
  rm -rf "$work/.ai-in" "$work/.ai-out" "$work/.ai-cache"
  work_git add -A -f
  work_git commit -q --allow-empty -m "$1"
}

# self-hosted runner는 이전 작업의 폴더를 지우지 않는다
rm -rf "${work:?}"
mkdir -p "$work"
work=$(cd "$work" && pwd)
work_git init -q -b work

if [ -n "$base" ]; then
  index=$(mktemp -d)
  GIT_INDEX_FILE="$index/index" git -C "$clean" read-tree "$merge_base"
  GIT_INDEX_FILE="$index/index" git -C "$clean" checkout-index -a --prefix="$work/"
  rm -rf "$index"
  commit_all base
  work_git tag base
  find "$work" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
fi

rsync -a --exclude=.git "$clean/" "$work/"

if [ "$mode" = restore ]; then
  restore=$(grep -iE "$PROTECTED_RE" <<<"$changed" || true)
  while IFS= read -r file; do
    [ -n "$file" ] || continue
    # PR이 상위 폴더를 링크로 바꿔 뒀으면 링크부터 지운다. 그대로 두면 <work> 밖에 쓰게 된다
    parent=$(dirname "$file")
    while [ "$parent" != . ]; do
      [ ! -L "$work/$parent" ] || rm "$work/$parent"
      parent=$(dirname "$parent")
    done
    rm -rf "${work:?}/$file"
    if work_git cat-file -e "base:$file" 2>/dev/null; then
      work_git checkout -q base -- ":(literal)$file"
    fi
    echo "AI에게는 기준 브랜치의 내용으로 보여 줌: $file"
  done <<<"$restore"
fi

if [ -n "$base" ]; then commit_all "pull request"; else commit_all base; fi
printf '.ai-in/\n.ai-out/\n.ai-cache/\n' >> "$work/.git/info/exclude"
mkdir -p "$work/.ai-in" "$work/.ai-out" "$work/.ai-cache"
