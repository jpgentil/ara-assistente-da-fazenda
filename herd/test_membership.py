import os
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.db import IntegrityError, OperationalError, connection, connections, transaction
from django.db.models import Model
from django.test import TestCase, TransactionTestCase

from herd.models import Farm, FarmUser, Lot


class FarmMembershipRoleTests(TestCase):
    def test_role_field_has_no_owner_default(self):
        field = FarmUser._meta.get_field("role")
        self.assertFalse(field.has_default())

    def test_first_user_on_a_farm_becomes_owner(self):
        farm = Farm.objects.create(name="Fazenda Nova")
        user = FarmUser.objects.create(
            farm=farm,
            name="Primeiro",
            phone="5595991000301",
        )
        self.assertEqual(user.role, FarmUser.Role.OWNER)

    def test_later_users_on_the_same_farm_become_workers(self):
        farm = Farm.objects.create(name="Fazenda Nova")
        FarmUser.objects.create(farm=farm, name="Primeiro", phone="5595991000301")
        second = FarmUser.objects.create(
            farm=farm,
            name="Segundo",
            phone="5595991000302",
        )
        third = FarmUser.objects.create(
            farm=farm,
            name="Terceiro",
            phone="5595991000303",
        )
        self.assertEqual(second.role, FarmUser.Role.WORKER)
        self.assertEqual(third.role, FarmUser.Role.WORKER)
        self.assertEqual(FarmUser.objects.filter(farm=farm, role=FarmUser.Role.OWNER).count(), 1)

    def test_first_user_on_another_farm_becomes_owner(self):
        first_farm = Farm.objects.create(name="Fazenda A")
        second_farm = Farm.objects.create(name="Fazenda B")
        FarmUser.objects.create(farm=first_farm, name="A", phone="5595991000301")
        other = FarmUser.objects.create(farm=second_farm, name="B", phone="5595991000302")
        self.assertEqual(other.role, FarmUser.Role.OWNER)

    def test_seed_demo_keeps_the_first_user_as_owner(self):
        call_command("seed_demo", verbosity=0)
        user = FarmUser.objects.get(phone="5595991000001")
        self.assertEqual(user.role, FarmUser.Role.OWNER)
        self.assertEqual(Lot.objects.filter(farm=user.farm, code=1).count(), 1)

    def test_existing_manual_owners_can_share_a_farm(self):
        farm = Farm.objects.create(name="Fazenda Dois Donos")
        FarmUser.objects.create(
            farm=farm,
            name="Dono",
            phone="5595991000501",
            role=FarmUser.Role.OWNER,
        )
        FarmUser.objects.create(
            farm=farm,
            name="Outro Dono",
            phone="5595991000502",
            role=FarmUser.Role.OWNER,
        )
        self.assertEqual(FarmUser.objects.filter(farm=farm, role=FarmUser.Role.OWNER).count(), 2)

    def test_database_rejects_a_second_automatic_owner_on_the_same_farm(self):
        farm = Farm.objects.create(name="Fazenda Auto")
        first = FarmUser.objects.create(
            farm=farm,
            name="Primeiro",
            phone="5595991000501",
        )
        self.assertEqual(first.role, FarmUser.Role.OWNER)
        self.assertTrue(first.auto_assigned)
        with self.assertRaises(IntegrityError), transaction.atomic():
            FarmUser.objects.create(
                farm=farm,
                name="Segundo Auto",
                phone="5595991000502",
                role=FarmUser.Role.OWNER,
                auto_assigned=True,
            )
        self.assertEqual(
            FarmUser.objects.filter(
                farm=farm, role=FarmUser.Role.OWNER, auto_assigned=True
            ).count(),
            1,
        )


class FarmMembershipRetryTests(TestCase):
    def _create_after_errors(self, errors):
        farm = Farm.objects.create(name="Fazenda Retry")
        real = Farm.objects.select_for_update
        calls = {"count": 0}

        def flaky(*args, **kwargs):
            calls["count"] += 1
            if calls["count"] <= len(errors):
                raise errors[calls["count"] - 1]
            return real(*args, **kwargs)

        with patch.object(Farm.objects, "select_for_update", side_effect=flaky):
            user = FarmUser.objects.create(
                farm=farm,
                name="Primeiro",
                phone="5595991000601",
            )
        return user, calls["count"]

    def test_sqlite_locked_error_is_retried_until_membership_saves(self):
        user, calls = self._create_after_errors([OperationalError("database is locked")])
        self.assertEqual(user.role, FarmUser.Role.OWNER)
        self.assertEqual(FarmUser.objects.filter(phone="5595991000601").count(), 1)
        self.assertEqual(calls, 2)

    def test_postgres_serialization_failure_is_retried_until_membership_saves(self):
        error = OperationalError("could not serialize access due to concurrent update")
        error.__cause__ = type("SerializationFailure", (Exception,), {"sqlstate": "40001"})()
        user, calls = self._create_after_errors([error])
        self.assertEqual(user.role, FarmUser.Role.OWNER)
        self.assertEqual(calls, 2)

    def test_postgres_deadlock_is_retried_until_membership_saves(self):
        error = OperationalError("deadlock detected")
        error.__cause__ = type("DeadlockDetected", (Exception,), {"sqlstate": "40P01"})()
        user, calls = self._create_after_errors([error])
        self.assertEqual(user.role, FarmUser.Role.OWNER)
        self.assertEqual(calls, 2)

    def test_retry_chooses_the_automatic_role_again(self):
        real_save = Model.save
        for index, role in enumerate(FarmUser.Role.values):
            farm = Farm.objects.create(name=f"Fazenda Papel {index}")
            failures = [OperationalError("database is locked")]

            def flaky_save(instance, *args, failures=failures, **kwargs):
                if getattr(instance, "name", "") == "Novo" and failures:
                    raise failures.pop()
                return real_save(instance, *args, **kwargs)

            def other_user_joins(_, farm=farm, role=role, index=index):
                FarmUser.objects.create(
                    farm=farm, name="Outro", phone=f"559599100071{index}", role=role
                )

            with (
                self.subTest(role=role),
                patch.object(Model, "save", flaky_save),
                patch("herd.membership.time.sleep", other_user_joins),
            ):
                user = FarmUser.objects.create(farm=farm, name="Novo", phone=f"559599100072{index}")
                self.assertEqual(user.role, FarmUser.Role.WORKER)
                user.refresh_from_db()
                self.assertEqual(user.role, FarmUser.Role.WORKER)

    def test_missing_table_error_is_not_retried(self):
        farm = Farm.objects.create(name="Fazenda Sem Tabela")
        calls = {"count": 0}

        def boom(*args, **kwargs):
            calls["count"] += 1
            raise OperationalError("no such table: herd_farm")

        with (
            patch.object(Farm.objects, "select_for_update", side_effect=boom),
            self.assertRaises(OperationalError),
        ):
            FarmUser.objects.create(
                farm=farm,
                name="Primeiro",
                phone="5595991000602",
            )
        self.assertEqual(calls["count"], 1)
        self.assertFalse(FarmUser.objects.filter(farm=farm).exists())

    def test_closed_connection_error_is_not_retried(self):
        farm = Farm.objects.create(name="Fazenda Sem Conexao")
        calls = {"count": 0}

        def boom(*args, **kwargs):
            calls["count"] += 1
            raise OperationalError("server closed the connection unexpectedly")

        with (
            patch.object(Farm.objects, "select_for_update", side_effect=boom),
            self.assertRaises(OperationalError),
        ):
            FarmUser.objects.create(
                farm=farm,
                name="Primeiro",
                phone="5595991000603",
            )
        self.assertEqual(calls["count"], 1)
        self.assertFalse(FarmUser.objects.filter(farm=farm).exists())


class FarmMembershipRaceTests(TransactionTestCase):
    def setUp(self):
        self._sqlite_race_path = None
        self._sqlite_memory_name = None
        if connection.vendor != "sqlite":
            return
        descriptor, path = tempfile.mkstemp(suffix=".sqlite3")
        os.close(descriptor)
        self._sqlite_race_path = path
        self._sqlite_memory_name = connection.settings_dict["NAME"]
        self._sqlite_memory_keepalive = sqlite3.connect(
            self._sqlite_memory_name,
            uri=True,
            check_same_thread=False,
        )
        self._point_sqlite_at(f"file:{self._sqlite_race_path}")
        call_command("migrate", verbosity=0, interactive=False)

    def tearDown(self):
        if self._sqlite_race_path is None:
            return
        self._point_sqlite_at(self._sqlite_memory_name)
        self.assertIn("herd_farm", connection.introspection.table_names())
        self._sqlite_memory_keepalive.close()
        Path(self._sqlite_race_path).unlink(missing_ok=True)

    def _point_sqlite_at(self, name):
        if connection.connection is not None:
            connection.connection.close()
            connection.connection = None
        connection.close()
        connection.settings_dict["NAME"] = name
        connections.databases["default"]["NAME"] = name
        settings.DATABASES["default"]["NAME"] = name

    def test_two_simultaneous_first_users_do_not_both_become_owner(self):
        farm = Farm.objects.create(name="Fazenda Corrida")

        def create_user(index):
            connection.close()
            try:
                return FarmUser.objects.create(
                    farm=farm,
                    name=f"Pessoa {index}",
                    phone=f"55959910004{index:02d}",
                )
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            users = list(pool.map(create_user, (1, 2)))

        roles = sorted(user.role for user in FarmUser.objects.filter(farm=farm))
        self.assertEqual(roles, [FarmUser.Role.OWNER, FarmUser.Role.WORKER])
        self.assertEqual(len(users), 2)
        self.assertEqual(
            FarmUser.objects.filter(farm=farm, role=FarmUser.Role.OWNER).count(),
            1,
        )
        Lot.objects.create(
            farm=farm,
            name="Lote 1",
            code=1,
            head_count=10,
            entry_date=date(2026, 9, 1),
            entry_avg_weight_kg=Decimal("300"),
        )
