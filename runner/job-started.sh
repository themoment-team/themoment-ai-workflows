#!/bin/bash
# 팀원 PC에서 모든 작업이 시작되기 전에 실행된다(runner .env의 ACTIONS_RUNNER_HOOK_JOB_STARTED=<이 파일 경로>).
# 0이 아닌 값으로 끝나면 GitHub이 첫 step 전에 작업을 실패시킨다.
#
# fork PR이나 다른 브랜치는 워크플로우 파일을 고칠 수 있어서 ai.yml의 if 조건만으로는 막을 수 없다.
# 이 검사는 PC에 있으므로 워크플로우가 바꾸지 못한다.
#
# 허용: allowed-owner 소유 레포의 기본 브랜치에 있는 ai.yml이,
#       항상 기본 브랜치의 워크플로우 파일을 쓰는 이벤트(issues, workflow_dispatch)로 시작한 작업.
set -u
PATH=/usr/bin:/bin:/usr/sbin:/sbin
deny() { echo "::error::이 PC에서 허용하지 않는 작업이라 실행하지 않습니다: $1"; exit 1; }

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || deny "hook 위치를 알 수 없음"
owner=$(tr -d '[:space:]' < "$here/allowed-owner" 2>/dev/null)
[ -n "$owner" ] || deny "allowed-owner 파일이 없음"

[ -f "${GITHUB_EVENT_PATH:-}" ] || deny "이벤트 정보가 없음"
# 워크플로우가 정한 값이 아니라 GitHub이 쓴 이벤트 정보에서 기본 브랜치를 읽는다
default=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["repository"]["default_branch"])' "$GITHUB_EVENT_PATH" 2>/dev/null)
[ -n "$default" ] || deny "기본 브랜치를 알 수 없음"

case "${GITHUB_REPOSITORY:-}" in "$owner"/*) ;; *) deny "레포 ${GITHUB_REPOSITORY:-없음}" ;; esac
case "${GITHUB_EVENT_NAME:-}" in issues | workflow_dispatch) ;; *) deny "이벤트 ${GITHUB_EVENT_NAME:-없음}" ;; esac
[ "${GITHUB_REF:-}" = "refs/heads/$default" ] || deny "브랜치 ${GITHUB_REF:-없음}"
[ "${GITHUB_WORKFLOW_REF:-}" = "$GITHUB_REPOSITORY/.github/workflows/ai.yml@refs/heads/$default" ] ||
  deny "워크플로우 ${GITHUB_WORKFLOW_REF:-없음}"
echo "허용된 작업: $GITHUB_WORKFLOW_REF ($GITHUB_EVENT_NAME)"
