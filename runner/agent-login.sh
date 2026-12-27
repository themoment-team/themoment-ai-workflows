#!/usr/bin/env bash
# 고른 AI에 로그인되어 있는지 본다. setup.sh와 doctor.sh가 함께 쓴다.
# 사용법: agent-login.sh <claude|codex>     종료 코드 0 = 로그인됨
set -uo pipefail
# run-agent.sh처럼 환경 변수의 API key와 토큰 없이도 로그인되는지 본다. 출력에는 계정 정보가 있어 버린다
as_agent() {
  env -i HOME="$HOME" USER="${USER:-$(id -un)}" LOGNAME="${USER:-$(id -un)}" PATH="$PATH" "$@" >/dev/null 2>&1 </dev/null
}
case "$1" in
  claude) as_agent claude auth status ;;
  # run-agent.sh는 이 파일로 로그인을 넘긴다
  codex) [ -f "$HOME/.codex/auth.json" ] && as_agent codex login status ;;
  *) exit 1 ;;
esac
