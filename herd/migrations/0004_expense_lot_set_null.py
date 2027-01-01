import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('herd', '0003_expense_lot_optional'),
    ]

    operations = [
        migrations.AlterField(
            model_name='expense',
            name='lot',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='expenses', to='herd.lot', verbose_name='lote'),
        ),
    ]
