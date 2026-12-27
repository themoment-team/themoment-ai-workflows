"""gh로 GitHub REST API를 부른다. 내용은 인자가 아니라 stdin의 JSON으로 넘긴다."""

import json
import os
import subprocess


def login_env():
    """워크플로우 토큰을 뺀 환경. gh가 PC의 로그인을 쓰게 한다."""
    return {name: value for name, value in os.environ.items() if name not in ("GH_TOKEN", "GITHUB_TOKEN")}


def api(path, method="GET", body=None, env=None):
    command = ["gh", "api", "-X", method, path]
    if body is not None:
        command += ["--input", "-"]
    text = None if body is None else json.dumps(body)
    result = subprocess.run(command, input=text, stdout=subprocess.PIPE, encoding="utf-8", check=True, env=env)
    return json.loads(result.stdout) if result.stdout.strip() else None


def api_list(path):
    """목록의 모든 페이지. path에는 ?가 이미 있어야 한다."""
    items, page = [], 1
    while True:
        found = api(f"{path}&per_page=100&page={page}")
        items += found
        if len(found) < 100:
            return items
        page += 1


def comment(repository, issue, text):
    # GitHub의 본문 제한은 65536자다
    api(f"repos/{repository}/issues/{issue}/comments", "POST", {"body": text[:60000]})


def add_label(repository, issue, label):
    # Ubuntu의 gh 2.46에서는 gh pr edit --add-label이 실패한다
    api(f"repos/{repository}/issues/{issue}/labels", "POST", {"labels": [label]})


def remove_label(repository, issue, label):
    labels = api(f"repos/{repository}/issues/{issue}")["labels"]
    if any(found["name"] == label for found in labels):
        api(f"repos/{repository}/issues/{issue}/labels/{label}", "DELETE")
