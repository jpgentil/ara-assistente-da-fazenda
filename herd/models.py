from django.core.exceptions import ValidationError
from django.db import models


class Farm(models.Model):
    name = models.CharField("nome", max_length=120)
    created_at = models.DateTimeField("criada em", auto_now_add=True)

    class Meta:
        verbose_name = "fazenda"
        verbose_name_plural = "fazendas"

    def __str__(self):
        return self.name


class FarmUser(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "dono"
        MANAGER = "manager", "gerente"
        WORKER = "worker", "funcionário"

    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="users", verbose_name="fazenda"
    )
    name = models.CharField("nome", max_length=120)
    phone = models.CharField("telefone", max_length=32)
    role = models.CharField("papel", max_length=16, choices=Role.choices, blank=True)
    auto_assigned = models.BooleanField("papel automático", default=False)
    is_active = models.BooleanField("ativo", default=True)

    class Meta:
        verbose_name = "usuário"
        verbose_name_plural = "usuários"
        constraints = [
            models.UniqueConstraint(fields=["farm", "phone"], name="unique_phone_per_farm"),
            models.UniqueConstraint(
                fields=["farm"],
                condition=models.Q(role="owner", auto_assigned=True),
                name="unique_auto_owner_per_farm",
            ),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding:
            from herd.membership import save_new_membership

            save_new_membership(self, *args, **kwargs)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.phone})"


class FarmPhoneSession(models.Model):
    phone = models.CharField("telefone", max_length=32, unique=True)
    farm_user = models.ForeignKey(
        FarmUser,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="phone_sessions",
        verbose_name="usuário",
    )
    choosing_farm = models.BooleanField("escolhendo fazenda", default=False)

    class Meta:
        verbose_name = "sessão do telefone"
        verbose_name_plural = "sessões do telefone"

    def __str__(self):
        return self.phone


class Lot(models.Model):
    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="lots", verbose_name="fazenda"
    )
    name = models.CharField("nome", max_length=80)
    code = models.PositiveIntegerField("número")
    head_count = models.PositiveIntegerField("cabeças")
    entry_date = models.DateField("data de entrada")
    entry_avg_weight_kg = models.DecimalField(
        "peso médio de entrada (kg)", max_digits=8, decimal_places=2
    )

    class Meta:
        verbose_name = "lote"
        verbose_name_plural = "lotes"
        constraints = [
            models.UniqueConstraint(fields=["farm", "code"], name="unique_lot_code_per_farm")
        ]

    def __str__(self):
        return f"{self.name} — {self.farm}"


class Weighing(models.Model):
    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="weighings", verbose_name="fazenda"
    )
    lot = models.ForeignKey(
        Lot, on_delete=models.CASCADE, related_name="weighings", verbose_name="lote"
    )
    weighed_on = models.DateField("data")
    avg_weight_kg = models.DecimalField("peso médio (kg)", max_digits=8, decimal_places=2)
    heads_weighed = models.PositiveIntegerField("cabeças pesadas")
    source_message = models.OneToOneField(
        "messaging.InboundMessage",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="weighing",
        verbose_name="mensagem",
    )
    created_at = models.DateTimeField("criada em", auto_now_add=True)

    class Meta:
        verbose_name = "pesagem"
        verbose_name_plural = "pesagens"
        ordering = ["-weighed_on", "-id"]

    def __str__(self):
        return f"{self.lot} {self.weighed_on} {self.avg_weight_kg} kg"


class Handling(models.Model):
    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="handlings", verbose_name="fazenda"
    )
    lot = models.ForeignKey(
        Lot, on_delete=models.CASCADE, related_name="handlings", verbose_name="lote"
    )
    kind = models.CharField("manejo", max_length=120)
    done_on = models.DateField("data")
    source_message = models.OneToOneField(
        "messaging.InboundMessage",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="handling",
        verbose_name="mensagem",
    )
    created_at = models.DateTimeField("criado em", auto_now_add=True)

    class Meta:
        verbose_name = "manejo"
        verbose_name_plural = "manejos"
        ordering = ["-done_on", "-id"]

    def __str__(self):
        return f"{self.kind} — {self.lot}"

    def clean(self):
        super().clean()
        if self.lot_id and self.farm_id and self.lot.farm_id != self.farm_id:
            raise ValidationError({"lot": "Este lote não é desta fazenda."})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class Pasture(models.Model):
    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="pastures", verbose_name="fazenda"
    )
    name = models.CharField("nome", max_length=80)

    class Meta:
        verbose_name = "pasto"
        verbose_name_plural = "pastos"
        constraints = [
            models.UniqueConstraint(fields=["farm", "name"], name="unique_pasture_name_per_farm")
        ]

    def __str__(self):
        return f"{self.name} — {self.farm}"


class PastureWork(models.Model):
    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="pasture_works", verbose_name="fazenda"
    )
    pasture = models.ForeignKey(
        Pasture, on_delete=models.CASCADE, related_name="works", verbose_name="pasto"
    )
    lot = models.ForeignKey(
        Lot,
        on_delete=models.SET_NULL,
        related_name="pasture_works",
        verbose_name="lote",
        null=True,
        blank=True,
    )
    kind = models.CharField("manejo", max_length=40)
    worked_on = models.DateField("data")
    source_message = models.OneToOneField(
        "messaging.InboundMessage",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pasture_work",
        verbose_name="mensagem",
    )
    created_at = models.DateTimeField("criado em", auto_now_add=True)

    class Meta:
        verbose_name = "manejo de pasto"
        verbose_name_plural = "manejos de pasto"
        ordering = ["-worked_on", "-id"]

    def __str__(self):
        return f"{self.kind} — {self.pasture}"

    def clean(self):
        super().clean()
        if self.pasture_id and self.farm_id and self.pasture.farm_id != self.farm_id:
            raise ValidationError({"pasture": "Este pasto não é desta fazenda."})
        if self.lot_id and self.farm_id and self.lot.farm_id != self.farm_id:
            raise ValidationError({"lot": "Este lote não é desta fazenda."})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class Plot(models.Model):
    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="plots", verbose_name="fazenda"
    )
    name = models.CharField("nome", max_length=80)

    class Meta:
        verbose_name = "talhão"
        verbose_name_plural = "talhões"
        constraints = [
            models.UniqueConstraint(fields=["farm", "name"], name="unique_plot_name_per_farm")
        ]

    def __str__(self):
        return f"{self.name} — {self.farm}"


class Planting(models.Model):
    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="plantings", verbose_name="fazenda"
    )
    plot = models.ForeignKey(
        Plot, on_delete=models.CASCADE, related_name="plantings", verbose_name="talhão"
    )
    crop = models.CharField("cultura", max_length=80)
    area_ha = models.DecimalField("área (ha)", max_digits=10, decimal_places=2)
    planted_on = models.DateField("data de plantio")
    variety = models.CharField("variedade", max_length=80, blank=True)
    source_message = models.OneToOneField(
        "messaging.InboundMessage",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="planting",
        verbose_name="mensagem",
    )
    created_at = models.DateTimeField("criado em", auto_now_add=True)

    class Meta:
        verbose_name = "plantio"
        verbose_name_plural = "plantios"
        ordering = ["-planted_on", "-id"]

    def __str__(self):
        return f"{self.crop} — {self.plot}"

    def clean(self):
        super().clean()
        if self.plot_id and self.farm_id and self.plot.farm_id != self.farm_id:
            raise ValidationError({"plot": "Este talhão não é desta fazenda."})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class Harvest(models.Model):
    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="harvests", verbose_name="fazenda"
    )
    plot = models.ForeignKey(
        Plot, on_delete=models.CASCADE, related_name="harvests", verbose_name="talhão"
    )
    crop = models.CharField("cultura", max_length=80)
    harvested_on = models.DateField("data da colheita")
    source_message = models.OneToOneField(
        "messaging.InboundMessage",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="harvest",
        verbose_name="mensagem",
    )
    created_at = models.DateTimeField("criado em", auto_now_add=True)

    class Meta:
        verbose_name = "colheita"
        verbose_name_plural = "colheitas"
        ordering = ["-harvested_on", "-id"]

    def __str__(self):
        return f"{self.crop} — {self.plot}"

    def clean(self):
        super().clean()
        if self.plot_id and self.farm_id and self.plot.farm_id != self.farm_id:
            raise ValidationError({"plot": "Este talhão não é desta fazenda."})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class Vaccination(models.Model):
    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="vaccinations", verbose_name="fazenda"
    )
    lot = models.ForeignKey(
        Lot, on_delete=models.CASCADE, related_name="vaccinations", verbose_name="lote"
    )
    product = models.CharField("produto", max_length=120)
    applied_on = models.DateField("data aplicada")
    next_dose_on = models.DateField("próxima dose")
    source_message = models.OneToOneField(
        "messaging.InboundMessage",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="vaccination",
        verbose_name="mensagem",
    )
    created_at = models.DateTimeField("criada em", auto_now_add=True)

    class Meta:
        verbose_name = "vacina"
        verbose_name_plural = "vacinas"
        ordering = ["-applied_on", "-id"]

    def __str__(self):
        return f"{self.product} — {self.lot}"


class Expense(models.Model):
    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="expenses", verbose_name="fazenda"
    )
    lot = models.ForeignKey(
        Lot,
        on_delete=models.SET_NULL,
        related_name="expenses",
        verbose_name="lote",
        null=True,
        blank=True,
    )
    category = models.CharField("categoria", max_length=80)
    amount = models.DecimalField("valor", max_digits=12, decimal_places=2)
    spent_on = models.DateField("data")
    due_on = models.DateField("vencimento", null=True, blank=True)
    paid = models.BooleanField("paga")
    source_message = models.OneToOneField(
        "messaging.InboundMessage",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="expense",
        verbose_name="mensagem",
    )
    created_at = models.DateTimeField("criada em", auto_now_add=True)

    class Meta:
        verbose_name = "despesa"
        verbose_name_plural = "despesas"
        ordering = ["-spent_on", "-id"]

    def __str__(self):
        target = self.lot if self.lot_id else self.farm
        return f"{self.category} {self.amount} — {target}"

    def clean(self):
        super().clean()
        if self.lot_id and self.farm_id and self.lot.farm_id != self.farm_id:
            raise ValidationError({"lot": "Este lote não é desta fazenda."})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
