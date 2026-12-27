"""이슈의 `## 결정 사항`에서 담당자가 승인한 라이브러리를 읽고 AI 단계 전에 설치한다.

사용법: approved_packages.py install <work> <clean> <이유 파일>
        approved_packages.py refused <이유 파일>     설치할 수 없는 승인을 사람에게 넘긴다
install은 GITHUB_OUTPUT에 result(ready나 refused)와 packages(PR 본문에 적을 목록)를 쓴다.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from collections import namedtuple
from pathlib import Path

import publish_result
import risk
from publish_result import run_git, script, write_output

MAX_PACKAGES = 5
MAX_NAME = 214
TITLE = "add(global): 승인한 라이브러리 설치"

SECTION = re.compile(r"## 결정 사항[ \t]*")
LINE = re.compile(r"- (개발용 )?라이브러리 추가: (\S+)")
# 승인하려던 것으로 보이는 줄. 모양이 틀리면 무시하지 않고 사람에게 알린다
LOOKS_APPROVED = re.compile(r"라이브러리\S*\s*추가\S*\s*[:：]|라이브러리\S*\s*추가.*@")
HEADING = re.compile(r" {0,3}#{1,6}([ \t]|$)")
UNDERLINE = re.compile(r" {0,3}(=+|-+)[ \t]*")
PARAGRAPH = re.compile(r" {0,3}(?![-*+>#]|\d+[.)])\S")
FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")
HTML = re.compile(r" {0,3}(<!--|<pre\b)", re.I)
HTML_END = {"<!--": "-->", "<pre": "</pre>"}

Package = namedtuple("Package", "name version dev")
Tool = namedtuple("Tool", "manifest lockfile name version command prod dev pin")
# 설치 스크립트를 실행하지 않는다: pnpm은 --ignore-scripts, uv는 wheel만 받는 --no-build
TOOLS = {
    "pnpm": Tool(
        "package.json", "pnpm-lock.yaml",
        re.compile(r"(@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*"),
        re.compile(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?"),
        "pnpm add --ignore-scripts --save-exact --ignore-workspace-root-check", " --save-prod", " --save-dev", "@"),
    "uv": Tool(
        "pyproject.toml", "uv.lock",
        re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?"),
        re.compile(r"[0-9]+(\.[0-9]+)*((a|b|rc)[0-9]+)?(\.post[0-9]+)?(\.dev[0-9]+)?"),
        # 프로젝트 자신은 이미 설치되어 있고, wheel이 없어서 --no-build와 함께 설치할 수 없다
        "uv add --no-build --no-install-workspace", "", " --dev", "=="),
}
# 커밋되지 않는 설치 폴더는 바뀌어도 된다. apply-ai-changes.sh도 같은 폴더를 뺀다
TRACKED = ("--", ".", ":(exclude,glob)**/node_modules/**", ":(exclude,glob)**/.venv/**")


class Refused(ValueError):
    """사람이 고쳐야 하는 승인. 첫 줄은 Discord에도 전달된다."""


def parse(body):
    """이슈 본문에서 승인한 라이브러리. 코드 블록과 주석 안, 다른 제목 아래의 줄은 승인이 아니다."""
    text = unicodedata.normalize("NFC", body).replace("\r\n", "\n").replace("\r", "\n")
    packages, inside, hidden_until, previous = [], False, None, ""
    for line in text.split("\n"):
        if hidden_until:
            if hidden_until.search(line):
                hidden_until = None
            continue
        if found := FENCE.match(line):
            mark = found.group(1)
            hidden_until = re.compile(rf"^ {{0,3}}{mark[0]}{{{len(mark)},}}[ \t]*$")
        elif found := HTML.match(line):
            end = re.compile(HTML_END[found.group(1).lower()], re.I)
            hidden_until = None if end.search(line, found.end()) else end
        elif HEADING.match(line) or (UNDERLINE.fullmatch(line) and PARAGRAPH.match(previous)):
            inside = SECTION.fullmatch(line) is not None
        elif inside and LOOKS_APPROVED.search(line):
            packages.append(read_line(line))
        previous = line
    if len(packages) > MAX_PACKAGES:
        raise Refused(f"라이브러리는 한 이슈에서 {MAX_PACKAGES}개까지만 승인할 수 있습니다. 지금은 {len(packages)}개입니다.")
    if len({package.name.lower() for package in packages}) < len(packages):
        raise Refused("같은 라이브러리를 두 번 승인했습니다. 하나만 남겨 주시겠어요?")
    return packages


def read_line(line):
    found = LINE.fullmatch(line)
    if not found:
        raise Refused(f"라이브러리 승인 줄의 모양이 다릅니다: {risk.quote(line)}")
    name, _, version = found.group(2).rpartition("@")
    package = Package(name, version, bool(found.group(1)))
    if not any(valid(tool, package) for tool in TOOLS.values()):
        raise Refused(f"라이브러리의 이름이 잘못되었거나 정확한 버전이 아닙니다: {risk.quote(line)}")
    return package


def valid(tool, package):
    return (len(package.name) <= MAX_NAME and tool.name.fullmatch(package.name) is not None
            and tool.version.fullmatch(package.version) is not None)


def find_tool(clean):
    found = [tool for tool in TOOLS.values() if (clean / tool.lockfile).is_file()]
    if any(clean.glob("*.gradle*")):
        raise Refused("Gradle 레포의 라이브러리는 자동으로 추가하지 않습니다. 직접 추가해 주시겠어요?")
    if len(found) != 1:
        raise Refused("이 레포의 라이브러리는 자동으로 추가할 수 없습니다. 최상위에 `pnpm-lock.yaml`이나 `uv.lock` 중 "
                      "하나만 있는 레포만 지원합니다. 직접 추가해 주시겠어요?")
    return found[0]


def declared(tool, manifest, name):
    """manifest가 직접 쓰는 라이브러리인지."""
    try:
        text = manifest.read_text(encoding="utf-8")
        if tool.manifest == "package.json":
            kinds = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
            return any(name in json.loads(text).get(kind, {}) for kind in kinds)
    except (OSError, ValueError, AttributeError, TypeError):
        raise Refused(f"`{tool.manifest}` 중에 읽을 수 없는 파일이 있어 라이브러리를 자동으로 추가하지 않습니다. "
                      "직접 추가해 주시겠어요?") from None
    # Python 3.9에는 TOML 파서가 없다. PyPI는 -, _, .을 구분하지 않는다
    pattern = "[-_.]+".join(re.split("[-_.]+", name))
    return re.search(rf"[\"']{pattern}\s*[\"'\[<>=!~;@]", text, re.I) is not None


def install_all(tool, packages, work):
    commands = []
    for option, dev in ((tool.prod, False), (tool.dev, True)):
        specs = [f"{package.name}{tool.pin}{package.version}" for package in packages if package.dev == dev]
        if specs:
            commands.append(" ".join([tool.command + option, *specs]))
    with tempfile.NamedTemporaryFile("w", encoding="utf-8") as config:
        json.dump({"setup": commands}, config)
        config.flush()
        result = script("install-deps.sh", work, config.name, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines = result.stdout.replace(str(Path.home()), "~").splitlines()
    # 레지스트리에서 온 글이 runner의 명령(::로 시작하는 줄)으로 읽히지 않게 앞에 글자를 붙인다
    print("\n".join(f"- {line}" for line in lines))
    if result.returncode != 0:
        tail = "\n".join(lines[-15:])[-3000:].replace("```", "'''")
        raise Refused(f"승인한 라이브러리를 설치하지 못했습니다. 이름과 버전을 확인해 주시겠어요?\n\n```\n{tail}\n```")


def names(work, *args):
    return run_git(work, "-c", "core.quotePath=false", *args, *TRACKED, stdout=subprocess.PIPE).stdout.splitlines()


def add(packages, work, clean):
    """승인한 것을 <work>에 설치하고 바뀐 의존성 파일을 <clean>과 <work>에 똑같이 커밋한다. PR에 적을 목록을 돌려준다."""
    tool = find_tool(clean)
    files = (tool.manifest, tool.lockfile)
    manifests = run_git(clean, "ls-files", "--", f":(glob)**/{tool.manifest}", stdout=subprocess.PIPE).stdout.splitlines()
    listed = []
    for package in packages:
        spec = f"`{package.name}@{package.version}`"
        if not valid(tool, package):
            raise Refused(f"{tool.lockfile}을 쓰는 레포에 맞는 이름과 정확한 버전이 아닙니다: {spec}")
        exists = declared(tool, clean / tool.manifest, package.name)
        # 최상위에 추가하면 하위 패키지의 버전은 그대로라 두 버전이 섞인다
        if not exists and any(declared(tool, clean / name, package.name) for name in manifests):
            raise Refused(f"하위 패키지가 이미 쓰는 라이브러리라 자동으로 바꿀 수 없습니다: {spec}. 직접 바꿔 주시겠어요?")
        listed.append(f"{'변경' if exists else '추가'}: {spec}{' (개발용)' if package.dev else ''}")
    # 기존 설치가 의존성 파일을 바꿨으면 승인하지 않은 변경이 함께 커밋된다
    for name in files:
        if (work / name).is_symlink() or (work / name).read_bytes() != (clean / name).read_bytes():
            sys.exit(f"::error::기존 의존성 설치가 {name}을 바꿨거나 링크라서 승인한 라이브러리를 설치하지 않았습니다.")

    run_git(work, "add", "-A", *TRACKED)
    install_all(tool, packages, work)
    changed = names(work, "diff", "--no-renames", "--name-only") + names(work, "ls-files", "--others", "--exclude-standard")
    run_git(work, "reset", "-q")
    extra = [name for name in changed if name not in files]
    if extra or any((work / name).is_symlink() or not (work / name).is_file() for name in files):
        print("\n".join(f"- {name}" for name in extra))
        sys.exit("::error::라이브러리 설치가 의존성 파일이 아닌 것을 바꿨습니다.")
    if changed:
        for name in changed:
            shutil.copyfile(work / name, clean / name)
        for folder in (clean, work):
            run_git(folder, "add", "--", *changed)
        publish_result.commit(clean, TITLE, "\n".join(f"- {item}" for item in listed))
        # AI의 git diff에 설치가 자기 변경으로 보이지 않게 한다
        run_git(work, "-c", "user.name=base", "-c", "user.email=base@local", "commit", "-q", "-m", "approved packages")
    return listed if changed else []


def install(work, clean, reason):
    work, clean = Path(work), Path(clean)
    # 시작할 때 읽은 글을 다시 확인한다. 첫 줄은 이슈의 제목이다
    issue = (work / ".ai-in/issue.md").read_text(encoding="utf-8").partition("\n")[2]
    try:
        packages = parse(issue)
        listed = add(packages, work, clean) if packages else []
    except Refused as error:
        Path(reason).write_text(str(error), encoding="utf-8")
        write_output("result", "refused")
        return
    if listed:
        (work / ".ai-in/approved-packages.txt").write_text("\n".join(listed) + "\n", encoding="utf-8")
        write_output("packages", ", ".join(listed))
    write_output("result", "ready")


def hand_over(reason):
    publish_result.hand_over(os.environ["GITHUB_REPOSITORY"], int(os.environ["ISSUE"]), (
        f"**결정 필요:** {reason}\n\n"
        "승인은 이슈 본문의 `## 결정 사항` 아래에 `- 라이브러리 추가: zod@4.1.5`나 `- 개발용 라이브러리 추가: @types/node@24.0.0` "
        "모양으로 적습니다. 직접 추가했다면 그 줄을 지워 주세요. 해결한 뒤 `ai-ready` 라벨을 다시 붙이면 새로 시작합니다."))


def refused(reason):
    hand_over(Path(reason).read_text(encoding="utf-8"))


if __name__ == "__main__":
    {"install": install, "refused": refused}[sys.argv[1]](*sys.argv[2:])
