from django.db import models


class InboundMessage(models.Model):
    class Status(models.TextChoices):
        RECEIVED = "received", "recebida"
        NEEDS_INFO = "needs_info", "faltam dados"
        AWAITING_CONFIRMATION = "awaiting_confirmation", "aguardando confirmação"
        SAVED = "saved", "salva"
        REJECTED = "rejected", "recusada"
        IGNORED = "ignored", "ignorada"
        FAILED = "failed", "falhou"
        DUPLICATE = "duplicate", "duplicada"

    external_id = models.CharField("id externo", max_length=128, unique=True)
    farm = models.ForeignKey(
        "herd.Farm",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="messages",
        verbose_name="fazenda",
    )
    farm_user = models.ForeignKey(
        "herd.FarmUser",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="messages",
        verbose_name="usuário",
    )
    phone = models.CharField("telefone", max_length=32)
    original_text = models.TextField("texto original", blank=True)
    transcription = models.TextField("transcrição", blank=True)
    audio_ref = models.CharField("áudio", max_length=255, blank=True)
    status = models.CharField(
        "situação", max_length=32, choices=Status.choices, default=Status.RECEIVED
    )
    reply_text = models.TextField("resposta", blank=True)
    created_at = models.DateTimeField("recebida em", auto_now_add=True)

    class Meta:
        verbose_name = "mensagem recebida"
        verbose_name_plural = "mensagens recebidas"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.external_id} ({self.status})"


class Conversation(models.Model):
    class State(models.TextChoices):
        IDLE = "idle", "livre"
        COLLECTING = "collecting", "coletando"
        CONFIRMING = "confirming", "confirmando"
        CORRECTING = "correcting", "corrigindo"

    farm_user = models.OneToOneField(
        "herd.FarmUser",
        on_delete=models.CASCADE,
        related_name="conversation",
        verbose_name="usuário",
    )
    state = models.CharField(
        "estado", max_length=32, choices=State.choices, default=State.IDLE
    )
    draft = models.JSONField("rascunho", default=dict, blank=True)
    pending_field = models.CharField("campo pendente", max_length=40, blank=True)
    source_message = models.ForeignKey(
        InboundMessage,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="conversations",
        verbose_name="mensagem de origem",
    )
    updated_at = models.DateTimeField("atualizada em", auto_now=True)

    class Meta:
        verbose_name = "conversa"
        verbose_name_plural = "conversas"

    def __str__(self):
        return f"{self.farm_user} ({self.state})"
