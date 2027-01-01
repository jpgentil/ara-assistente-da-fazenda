from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class FarmUserRoleMigrationTests(TransactionTestCase):
    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_existing_farm_users_become_owners(self):
        migrate_from = [("herd", "0002_initial"), ("messaging", "0001_initial")]
        executor = MigrationExecutor(connection)
        executor.migrate(migrate_from)
        old_apps = executor.loader.project_state(migrate_from).apps
        Farm = old_apps.get_model("herd", "Farm")
        FarmUser = old_apps.get_model("herd", "FarmUser")
        farm = Farm.objects.create(name="Fazenda Antiga")
        FarmUser.objects.create(
            farm=farm,
            name="Usuario Antigo",
            phone="5595991000088",
            is_active=True,
        )

        executor = MigrationExecutor(connection)
        migrate_to = executor.loader.graph.leaf_nodes()
        executor.migrate(migrate_to)
        new_apps = executor.loader.project_state(migrate_to).apps
        NewFarmUser = new_apps.get_model("herd", "FarmUser")
        user = NewFarmUser.objects.get(phone="5595991000088")
        self.assertEqual(user.role, "owner")
        self.assertEqual(user.farm.name, "Fazenda Antiga")
