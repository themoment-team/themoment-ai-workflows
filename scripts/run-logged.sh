#!/usr/bin/env bash
# 명령의 출력을 이 PC의 파일로만 남긴다. Actions 로그는 공개되고, 출력에서 ::로 시작하는 줄은 runner가 명령으로 읽는다.
# 사용법: run-logged.sh <로그 파일> <명령...>
set -euo pipefail
log=$1
shift
code=0
"$@" > "$log" 2>&1 || code=$?
echo "종료 코드 $code. 전체 출력은 이 PC의 파일에 있습니다: $PWD/$log"
exit "$code"
