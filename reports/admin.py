from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import DailyReport, PurchaseRequest, ShoppingItem, User, WeeklyDayPlan, WeeklyReport


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("username", "display_name", "department", "is_active", "is_staff")
    list_filter = ("is_active", "is_staff", "department")
    search_fields = ("username", "display_name", "first_name", "department")
    fieldsets = DjangoUserAdmin.fieldsets + (
        ("团队信息", {"fields": ("display_name", "department", "job_title")}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ("团队信息", {"fields": ("display_name", "department", "job_title")}),
    )


@admin.register(DailyReport)
class DailyReportAdmin(admin.ModelAdmin):
    list_display = ("user", "report_date", "status", "updated_at")
    list_filter = ("report_date", "status", "user__department")
    search_fields = ("user__username", "user__display_name", "planned_work")
    readonly_fields = ("created_at", "updated_at")


class WeeklyDayPlanInline(admin.StackedInline):
    model = WeeklyDayPlan
    extra = 0


@admin.register(WeeklyReport)
class WeeklyReportAdmin(admin.ModelAdmin):
    list_display = ("user", "week_start", "updated_at")
    list_filter = ("week_start", "user__department")
    search_fields = ("user__username", "user__display_name", "week_summary")
    readonly_fields = ("created_at", "updated_at")
    inlines = (WeeklyDayPlanInline,)


@admin.register(PurchaseRequest)
class PurchaseRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "applicant", "amount_yuan", "status", "submitted", "reviewer")
    list_filter = ("status", "submitted")
    search_fields = ("applicant__username", "applicant__display_name", "note")
    readonly_fields = ("submitted", "reviewed")

    @admin.display(description="申请金额（元）", ordering="cents")
    def amount_yuan(self, obj):
        return f"{obj.cents / 100:.2f}"


@admin.register(ShoppingItem)
class ShoppingItemAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "quantity", "estimated_price_yuan", "status", "expected_date", "created_by")
    list_filter = ("status", "category", "expected_date")
    search_fields = ("name", "specification", "notes", "created_by__display_name")
    readonly_fields = ("created_at", "updated_at", "bought_at")

