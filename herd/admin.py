from django import forms
from django.contrib import admin

from herd.models import (
    Expense,
    Farm,
    FarmUser,
    Handling,
    Harvest,
    Lot,
    Pasture,
    PastureWork,
    Planting,
    Plot,
    Vaccination,
    Weighing,
)


class FarmLotAdminForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        farm_id = _valid_farm_id(self.data.get("farm") if self.is_bound else None)
        if farm_id is None:
            farm_id = self.instance.farm_id
        if farm_id:
            self.fields["lot"].queryset = Lot.objects.filter(farm_id=farm_id)


class ExpenseAdminForm(FarmLotAdminForm):
    class Meta:
        model = Expense
        fields = "__all__"


class HandlingAdminForm(FarmLotAdminForm):
    class Meta:
        model = Handling
        fields = "__all__"


class PastureWorkAdminForm(forms.ModelForm):
    class Meta:
        model = PastureWork
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        farm_id = _valid_farm_id(self.data.get("farm") if self.is_bound else None)
        if farm_id is None:
            farm_id = self.instance.farm_id
        if farm_id:
            self.fields["lot"].queryset = Lot.objects.filter(farm_id=farm_id)
            self.fields["pasture"].queryset = Pasture.objects.filter(farm_id=farm_id)


class FarmPlotAdminForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        farm_id = _valid_farm_id(self.data.get("farm") if self.is_bound else None)
        if farm_id is None:
            farm_id = self.instance.farm_id
        if farm_id:
            self.fields["plot"].queryset = Plot.objects.filter(farm_id=farm_id)


class PlantingAdminForm(FarmPlotAdminForm):
    class Meta:
        model = Planting
        fields = "__all__"


class HarvestAdminForm(FarmPlotAdminForm):
    class Meta:
        model = Harvest
        fields = "__all__"


def _valid_farm_id(value):
    if value in (None, ""):
        return None
    try:
        farm_id = int(value)
    except (TypeError, ValueError):
        return None
    if farm_id <= 0:
        return None
    return farm_id


@admin.register(Farm)
class FarmAdmin(admin.ModelAdmin):
    search_fields = ["name"]


@admin.register(FarmUser)
class FarmUserAdmin(admin.ModelAdmin):
    list_display = ["name", "phone", "farm", "role", "is_active"]
    list_filter = ["farm", "role", "is_active"]
    search_fields = ["name", "phone"]


@admin.register(Plot)
class PlotAdmin(admin.ModelAdmin):
    list_display = ["name", "farm"]
    list_filter = ["farm"]
    search_fields = ["name"]


@admin.register(Pasture)
class PastureAdmin(admin.ModelAdmin):
    list_display = ["name", "farm"]
    list_filter = ["farm"]
    search_fields = ["name"]


@admin.register(Lot)
class LotAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "farm", "head_count", "entry_date", "entry_avg_weight_kg"]
    list_filter = ["farm"]
    search_fields = ["name"]


@admin.register(Weighing)
class WeighingAdmin(admin.ModelAdmin):
    list_display = ["lot", "farm", "weighed_on", "avg_weight_kg", "heads_weighed"]
    list_filter = ["farm", "lot"]


@admin.register(Vaccination)
class VaccinationAdmin(admin.ModelAdmin):
    list_display = ["lot", "farm", "product", "applied_on", "next_dose_on"]
    list_filter = ["farm", "lot"]
    search_fields = ["product"]


@admin.register(PastureWork)
class PastureWorkAdmin(admin.ModelAdmin):
    form = PastureWorkAdminForm
    list_display = ["pasture", "farm", "kind", "lot", "worked_on"]
    list_filter = ["farm", "pasture", "kind"]
    search_fields = ["kind"]


@admin.register(Handling)
class HandlingAdmin(admin.ModelAdmin):
    form = HandlingAdminForm
    list_display = ["lot", "farm", "kind", "done_on"]
    list_filter = ["farm", "lot", "kind"]
    search_fields = ["kind"]


@admin.register(Planting)
class PlantingAdmin(admin.ModelAdmin):
    form = PlantingAdminForm
    list_display = ["plot", "farm", "crop", "area_ha", "planted_on", "variety"]
    list_filter = ["farm", "plot", "crop"]
    search_fields = ["crop", "variety"]


@admin.register(Harvest)
class HarvestAdmin(admin.ModelAdmin):
    form = HarvestAdminForm
    list_display = ["plot", "farm", "crop", "harvested_on"]
    list_filter = ["farm", "plot", "crop"]
    search_fields = ["crop"]


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    form = ExpenseAdminForm
    list_display = ["lot", "farm", "category", "amount", "spent_on", "due_on", "paid"]
    list_filter = ["farm", "lot", "paid", "category"]
    search_fields = ["category"]
