from django.urls import path

from . import views, workspace, center, purchases, assistant, auth_views, invitations
from . import milestones, shopping

urlpatterns = [
    path("milestones/", milestones.timeline, name="milestones"),
    path("milestones/new/", milestones.edit, name="milestone_create"),
    path("milestones/<int:pk>/edit/", milestones.edit, name="milestone_edit"),
    path("milestones/<int:pk>/delete/", milestones.delete, name="milestone_delete"),
    path("center/purchases/", purchases.api, name="purchase_api"),
    path("center/", center.index, name="center"),
    path("center/data/", center.api, name="center_api"),
    path("weekly/workspace/", workspace.workspace, name="weekly_workspace"),
    path("assistant/", assistant.chat, name="assistant_chat"),
    path("accounts/register/", auth_views.register, name="register"),
    path("accounts/password-reset/", auth_views.password_reset, name="password_reset"),
    path("accounts/email-code/", auth_views.email_code, name="email_code"),
    path("account/", views.account, name="account"),
    path("account/email/", auth_views.bind_email, name="bind_email"),
    path("invitations/", invitations.index, name="invitations"),
    path("invitations/<int:invitation_id>/revoke/", invitations.revoke, name="invitation_revoke"),
    path("accounts/invite/", invitations.invitation_login, name="invitation_login"),
    path("shopping/", shopping.index, name="shopping_list"),
    path("shopping/summary/", shopping.summary, name="shopping_summary"),
    path("shopping/new/", shopping.edit, name="shopping_create"),
    path("shopping/<int:item_id>/edit/", shopping.edit, name="shopping_edit"),
    path("shopping/<int:item_id>/toggle/", shopping.toggle, name="shopping_toggle"),
    path("shopping/<int:item_id>/delete/", shopping.delete, name="shopping_delete"),
    path("", views.dashboard, name="dashboard"),
    path("my/", views.history, name="history"),
    path("daily/new/", views.daily_edit, name="daily_create"),
    path("daily/<int:report_id>/edit/", views.daily_edit, name="daily_edit"),
    path("daily/<int:report_id>/delete/", views.daily_delete, name="daily_delete"),
    path("weekly/new/", views.weekly_edit, name="weekly_create"),
    path("weekly/<int:report_id>/edit/", views.weekly_edit, name="weekly_edit"),
    path("weekly/<int:report_id>/delete/", views.weekly_delete, name="weekly_delete"),
    path("team/daily/", views.team_daily, name="team_daily"),
    path("team/weekly/", views.team_weekly, name="team_weekly"),
    path("export/daily.csv", views.export_daily, name="export_daily"),
    path("export/weekly.csv", views.export_weekly, name="export_weekly"),
    path("health/", views.health, name="health"),
]

