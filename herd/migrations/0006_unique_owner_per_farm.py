from django.db import migrations, models


def keep_one_owner_per_farm(apps, schema_editor):
    FarmUser = apps.get_model("herd", "FarmUser")
    farm_ids = FarmUser.objects.values_list("farm_id", flat=True).distinct()
    for farm_id in farm_ids:
        owners = list(FarmUser.objects.filter(farm_id=farm_id, role="owner").order_by("id"))
        for extra in owners[1:]:
            extra.role = "worker"
            extra.save(update_fields=["role"])


class Migration(migrations.Migration):
    dependencies = [
        ("herd", "0005_merge_0003_farm_user_roles_0004_expense_lot_set_null"),
    ]

    operations = [
        migrations.RunPython(keep_one_owner_per_farm, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="farmuser",
            constraint=models.UniqueConstraint(
                condition=models.Q(("role", "owner")),
                fields=("farm",),
                name="unique_owner_per_farm",
            ),
        ),
    ]
