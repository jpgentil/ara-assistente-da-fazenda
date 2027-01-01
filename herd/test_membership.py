from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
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


class FarmMembershipRaceTests(TransactionTestCase):
    def test_two_simultaneous_first_users_do_not_both_become_owner(self):
        farm = Farm.objects.create(name="Fazenda Corrida")

        def create_user(index):
            connection.close()
            return FarmUser.objects.create(
                farm=farm,
                name=f"Pessoa {index}",
                phone=f"55959910004{index:02d}",
            )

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
