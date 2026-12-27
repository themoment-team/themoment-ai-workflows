#!/usr/bin/env bash
# AI의 결과를 <work>에서 신뢰하는 checkout <clean>으로 옮기고 스테이징한다.
# sandbox 밖에서 돌기 때문에 <work>의 어떤 것도 실행하지 않는다(hook, 테스트, 설치 모두).
# 사용법: apply-ai-changes.sh <work> <clean>
# 종료 코드: 1 = 허용하지 않는 변경, 4 = 의존성 변경(needs-human으로 넘김)
set -euo pipefail
work=$1 clean=$(cd "$2" && pwd)
# shellcheck source=scripts/protected-paths.sh
. "$(dirname "$0")/protected-paths.sh"

# 거부하거나 실패하면 <clean>을 원래대로 되돌린다. 이후 단계가 AI의 변경을 커밋하지 못하게 한다
restore_on_failure() {
  local code=$?
  [ "$code" = 0 ] || {
    git -C "$clean" -c core.hooksPath=/dev/null reset -q --hard
    git -C "$clean" clean -ffdxq
  }
  exit "$code"
}
trap restore_on_failure EXIT

rsync -a --delete --no-specials --no-devices \
  --exclude=.git --exclude=/.ai-in --exclude=/.ai-out --exclude=/.ai-cache --exclude=node_modules --exclude=.venv \
  "$work/" "$clean/"
cd "$clean"
git -c core.hooksPath=/dev/null add -A
changed=$(git -c core.quotePath=false diff --cached --no-renames --name-only)

fail=0
report() { echo "::error::$1"; echo "$2"; fail=1; }
protected=$(grep -iE "$PROTECTED_RE" <<<"$changed" || true)
[ -z "$protected" ] || report "AI가 보호 경로를 바꿨습니다." "$protected"
# 120000 = 심볼릭 링크(로그인 파일을 가리킬 수 있음), 160000 = 다른 레포를 가리키는 서브모듈
links=$(git -c core.quotePath=false diff --cached --no-renames --raw | awk -F'\t' '{split($1, m, " "); if (m[2] == "120000" || m[2] == "160000") print $2}')
[ -z "$links" ] || report "AI가 링크나 서브모듈을 추가했습니다." "$links"
[ "$fail" = 0 ] || exit 1

dependencies=$(grep -iE "$DEPENDENCY_RE" <<<"$changed" || true)
if [ -n "$dependencies" ]; then
  echo "::error::의존성이나 빌드 설정 변경은 사람이 해야 합니다."
  echo "$dependencies"
  exit 4
fi
