import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('herd', '0002_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='expense',
            name='lot',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='expenses', to='herd.lot', verbose_name='lote'),
        ),
    ]
