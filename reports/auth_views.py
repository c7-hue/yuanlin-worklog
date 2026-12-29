import json
import logging
import smtplib

from django.contrib.auth import login
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from .auth_forms import EmailBindForm, PasswordResetForm, RegisterForm, find_user
from .emailing import EmailCodeError, send_verification_code
from .forms import AccountPasswordChangeForm, ProfileForm
from .models import EmailVerification

logger = logging.getLogger(__name__)


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    if not settings.REGISTRATION_INVITE_CODE:
        return HttpResponse(
            "当前未配置公司邀请码，暂不开放注册，请联系管理员。",
            content_type="text/plain; charset=utf-8",
            status=503,
        )
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            user = form.save()
        except IntegrityError:
            form.add_error("email", "该邮箱已注册，请直接登录。")
        else:
            login(request, user)
            messages.success(request, "注册成功，欢迎来到远聆工作台。")
            return redirect("dashboard")
    return render(request, "registration/register.html", {"form": form})


@require_http_methods(["GET", "POST"])
def password_reset(request):
    form = PasswordResetForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "密码已重置，请使用新密码登录。")
        return redirect("login")
    return render(request, "registration/password_reset.html", {"form": form})


@login_required
@require_http_methods(["POST"])
def bind_email(request):
    form = EmailBindForm(request.user, request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, "邮箱绑定成功，现在可以使用邮箱登录和找回密码。")
        return redirect("account")
    return render(
        request,
        "reports/account.html",
        {
            "form": AccountPasswordChangeForm(request.user),
            "email_form": form,
            "profile_form": ProfileForm(instance=request.user),
        },
    )


@require_POST
def email_code(request):
    try:
        body = json.loads(request.body)
        email = body.get("email", "").strip().lower()
        purpose = body.get("purpose")
        validate_email(email)
        if purpose not in {
            EmailVerification.Purpose.REGISTER,
            EmailVerification.Purpose.RESET,
            EmailVerification.Purpose.BIND,
        }:
            raise ValidationError("验证码用途无效。")
    except (ValueError, TypeError, ValidationError, json.JSONDecodeError):
        return JsonResponse({"message": "请输入正确的邮箱地址。"}, status=400)

    exists = bool(find_user(email))
    if purpose == EmailVerification.Purpose.BIND and not request.user.is_authenticated:
        return JsonResponse({"message": "请先登录后再绑定邮箱。"}, status=403)
    should_send = (
        (purpose == EmailVerification.Purpose.RESET and exists)
        or (purpose == EmailVerification.Purpose.REGISTER and not exists)
        or (
            purpose == EmailVerification.Purpose.BIND
            and request.user.is_authenticated
            and (not exists or find_user(email).pk == request.user.pk)
        )
    )
    dev_code = ""
    if should_send:
        try:
            dev_code = send_verification_code(email, purpose)
        except EmailCodeError as error:
            return JsonResponse({"message": str(error)}, status=429)
        except (smtplib.SMTPException, OSError):
            logger.warning("Verification email failed to send", exc_info=True)
            return JsonResponse(
                {"message": "验证码发送失败，请检查邮箱服务配置或稍后重试。"}, status=502
            )
    return JsonResponse(
        {
            "message": "如果该邮箱可以使用，验证码已发送，请查收邮件。",
            "dev_code": dev_code,
        }
    )

