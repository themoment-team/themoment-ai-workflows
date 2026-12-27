#!/usr/bin/env bash
# PC의 gh 로그인이 담당자인지 확인하고 커밋에 쓸 이메일을 GITHUB_OUTPUT에 쓴다.
# 사용법: check-login.sh <담당자>
set -euo pipefail
owner=$1
# gh api는 실패해도 응답 본문을 출력하므로 종료 코드를 본다
account=$(env -u GH_TOKEN -u GITHUB_TOKEN gh api user --jq '"\(.id) \(.login)"') || account=""
if [ -z "$owner" ] || [ "${account#* }" != "$owner" ]; then
  # 공개 로그라 PC에 로그인된 다른 계정 이름은 적지 않는다
  echo "::error::이 PC의 gh 로그인이 담당자($owner)가 아닙니다. 'gh auth status'로 확인하고 'gh auth login'이나 'gh auth switch'를 해 주세요."
  exit 1
fi
echo "email=${account%% *}+$owner@users.noreply.github.com" >> "$GITHUB_OUTPUT"
