#!/usr/bin/env bash
# 이 PC에 GitHub Actions runner를 설치하고 조직에 등록한다. 다시 실행하면 hook과 설정만 새로 맞춘다.
# 사용법: setup.sh [--agent claude|codex] [--dir <설치 폴더, 기본 ~/actions-runner>]
set -euo pipefail
umask 077
# 환경 변수의 토큰이 아니라 gh에 로그인한 계정을 쓴다
unset GH_TOKEN GITHUB_TOKEN
fail() { echo "오류: $1" >&2; exit 1; }
here=$(cd "$(dirname "$0")" && pwd)
version=2.339.1

dir="$HOME/actions-runner" agent=""
while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || fail "$1 뒤에 값이 필요합니다."
  case "$1" in
    --agent) agent=$2 ;;
    --dir) dir=$2 ;;
    *) fail "모르는 옵션: $1" ;;
  esac
  shift 2
done
case "$dir" in /*) ;; *) dir="$PWD/$dir" ;; esac

case "$(uname -s)" in
  Darwin) os=osx ;;
  Linux) os=linux ;;
  MINGW* | MSYS* | CYGWIN*) fail "Windows에서는 WSL2의 Ubuntu 안에서 실행해 주세요. 방법은 docs/runner-setup.md에 있습니다." ;;
  *) fail "지원하지 않는 운영체제입니다." ;;
esac
case "$(uname -m)" in
  arm64 | aarch64) arch=arm64 ;;
  x86_64) arch=x64 ;;
  *) fail "지원하지 않는 CPU입니다." ;;
esac
[ "$(id -u)" != 0 ] || fail "root나 sudo로 실행하지 마세요. 평소 쓰는 계정으로 실행해 주세요."

# https://github.com/actions/runner/releases/tag/v2.339.1 의 SHA-256 값. version을 바꾸면 함께 바꾼다
case "$os-$arch" in
  osx-arm64) sha256="7858ee3f0b31047857e4d2a5ab1858ac57dc585152033cc3c806434376826962" ;;
  osx-x64) sha256="f959dbe3ace5e5a606cddbdd3ea71f0fedaffcb9b65e1d1e12732a4282287c35" ;;
  linux-arm64) sha256="e281e58381a03c67a5f4387b0323ac57c879e24872a46e14570b1ef0690f49d0" ;;
  linux-x64) sha256="54f810059f43463d2caf9d57fec2fc04fab8f57fd207c6d77be57ff7f07ba11f" ;;
esac

env_value() { sed -n "s/^$1=//p" "$dir/.env" 2>/dev/null | tail -n 1 || true; }
set_env() {
  { grep -v "^$1=" "$dir/.env" 2>/dev/null || true; echo "$1=$2"; } > "$dir/.env.new"
  mv -f "$dir/.env.new" "$dir/.env"
}

[ -n "$agent" ] || agent=$(env_value AI_AGENT)
if [ -z "$agent" ]; then
  printf '사용할 AI를 입력하세요 (claude 또는 codex): ' >&2
  read -r agent || true
fi
case "$agent" in
  claude | codex) ;;
  *) fail "AI는 claude나 codex여야 합니다: '$agent'. --agent로 다시 골라 주세요." ;;
esac

# 없는 프로그램을 모아서 한 번에 알린다
missing="" install=""
for tool in curl git gh rsync; do
  command -v "$tool" >/dev/null || missing="$missing $tool"
done
if [ "$os" = linux ]; then
  command -v bwrap >/dev/null || missing="$missing bubblewrap"
  command -v socat >/dev/null || missing="$missing socat"
fi
[ -z "$missing" ] || install="brew install$missing"
# hook은 시스템 폴더의 python3만 쓴다. macOS의 python3는 명령줄 도구가 없으면 이름만 있고 실행되지 않는다
if ! env PATH=/usr/bin:/bin:/usr/sbin:/sbin python3 -c '' >/dev/null 2>&1; then
  [ "$os" = linux ] || install="xcode-select --install${install:+
  $install}"
  missing="$missing python3"
fi
[ "$os" = osx ] || [ -z "$missing" ] || install="sudo apt update && sudo apt install -y$missing"
if ! command -v "$agent" >/dev/null; then
  missing="$missing $agent"
  case "$agent" in
    claude) agent_install="curl -fsSL https://claude.ai/install.sh | bash" ;;
    codex) agent_install="npm install -g @openai/codex" ;;
  esac
  install="${install:+$install
  }$agent_install"
fi
[ -z "$missing" ] || fail "필요한 프로그램이 없습니다:$missing
아래 명령으로 설치한 뒤 다시 실행해 주세요.
  $install"

# gh api는 실패해도 응답 본문을 출력하므로 종료 코드를 본다
login=$(gh api user --jq .login 2>/dev/null) || login=""
[ -n "$login" ] || fail "gh 로그인을 확인할 수 없습니다. 'gh auth login'을 실행한 뒤 다시 실행해 주세요."

if ! bash "$here/agent-login.sh" "$agent"; then
  login_command="claude auth login"
  [ "$agent" != codex ] || login_command="codex login"
  fail "${agent}에 로그인되어 있지 않습니다. '$login_command'을 실행한 뒤 다시 실행해 주세요."
fi

registered=false
[ ! -e "$dir/.runner" ] || registered=true
if ! $registered; then
  [ -n "$sha256" ] || fail "runner $version ($os-$arch)의 SHA256이 runner/setup.sh에 없어 설치하지 않습니다. 코드 오너에게 알려 주세요."
  archive="$dir/actions-runner.tar.gz"
  if [ ! -e "$dir/config.sh" ] && [ ! -e "$archive" ] && [ -n "$(find "$dir" -mindepth 1 -maxdepth 1 ! -name .DS_Store 2>/dev/null)" ]; then
    fail "다른 파일이 있는 폴더에는 설치하지 않습니다: $dir"
  fi
  mkdir -p "$dir"
fi
dir=$(cd "$dir" && pwd -P)

if ! $registered; then
  archive="$dir/actions-runner.tar.gz"
  checksum_ok() {
    [ -f "$archive" ] && [ "$(/usr/bin/python3 -I -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$archive")" = "$sha256" ]
  }
  # 등록에 실패해 다시 실행한 경우에는 받아 둔 파일을 쓴다
  if ! checksum_ok; then
    echo "runner ${version}을 받습니다."
    curl -fL --proto '=https' -o "$archive" \
      "https://github.com/actions/runner/releases/download/v$version/actions-runner-$os-$arch-$version.tar.gz"
    checksum_ok || { rm -f "$archive"; fail "받은 파일의 SHA256이 달라 설치하지 않습니다."; }
  fi
  tar -xzf "$archive" -C "$dir"
fi

# 등록하면 작업을 받을 수 있게 되므로 hook과 설정을 반드시 먼저 넣는다.
# 레포의 파일은 브랜치를 바꾸면 달라지므로 복사본을 쓴다. 실행 중인 hook이 반만 쓰인 파일을 읽지 않게 mv로 바꾼다
mkdir -p "$dir/hook"
for name in allowed-owner job-started.sh; do
  cp "$here/$name" "$dir/hook/$name.new"
  chmod 500 "$dir/hook/$name.new"
  mv -f "$dir/hook/$name.new" "$dir/hook/$name"
done
set_env ACTIONS_RUNNER_HOOK_JOB_STARTED "$dir/hook/job-started.sh"
set_env AI_AGENT "$agent"
[ -z "${JAVA_HOME:-}" ] || set_env JAVA_HOME "$JAVA_HOME"

if $registered; then
  echo "이미 등록된 runner라 등록은 건너뛰고 hook과 설정만 새로 맞췄습니다. runner가 켜져 있으면 다시 시작해 주세요."
else
  # doctor.sh가 gh 로그인과 비교할 수 있게 등록한 라벨을 적어 둔다
  set_env AI_RUNNER_LABEL "$login"
  printf '조직 관리자에게 받은 등록 토큰을 붙여 넣으세요 (화면에 보이지 않습니다): ' >&2
  IFS= read -rs token || true
  echo >&2
  token=${token//[[:space:]]/}
  [ -n "$token" ] || fail "등록 토큰이 없습니다. 받은 뒤 다시 실행해 주세요."
  name="$login-$(hostname -s)"
  # --token 인자는 PC의 모든 사용자가 ps로 볼 수 있어서 config.sh가 읽는 환경 변수로 넘긴다.
  # 한계: 같은 계정의 프로그램은 config.sh가 도는 동안 환경 변수를 볼 수 있다
  (cd "$dir" && ACTIONS_RUNNER_INPUT_TOKEN="$token" ./config.sh --unattended \
    --url https://github.com/themoment-team --runnergroup ai-workflows \
    --name "${name:0:64}" --labels "$login" --work _work </dev/null) ||
    fail "등록하지 못했습니다. 토큰은 1시간이 지나면 쓸 수 없습니다. 새 토큰을 받아 다시 실행해 주세요."
  unset token
  rm -f "$archive"
fi

echo
bash "$here/doctor.sh" --dir "$dir" || fail "실패한 항목을 고친 뒤 확인해 주세요: bash \"$here/doctor.sh\" --dir \"$dir\""
echo
echo "준비됐습니다. 아래 명령으로 runner를 켜고, Ctrl+C로 끕니다."
echo "  cd \"$dir\" && env -u GH_TOKEN -u GITHUB_TOKEN ./run.sh"
