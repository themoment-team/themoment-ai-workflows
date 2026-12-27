#!/usr/bin/env bash
# 이 PC에서 고른 AI(runner .env의 AI_AGENT, 기본 claude)를 OS sandbox 안에서 실행한다.
# 사용법: run-agent.sh <work> <프롬프트 파일> <edit|review> <레포 설정 파일>
#
#   - <work> 밖은 읽지 못한다: gh·codex·claude 로그인 파일, 키체인, runner 인증 정보
#   - AI가 실행하는 명령에는 네트워크가 없고, <work> 밖과 .git·.github·에이전트 설정에는 쓰지 못한다
#   - env -i로 최소한의 환경 변수만 넘긴다. 토큰은 하나도 넘어가지 않는다
#   - sandbox를 켤 수 없으면 실행하지 않는다
set -euo pipefail
workdir=$(cd "$1" && pwd) prompt=$(cat "$2") mode=$3 config=$4
here=$(cd "$(dirname "$0")" && pwd) root=$(cd "$(dirname "$0")/.." && pwd)
guide="$root/team-guide.md"
case "$mode" in edit | review) ;; *) echo "::error::모르는 모드: $mode"; exit 1 ;; esac

clean_env=(env -i HOME="$HOME" USER="${USER:-$(id -un)}" LOGNAME="${USER:-$(id -un)}" PATH="$PATH"
  LANG="${LANG:-C.UTF-8}" TMPDIR="${TMPDIR:-/tmp}" TERM=dumb CI=1 GIT_CONFIG_GLOBAL=/dev/null
  npm_config_cache="$workdir/.ai-cache/npm" npm_config_update_notifier=false
  GRADLE_USER_HOME="$workdir/.ai-cache/gradle")
toolchains=$(python3 "$here/repo_config.py" toolchains "$config")
repo_env=$(python3 "$here/repo_config.py" env "$config")
if grep -qx java <<<"$toolchains"; then
  [ -n "${JAVA_HOME:-}" ] || { echo "::error::Java 레포입니다. runner .env에 JAVA_HOME을 넣어 주세요."; exit 1; }
  clean_env+=(JAVA_HOME="$JAVA_HOME")
fi
while IFS= read -r pair; do
  [ -z "$pair" ] || clean_env+=("$pair")
done <<<"$repo_env"

agent=${AI_AGENT:-claude}
echo "agent=$agent mode=$mode env=$("${clean_env[@]}" env | cut -d= -f1 | sort | tr '\n' ' ')"
cd "$workdir"
mkdir -p .ai-cache/home

# sandbox 안에서 읽을 수 있게 할 프로그램 폴더를 Codex 설정 형식으로 출력한다
readable_paths() {
  local path
  { program_dirs codex ../../..; program_dirs node ..; printf '%s\n' /opt/homebrew /usr/local "${JAVA_HOME:-}"; } |
    while IFS= read -r path; do
      [ -d "$path" ] || continue
      path=$(cd "$path" && pwd -P)
      # /usr/bin/node처럼 짧은 경로에서는 위의 ../..가 디스크 전체나 홈 폴더가 된다
      case "$HOME/" in "${path%/}/"*) continue ;; esac
      case "$(pwd -P)/" in "${path%/}/"*) continue ;; esac
      echo "\"$path\" = \"read\""
    done | awk '!seen[$0]++'
}
# <프로그램>이 있는 폴더와, 실제 파일 위치에서 <상대 경로>만큼 올라간 설치 폴더. 프로그램이 없으면 출력하지 않는다
program_dirs() {
  local found
  found=$(command -v "$1") || return 0
  dirname "$found"
  echo "$(dirname "$(readlink -f "$found")")/$2"
}

case "$agent" in
  claude)
    if [ "$mode" = edit ]; then
      allowed="Bash,Read,Edit,Write,Glob,Grep,Skill" denied="WebFetch,WebSearch"
    else
      allowed="Read,Glob,Grep,Write,Skill" denied="Bash,WebFetch,WebSearch"
    fi
    "${clean_env[@]}" claude -p "$prompt" --setting-sources project \
      --settings "$root/config/claude-sandbox.json" --append-system-prompt-file "$guide" \
      --allowedTools "$allowed" --disallowedTools "$denied" --max-turns 60 </dev/null
    ;;
  codex)
    # CODEX_HOME을 나눠 개인 AGENTS.md, 설정, MCP 서버를 빼고 로그인만 함께 쓴다.
    # -s/--sandbox를 넘기면 아래 권한 설정이 무시되므로 쓰지 않는다.
    codex_home="$HOME/.codex-ci"
    mkdir -p "$codex_home"
    ln -sf "$HOME/.codex/auth.json" "$codex_home/auth.json"
    cat > "$codex_home/config.toml" <<EOF
default_permissions = "ci"
[permissions.ci]
extends = ":workspace"
[permissions.ci.filesystem]
":root" = "deny"
":minimal" = "read"
$(readable_paths)
[permissions.ci.filesystem.":workspace_roots"]
"." = "write"
".github" = "read"
".claude" = "read"
[permissions.ci.network]
enabled = false
[shell_environment_policy.set]
# 도구가 실제 홈의 설정 파일을 읽으려다 막히면 실패한다(turbo의 Vercel 로그인 등). AI가 실행하는 명령에만 빈 홈을 준다
HOME = "$workdir/.ai-cache/home"
EOF
    "${clean_env[@]}" CODEX_HOME="$codex_home" codex exec --ephemeral --ignore-rules --disable apps \
      -c developer_instructions="$(cat "$guide")" "$prompt" </dev/null
    ;;
  *) echo "::error::모르는 AI_AGENT: $agent (claude 또는 codex)"; exit 1 ;;
esac
