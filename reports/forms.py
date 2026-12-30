from datetime import timedelta

from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.core.exceptions import ValidationError
from django.forms import inlineformset_factory
from django.forms.widgets import Input
from django.utils import timezone

from .models import DailyReport, EmployeeInvitation, ShoppingItem, User, WeeklyDayPlan, WeeklyReport


def styled_fields(form):
    for field in form.fields.values():
        if isinstance(field.widget, (Input, forms.Textarea, forms.Select)):
            field.widget.attrs.setdefault("class", "form-control")


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label="账号或邮箱",
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username", "placeholder": "请输入账号或邮箱"}),
    )
    password = forms.CharField(
        label="密码",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "placeholder": "请输入密码"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        styled_fields(self)


class AccountPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].label = "当前密码"
        self.fields["new_password1"].label = "新密码"
        self.fields["new_password2"].label = "确认新密码"
        self.fields["old_password"].widget.attrs["autocomplete"] = "current-password"
        self.fields["new_password1"].widget.attrs["autocomplete"] = "new-password"
        self.fields["new_password2"].widget.attrs["autocomplete"] = "new-password"
        styled_fields(self)


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["display_name", "department", "job_title"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["display_name"].widget.attrs["placeholder"] = "你的真实姓名"
        self.fields["department"].widget.attrs["placeholder"] = "例如：软件部、硬件部、产品部"
        self.fields["job_title"].widget.attrs["placeholder"] = "例如：软件工程师、产品经理、负责人"
        styled_fields(self)


class EmployeeInvitationForm(forms.ModelForm):
    class Meta:
        model = EmployeeInvitation
        fields = ["email", "expires_at", "note"]
        widgets = {
            "expires_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}
            )
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].help_text = "填写受邀员工邮箱；通用注册邀请码可留空，但不能用于邀请码登录。"
        self.fields["expires_at"].help_text = "不填写则默认 7 天后过期。"
        styled_fields(self)


class InvitationLoginForm(forms.Form):
    email = forms.EmailField(label="受邀邮箱")
    code = forms.CharField(label="员工邀请码", max_length=64)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["code"].widget.attrs["placeholder"] = "输入管理员发送的邀请码"
        styled_fields(self)

    def clean(self):
        cleaned_data = super().clean()
        email = cleaned_data.get("email", "").lower()
        code = cleaned_data.get("code", "")
        invitation = EmployeeInvitation.objects.filter(code=code).first()
        if not invitation or not invitation.is_valid():
            self.add_error("code", "邀请码无效、已使用或已过期。")
            return cleaned_data
        if not invitation.email:
            self.add_error("code", "通用注册邀请码不能用于登录，请通过注册页面使用。")
            return cleaned_data
        if not invitation.matches_email(email):
            self.add_error("email", "邀请码与邮箱不匹配。")
            return cleaned_data
        self.invitation = invitation
        return cleaned_data


class ShoppingItemForm(forms.ModelForm):
    estimated_price = forms.DecimalField(
        label="预计单价（元）",
        required=False,
        min_value=0,
        max_digits=12,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"min": "0", "step": "0.01", "placeholder": "0.00"}),
    )

    class Meta:
        model = ShoppingItem
        fields = [
            "name",
            "specification",
            "category",
            "quantity",
            "estimated_price",
            "expected_date",
            "notes",
        ]
        widgets = {
            "expected_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 4, "placeholder": "为什么要买、用于哪个项目、报价链接等，可留空。"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"] = forms.ChoiceField(
            label="费用类别",
            choices=[
                (value, value)
                for value in ("硬件物料", "研发打样", "软件与服务", "办公设备", "市场调研", "其他")
            ],
        )
        if self.instance.pk:
            self.fields["estimated_price"].initial = self.instance.estimated_price_cents / 100
        styled_fields(self)

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if quantity < 1:
            raise ValidationError("数量至少为 1。")
        return quantity

    def save(self, commit=True):
        item = super().save(commit=False)
        price = self.cleaned_data.get("estimated_price")
        item.estimated_price_cents = int(round((price or 0) * 100))
        if commit:
            item.save()
        return item


class DailyReportForm(forms.ModelForm):
    class Meta:
        model = DailyReport
        fields = [
            "report_date",
            "planned_work",
            "expected_result",
            "tomorrow_plan",
            "difficulty",
            "status",
        ]
        widgets = {
            "report_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "planned_work": forms.Textarea(
                attrs={"rows": 7, "placeholder": "今天计划完成哪些工作？建议按事项分条填写。"}
            ),
            "expected_result": forms.Textarea(
                attrs={"rows": 3, "placeholder": "预期成果、交付物，或可检查的目标；也可粘贴文档链接。"}
            ),
            "tomorrow_plan": forms.Textarea(
                attrs={"rows": 5, "placeholder": "明天准备推进哪些工作？"}
            ),
            "difficulty": forms.Textarea(
                attrs={"rows": 4, "placeholder": "遇到什么问题？需要谁协助？没有可留空。"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["report_date"].widget.attrs["max"] = timezone.localdate().isoformat()
        styled_fields(self)

    def clean(self):
        cleaned_data = super().clean()
        report_date = cleaned_data.get("report_date")
        if report_date and self.instance.user_id:
            duplicate = DailyReport.objects.filter(
                user_id=self.instance.user_id, report_date=report_date
            ).exclude(pk=self.instance.pk)
            if duplicate.exists():
                self.add_error("report_date", "这一天已经有日报了，请在“我的汇报”中修改。")
        return cleaned_data


class WeeklyReportForm(forms.ModelForm):
    class Meta:
        model = WeeklyReport
        fields = [
            "week_start",
            "coordination_needed",
            "week_summary",
            "unfinished_work",
            "risks",
            "support_needed",
            "next_week_plan",
        ]
        widgets = {
            "week_start": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "coordination_needed": forms.Textarea(
                attrs={"rows": 3, "placeholder": "本周需要跨成员或跨部门协调的事项，没有可留空。"}
            ),
            "week_summary": forms.Textarea(
                attrs={"rows": 7, "placeholder": "对照本周计划，写最重要的实际成果，可附文件或文档链接。"}
            ),
            "unfinished_work": forms.Textarea(
                attrs={"rows": 4, "placeholder": "哪些计划没有完成？主要原因是什么？没有可留空。"}
            ),
            "next_week_plan": forms.Textarea(
                attrs={"rows": 5, "placeholder": "请列出下周最重要的 1–3 项工作。"}
            ),
            "risks": forms.Textarea(
                attrs={"rows": 4, "placeholder": "是否影响工作进度或交付质量？有哪些风险？"}
            ),
            "support_needed": forms.Textarea(
                attrs={"rows": 4, "placeholder": "需要谁提供什么支持？希望何时解决？"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields["week_start"].widget.attrs["max"] = (
            today - timedelta(days=today.weekday())
        ).isoformat()
        self.fields["week_start"].help_text = "请选择这一周的周一。"
        styled_fields(self)

    def clean(self):
        cleaned_data = super().clean()
        week_start = cleaned_data.get("week_start")
        if week_start and self.instance.user_id:
            duplicate = WeeklyReport.objects.filter(
                user_id=self.instance.user_id, week_start=week_start
            ).exclude(pk=self.instance.pk)
            if duplicate.exists():
                self.add_error("week_start", "这一周已经有周报了，请在“我的汇报”中修改。")
        return cleaned_data


class WeeklyDayPlanForm(forms.ModelForm):
    class Meta:
        model = WeeklyDayPlan
        fields = [
            "weekday",
            "planned_work",
            "expected_result",
            "actual_completion",
            "difficulty",
            "status",
        ]
        widgets = {
            "planned_work": forms.Textarea(attrs={"rows": 3}),
            "expected_result": forms.Textarea(attrs={"rows": 3}),
            "actual_completion": forms.Textarea(attrs={"rows": 3}),
            "difficulty": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        styled_fields(self)


class WeeklyDayPlanFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        weekdays = set()
        for form in self.forms:
            if not hasattr(form, "cleaned_data"):
                continue
            weekday = form.cleaned_data.get("weekday")
            if weekday is None:
                continue
            if weekday in weekdays:
                raise ValidationError("同一周不能重复选择同一天。")
            weekdays.add(weekday)


def build_day_formset(report, data=None):
    existing_weekdays = (
        set(report.day_plans.values_list("weekday", flat=True)) if report.pk else set()
    )
    initial = [
        {"weekday": weekday, "status": WeeklyDayPlan.Status.NOT_STARTED}
        for weekday in range(5)
        if weekday not in existing_weekdays
    ]
    formset_class = inlineformset_factory(
        WeeklyReport,
        WeeklyDayPlan,
        form=WeeklyDayPlanForm,
        formset=WeeklyDayPlanFormSet,
        extra=len(initial),
        max_num=5,
        can_delete=False,
    )
    return formset_class(
        data=data,
        instance=report,
        initial=initial,
        prefix="day_plans",
    )

