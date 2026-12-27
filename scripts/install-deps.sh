#!/usr/bin/env bash
# AI 단계에는 네트워크가 없으므로 의존성을 미리 <work>에 설치한다. sandbox 밖에서 돌고, 설치 명령은 레포의
# 코드를 실행할 수 있다(Gradle 플러그인, 테스트 등). 그래서 PR 작업이면 기준 브랜치의 코드로 설치한 뒤 PR의 코드로 바꾼다.
# 사용법: install-deps.sh <work> <레포 설정 파일>
set -euo pipefail
work=$(cd "$1" && pwd) config=$2
here=$(cd "$(dirname "$0")" && pwd)
clean_env=(env -i HOME="$HOME" USER="${USER:-$(id -un)}" PATH="$PATH" LANG="${LANG:-C.UTF-8}" TMPDIR="${TMPDIR:-/tmp}" CI=1
  # 기본값인 하드링크로 설치하면 AI가 <work>의 파일을 고칠 때 PC 공용 저장소의 같은 파일이 바뀐다
  npm_config_package_import_method=copy UV_LINK_MODE=copy
  # uv가 내려받는 Python의 기본 위치는 홈 폴더라서 AI의 sandbox에서 실행되지 않는다
  UV_PYTHON_INSTALL_DIR="$work/.ai-cache/uv-python"
  GRADLE_USER_HOME="$work/.ai-cache/gradle")
[ -z "${JAVA_HOME:-}" ] || clean_env+=(JAVA_HOME="$JAVA_HOME")

work_git() { GIT_CONFIG_GLOBAL=/dev/null git -C "$work" -c core.hooksPath=/dev/null "$@"; }
pull_request=false
if work_git rev-parse -q --verify refs/tags/base >/dev/null; then
  pull_request=true
  work_git checkout -qf refs/tags/base
fi

commands=$(python3 "$here/repo_config.py" setup "$config")
while IFS= read -r command; do
  [ -n "$command" ] || continue
  echo "+ $command"
  (cd "$work" && "${clean_env[@]}" bash -c "$command" </dev/null)
done <<<"$commands"
[ "$pull_request" = false ] || work_git checkout -qf work

linked=$(find "$work" -type f -links +1 -print | sed -n 1,5p)
if [ -n "$linked" ]; then
  echo "::error::다른 위치와 공유되는 파일(하드링크)이 있어 AI에게 줄 수 없습니다."
  echo "$linked"
  exit 1
fi
