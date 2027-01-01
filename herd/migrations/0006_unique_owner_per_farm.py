from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("herd", "0005_merge_0003_farm_user_roles_0004_expense_lot_set_null"),
    ]

    operations = [
        migrations.AddField(
            model_name="farmuser",
            name="auto_assigned",
            field=models.BooleanField(default=False, verbose_name="papel automático"),
        ),
        migrations.AddConstraint(
            model_name="farmuser",
            constraint=models.UniqueConstraint(
                condition=models.Q(("auto_assigned", True), ("role", "owner")),
                fields=("farm",),
                name="unique_auto_owner_per_farm",
            ),
        ),
    ]
