import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('herd', '0007_handling'),
        ('messaging', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='Pasture',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=80, verbose_name='nome')),
                ('farm', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='pastures', to='herd.farm', verbose_name='fazenda')),
            ],
            options={
                'verbose_name': 'pasto',
                'verbose_name_plural': 'pastos',
            },
        ),
        migrations.CreateModel(
            name='PastureWork',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(max_length=40, verbose_name='manejo')),
                ('worked_on', models.DateField(verbose_name='data')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='criado em')),
                ('farm', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='pasture_works', to='herd.farm', verbose_name='fazenda')),
                ('lot', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='pasture_works', to='herd.lot', verbose_name='lote')),
                ('pasture', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='works', to='herd.pasture', verbose_name='pasto')),
                ('source_message', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='pasture_work', to='messaging.inboundmessage', verbose_name='mensagem')),
            ],
            options={
                'verbose_name': 'manejo de pasto',
                'verbose_name_plural': 'manejos de pasto',
                'ordering': ['-worked_on', '-id'],
            },
        ),
        migrations.AddConstraint(
            model_name='pasture',
            constraint=models.UniqueConstraint(fields=('farm', 'name'), name='unique_pasture_name_per_farm'),
        ),
    ]
