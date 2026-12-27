"""커밋의 CI 결과를 읽는다. 검사 이름과 로그는 PR의 코드가 정하므로 믿지 않는 입력이다."""

import subprocess

import gh

PASSED = {"success", "neutral", "skipped"}
PIPELINE = ".github/workflows/ai.yml"
MAX_LOG_LINES = 200
MAX_LOG = 20_000
MAX_REPORT = 100_000


def read(repository, sha):
    """(실패한 검사 목록, 아직 도는 것이 있는지, 검사가 하나라도 있는지). ai.yml의 실행은 세지 않는다."""
    commit = f"repos/{repository}/commits/{sha}"
    runs = gh.api_list(f"repos/{repository}/actions/runs?head_sha={sha}", "workflow_runs")
    ours = {run["check_suite_id"] for run in runs if run["path"].split("@")[0] == PIPELINE}
    runs = [run for run in runs if run["check_suite_id"] not in ours]
    checks = [check for check in gh.api_list(f"{commit}/check-runs?filter=latest", "check_runs")
              if check["check_suite"]["id"] not in ours]
    statuses = gh.api_list(f"{commit}/status?", "statuses")

    failed, failed_suites = [], set()
    for check in checks:
        if check["status"] == "completed" and check["conclusion"] not in PASSED:
            failed_suites.add(check["check_suite"]["id"])
            # GitHub Actions의 검사 번호는 작업 번호와 같다
            job = check["id"] if check["app"]["slug"] == "github-actions" else None
            failed.append({"name": check["name"], "url": check["html_url"], "job": job})
    # 워크플로우 파일이 틀리면 작업(검사) 없이 실행만 실패한다
    failed += [{"name": run["name"], "url": run["html_url"], "job": None} for run in runs
               if run["status"] == "completed" and run["conclusion"] not in PASSED
               and run["check_suite_id"] not in failed_suites]
    failed += [{"name": status["context"], "url": status["target_url"] or "", "job": None} for status in statuses
               if status["state"] in ("failure", "error")]
    running = (any(item["status"] != "completed" for item in [*runs, *checks])
               or any(status["state"] == "pending" for status in statuses))
    return failed, running, bool(runs or checks or statuses)


def report(repository, failed):
    """AI에게 줄 실패한 검사의 이름과 로그 끝부분."""
    parts, size = [], 0
    for check in failed:
        # 어차피 잘릴 로그는 내려받지 않는다
        if size >= MAX_REPORT:
            break
        log = _log_tail(repository, check["job"])
        parts.append(f"## {check['name']}\n\n" + (f"```\n{log}\n```" if log else "(로그 없음)"))
        size += len(parts[-1])
    return "\n\n".join(parts)[:MAX_REPORT] + "\n" if parts else "실패한 검사가 없습니다.\n"


def _log_tail(repository, job):
    if job is None:
        return ""
    try:
        log = gh.text(f"repos/{repository}/actions/jobs/{job}/logs")
    except subprocess.CalledProcessError:
        return ""
    return "\n".join(log.splitlines()[-MAX_LOG_LINES:])[-MAX_LOG:]
