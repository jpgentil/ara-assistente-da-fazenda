import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('herd', '0001_initial'),
        ('messaging', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='expense',
            name='source_message',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='expense', to='messaging.inboundmessage', verbose_name='mensagem'),
        ),
        migrations.AddField(
            model_name='expense',
            name='farm',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='expenses', to='herd.farm', verbose_name='fazenda'),
        ),
        migrations.AddField(
            model_name='farmuser',
            name='farm',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='users', to='herd.farm', verbose_name='fazenda'),
        ),
        migrations.AddField(
            model_name='lot',
            name='farm',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lots', to='herd.farm', verbose_name='fazenda'),
        ),
        migrations.AddField(
            model_name='expense',
            name='lot',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='expenses', to='herd.lot', verbose_name='lote'),
        ),
        migrations.AddField(
            model_name='vaccination',
            name='farm',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='vaccinations', to='herd.farm', verbose_name='fazenda'),
        ),
        migrations.AddField(
            model_name='vaccination',
            name='lot',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='vaccinations', to='herd.lot', verbose_name='lote'),
        ),
        migrations.AddField(
            model_name='vaccination',
            name='source_message',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='vaccination', to='messaging.inboundmessage', verbose_name='mensagem'),
        ),
        migrations.AddField(
            model_name='weighing',
            name='farm',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='weighings', to='herd.farm', verbose_name='fazenda'),
        ),
        migrations.AddField(
            model_name='weighing',
            name='lot',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='weighings', to='herd.lot', verbose_name='lote'),
        ),
        migrations.AddField(
            model_name='weighing',
            name='source_message',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='weighing', to='messaging.inboundmessage', verbose_name='mensagem'),
        ),
        migrations.AddConstraint(
            model_name='lot',
            constraint=models.UniqueConstraint(fields=('farm', 'code'), name='unique_lot_code_per_farm'),
        ),
    ]
