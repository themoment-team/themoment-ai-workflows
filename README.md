# themoment-ai-workflows

더모먼트 팀의 이슈 → 구현 → PR → 리뷰 → 반영 자동화 규칙을 모아 둔 레포입니다.
각자 PC의 GitHub Actions runner에서 본인이 구독하는 Claude Code나 Codex로 실행합니다. AI API key는 쓰지 않습니다.

> 개발 중입니다. 아직 어느 서비스 레포에도 적용되지 않았습니다.

## 폴더

| 위치 | 내용 |
|---|---|
| `team-guide.md` | runner의 AI가 모든 작업에서 따르는 팀 공통 지침 |
| `runner/` | 팀원 PC의 runner에 설치하는 파일 |
| `tests/` | 단위 테스트 |

## PC에서 실행되는 작업 제한

이 레포를 쓰는 서비스 레포는 공개되어 있어서 외부인도 PR을 보낼 수 있습니다.
`runner/job-started.sh`는 작업이 시작되기 전에 PC에서 실행되어, 기본 브랜치의 `ai.yml`이 시작한 작업만 통과시킵니다.

runner의 `.env`에 아래 줄을 넣고 runner를 다시 시작하면 적용됩니다. 같은 폴더의 `allowed-owner`도 필요합니다.

```
ACTIONS_RUNNER_HOOK_JOB_STARTED=<이 레포 경로>/runner/job-started.sh
```

## 검사

```bash
python3 -m unittest discover -s tests
shellcheck runner/*.sh
actionlint
```
