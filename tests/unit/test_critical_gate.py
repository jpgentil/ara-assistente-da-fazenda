import os
import subprocess
import tempfile
import textwrap
from pathlib import Path

from django.test import SimpleTestCase

from scripts.automerge_gate import blocked_reason

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/critical-gate.yml"


def run_gate(fake_gh: str) -> int:
    script = textwrap.dedent(WORKFLOW.read_text(encoding="utf-8").split("run: |\n", 1)[1])
    with tempfile.TemporaryDirectory() as folder:
        gh = Path(folder) / "gh"
        gh.write_text(f"#!/bin/bash\n{fake_gh}\n", encoding="utf-8")
        gh.chmod(0o755)
        env = {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}", "REPO": "a/b", "NUMBER": "1"}
        return subprocess.run(
            ["bash", "-e", "-c", script], env=env, capture_output=True, check=False
        ).returncode


class CriticalGateTests(SimpleTestCase):
    def test_critical_label_fails_the_check(self):
        self.assertNotEqual(run_gate("printf 'python\\ncritico\\n'"), 0)

    def test_other_labels_pass(self):
        self.assertEqual(run_gate("printf 'python\\nnao-critico\\n'"), 0)
        self.assertEqual(run_gate("true"), 0)

    def test_unreadable_labels_fail_closed(self):
        self.assertNotEqual(run_gate("exit 1"), 0)

    def test_automerge_refuses_a_critical_pull_request(self):
        pr = {
            "state": "open",
            "base": {"ref": "main"},
            "head": {"repo": {"full_name": "a/b"}},
            "labels": [{"name": "automerge"}, {"name": "critico"}],
        }
        self.assertIn("critico", blocked_reason(pr, "a/b"))
        pr["labels"].pop()
        self.assertEqual(blocked_reason(pr, "a/b"), "")
