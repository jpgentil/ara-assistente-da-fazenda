from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='Expense',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('category', models.CharField(max_length=80, verbose_name='categoria')),
                ('amount', models.DecimalField(decimal_places=2, max_digits=12, verbose_name='valor')),
                ('spent_on', models.DateField(verbose_name='data')),
                ('due_on', models.DateField(blank=True, null=True, verbose_name='vencimento')),
                ('paid', models.BooleanField(verbose_name='paga')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='criada em')),
            ],
            options={
                'verbose_name': 'despesa',
                'verbose_name_plural': 'despesas',
                'ordering': ['-spent_on', '-id'],
            },
        ),
        migrations.CreateModel(
            name='Farm',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=120, verbose_name='nome')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='criada em')),
            ],
            options={
                'verbose_name': 'fazenda',
                'verbose_name_plural': 'fazendas',
            },
        ),
        migrations.CreateModel(
            name='FarmUser',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=120, verbose_name='nome')),
                ('phone', models.CharField(max_length=32, unique=True, verbose_name='telefone')),
                ('is_active', models.BooleanField(default=True, verbose_name='ativo')),
            ],
            options={
                'verbose_name': 'usuário',
                'verbose_name_plural': 'usuários',
            },
        ),
        migrations.CreateModel(
            name='Lot',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=80, verbose_name='nome')),
                ('code', models.PositiveIntegerField(verbose_name='número')),
                ('head_count', models.PositiveIntegerField(verbose_name='cabeças')),
                ('entry_date', models.DateField(verbose_name='data de entrada')),
                ('entry_avg_weight_kg', models.DecimalField(decimal_places=2, max_digits=8, verbose_name='peso médio de entrada (kg)')),
            ],
            options={
                'verbose_name': 'lote',
                'verbose_name_plural': 'lotes',
            },
        ),
        migrations.CreateModel(
            name='Vaccination',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('product', models.CharField(max_length=120, verbose_name='produto')),
                ('applied_on', models.DateField(verbose_name='data aplicada')),
                ('next_dose_on', models.DateField(verbose_name='próxima dose')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='criada em')),
            ],
            options={
                'verbose_name': 'vacina',
                'verbose_name_plural': 'vacinas',
                'ordering': ['-applied_on', '-id'],
            },
        ),
        migrations.CreateModel(
            name='Weighing',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('weighed_on', models.DateField(verbose_name='data')),
                ('avg_weight_kg', models.DecimalField(decimal_places=2, max_digits=8, verbose_name='peso médio (kg)')),
                ('heads_weighed', models.PositiveIntegerField(verbose_name='cabeças pesadas')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='criada em')),
            ],
            options={
                'verbose_name': 'pesagem',
                'verbose_name_plural': 'pesagens',
                'ordering': ['-weighed_on', '-id'],
            },
        ),
    ]
