from datetime import timedelta

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    display_name = models.CharField("姓名", max_length=50, blank=True)
    department = models.CharField("部门", max_length=50, blank=True)
    job_title = models.CharField("职务", max_length=50, blank=True)

    @property
    def name(self) -> str:
        return self.display_name or self.first_name or self.username

    def __str__(self) -> str:
        return self.name


class DailyReport(models.Model):
    class Status(models.TextChoices):
        COMPLETED = "completed", "已完成"
        PARTIAL = "partial", "部分完成"
        NOT_DONE = "not_done", "未完成"
        ADJUSTED = "adjusted", "调整计划"

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="daily_reports", verbose_name="成员"
    )
    report_date = models.DateField("日期", default=timezone.localdate)
    planned_work = models.TextField("今天目标完成")
    expected_result = models.TextField("预期成果 / 交付物", blank=True)
    tomorrow_plan = models.TextField("下一步工作计划")
    difficulty = models.TextField("是否遇到困难 / 需要协助", blank=True)
    status = models.CharField(
        "完成状态", max_length=20, choices=Status.choices, default=Status.COMPLETED
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-report_date", "-updated_at"]
        verbose_name = "日报"
        verbose_name_plural = "日报"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "report_date"], name="unique_daily_report_per_user"
            )
        ]
        indexes = [models.Index(fields=["report_date"], name="daily_report_date_idx")]

    def clean(self):
        if self.report_date and self.report_date > timezone.localdate():
            raise ValidationError({"report_date": "不能填写未来日期的日报。"})

    def __str__(self) -> str:
        return f"{self.user.name} · {self.report_date:%Y-%m-%d}"


class WeeklyReport(models.Model):
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="weekly_reports", verbose_name="成员"
    )
    week_start = models.DateField("周起始日（周一）")
    week_summary = models.TextField("本周最重要的工作成果", blank=True)
    unfinished_work = models.TextField("未完成的工作及原因", blank=True)
    next_week_plan = models.TextField("下周优先推进的工作（1–3 项）", blank=True)
    coordination_needed = models.TextField("本周需要协调的事项", blank=True)
    plan_help = models.TextField("计划协助人、事项与时限", blank=True)
    review_date = models.DateField("复盘日期", blank=True, null=True)
    risks = models.TextField("本周遇到的问题 / 风险", blank=True)
    support_needed = models.TextField("需要团队或负责人协助的事项", blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-week_start", "-updated_at"]
        verbose_name = "周报"
        verbose_name_plural = "周报"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "week_start"], name="unique_weekly_report_per_user"
            )
        ]
        indexes = [models.Index(fields=["week_start"], name="weekly_report_week_idx")]

    @property
    def week_end(self):
        return self.week_start + timedelta(days=4)

    def clean(self):
        if not self.week_start:
            return
        if self.week_start.weekday() != 0:
            raise ValidationError({"week_start": "周起始日必须选择周一。"})
        today = timezone.localdate()
        current_week = today - timedelta(days=today.weekday())
        if self.week_start > current_week:
            raise ValidationError({"week_start": "不能填写未来周的周报。"})

    def __str__(self) -> str:
        return f"{self.user.name} · {self.week_start:%Y-%m-%d} 周"


class WeeklyDayPlan(models.Model):
    class Weekday(models.IntegerChoices):
        MONDAY = 0, "周一"
        TUESDAY = 1, "周二"
        WEDNESDAY = 2, "周三"
        THURSDAY = 3, "周四"
        FRIDAY = 4, "周五"

    class Status(models.TextChoices):
        NOT_STARTED = "not_started", "未开始"
        COMPLETED = "completed", "已完成"
        PARTIAL = "partial", "部分完成"
        NOT_DONE = "not_done", "未完成"
        ADJUSTED = "adjusted", "调整计划"
        UNMARKED = "unmarked", "未标记"

    weekly_report = models.ForeignKey(
        WeeklyReport,
        on_delete=models.CASCADE,
        related_name="day_plans",
        verbose_name="所属周报",
    )
    weekday = models.IntegerField("日期", choices=Weekday.choices)
    planned_work = models.TextField("当天计划完成的工作", blank=True)
    expected_result = models.TextField("预期成果 / 交付物", blank=True)
    actual_completion = models.TextField("实际完成情况", blank=True)
    difficulty = models.TextField("是否遇到困难 / 备注", blank=True)
    status = models.CharField(
        "状态", max_length=20, choices=Status.choices, default=Status.NOT_STARTED
    )

    class Meta:
        ordering = ["weekday"]
        verbose_name = "每周每日计划"
        verbose_name_plural = "每周每日计划"
        constraints = [
            models.UniqueConstraint(
                fields=["weekly_report", "weekday"], name="unique_weekly_day_plan"
            )
        ]

    @property
    def date(self):
        return self.weekly_report.week_start + timedelta(days=self.weekday)

    def __str__(self) -> str:
        return f"{self.weekly_report} · {self.get_weekday_display()}"



class WeeklyDraft(models.Model):
    """Residual private copy (e.g. future-week review notes). Autosaves publish to the team tables."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="weekly_drafts")
    week_start = models.DateField()
    payload = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "week_start"], name="one_draft_per_week")
        ]


class PurchaseRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "待审批"
        APPROVED = "approved", "已批准"
        RETURNED = "returned", "已退回"
        REJECTED = "rejected", "已拒绝"

    applicant = models.ForeignKey(User, on_delete=models.PROTECT, related_name="purchases")
    submitted = models.DateTimeField(auto_now_add=True, db_index=True)
    detail = models.JSONField("采购明细")
    cents = models.PositiveBigIntegerField("总额（分）")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    reviewer = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True, related_name="purchase_reviews"
    )
    reviewed = models.DateTimeField(null=True, blank=True)
    note = models.TextField("审批意见", blank=True)

    class Meta:
        ordering = ["-submitted", "-pk"]
        verbose_name = verbose_name_plural = "采购申请"

    def __str__(self):
        return f"采购申请 #{self.pk} · {self.applicant.name} · {self.cents / 100:.2f} 元"


class EmailVerification(models.Model):
    class Purpose(models.TextChoices):
        REGISTER = "register", "注册"
        RESET = "reset", "找回密码"
        BIND = "bind", "绑定邮箱"

    email = models.EmailField("邮箱")
    purpose = models.CharField("用途", max_length=12, choices=Purpose.choices)
    code_hash = models.CharField("验证码摘要", max_length=128)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    expires_at = models.DateTimeField("过期时间")
    used_at = models.DateTimeField("使用时间", null=True, blank=True)
    attempts = models.PositiveSmallIntegerField("错误尝试次数", default=0)

    class Meta:
        indexes = [
            models.Index(fields=["email", "purpose", "created_at"], name="email_verify_lookup_idx"),
        ]
        verbose_name = "邮箱验证码"
        verbose_name_plural = "邮箱验证码"

    def __str__(self):
        return f"{self.email} · {self.get_purpose_display()} · {self.created_at:%Y-%m-%d %H:%M}"


class ShoppingItem(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "待购买"
        BOUGHT = "bought", "已购买"

    name = models.CharField("物品名称", max_length=100)
    specification = models.CharField("规格 / 型号", max_length=200, blank=True)
    category = models.CharField("费用类别", max_length=30, default="其他")
    quantity = models.PositiveIntegerField("数量", default=1)
    estimated_price_cents = models.PositiveBigIntegerField("预计单价（分）", default=0)
    expected_date = models.DateField("预计购买日期", null=True, blank=True)
    notes = models.TextField("备注", blank=True)
    status = models.CharField("购买状态", max_length=12, choices=Status.choices, default=Status.PENDING)
    created_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="shopping_items", verbose_name="记录人"
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)
    bought_at = models.DateTimeField("购买时间", null=True, blank=True)

    class Meta:
        ordering = ["status", "-updated_at", "-pk"]
        verbose_name = "待购清单"
        verbose_name_plural = "待购清单"

    @property
    def subtotal_cents(self):
        return self.quantity * self.estimated_price_cents

    @property
    def estimated_price_yuan(self):
        return f"{self.estimated_price_cents / 100:.2f}"

    @property
    def subtotal_yuan(self):
        return f"{self.subtotal_cents / 100:.2f}"

    def __str__(self):
        return f"{self.name} · {self.get_status_display()}"


class EmployeeInvitation(models.Model):
    email = models.EmailField("受邀邮箱", blank=True)
    code = models.CharField("邀请码", max_length=64, unique=True)
    note = models.CharField("备注", max_length=200, blank=True)
    invited_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="sent_invitations", verbose_name="邀请人"
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    expires_at = models.DateTimeField("过期时间", null=True, blank=True)
    used_at = models.DateTimeField("使用时间", null=True, blank=True)
    is_active = models.BooleanField("有效", default=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "员工邀请码"
        verbose_name_plural = "员工邀请码"

    def is_valid(self):
        return (
            self.is_active
            and self.used_at is None
            and (self.expires_at is None or self.expires_at >= timezone.now())
        )

    def matches_email(self, email):
        return not self.email or self.email.lower() == email.lower()

    def __str__(self):
        target = self.email or "通用注册邀请码"
        return f"{target} · {self.code}"


class Milestone(models.Model):
    class Category(models.TextChoices):
        SOFTWARE = "software", "软件"
        HARDWARE = "hardware", "硬件"
        COMPANY = "company", "公司发展"

    category = models.CharField("类别", max_length=12, choices=Category.choices, default=Category.SOFTWARE)
    source_key = models.CharField(max_length=64, unique=True, null=True, editable=False)

    assignees = models.ManyToManyField(User, blank=True, related_name="assigned_milestones", verbose_name="负责人")

    class Status(models.TextChoices):
        PLANNED = "planned", "计划中"
        ACTIVE = "active", "进行中"
        DONE = "done", "已达成"

    completed_on = models.DateField("实际完成日期", null=True, blank=True)
    completed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="confirmed_milestones")
    title = models.CharField("里程碑名称", max_length=100)
    date = models.DateField("截止日期", null=True, blank=True)
    status = models.CharField("进度", max_length=10, choices=Status.choices, default=Status.PLANNED)
    details = models.TextField("目标与成果", max_length=3000, blank=True)
    creator = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="milestones")

    class Meta:
        ordering = ["-date", "-pk"]
        verbose_name = verbose_name_plural = "创业里程碑"

    def clean(self):
        if self.status == self.Status.DONE and not self.completed_on and self.date and self.date > timezone.localdate():
            raise ValidationError({"date": "已达成的里程碑请填写今天或之前的实际达成日期。"})
