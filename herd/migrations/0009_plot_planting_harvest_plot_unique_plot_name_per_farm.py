import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('herd', '0008_pasture_pasturework_and_more'),
        ('messaging', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='Plot',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=80, verbose_name='nome')),
                ('farm', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='plots', to='herd.farm', verbose_name='fazenda')),
            ],
            options={
                'verbose_name': 'talhão',
                'verbose_name_plural': 'talhões',
            },
        ),
        migrations.CreateModel(
            name='Planting',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('crop', models.CharField(max_length=80, verbose_name='cultura')),
                ('area_ha', models.DecimalField(decimal_places=2, max_digits=10, verbose_name='área (ha)')),
                ('planted_on', models.DateField(verbose_name='data de plantio')),
                ('variety', models.CharField(blank=True, max_length=80, verbose_name='variedade')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='criado em')),
                ('farm', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='plantings', to='herd.farm', verbose_name='fazenda')),
                ('source_message', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='planting', to='messaging.inboundmessage', verbose_name='mensagem')),
                ('plot', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='plantings', to='herd.plot', verbose_name='talhão')),
            ],
            options={
                'verbose_name': 'plantio',
                'verbose_name_plural': 'plantios',
                'ordering': ['-planted_on', '-id'],
            },
        ),
        migrations.CreateModel(
            name='Harvest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('crop', models.CharField(max_length=80, verbose_name='cultura')),
                ('harvested_on', models.DateField(verbose_name='data da colheita')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='criado em')),
                ('farm', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='harvests', to='herd.farm', verbose_name='fazenda')),
                ('source_message', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='harvest', to='messaging.inboundmessage', verbose_name='mensagem')),
                ('plot', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='harvests', to='herd.plot', verbose_name='talhão')),
            ],
            options={
                'verbose_name': 'colheita',
                'verbose_name_plural': 'colheitas',
                'ordering': ['-harvested_on', '-id'],
            },
        ),
        migrations.AddConstraint(
            model_name='plot',
            constraint=models.UniqueConstraint(fields=('farm', 'name'), name='unique_plot_name_per_farm'),
        ),
    ]
