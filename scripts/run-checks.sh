#!/usr/bin/env bash
# 레포 설정의 checks를 AI와 별도의 sandbox에서 실행한다. Linux(WSL2 포함) 전용.
# 사용법: run-checks.sh <work> <레포 설정 파일>     종료 코드 3 = 이 PC에서는 지원하지 않음
#
# Gradle은 시작할 때 localhost 소켓이 필요한데 AI의 sandbox는 그것까지 막는다. 여기서는 네트워크를 따로 만들어
# (--unshare-net) 이 안의 localhost만 열고, 외부와 PC의 다른 localhost 서비스에는 닿지 못하게 한다.
# AI가 쓴 코드를 실행하므로 홈 폴더는 보이지 않고 <work>에만 쓸 수 있다.
set -euo pipefail
work=$(cd "$1" && pwd) config=$2
here=$(cd "$(dirname "$0")" && pwd)
if [ "$(uname -s)" != Linux ]; then
  echo "macOS에서는 같은 수준의 격리를 만들 수 없어 검사를 CI에 맡깁니다."
  exit 3
fi
checks=$(python3 "$here/repo_config.py" isolated_checks "$config")
toolchains=$(python3 "$here/repo_config.py" toolchains "$config")
repo_env=$(python3 "$here/repo_config.py" env "$config")

sandbox=(bwrap --unshare-all --die-with-parent --new-session --clearenv
  --ro-bind /usr /usr --ro-bind /etc /etc --proc /proc --dev /dev --tmpfs /tmp --tmpfs /run)
for path in /bin /sbin /lib /lib64; do
  if [ -L "$path" ]; then sandbox+=(--symlink "$(readlink "$path")" "$path")
  elif [ -d "$path" ]; then sandbox+=(--ro-bind "$path" "$path"); fi
done
sandbox+=(--dir /tmp/home --bind "$work" "$work" --chdir "$work")
# 레포 설정과 hook은 읽기만 가능하다
for path in .git .github .claude .codex .agents; do
  [ ! -e "$work/$path" ] || sandbox+=(--ro-bind "$work/$path" "$work/$path")
done
sandbox+=(--setenv HOME /tmp/home --setenv PATH /usr/local/bin:/usr/bin:/bin --setenv LANG C.UTF-8 --setenv CI 1
  --setenv GRADLE_USER_HOME "$work/.ai-cache/gradle")
if grep -qx java <<<"$toolchains"; then
  [ -n "${JAVA_HOME:-}" ] || { echo "::error::Java 레포입니다. runner .env에 JAVA_HOME을 넣어 주세요."; exit 1; }
  sandbox+=(--ro-bind "$JAVA_HOME" "$JAVA_HOME" --setenv JAVA_HOME "$JAVA_HOME")
fi
while IFS= read -r pair; do
  [ -z "$pair" ] || sandbox+=(--setenv "${pair%%=*}" "${pair#*=}")
done <<<"$repo_env"

while IFS= read -r command; do
  [ -n "$command" ] || continue
  echo "+ $command"
  "${sandbox[@]}" bash -c "$command" </dev/null
done <<<"$checks"
