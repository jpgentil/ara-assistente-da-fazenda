import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('herd', '0002_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='FarmPhoneSession',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('phone', models.CharField(max_length=32, unique=True, verbose_name='telefone')),
                ('choosing_farm', models.BooleanField(default=False, verbose_name='escolhendo fazenda')),
            ],
            options={
                'verbose_name': 'sessão do telefone',
                'verbose_name_plural': 'sessões do telefone',
            },
        ),
        migrations.AddField(
            model_name='farmuser',
            name='role',
            field=models.CharField(choices=[('owner', 'dono'), ('manager', 'gerente'), ('worker', 'funcionário')], default='owner', max_length=16, verbose_name='papel'),
        ),
        migrations.AlterField(
            model_name='farmuser',
            name='role',
            field=models.CharField(blank=True, choices=[('owner', 'dono'), ('manager', 'gerente'), ('worker', 'funcionário')], max_length=16, verbose_name='papel'),
        ),
        migrations.AlterField(
            model_name='farmuser',
            name='phone',
            field=models.CharField(max_length=32, verbose_name='telefone'),
        ),
        migrations.AddConstraint(
            model_name='farmuser',
            constraint=models.UniqueConstraint(fields=('farm', 'phone'), name='unique_phone_per_farm'),
        ),
        migrations.AddField(
            model_name='farmphonesession',
            name='farm_user',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='phone_sessions', to='herd.farmuser', verbose_name='usuário'),
        ),
    ]
