from django.db.migrations.loader import MigrationLoader
from django.test import SimpleTestCase


class MigrationLeafTests(SimpleTestCase):
    def test_each_app_has_a_single_migration_leaf(self):
        loader = MigrationLoader(None, ignore_no_migrations=True)
        leaves_by_app = {}
        for app_label, name in loader.graph.leaf_nodes():
            leaves_by_app.setdefault(app_label, []).append(name)
        conflicts = {
            app_label: sorted(names) for app_label, names in leaves_by_app.items() if len(names) > 1
        }
        self.assertEqual(conflicts, {})
        self.assertEqual(loader.detect_conflicts(), {})
