from django import forms
from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from .emailing import EmailCodeError, verify_code
from .forms import styled_fields
from .models import EmailVerification, EmployeeInvitation, User


def find_user(email):
    return (
        User.objects.filter(email__iexact=email).first()
        or User.objects.filter(username__iexact=email).first()
    )


class EmailCodeForm(forms.Form):
    email = forms.EmailField(label="邮箱")
    code = forms.CharField(label="邮箱验证码", max_length=6)

    purpose = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].widget.attrs.update(
            {"placeholder": "例如：name@qq.com 或 name@163.com", "autocomplete": "email"}
        )
        self.fields["code"].widget.attrs.update(
            {"placeholder": "6 位数字验证码", "inputmode": "numeric", "autocomplete": "one-time-code"}
        )
        styled_fields(self)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        validate_email(email)
        return email

    def clean_code(self):
        code = self.cleaned_data["code"].strip()
        if not code.isdigit() or len(code) != 6:
            raise ValidationError("请输入 6 位数字验证码。")
        return code

    def clean(self):
        cleaned_data = super().clean()
        if self.errors:
            return cleaned_data
        try:
            verify_code(cleaned_data["email"], self.purpose, cleaned_data["code"])
        except EmailCodeError as error:
            self.add_error("code", str(error))
        return cleaned_data


class RegisterForm(EmailCodeForm):
    invite_code = forms.CharField(
        label="员工邀请码",
        max_length=64,
        widget=forms.PasswordInput(attrs={"placeholder": "由公司管理员提供"}),
    )
    display_name = forms.CharField(label="姓名", max_length=50)
    password1 = forms.CharField(label="设置密码", widget=forms.PasswordInput)
    password2 = forms.CharField(label="确认密码", widget=forms.PasswordInput)
    purpose = EmailVerification.Purpose.REGISTER

    def __init__(self, *args, **kwargs):
        self.invitation = None
        super().__init__(*args, **kwargs)
        invite_code = self.fields.pop("invite_code")
        self.fields = {"invite_code": invite_code, **self.fields}
        self.fields["display_name"].widget.attrs["placeholder"] = "你的真实姓名"
        self.fields["password1"].widget.attrs.update(
            {"placeholder": "至少 8 位，不能是常见密码或纯数字", "autocomplete": "new-password"}
        )
        self.fields["password2"].widget.attrs.update(
            {"placeholder": "再次输入密码", "autocomplete": "new-password"}
        )

    def clean(self):
        cleaned_data = super().clean()
        email = cleaned_data.get("email")
        if email and find_user(email):
            self.add_error("email", "该邮箱已注册，请直接登录或找回密码。")
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "两次输入的密码不一致。")
        if password1:
            password_validation.validate_password(password1)
        if self.invitation and not self.invitation.matches_email(email or ""):
            self.add_error("invite_code", "邀请码与注册邮箱不匹配。")
        return cleaned_data

    def clean_invite_code(self):
        invite_code = self.cleaned_data["invite_code"]
        invitation = EmployeeInvitation.objects.filter(code=invite_code).first()
        if not invitation or not invitation.is_valid():
            raise ValidationError("员工邀请码无效、已使用或已过期。")
        self.invitation = invitation
        return invite_code

    def save(self):
        with transaction.atomic():
            user = User.objects.create_user(
                username=self.cleaned_data["email"],
                email=self.cleaned_data["email"],
                password=self.cleaned_data["password1"],
                display_name=self.cleaned_data["display_name"].strip(),
            )
            updated = EmployeeInvitation.objects.filter(
                pk=self.invitation.pk, used_at__isnull=True, is_active=True
            ).update(used_at=timezone.now())
            if not updated:
                raise IntegrityError("邀请码已被使用，请向管理员申请新的邀请码。")
        return user


class PasswordResetForm(EmailCodeForm):
    password1 = forms.CharField(label="新密码", widget=forms.PasswordInput)
    password2 = forms.CharField(label="确认新密码", widget=forms.PasswordInput)
    purpose = EmailVerification.Purpose.RESET

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].widget.attrs.update(
            {"placeholder": "至少 8 位，不能是常见密码或纯数字", "autocomplete": "new-password"}
        )
        self.fields["password2"].widget.attrs.update(
            {"placeholder": "再次输入新密码", "autocomplete": "new-password"}
        )

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("email") and not find_user(cleaned_data["email"]):
            self.add_error("email", "该邮箱尚未注册，请先注册账号。")
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "两次输入的密码不一致。")
        if password1:
            password_validation.validate_password(password1)
        return cleaned_data

    def save(self):
        user = find_user(self.cleaned_data["email"])
        user.set_password(self.cleaned_data["password1"])
        user.save(update_fields=["password"])
        return user


class EmailBindForm(EmailCodeForm):
    purpose = EmailVerification.Purpose.BIND

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = super().clean_email()
        existing = find_user(email)
        if existing and existing.pk != self.user.pk:
            raise ValidationError("该邮箱已绑定其他账号，请更换邮箱。")
        return email

    def save(self):
        self.user.email = self.cleaned_data["email"]
        self.user.save(update_fields=["email"])
        return self.user

