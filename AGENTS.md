# themoment-ai-workflows

한국어로 응답하고 작업한다. 식별자와 파일 이름은 영어로 쓴다.

## 이 레포의 특성

- 여기 있는 코드는 **팀원 PC에서, 그 사람의 GitHub 계정으로** 실행된다. 편의보다 안전을 우선한다.
- `team-guide.md`는 이 레포를 작업할 때 따르는 지침이 아니라, runner의 AI에게 전달되는 배포물이다.

## 규칙

- AI 단계에는 토큰을 주지 않는다. push, PR, 코멘트는 스크립트 단계가 한다.
- AI가 만들거나 바꾼 파일은 sandbox 밖에서 실행하지 않는다.
- AI가 쓴 파일을 GitHub에 올리기 전에 링크 여부와 비밀값을 검사한다.
- 보안 검사를 추가하거나 바꾸면 막아야 하는 경우의 테스트를 함께 추가한다.
- 셸 스크립트는 macOS 기본 bash 3.2와 Ubuntu에서 모두 돌아야 한다.
- 판단 로직은 Python 표준 라이브러리로 쓴다. 팀원 PC에 추가 설치를 요구하지 않는다.

## 검사

`python3 -m unittest discover -s tests`, `shellcheck -x runner/*.sh scripts/*.sh`, `actionlint`. CI가 같은 검사를 돌린다.

## 커밋

`type(scope): 한국어 설명`. type은 add, update, fix, refactor, docs, test, ci/cd.
