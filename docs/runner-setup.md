# 내 PC에 runner 설치하기

이슈를 구현하는 AI가 내 PC에서, 내 GitHub 계정과 AI 구독으로 실행되게 한다. 맥과 Windows(WSL2의 Ubuntu)를 지원한다.

## 준비

1. **Windows만**: PowerShell에서 `wsl --install -d Ubuntu`를 실행하고 다시 시작한다. 이후 명령은 모두 Ubuntu 터미널에서, `/mnt/c`가 아닌 홈 폴더에서 실행한다.
2. `gh auth login`으로 GitHub에 로그인한다.
3. 쓸 AI에 로그인한다. Claude Code는 `claude auth login`, Codex는 `codex login`.
4. 조직 관리자에게 등록 토큰을 받는다. 1시간 동안만 쓸 수 있으니 설치하기 직전에 받는다.

프로그램이 없으면 `setup.sh`가 설치 명령을 알려 준다. 스스로 설치하지는 않는다.

### 관리자가 토큰을 만드는 명령

```bash
gh auth refresh -h github.com -s admin:org   # 권한이 없을 때 한 번만
gh api -X POST orgs/themoment-team/actions/runners/registration-token --jq .token
```

토큰은 공개 채널이 아니라 개인 메시지로 보낸다.

## 설치

```bash
git clone https://github.com/themoment-team/themoment-ai-workflows.git
bash themoment-ai-workflows/runner/setup.sh
```

- AI를 미리 고르려면 `--agent claude`나 `--agent codex`, 설치 폴더를 바꾸려면 `--dir <폴더>`를 붙인다. 기본 폴더는 `~/actions-runner`다. `--dir`을 썼으면 이 문서의 `~/actions-runner`를 그 폴더로 바꿔 읽는다.
- 설치 폴더의 경로에는 공백이 없는 것이 좋다. 공백이 있는 경로에서 실제 runner의 작업은 확인하지 않았다.
- Java 레포를 맡는다면 `JAVA_HOME`이 설정된 터미널에서 실행한다.
- runner 라벨은 `gh`에 로그인한 아이디로 정해진다.

AI나 Java를 바꾸거나 이 레포의 `runner/`가 바뀌면, `git pull`로 최신 `main`을 받고 `setup.sh`를 다시 실행한 뒤 runner를 다시 시작한다. 이때는 토큰이 필요 없다.

## 켜고 끄기

```bash
cd ~/actions-runner && env -u GH_TOKEN -u GITHUB_TOKEN ./run.sh
```

터미널을 열어 둔 동안만 작업을 받는다. 끄려면 `Ctrl+C`를 누른다. 실행 중인 작업이 있으면 그 작업은 취소된다.
PC가 잠들면 작업이 끊기므로 맥에서는 명령의 `./run.sh`를 `caffeinate -i ./run.sh`로 바꿔도 된다.

### 자동으로 켜기 (선택)

로그인하거나 부팅할 때 자동으로 켜고 싶을 때만 설치한다. 켜져 있는 동안 언제든 작업을 받는다는 점을 알고 쓴다.

```bash
cd ~/actions-runner
# 맥
./svc.sh install && ./svc.sh start
# Ubuntu/WSL2 (systemd 필요)
sudo ./svc.sh install "$USER" && sudo ./svc.sh start
```

끄려면 같은 방식으로 `./svc.sh stop`, 서비스를 없애려면 `./svc.sh uninstall`을 실행한다(Ubuntu는 `sudo`).
서비스는 등록할 때의 `PATH`를 쓴다. 나중에 설치한 프로그램을 찾지 못하면 runner 폴더에서 `./env.sh`를 실행하고 서비스를 다시 시작한다.

## 점검

```bash
bash themoment-ai-workflows/runner/doctor.sh
```

설치된 파일은 바꾸지 않으므로 언제든 실행해도 된다. 설치할 때 `--dir`을 썼으면 같은 값을 붙인다.

## 완전히 지우기

1. runner를 끈다. 서비스를 설치했으면 `stop`과 `uninstall`을 한다.
2. 등록을 지운다. 관리자에게 제거 토큰을 받아 물어볼 때 붙여 넣는다.

   ```bash
   cd ~/actions-runner && ./config.sh remove
   ```

   관리자가 토큰을 만드는 명령: `gh api -X POST orgs/themoment-team/actions/runners/remove-token --jq .token`
   토큰을 받기 어려우면 관리자에게 조직 설정의 runner 목록에서 지워 달라고 해도 된다.
3. 폴더를 지운다. 작업 로그도 함께 지워진다.

   ```bash
   rm -rf ~/actions-runner
   rm -rf ~/.codex-ci   # Codex를 썼을 때만. 원래 로그인(~/.codex)은 그대로다
   ```

4. 내려받은 `themoment-ai-workflows` 폴더를 지운다.

## 자주 막히는 곳

| 증상 | 해결 |
|---|---|
| SHA256이 없어 설치하지 않는다고 나옴 | 코드 오너가 [릴리스 페이지](https://github.com/actions/runner/releases)에서 `runner/setup.sh`의 `version`과 같은 버전의 값을 채워야 한다 |
| 등록하지 못함 | 토큰이 만료됐으면 새로 받는다. 같은 이름의 runner가 이미 있다고 나오면 관리자가 조직 설정의 runner 목록에서 지운다 |
| 등록할 때 Dotnet Core 관련 파일이 없다고 나옴 (Ubuntu) | `cd ~/actions-runner && sudo ./bin/installdependencies.sh` |
| gh 로그인과 runner 라벨이 다름 | `gh auth switch`로 계정을 바꾼다. 계정 자체를 바꾸려면 `./config.sh remove`로 등록을 지우고 `setup.sh`를 다시 실행한다 |
| 오래 꺼 두었더니 등록이 없다고 나옴 | GitHub은 오래 연결되지 않은 runner를 지운다. `./config.sh remove --local` 뒤에 새 토큰으로 `setup.sh`를 다시 실행한다 |
| 이슈에 `ai-ready`를 붙여도 시작하지 않음 | runner가 켜져 있는지, 이슈 담당자가 나인지, 레포가 [runner 그룹](org-setup.md)에 있는지 확인한다 |
| "이 PC에서 허용하지 않는 작업" | 정상적인 거부다. 기본 브랜치의 `ai.yml`이 시작한 작업만 받는다 |
| bwrap으로 sandbox를 만들 수 없음 | 아래 참고 |

Ubuntu 24.04부터는 AppArmor가 bwrap을 막을 수 있다. bwrap에만 허용한다.

```bash
sudo tee /etc/apparmor.d/bwrap >/dev/null <<'EOF'
abi <abi/4.0>,
include <tunables/global>

profile bwrap /usr/bin/bwrap flags=(unconfined) {
  userns,
  include if exists <local/bwrap>
}
EOF
sudo systemctl reload apparmor
```

WSL에서 계속 실패하면 PowerShell에서 `wsl -l -v`로 버전이 2인지 확인한다. 1이면 `wsl --set-version Ubuntu 2`를 실행한다.
