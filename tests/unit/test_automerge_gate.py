from django.test import SimpleTestCase

from scripts.automerge_gate import owned_paths, parse_codeowners, pattern_matches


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
