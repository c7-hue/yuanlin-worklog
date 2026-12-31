import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.utils import timezone

from .models import EmailVerification


class EmailCodeError(ValueError):
    pass


def send_verification_code(email, purpose):
    recent = EmailVerification.objects.filter(
        email=email, purpose=purpose, used_at__isnull=True
    ).order_by("-created_at").first()
    if recent and recent.created_at > timezone.now() - timedelta(seconds=60):
        raise EmailCodeError("请 60 秒后再获取验证码。")
    code = f"{secrets.randbelow(1000000):06d}"
    EmailVerification.objects.create(
        email=email,
        purpose=purpose,
        code_hash=make_password(code),
        expires_at=timezone.now() + timedelta(minutes=10),
    )
    subject = "远聆创新科技 · 邮箱验证码"
    action = {
        EmailVerification.Purpose.REGISTER: "注册账号",
        EmailVerification.Purpose.RESET: "找回密码",
        EmailVerification.Purpose.BIND: "绑定邮箱",
    }[purpose]
    message = (
        f"你正在{action}。\n\n"
        f"验证码：{code}\n\n"
        "验证码 10 分钟内有效，只能使用一次。若非本人操作，请忽略此邮件。"
    )
    send_mail(subject, message, None, [email], fail_silently=False)
    return code if settings.EMAIL_DEV_SHOW_CODE else ""


def verify_code(email, purpose, code):
    record = EmailVerification.objects.filter(
        email=email, purpose=purpose, used_at__isnull=True
    ).order_by("-created_at").first()
    if not record or record.expires_at < timezone.now():
        raise EmailCodeError("验证码已过期，请重新获取。")
    if record.attempts >= 5:
        raise EmailCodeError("验证码错误次数过多，请重新获取。")
    record.attempts += 1
    record.save(update_fields=["attempts"])
    if not check_password(code, record.code_hash):
        raise EmailCodeError("邮箱验证码不正确。")
    record.used_at = timezone.now()
    record.save(update_fields=["used_at"])

