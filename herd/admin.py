from django.contrib import admin

from herd.models import Expense, Farm, FarmUser, Lot, Vaccination, Weighing


@admin.register(Farm)
class FarmAdmin(admin.ModelAdmin):
    search_fields = ["name"]


@admin.register(FarmUser)
class FarmUserAdmin(admin.ModelAdmin):
    list_display = ["name", "phone", "farm", "role", "is_active"]
    list_filter = ["farm", "role", "is_active"]
    search_fields = ["name", "phone"]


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


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ["lot", "farm", "category", "amount", "spent_on", "due_on", "paid"]
    list_filter = ["farm", "lot", "paid", "category"]
    search_fields = ["category"]
