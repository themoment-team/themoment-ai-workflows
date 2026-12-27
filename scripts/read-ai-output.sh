#!/usr/bin/env bash
# AI가 <work>/.ai-out에 쓴 파일 하나를 출력한다. 이 내용은 GitHub에 올라간다.
# 이 스크립트는 sandbox 밖에서 돈다. 링크를 따라가면 AI가 읽지 못하는 로그인 파일을 대신 올려 주게 된다
# (예: .ai-out/summary.md -> ~/.codex/auth.json). 그래서 일반 파일만 받는다.
# 사용법: read-ai-output.sh <work> <이름>     종료 코드 3 = 파일이 없음
set -euo pipefail
name=$2 dir="$1/.ai-out" file="$1/.ai-out/$2"
die() { echo "::error::AI 출력 $name: $1" >&2; exit 1; }

case "$name" in "" | */* | . | ..) die "파일 이름만 받습니다" ;; esac
[ -L "$dir" ] && die ".ai-out이 링크입니다"
[ -L "$file" ] && die "링크는 허용하지 않습니다"
[ -e "$file" ] || exit 3
[ -f "$file" ] || die "일반 파일이 아닙니다"
[ -n "$(find "$file" -prune -links 1)" ] || die "하드링크는 허용하지 않습니다"
[ "$(wc -c < "$file")" -le 200000 ] || die "200KB를 넘습니다"
bash "$(dirname "$0")/guard-secrets.sh" "$file" >&2
cat "$file"
