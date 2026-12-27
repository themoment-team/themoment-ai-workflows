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
| `config/` | Claude Code sandbox 설정, Discord 사용자 ID, 위험도 규칙 |
| `prompts/` | AI에게 주는 작업 지시 |
| `skills/` | 팀원이 자기 PC의 Claude Code나 Codex에서 직접 부르는 스킬 원본. 배포는 하네스가 한다 |
| `.github/workflows/implement.yml` | `ai-ready` 이슈를 구현하고 PR을 여는 reusable workflow |
| `.github/workflows/start-review.yml`, `review.yml` | 팀원 AI 리뷰를 순서대로 이어 가는 reusable workflow |
| `.github/workflows/resolve.yml`, `request-fix.yml` | 리뷰 의견을 작성자 PC에서 한 번에 반영하는 reusable workflow |
| `.github/workflows/watchdog.yml` | 멈춘 리뷰 순서를 이어 주고 오래 기다리는 반영을 알리는 reusable workflow |
| `.github/workflows/summarize.yml` | 머지된 `ai-generated` PR의 처리 결과를 요약하는 reusable workflow |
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

### 라이브러리 승인하기

AI는 의존성을 바꿀 수 없습니다. 필요한 라이브러리는 이슈 본문의 `## 결정 사항` 바로 아래에 정확한 버전으로 적습니다. 다른 제목 아래, 코드 블록, 코멘트에 적은 것은 승인이 아닙니다.

```
- 라이브러리 추가: zod@4.1.5
- 개발용 라이브러리 추가: @types/node@24.0.0
```

- AI 단계 전에 스크립트가 패키지의 설치 스크립트를 실행하지 않고 설치해서 같은 PR에 별도 커밋으로 넣습니다. 이미 쓰는 라이브러리면 버전을 바꿉니다. 한 이슈에 5개까지입니다.
- 최상위에 `pnpm-lock.yaml`이나 `uv.lock`이 있는 레포만 지원하고 최상위 패키지에 추가합니다. Gradle처럼 지원하지 않는 레포, 하위 패키지가 이미 쓰는 라이브러리, 모양이 틀린 줄, 설치 실패는 `needs-human`으로 넘깁니다.
- 이렇게 만든 PR은 의존성 파일을 바꾼 PR이라 리뷰 의견이 자동으로 반영되지 않습니다.

### 직접 부르는 스킬

- `/ready <이슈 번호>`: 애매한 점을 정해 `## 결정 사항`에 적고 `ai-ready`를 붙입니다. `needs-human`으로 멈춘 이슈를 다시 시작할 때도 씁니다.
- `/review-pr <PR 번호>`: 자동 순서와 별개로 PR을 직접 리뷰합니다. 기준은 이 레포 `main`의 `prompts/review.md`를 매번 읽어 씁니다.

## 팀원 AI가 PR을 리뷰하기

1. 리뷰 봇이 PR에 리뷰를 달면 `review:team` 라벨이 붙고 리뷰가 시작됩니다. 봇이 20분 안에 리뷰하지 않으면 봇 리뷰 없이 시작합니다.
2. 레포나 조직 변수 `AI_REVIEWERS`(예: `alice,bob`)의 순서대로 한 명씩, 그 사람의 PC에서 AI가 리뷰하고 그 사람의 `gh` 로그인으로 올립니다. PR 작성자는 빠집니다. 아이디의 대소문자까지 GitHub과 같아야 합니다.
3. 리뷰가 실패하거나 PC가 30분 넘게 응답하지 않으면 PR에 표시를 남기고 다음 사람으로 넘어갑니다. 봇이 리뷰하지 않은 PR은 10분마다 도는 예약 실행이 찾는데, GitHub 사정으로 몇 시간씩 늦을 수 있습니다. 급하면 Actions에서 `ai` 워크플로우를 `watchdog`으로 실행합니다.

기준 브랜치로 가는 같은 레포의 PR만 리뷰합니다. fork, `hotfix/`, draft PR은 제외합니다. 리뷰는 항상 코멘트이고 approve하지 않습니다.
한 PR의 리뷰 순서는 한 번만 돕니다. 도중에 사람이 실행을 취소하거나 PR을 draft로 바꾸면 거기서 멈춥니다. 이어 가려면 Actions에서 `ai` 워크플로우를 `review`, PR 번호, 이번 차례의 리뷰어로 실행합니다.

## 리뷰 의견을 반영시키기

1. 리뷰 순서가 끝나면 `ai-generated` PR은 작성자 PC에서 AI가 남은 리뷰 코멘트와 CI 실패를 한 번에 반영합니다. 작성자의 `gh` 로그인으로 커밋 하나를 push하고 코멘트마다 답글을 답니다. 자동 반영은 PR마다 한 번뿐이고 봇에게 다시 리뷰를 부탁하지 않습니다.
2. 더 반영하려면 PR 작성자가 PR에 `/fix`만 적은 코멘트를 답니다. 사람이 만든 PR에서도 됩니다. 그 PR의 AI 리뷰나 반영이 진행 중이면 시작하지 않고 알려 줍니다.
3. 반영한 뒤 CI를 20분까지 기다립니다. 통과하면 코멘트를 남긴 사람에게 확인과 approve를 부탁하고, 실패하면 `needs-human` 라벨을 붙이고 작성자에게 알립니다. approve와 머지는 사람만 합니다.

리뷰 봇, 쓰기 권한이 있는 사람, `AI_REVIEWERS`의 사람이 단 인라인 코멘트 중 답글이 없는 것만 반영합니다.
보호 경로나 의존성을 바꾸는 PR과 사람이 정해야 하는 일은 이유를 적고 `needs-human`으로 넘깁니다. AI의 질문에는 PR 본문에 답을 적고 `/fix`를 답니다.
작성자 PC가 30분 넘게 응답하지 않으면 PR에 한 번 알리고 계속 기다립니다.

### 위험도 참고

3번의 코멘트에는 DB 스키마, 인증, 공개 API, 배포, 의존성처럼 눈여겨볼 변경이 함께 적힙니다. 400줄이 넘는 변경과 반영하지 않은 `[security]` 지적도 알려 줍니다.
정해진 규칙으로 찾은 참고 정보이고 머지를 막거나 허용하지 않습니다. 신호가 없어도 안전하다는 뜻은 아닙니다. 경로 규칙은 `config/risk.json`에 있습니다.

## 처리 요약 보기

`ai-generated` PR이 머지되면 리뷰한 사람과 건너뛴 사람, 지적과 처리 수, 사람에게 넘긴 횟수, 이슈에 `ai-ready`를 처음 붙인 때부터 머지까지 걸린 시간이 PR에 코멘트로 남습니다.

- `반영함`이나 `반영 안 함`으로 시작하는 마지막 답글로 셉니다. 둘 다 없으면 `답 없음`입니다. 외부인의 코멘트와 답글은 세지 않습니다.
- 사람에게 넘긴 횟수는 이슈와 PR에 남긴 질문, 반영 뒤의 CI 실패를 더한 것입니다.
- 코멘트의 첫 줄 `<!-- ai-summary:{...} -->`에 같은 값이 JSON으로 들어 있습니다. 누구나 같은 주석을 쓸 수 있으므로, 읽을 때는 `github-actions[bot]`이 쓴 코멘트의 첫 줄만 믿어야 합니다.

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
2. `install-deps.sh`가 의존성을 미리 설치한다. AI 단계에는 네트워크가 없다. PR 작업이면 기준 브랜치의 코드로 설치해서 PR의 코드가 sandbox 밖에서 실행되지 않는다. 이슈를 구현할 때는 이어서 `approved_packages.py`가 승인한 라이브러리를 설치한다.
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

사람이 움직여야 할 때만 `scripts/notify_discord.py`가 Discord 채널에 알립니다. 리뷰 시작이나 정상 완료는 알리지 않습니다.

```bash
python3 scripts/notify_discord.py <종류> <GitHub 링크> [받을 사람의 GitHub 아이디...]
```

| 종류 | 언제 | 받을 사람 |
|---|---|---|
| `needs-human` | AI가 이슈나 PR을 사람에게 넘김. 남긴 글을 stdin으로 받아 첫 줄을 전달한다 | 담당자(PR은 작성자) |
| `merge-approval` | 반영이 끝나 확인을 부탁함 | PR에서 멘션한 사람 |
| `no-response` | 반영 작업이 PC를 30분 넘게 기다림. 작업마다 한 번 | 작성자 |
| `reviewer-skipped` | 리뷰어를 건너뜀 | 건너뛴 리뷰어 |
| `job-failed` | 구현이나 반영 작업 실패, 반영 뒤의 CI 실패 | 담당자(PR은 작성자) |
| `dev-check-failed` | dev 검증 실패. 아직 보내는 곳이 없다 | |

웹훅 주소는 비밀값이므로 secret `DISCORD_WEBHOOK_URL`에 넣고 환경 변수로만 넘깁니다. 팀원 PC의 job에는 넘기지 않고, PC가 사람에게 넘긴 일도 GitHub 기본 runner가 알립니다. 주소가 없거나 전송에 실패하면 경고만 남기고 작업은 계속됩니다.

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
