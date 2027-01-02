import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('herd', '0006_unique_owner_per_farm'),
        ('messaging', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='Handling',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(max_length=120, verbose_name='manejo')),
                ('done_on', models.DateField(verbose_name='data')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='criado em')),
                ('farm', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='handlings', to='herd.farm', verbose_name='fazenda')),
                ('lot', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='handlings', to='herd.lot', verbose_name='lote')),
                ('source_message', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='handling', to='messaging.inboundmessage', verbose_name='mensagem')),
            ],
            options={
                'verbose_name': 'manejo',
                'verbose_name_plural': 'manejos',
                'ordering': ['-done_on', '-id'],
            },
        ),
    ]
