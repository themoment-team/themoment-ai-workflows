#!/usr/bin/env bash
# AI 단계에는 네트워크가 없으므로 의존성을 미리 <work>에 설치한다. sandbox 밖에서 돌기 때문에
# 기준 브랜치의 의존성 파일로만 실행한다. PR 작업은 prepare-work.sh refuse가 먼저 확인한다.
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

commands=$(python3 "$here/repo_config.py" setup "$config")
while IFS= read -r command; do
  [ -n "$command" ] || continue
  echo "+ $command"
  (cd "$work" && "${clean_env[@]}" bash -c "$command" </dev/null)
done <<<"$commands"

linked=$(find "$work" -type f -links +1 -print | sed -n 1,5p)
if [ -n "$linked" ]; then
  echo "::error::다른 위치와 공유되는 파일(하드링크)이 있어 AI에게 줄 수 없습니다."
  echo "$linked"
  exit 1
fi
