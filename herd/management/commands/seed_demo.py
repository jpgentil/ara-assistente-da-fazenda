from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand

from herd.models import Farm, FarmUser, Lot


class Command(BaseCommand):
    help = "Create the demo farm, user, and Lot 1 used by the local simulator."

    def handle(self, *args, **options):
        farm, _ = Farm.objects.get_or_create(name="Fazenda Demo")
        user, _ = FarmUser.objects.get_or_create(
            phone="5595991000001",
            farm=farm,
            defaults={
                "name": "Fazendeiro Demo",
                "is_active": True,
                "role": FarmUser.Role.OWNER,
            },
        )
        if user.role != FarmUser.Role.OWNER:
            user.role = FarmUser.Role.OWNER
            user.save(update_fields=["role"])
        lot, created = Lot.objects.get_or_create(
            farm=farm,
            code=1,
            defaults={
                "name": "Lote 1",
                "head_count": 50,
                "entry_date": date(2026, 10, 1),
                "entry_avg_weight_kg": Decimal("320.00"),
            },
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Farm {farm.name}, phone {user.phone}, lot {lot.name}"
                + (" (created)" if created else "")
            )
        )
