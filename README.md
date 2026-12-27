# themoment-ai-workflows

더모먼트 팀의 이슈 → 구현 → PR → 리뷰 → 반영 자동화 규칙을 모아 둔 레포입니다.
각자 PC의 GitHub Actions runner에서 본인이 구독하는 Claude Code나 Codex로 실행합니다. AI API key는 쓰지 않습니다.

> 개발 중입니다. 아직 어느 서비스 레포에도 적용되지 않았습니다.

## 폴더

| 위치 | 내용 |
|---|---|
| `team-guide.md` | runner의 AI가 모든 작업에서 따르는 팀 공통 지침 |
| `runner/` | 팀원 PC의 runner에 설치하는 파일 |
| `scripts/` | 워크플로우가 쓰는 스크립트. 셸은 파일 이동과 AI 실행, Python은 판단 로직 |
| `config/` | Claude Code sandbox 설정, Discord 사용자 ID |
| `prompts/` | AI에게 주는 작업 지시 |
| `.github/workflows/implement.yml` | `ai-ready` 이슈를 구현하고 PR을 여는 reusable workflow |
| `templates/` | 서비스 레포에 두는 파일. `ai.yml`은 서비스 레포의 `.github/workflows/ai.yml`이 된다 |
| `examples/` | 서비스 레포 설정 예시 |
| `docs/` | [sandbox에서 되는 검사와 안 되는 검사](docs/sandbox-limits.md) |
| `tests/` | 단위 테스트 |

## 이슈를 구현시키기

1. 이슈에 담당자를 한 명만 지정하고 `ai-ready` 라벨을 붙입니다. 작성자와 담당자 모두 레포 쓰기 권한이 있어야 합니다.
2. 담당자 PC의 runner가 구현하고, 담당자의 `gh` 로그인으로 PR을 엽니다. runner의 라벨과 `gh` 로그인이 담당자의 GitHub 아이디와 같아야 합니다.
3. AI가 정할 수 없는 일이 있으면 이슈에 질문을 남기고 `needs-human` 라벨을 붙입니다. 이슈 본문에 답을 적고 `ai-ready`를 다시 붙이면 새로 시작합니다. 코멘트는 AI에게 전달되지 않습니다.
4. 거부되거나 실패하면 이유나 실행 기록이 이슈에 남습니다. 해결한 뒤 `ai-ready`를 뗐다가 다시 붙입니다.

공개 로그에는 AI의 출력을 남기지 않습니다. 담당자 PC의 runner 작업 폴더에 있는 `ai-log.txt`와 `checks-log.txt`에서 볼 수 있고, 다음 작업이 시작되면 지워집니다.

## PC에서 실행되는 작업 제한

이 레포를 쓰는 서비스 레포는 공개되어 있어서 외부인도 PR을 보낼 수 있습니다.
`runner/job-started.sh`는 작업이 시작되기 전에 PC에서 실행되어, 기본 브랜치의 `ai.yml`이 시작한 작업만 통과시킵니다.

runner의 `.env`에 아래 줄을 넣고 runner를 다시 시작하면 적용됩니다. 같은 폴더의 `allowed-owner`도 필요합니다.

```
ACTIONS_RUNNER_HOOK_JOB_STARTED=<이 레포 경로>/runner/job-started.sh
```

## AI를 실행하는 방법

AI가 이슈나 리뷰 글에 속더라도 PC의 로그인 정보가 새지 않고, AI가 쓴 코드가 PC에서 실행되지 않게 하는 구조입니다.

| 폴더 | 누가 쓰나 | 내용 |
|---|---|---|
| `clean/` | 스크립트 | 원본 checkout. 커밋과 push는 여기서만 한다 |
| `work/` | AI (sandbox 안) | 원본 `.git`이 없는 복사본. `.ai-in/`으로 입력을 받고 `.ai-out/`에 결과를 쓴다 |

1. `prepare-work.sh`가 `clean/`에서 `work/`를 만든다. PR에 든 에이전트 설정은 기준 브랜치의 것으로 되돌리거나 거부한다.
2. `install-deps.sh`가 의존성을 미리 설치한다. AI 단계에는 네트워크가 없다. PR 작업이면 기준 브랜치의 코드로 설치해서 PR의 코드가 sandbox 밖에서 실행되지 않는다.
3. `run-agent.sh`가 Claude Code나 Codex를 sandbox 안에서 실행한다. 토큰은 넘기지 않는다.
4. Gradle처럼 AI의 sandbox에서 돌지 않는 검사는 `run-checks.sh`가 별도 sandbox에서 돌린다(Linux, WSL2만).
5. `apply-ai-changes.sh`가 변경만 `clean/`으로 옮긴다. CI, 에이전트 설정, 링크, 의존성 변경은 거부하고 `clean/`을 원래대로 되돌린다.
6. `guard-secrets.sh`와 `read-ai-output.sh`가 GitHub에 올리기 직전에 비밀값과 링크를 검사한다.
7. `publish_result.py`가 커밋하고 PR을 열거나, 사람이 정해야 하는 일을 이슈에 넘긴다.

시범 운영까지 서비스 레포는 이 레포의 `main`을 그대로 씁니다. `main`에 머지한 변경은 바로 팀원 PC에서 실행되므로 스크립트와 워크플로우는 PR로만 바꿉니다. 시범 운영이 끝나면 태그로 고정합니다.

## 서비스 레포 설정

각 레포의 기본 브랜치에 `.github/ai-workflows.json`을 둡니다. 모든 항목은 생략할 수 있습니다.

| 항목 | 뜻 |
|---|---|
| `base_branch` | 자동화 PR의 대상 브랜치. 기본값 `develop` |
| `setup` | AI 단계 전에 의존성을 설치하는 명령. 네트워크가 되는 sandbox 밖에서 실행된다 |
| `checks` | AI가 자기 sandbox 안에서 돌려 볼 검사 명령 |
| `isolated_checks` | AI의 sandbox에서 돌지 않아 `run-checks.sh`가 돌릴 검사 명령. `/usr`에 설치된 도구와 `JAVA_HOME`만 쓸 수 있다 |
| `env` | 검사에 필요한 환경 변수. 공개되는 파일이라 자리 표시용 값만 쓴다 |
| `toolchains` | `node`, `java`, `python` 중 필요한 것 |

## Discord 알림

`scripts/notify_discord.py`가 사람이 볼 일을 Discord 채널에 알립니다. 아직 워크플로우에 연결하지 않았습니다.

```bash
python3 scripts/notify_discord.py <종류> <GitHub 링크> [받을 사람의 GitHub 아이디...]
```

| 종류 | 언제 |
|---|---|
| `needs-human` | 결정 필요. 이슈에 남긴 글을 stdin으로 받아 첫 줄을 전달한다 |
| `merge-approval` | 머지 승인 요청 |
| `no-response` | 봇 무응답이나 대기 초과 |
| `reviewer-skipped` | 리뷰어 건너뜀. 받을 사람은 건너뛴 리뷰어 |
| `job-failed` | 작업 실패 |
| `dev-check-failed` | dev 검증 실패 |

웹훅 주소는 비밀값이므로 환경 변수 `DISCORD_WEBHOOK_URL`로만 넘깁니다. 주소가 없거나 전송에 실패하면 경고만 남기고 작업은 계속됩니다.

멘션을 받으려면 `config/discord-ids.json`에 GitHub 아이디와 Discord 사용자 ID를 문자열로 적습니다. 없는 사람은 GitHub 아이디가 글자로 나옵니다. 공개 레포이므로 본인이 동의한 ID만 넣습니다.

```json
{ "github-login": "123456789012345678" }
```

## 검사

```bash
python3 -m unittest discover -s tests
shellcheck -x runner/*.sh scripts/*.sh
actionlint
```
