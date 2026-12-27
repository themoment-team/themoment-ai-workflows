"""runner/job-started.sh: 팀원 PC에서 실행해도 되는 작업만 통과시키는지 확인한다."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "runner" / "job-started.sh"
REPO = "themoment-team/service"
AI_YML = f"{REPO}/.github/workflows/ai.yml@refs/heads/main"


class JobHookTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.hook = self.dir / "job-started.sh"
        shutil.copy(HOOK, self.hook)
        (self.dir / "allowed-owner").write_text("themoment-team\n")
        self.event = self.dir / "event.json"
        self.event.write_text(json.dumps({"repository": {"default_branch": "main"}}))

    def run_hook(self, **overrides):
        env = {
            "PATH": os.environ["PATH"],
            "GITHUB_EVENT_PATH": str(self.event),
            "GITHUB_REPOSITORY": REPO,
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_WORKFLOW_REF": AI_YML,
            **overrides,
        }
        return subprocess.run(["bash", str(self.hook)], env=env, capture_output=True, text=True)

    def assert_denied(self, **overrides):
        result = self.run_hook(**overrides)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("::error::", result.stdout)

    def test_allows_ai_workflow_on_default_branch(self):
        for event in ("issues", "workflow_dispatch"):
            with self.subTest(event):
                self.assertEqual(self.run_hook(GITHUB_EVENT_NAME=event).returncode, 0)

    def test_denies_events_that_use_the_pull_request_workflow_file(self):
        for event in ("pull_request", "pull_request_target", "pull_request_review", "push", ""):
            with self.subTest(event):
                self.assert_denied(GITHUB_EVENT_NAME=event)

    def test_denies_dispatch_from_another_branch(self):
        self.assert_denied(GITHUB_REF="refs/heads/evil", GITHUB_WORKFLOW_REF=AI_YML.replace("main", "evil"))
        self.assert_denied(GITHUB_REF="refs/heads/evil")
        self.assert_denied(GITHUB_WORKFLOW_REF=AI_YML.replace("main", "evil"))

    def test_denies_other_workflow_file(self):
        self.assert_denied(GITHUB_WORKFLOW_REF=AI_YML.replace("ai.yml", "other.yml"))

    def test_denies_other_owner_even_with_similar_name(self):
        for repo in ("someone/service", "themoment-team-evil/service"):
            with self.subTest(repo):
                self.assert_denied(GITHUB_REPOSITORY=repo, GITHUB_WORKFLOW_REF=AI_YML.replace(REPO, repo))

    def test_denies_when_it_cannot_decide(self):
        self.assert_denied(GITHUB_EVENT_PATH=str(self.dir / "missing.json"))
        (self.dir / "allowed-owner").unlink()
        self.assert_denied()


if __name__ == "__main__":
    unittest.main()
