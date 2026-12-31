import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('herd', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='InboundMessage',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('external_id', models.CharField(max_length=128, unique=True, verbose_name='id externo')),
                ('phone', models.CharField(max_length=32, verbose_name='telefone')),
                ('original_text', models.TextField(blank=True, verbose_name='texto original')),
                ('transcription', models.TextField(blank=True, verbose_name='transcrição')),
                ('audio_ref', models.CharField(blank=True, max_length=255, verbose_name='áudio')),
                ('status', models.CharField(choices=[('received', 'recebida'), ('needs_info', 'faltam dados'), ('awaiting_confirmation', 'aguardando confirmação'), ('saved', 'salva'), ('rejected', 'recusada'), ('ignored', 'ignorada'), ('failed', 'falhou'), ('duplicate', 'duplicada')], default='received', max_length=32, verbose_name='situação')),
                ('reply_text', models.TextField(blank=True, verbose_name='resposta')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='recebida em')),
                ('farm', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='messages', to='herd.farm', verbose_name='fazenda')),
                ('farm_user', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='messages', to='herd.farmuser', verbose_name='usuário')),
            ],
            options={
                'verbose_name': 'mensagem recebida',
                'verbose_name_plural': 'mensagens recebidas',
                'ordering': ['-created_at', '-id'],
            },
        ),
        migrations.CreateModel(
            name='Conversation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('state', models.CharField(choices=[('idle', 'livre'), ('collecting', 'coletando'), ('confirming', 'confirmando'), ('correcting', 'corrigindo')], default='idle', max_length=32, verbose_name='estado')),
                ('draft', models.JSONField(blank=True, default=dict, verbose_name='rascunho')),
                ('pending_field', models.CharField(blank=True, max_length=40, verbose_name='campo pendente')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='atualizada em')),
                ('farm_user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='conversation', to='herd.farmuser', verbose_name='usuário')),
                ('source_message', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='conversations', to='messaging.inboundmessage', verbose_name='mensagem de origem')),
            ],
            options={
                'verbose_name': 'conversa',
                'verbose_name_plural': 'conversas',
            },
        ),
    ]
