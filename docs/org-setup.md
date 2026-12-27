# 조직 설정

자동화를 쓰는 레포에만 적용한다. 조직 전체 설정은 바꾸지 않아 다른 팀에 영향이 없다.

## 현재 설정 (2026-12-27)

| 설정 | 값 |
|---|---|
| runner 그룹 `ai-workflows` | 선택한 레포만 사용, 공개 레포 허용. 현재 `ai-workflows-sandbox` |
| 조직 변수 `REVIEW_BOT_LOGIN` | `pr-agent-demo[bot]`. 선택한 레포만 읽음. 현재 `ai-workflows-sandbox` |
| 외부인 PR의 워크플로우 승인 | 레포마다 `all_external_contributors`. 현재 `ai-workflows-sandbox` |

팀원 PC의 runner는 `Default`가 아니라 `ai-workflows` 그룹에 등록한다. `Default`는 모든 레포가 대상이지만 공개 레포를 허용하지 않아 작업을 받지 못한다.

runner 그룹은 어느 레포가 PC를 쓸 수 있는지만 정한다. 그 레포의 어떤 작업을 받을지는 PC의 `runner/job-started.sh`가 확인하므로 둘 다 필요하다.

## 레포 추가

조직 관리자가 `admin:org` 권한으로 실행한다.

```bash
REPO=themoment-team/<레포>
ID=$(gh api "repos/$REPO" --jq .id)
GROUP=$(gh api orgs/themoment-team/actions/runner-groups --jq '.runner_groups[] | select(.name == "ai-workflows") | .id')

# 외부인 PR 승인을 먼저 강화한 뒤 runner를 열어 준다
gh api -X PUT "repos/$REPO/actions/permissions/fork-pr-contributor-approval" -f approval_policy=all_external_contributors
gh api -X PUT "orgs/themoment-team/actions/variables/REVIEW_BOT_LOGIN/repositories/$ID"
gh api -X PUT "orgs/themoment-team/actions/runner-groups/$GROUP/repositories/$ID"
```

## 레포 빼기

아래 명령을 실행하면 그 레포의 새 작업이 팀원 PC에서 돌지 않는다.

```bash
gh api -X DELETE "orgs/themoment-team/actions/runner-groups/$GROUP/repositories/$ID"
```

## 남은 설정

- 변수 `AI_REVIEWERS`: 팀원 AI 리뷰 순서(쉼표로 구분). 자동화를 쓰는 레포마다 추가한다.
- secret `DISCORD_WEBHOOK_URL`(Discord 웹훅): 알림 채널을 정한 뒤 추가한다.
