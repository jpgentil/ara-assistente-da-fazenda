import base64
import json
import os
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase

from scripts.automerge_gate import (
    check_state,
    latest_check_runs,
    main,
    owned_paths,
    parse_codeowners,
    pattern_matches,
)

WORKFLOW = Path(".github/workflows/automerge.yml")
CHECKOUT_ACTION = "actions/checkout@"
SAFE_CHECKOUT_REFS = {
    "main",
    "${{ github.event.repository.default_branch }}",
}
FORBIDDEN_CHECKOUT_REFS = (
    "head.sha",
    "head.ref",
    "refs/pull",
    "github.event.pull_request.head",
    "github.event.pull_request.base",
    "github.head_ref",
    "github.sha",
    "workflow_run.head_sha",
    "workflow_run.head_branch",
)


def checkout_steps(text: str) -> list[dict[str, str]]:
    steps = []
    current = None
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith("- "):
            if current is not None:
                steps.append(current)
            current = {}
        if current is None or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        current[key.strip()] = value.strip().strip("\"'")
    if current is not None:
        steps.append(current)
    return [step for step in steps if CHECKOUT_ACTION in step.get("uses", "")]


def completed(name: str, conclusion: str, stamp: str = "2026-12-31T19:00:00Z") -> dict:
    return {
        "name": name,
        "status": "completed",
        "conclusion": conclusion,
        "completed_at": stamp,
        "started_at": stamp,
    }


def all_green(**overrides) -> list[dict]:
    names = ("Check", "Analyze", "Critical", "CodeQL")
    return [completed(name, overrides.get(name, "success")) for name in names]


class AutomergeGateTests(SimpleTestCase):
    def test_directory_pattern_matches_nested_files(self):
        self.assertTrue(pattern_matches("/messaging/", "messaging/views.py"))
        self.assertTrue(pattern_matches("/herd/", "herd/migrations/0001_initial.py"))
        self.assertFalse(pattern_matches("/herd/", "simulator/views.py"))

    def test_file_pattern_matches_exact_path(self):
        self.assertTrue(pattern_matches("/config/settings.py", "config/settings.py"))
        self.assertFalse(pattern_matches("/config/settings.py", "config/urls.py"))

    def test_unanchored_pattern_matches_any_directory(self):
        self.assertTrue(pattern_matches("migrations", "herd/migrations/0001_initial.py"))
        self.assertTrue(pattern_matches("settings.py", "config/settings.py"))
        self.assertFalse(pattern_matches("settings.py", "config/urls.py"))

    def test_owned_paths_returns_only_sensitive_files(self):
        patterns = parse_codeowners("/messaging/ @jpgentil\n/config/settings.py @jpgentil\n")
        hits = owned_paths(
            ["README.md", "messaging/views.py", "config/settings.py"],
            patterns,
        )
        self.assertEqual(hits, ["messaging/views.py", "config/settings.py"])

    def test_any_missing_check_is_pending(self):
        for missing in ("Check", "Analyze", "Critical", "CodeQL"):
            with self.subTest(missing=missing):
                runs = [run for run in all_green() if run["name"] != missing]
                self.assertEqual(check_state(runs), "pending")
        self.assertEqual(check_state([]), "pending")

    def test_any_check_that_is_not_successful_fails(self):
        for name in ("Check", "Analyze", "Critical", "CodeQL"):
            for conclusion in ("failure", "cancelled", "skipped", "neutral", "timed_out"):
                with self.subTest(name=name, conclusion=conclusion):
                    self.assertEqual(check_state(all_green(**{name: conclusion})), "failed")

    def test_latest_result_wins_over_an_older_success(self):
        runs = [
            *all_green(Analyze="failure"),
            completed("Analyze", "success", "2026-12-31T17:00:00Z"),
        ]
        self.assertEqual(check_state(runs), "failed")
        self.assertEqual(latest_check_runs(runs)["Analyze"]["conclusion"], "failure")

    def test_all_green_checks_succeed(self):
        self.assertEqual(check_state(all_green()), "success")

    def test_an_extra_check_also_has_to_pass(self):
        self.assertEqual(check_state([*all_green(), completed("Extra", "success")]), "success")
        self.assertEqual(check_state([*all_green(), completed("Extra", "failure")]), "failed")
        running = {"name": "Extra", "status": "in_progress", "conclusion": None}
        self.assertEqual(check_state([*all_green(), running]), "pending")

    def test_queued_rerun_stays_pending_even_if_older_run_was_green(self):
        runs = [
            *all_green(),
            {
                "name": "Analyze",
                "status": "queued",
                "conclusion": None,
                "completed_at": None,
                "started_at": None,
            },
        ]
        self.assertEqual(check_state(runs), "pending")


class AutomergeWorkflowCheckoutTests(SimpleTestCase):
    def test_every_checkout_pins_main_and_never_uses_pull_request_code(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertNotIn("pull_request_target", text)
        self.assertNotIn("\n  pull_request:\n", text)
        steps = checkout_steps(text)
        self.assertTrue(steps)
        for step in steps:
            ref = step.get("ref", "")
            self.assertIn(ref, SAFE_CHECKOUT_REFS)
            self.assertEqual(step.get("persist-credentials"), "false")
            lowered = ref.lower()
            for marker in FORBIDDEN_CHECKOUT_REFS:
                self.assertNotIn(marker, lowered)

    def test_gate_runs_after_every_pull_request_workflow(self):
        folder = WORKFLOW.parent
        listed = WORKFLOW.read_text(encoding="utf-8").split("workflows:\n", 1)[1]
        listed = listed.split("types:", 1)[0]
        for path in folder.glob("*.yml"):
            text = path.read_text(encoding="utf-8")
            if "\n  pull_request:" in text:
                name = text.splitlines()[0].removeprefix("name: ")
                with self.subTest(workflow=name):
                    self.assertIn(f"- {name}\n", listed)

    def test_label_changes_reach_the_gate_through_the_critical_workflow(self):
        text = (WORKFLOW.parent / "critical-gate.yml").read_text(encoding="utf-8")
        for event in ("opened", "synchronize", "labeled", "unlabeled"):
            self.assertIn(f"- {event}\n", text)


class AutomergeGateFlowTests(SimpleTestCase):
    def setUp(self):
        self.pr = {
            "number": 12,
            "state": "open",
            "draft": False,
            "mergeable": True,
            "node_id": "PR_node",
            "labels": [{"name": "automerge"}],
            "base": {"ref": "main", "sha": "base-sha"},
            "head": {"sha": "head-sha", "repo": {"full_name": "owner/repo"}},
        }
        self.files = [{"filename": "README.md"}]
        self.codeowners = ""
        self.event_path = self._write_event()

    def _write_event(self) -> str:
        path = "/tmp/automerge-event.json"
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"workflow_run": {"pull_requests": [{"number": 12}]}}, handle)
        return path

    def run_gate(self, checks, mergeable=True):
        self.pr["mergeable"] = mergeable
        calls = []

        def fake_request(method, url, payload=None, allow_404=False, allow_statuses=()):
            calls.append((method, url, payload))
            if url.endswith("/pulls/12") and method == "GET":
                return 200, self.pr, ""
            if "/pulls/12/files" in url:
                return 200, self.files, ""
            if "/contents/.github/CODEOWNERS" in url:
                content = base64.b64encode(self.codeowners.encode("utf-8")).decode("ascii")
                return 200, {"content": content}, ""
            if "/comments" in url and method == "GET":
                return 200, [], ""
            if "/check-runs" in url:
                return 200, {"check_runs": checks}, ""
            if url.endswith("/pulls/12/merge"):
                return 200, {"merged": True}, ""
            if url.endswith("/graphql"):
                return 200, {"data": {"enablePullRequestAutoMerge": {}}}, ""
            return 200, {}, ""

        env = {
            "GITHUB_REPOSITORY": "owner/repo",
            "GITHUB_EVENT_NAME": "workflow_run",
            "GITHUB_EVENT_PATH": self.event_path,
            "GH_TOKEN": "token",
        }
        with (
            patch.dict(os.environ, env, clear=False),
            patch("scripts.automerge_gate.request_json", side_effect=fake_request),
        ):
            main()
        return calls

    def test_green_mergeable_pull_request_is_squash_merged_with_head_sha(self):
        calls = self.run_gate(
            all_green(),
        )
        merges = [call for call in calls if call[0] == "PUT"]
        self.assertEqual(len(merges), 1)
        self.assertEqual(merges[0][2], {"merge_method": "squash", "sha": "head-sha"})
        self.assertFalse(any(call[1].endswith("/graphql") for call in calls))

    def test_pending_checks_wait_without_native_auto_merge(self):
        calls = self.run_gate([completed("Check", "success"), completed("Analyze", "success")])
        self.assertFalse(any(call[1].endswith("/graphql") for call in calls))
        self.assertFalse(any(call[0] == "PUT" for call in calls))

    def test_failed_checks_do_not_merge(self):
        calls = self.run_gate(
            all_green(Critical="failure"),
        )
        self.assertFalse(any(call[0] == "PUT" for call in calls))
        self.assertFalse(any(call[1].endswith("/graphql") for call in calls))

    def test_pull_request_that_is_not_mergeable_yet_does_not_fail(self):
        calls = self.run_gate(
            all_green(),
            mergeable=False,
        )
        self.assertFalse(any(call[0] == "PUT" for call in calls))

    def test_pull_request_that_does_not_target_main_is_left_alone(self):
        self.pr["base"]["ref"] = "cursor/other"
        calls = self.run_gate(
            all_green(),
        )
        self.assertFalse(any(call[0] == "PUT" for call in calls))

    def test_merge_starts_the_main_checks_that_github_does_not_start(self):
        calls = self.run_gate(all_green())
        started = [call[1].split("/workflows/")[1] for call in calls if "/dispatches" in call[1]]
        self.assertEqual(started, ["ci.yml/dispatches", "codeql.yml/dispatches"])
        for name in ("ci.yml", "codeql.yml"):
            text = (WORKFLOW.parent / name).read_text(encoding="utf-8")
            self.assertIn("\n  workflow_dispatch:\n", text)

    def test_nothing_is_started_when_there_is_no_merge(self):
        calls = self.run_gate(all_green(Check="failure"))
        self.assertFalse(any("/dispatches" in call[1] for call in calls))

    def test_moving_a_sensitive_file_out_of_its_folder_does_not_merge(self):
        self.codeowners = "/herd/ @jpgentil\n"
        self.files = [{"filename": "docs/models.py", "previous_filename": "herd/models.py"}]
        calls = self.run_gate(all_green())
        self.assertFalse(any(call[0] == "PUT" for call in calls))
        self.assertTrue(any(call[0] == "DELETE" for call in calls))
