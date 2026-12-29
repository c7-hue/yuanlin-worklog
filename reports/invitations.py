import secrets
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from .auth_forms import find_user
from .forms import EmployeeInvitationForm, InvitationLoginForm
from .models import EmployeeInvitation, User


def owner_required(user):
    if not user.is_superuser:
        raise PermissionDenied


@login_required
def index(request):
    owner_required(request.user)
    if request.method == "POST":
        form = EmployeeInvitationForm(request.POST)
        if form.is_valid():
            invitation = form.save(commit=False)
            invitation.code = secrets.token_urlsafe(12)
            invitation.invited_by = request.user
            invitation.expires_at = invitation.expires_at or timezone.now() + timedelta(days=7)
            invitation.save()
            messages.success(request, "邀请码已生成，请复制后发送给新员工。")
            return redirect("invitations")
    else:
        form = EmployeeInvitationForm()
    return render(
        request,
        "reports/invitations.html",
        {"form": form, "invitations": EmployeeInvitation.objects.select_related("invited_by")},
    )


@login_required
@require_POST
def revoke(request, invitation_id):
    owner_required(request.user)
    invitation = EmployeeInvitation.objects.get(pk=invitation_id)
    invitation.is_active = False
    invitation.save(update_fields=["is_active"])
    messages.success(request, "邀请码已撤销。")
    return redirect("invitations")


@require_http_methods(["GET", "POST"])
def invitation_login(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = InvitationLoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        invitation = form.invitation
        email = form.cleaned_data["email"].lower()
        with transaction.atomic():
            updated = EmployeeInvitation.objects.filter(
                pk=invitation.pk, used_at__isnull=True, is_active=True
            ).update(used_at=timezone.now())
            if not updated:
                form.add_error("code", "邀请码已被使用，请向管理员申请新的邀请码。")
                return render(request, "registration/invitation_login.html", {"form": form})
            user = find_user(email)
            if not user:
                user = User.objects.create_user(
                    username=email,
                    email=email,
                    display_name=email.split("@", 1)[0],
                )
                user.set_unusable_password()
                user.save()
            login(request, user)
        messages.success(request, "邀请码登录成功，请在个人中心设置密码并确认邮箱。")
        return redirect("account")
    return render(request, "registration/invitation_login.html", {"form": form})

