#!/usr/bin/env bash
# 내용이 PC 밖으로 나가기 직전의 검사. 로그인 정보로 보이는 문자열이 있으면 멈춘다.
#   guard-secrets.sh          현재 레포에 스테이징된 변경 중 추가된 줄
#   guard-secrets.sh <파일>   GitHub에 올릴 파일
set -euo pipefail
re='gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|"(access|refresh|id)_token"[[:space:]]*:[[:space:]]*"[^"]{20,}|eyJ[A-Za-z0-9_-]{15,}\.eyJ|-----BEGIN [A-Z ]*PRIVATE KEY-----'
if [ $# -gt 0 ]; then
  found=$(grep -cE -e "$re" "$1" || true)
else
  found=$(git diff --cached --no-ext-diff --no-textconv -U0 | grep -aE '^\+' | grep -acE -e "$re" || true)
fi
if [ "$found" -gt 0 ]; then
  echo "::error::로그인 정보로 보이는 문자열이 있어 GitHub로 보내지 않았습니다. (${1:-변경분})"
  exit 1
fi
