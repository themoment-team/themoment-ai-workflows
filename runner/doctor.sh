#!/usr/bin/env bash
# setup.sh로 설치한 runner를 점검한다. 설치된 파일은 읽기만 하고, 실패가 있으면 1로 끝난다.
# 사용법: doctor.sh [--dir <설치 폴더, 기본 ~/actions-runner>]
set -uo pipefail
unset GH_TOKEN GITHUB_TOKEN
here=$(cd "$(dirname "$0")" && pwd)
dir="$HOME/actions-runner"
if [ $# -gt 0 ]; then
  if [ $# -ne 2 ] || [ "$1" != --dir ]; then echo "사용법: doctor.sh [--dir <설치 폴더>]" >&2; exit 1; fi
  dir=$2
fi
dir=$(cd "$dir" 2>/dev/null && pwd -P) || { echo "실패  설치 폴더가 없음 → runner/setup.sh를 실행하세요."; exit 1; }

failed=0
pass() { echo "통과  $1"; }
bad() { echo "실패  $1 → $2"; failed=1; }
env_value() { sed -n "s/^$1=//p" "$dir/.env" 2>/dev/null | tail -n 1; }
agent=$(env_value AI_AGENT) label=$(env_value AI_RUNNER_LABEL)

# 프로그램과 버전
tools="git gh rsync python3"
case "$agent" in claude | codex) tools="$tools $agent" ;; esac
[ "$(uname -s)" != Linux ] || tools="$tools bwrap socat"
for tool in $tools; do
  if ! command -v "$tool" >/dev/null; then
    bad "$tool 없음" "runner/setup.sh를 다시 실행하면 설치 명령을 알려 줍니다."
    continue
  fi
  option=--version
  [ "$tool" != socat ] || option=-V
  found=$("$tool" "$option" 2>/dev/null </dev/null | grep -m 1 '[0-9]')
  if [ -n "$found" ]; then pass "$found"; else bad "$tool 실행 안 됨" "다시 설치하세요."; fi
done
if [ "$(uname -s)" = Linux ] && command -v bwrap >/dev/null; then
  if bwrap --unshare-all --ro-bind / / true 2>/dev/null; then
    pass "bwrap으로 sandbox를 만들 수 있음"
  else
    bad "bwrap으로 sandbox를 만들 수 없음" "docs/runner-setup.md의 '자주 막히는 곳'을 보세요."
  fi
fi

# 등록과 로그인
if [ -e "$dir/.runner" ]; then pass "runner가 등록됨"; else bad "runner가 등록되지 않음" "runner/setup.sh를 실행하세요."; fi
login=$(gh api user --jq .login 2>/dev/null </dev/null) || login=""
if [ -z "$login" ]; then
  bad "gh 로그인을 확인할 수 없음" "네트워크를 확인하고 'gh auth login'을 실행하세요."
elif [ -z "$label" ]; then
  bad "등록한 라벨이 기록되지 않음" "GitHub의 runner 라벨을 확인해 $dir/.env에 AI_RUNNER_LABEL=<라벨>을 적으세요."
elif [ "$login" != "$label" ]; then
  bad "gh 로그인($login)과 runner 라벨($label)이 다름" "'gh auth switch'로 $label 계정을 고르거나 runner를 지우고 다시 등록하세요."
else
  pass "gh 로그인과 runner 라벨이 같음 ($login)"
fi

# run-agent.sh처럼 환경 변수의 API key와 토큰 없이도 로그인되는지 본다. 출력에는 계정 정보가 있어 버린다
as_agent() {
  env -i HOME="$HOME" USER="${USER:-$(id -un)}" LOGNAME="${USER:-$(id -un)}" PATH="$PATH" "$@" >/dev/null 2>&1 </dev/null
}
case "$agent" in
  claude)
    pass "AI_AGENT=claude"
    if as_agent claude auth status; then pass "claude 로그인"; else bad "claude 로그인 안 됨" "'claude auth login'을 실행하세요."; fi
    ;;
  codex)
    pass "AI_AGENT=codex"
    # run-agent.sh는 이 파일로 로그인을 넘긴다
    if [ -f "$HOME/.codex/auth.json" ] && as_agent codex login status; then
      pass "codex 로그인"
    else
      bad "codex 로그인 안 됨" "'codex login'을 실행하세요."
    fi
    ;;
  *) bad "AI_AGENT 값이 잘못됨: '$agent'" "runner/setup.sh --agent <claude 또는 codex>를 실행하세요." ;;
esac

# hook
hook="$dir/hook/job-started.sh"
if [ "$(env_value ACTIONS_RUNNER_HOOK_JOB_STARTED)" = "$hook" ]; then
  pass "hook이 .env에 설정됨"
else
  bad "hook이 .env에 설정되지 않음" "runner를 끄고 runner/setup.sh를 다시 실행하세요."
fi
same() { [ -f "$dir/hook/$1" ] && [ "$(cat "$dir/hook/$1")" = "$(cat "$here/$1")" ]; }
if same job-started.sh && same allowed-owner; then
  pass "hook이 이 레포의 파일과 같음"
  event=$(mktemp) || exit 1
  trap 'rm -f "$event"' EXIT
  echo '{"repository": {"default_branch": "main"}}' > "$event"
  repo="$(cat "$here/allowed-owner")/doctor"
  run_hook() {
    env -i PATH="$PATH" GITHUB_EVENT_PATH="$event" GITHUB_REPOSITORY="$repo" GITHUB_EVENT_NAME=issues \
      GITHUB_REF="refs/heads/$1" GITHUB_WORKFLOW_REF="$repo/.github/workflows/ai.yml@refs/heads/$1" \
      bash -e "$hook" >/dev/null 2>&1
  }
  if run_hook main; then pass "hook이 정상 작업을 통과시킴"; else bad "hook이 정상 작업을 거부함" "/usr/bin/python3가 실행되는지 확인하세요."; fi
  if run_hook other; then bad "hook이 다른 브랜치의 작업을 통과시킴" "runner를 끄고 코드 오너에게 알려 주세요."; else pass "hook이 다른 브랜치의 작업을 거부함"; fi
else
  # 내용이 다른 hook은 믿을 수 없으므로 실행해 보지 않는다
  bad "hook이 없거나 이 레포의 파일과 다름" "이 레포를 최신 main으로 맞추고 runner/setup.sh를 다시 실행하세요."
fi

exit "$failed"
