# sandbox에서 되는 검사와 안 되는 검사

AI 단계에는 네트워크가 없고 작업 폴더 밖을 읽지 못한다. 그래서 일부 검사는 sandbox에서 돌지 않고 CI에 맡긴다.
2026-12-27에 실제 레포의 사본으로 확인한 결과다. AI는 Codex 0.180.0으로만 확인했고 Claude Code는 아직 확인하지 않았다.

| 레포 | AI의 sandbox에서 통과 | CI에 맡기는 것 |
|---|---|---|
| datagsm-client-v2 (macOS) | 타입 검사, 테스트, lint, prettier | `lint:fsd`(파일 감시 오류), `build`(끝나지 않음), E2E(포트 필요) |
| datagsm-openapi-sdk-python (macOS) | ruff, mypy, pytest | 없음 |
| datagsm-server (Ubuntu) | 없음. Gradle이 시작되지 않음 | 아래 참고 |

각 레포의 설정은 `examples/`에 있다.

## Gradle (Spring Boot)

Gradle은 시작할 때 localhost 소켓이 필요한데 AI의 sandbox는 이것도 막는다. 그래서 AI가 직접 돌리지 못하고,
AI 단계가 끝난 뒤 `scripts/run-checks.sh`가 별도 sandbox에서 돌린다.

- **Linux와 WSL2**: `run-checks.sh`가 외부와 PC의 다른 서비스에는 닿지 않고 자기 안의 localhost만 쓸 수 있는 네트워크를 만든다.
  datagsm-server에서 `datagsm-common`을 뺀 테스트가 통과하고, 컴파일 오류를 실패로 잡는 것을 확인했다.
- **macOS**: 지원하지 않고 CI에 맡긴다. macOS의 `sandbox-exec`로는 키체인과 다른 프로그램 실행까지 빠짐없이 막기 어렵고,
  PC에서 켜 둔 모든 localhost 서비스에 닿는다.
- `datagsm-common`의 `EventUrlValidatorTest` 2개는 실제 DNS를 조회해서 외부가 막히면 실패한다. DNS를 쓰지 않게 고치면 뺄 필요가 없다.
- `setup`에서 테스트를 한 번 돌린다. `testClasses`만 돌리면 테스트를 실행할 때 필요한 라이브러리를 받지 않아 오프라인 검사가 실패했다.
  기준 브랜치의 테스트가 깨져 있으면 AI 작업도 시작되지 않는다.
- 의존성을 작업마다 새로 받아 준비에 3~6분 걸린다.

## 쓰면 안 되는 설정

Codex의 `network.enabled = true`와 `allow_local_binding = true`에 `localhost`만 허용하는 설정은 Gradle을 시작시키지만
외부 접속까지 열린다. 네트워크 설정을 바꾸면 외부 IP에 직접 접속해 보고 막히는지 확인한다.

## 로그

서비스 레포가 공개라 Actions 로그도 공개된다. AI의 전체 출력은 로그에 남기지 않고 PC의 파일로만 둔다.
