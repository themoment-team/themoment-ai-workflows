"""GitHub 응답을 보고 판단하는 로직."""

import json
import unittest

import support  # noqa: F401  scripts/를 import 경로에 넣는다
import repo_config


class RepoConfigTest(unittest.TestCase):
    def test_defaults(self):
        config = repo_config.parse("{}")
        self.assertEqual(config["base_branch"], "develop")
        self.assertEqual(config["setup"], [])

    def test_env_cannot_change_what_runs(self):
        for name in ("PATH", "HOME", "BASH_ENV", "NODE_OPTIONS", "LD_PRELOAD", "DYLD_INSERT_LIBRARIES", "GH_TOKEN",
                     "GIT_SSH_COMMAND", "CODEX_HOME", "ANTHROPIC_BASE_URL", "OPENAI_BASE_URL", "PYTHONPATH", "lower", "A=B"):
            with self.subTest(name), self.assertRaises(repo_config.ConfigError):
                repo_config.parse(json.dumps({"env": {name: "x"}}))

    def test_service_env_is_allowed(self):
        env = {"API_BASE_URL": "http://localhost:8080"}
        self.assertEqual(repo_config.parse(json.dumps({"env": env}))["env"], env)

    def test_rejects_mistakes(self):
        for raw in ("[]", "{", '{"check": []}', '{"setup": "pnpm i"}', '{"checks": ["a\\nb"]}', '{"toolchains": ["ruby"]}',
                    '{"base_branch": "--upload-pack=x"}', '{"env": {"A": 1}}'):
            with self.subTest(raw), self.assertRaises(repo_config.ConfigError):
                repo_config.parse(raw)


if __name__ == "__main__":
    unittest.main()
