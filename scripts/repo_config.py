"""서비스 레포의 .github/ai-workflows.json을 읽고 검사한다.

항상 기본 브랜치의 파일을 넘겨야 한다. PR 브랜치의 파일은 PR 작성자가 바꿀 수 있다.
"""

import json
import re
import sys

TOOLCHAINS = {"node", "java", "python"}
KEYS = {"base_branch", "setup", "checks", "isolated_checks", "env", "toolchains"}
# 실행되는 프로그램, 접속 대상, 로그인 위치를 바꾸는 변수는 레포 설정으로 정할 수 없다. AI 프로그램 자체에도 전달된다
FORBIDDEN_ENV = re.compile(
    r"^(PATH|HOME|USER|SHELL|SHELLOPTS|ZDOTDIR|TMPDIR|BASH_ENV|ENV|IFS|JAVA_HOME|.*_PROXY|.*_OPTS|.*_OPTIONS"
    r"|NODE_(PATH|EXTRA_CA_CERTS|TLS_REJECT_UNAUTHORIZED|REPL_EXTERNAL_MODULE)|PYTHON.*|PERL5.*|RUBY(OPT|LIB)"
    r"|(LD|DYLD|GIT|GH|GITHUB|CODEX|CLAUDE|ANTHROPIC|OPENAI|AI|ACTIONS|RUNNER|SSH|SSL|XDG"
    r"|NPM_CONFIG|PNPM|YARN|COREPACK|PIP|UV|GRADLE|MAVEN|GEM|BUNDLE)_.*)$"
)


class ConfigError(ValueError):
    pass


def parse(text):
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        raise ConfigError(f"JSON 형식이 아닙니다: {error}") from error
    if not isinstance(raw, dict):
        raise ConfigError("최상위 값은 객체여야 합니다")
    if unknown := set(raw) - KEYS:
        raise ConfigError(f"모르는 항목: {', '.join(sorted(unknown))}")

    base = raw.get("base_branch", "develop")
    if not isinstance(base, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", base):
        raise ConfigError("base_branch는 브랜치 이름이어야 합니다")

    env = raw.get("env", {})
    if not isinstance(env, dict):
        raise ConfigError("env는 객체여야 합니다")
    for name, value in env.items():
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name) or FORBIDDEN_ENV.match(name):
            raise ConfigError(f"env에 쓸 수 없는 이름: {name}")
        if not isinstance(value, str) or "\n" in value:
            raise ConfigError(f"env.{name}은 한 줄 문자열이어야 합니다")

    toolchains = _lines(raw, "toolchains")
    if unknown := set(toolchains) - TOOLCHAINS:
        raise ConfigError(f"모르는 toolchain: {', '.join(sorted(unknown))}")
    return {
        "base_branch": base,
        "setup": _lines(raw, "setup"),
        "checks": _lines(raw, "checks"),
        "isolated_checks": _lines(raw, "isolated_checks"),
        "env": env,
        "toolchains": toolchains,
    }


def _lines(raw, key):
    value = raw.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() and "\n" not in v for v in value):
        raise ConfigError(f"{key}는 한 줄 문자열의 목록이어야 합니다")
    return value


def main(argv):
    """repo_config.py <base_branch|setup|checks|isolated_checks|env|toolchains> <파일>: 값을 한 줄에 하나씩 출력한다."""
    key, path = argv
    try:
        with open(path, encoding="utf-8") as file:
            value = parse(file.read())[key]
    except (ConfigError, OSError) as error:
        print(f"::error::레포 설정({path}): {error}", file=sys.stderr)
        return 1
    if isinstance(value, dict):
        value = [f"{name}={text}" for name, text in value.items()]
    print("\n".join([value] if isinstance(value, str) else value))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
