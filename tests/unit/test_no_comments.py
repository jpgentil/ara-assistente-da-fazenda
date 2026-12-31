from pathlib import Path

from django.test import SimpleTestCase

from scripts.check_no_comments import collect


class NoCommentsCheckTests(SimpleTestCase):
    def test_repository_has_no_comments(self):
        findings = collect()
        self.assertEqual(findings, [], [item.message() for item in findings])

    def test_checker_script_exists(self):
        self.assertTrue(Path("scripts/check_no_comments.py").is_file())
