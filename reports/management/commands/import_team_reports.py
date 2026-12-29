import json
from datetime import date
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from reports.models import WeeklyDayPlan, WeeklyReport


class Command(BaseCommand):
    help = "Import team accounts and editable weekly reports from a JSON file."

    def add_arguments(self, parser):
        parser.add_argument("path", type=str)
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help="Reset imported accounts to the initial passwords in the JSON file.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        path = Path(options["path"])
        if not path.is_file():
            raise CommandError(f"导入文件不存在：{path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        user_model = get_user_model()
        users = {}

        for item in data["users"]:
            username = item["username"]
            user = user_model.objects.filter(username=username).first()
            if not user and item.get("replace_username"):
                user = user_model.objects.filter(
                    username=item["replace_username"]
                ).first()
            created = user is None
            if created:
                user = user_model(username=username)
            user.username = username
            user.display_name = item["display_name"]
            user.department = item.get("department", "")
            user.is_active = True
            user.is_staff = item.get("is_admin", False)
            user.is_superuser = item.get("is_admin", False)
            if created or options["reset_passwords"]:
                user.set_password(item["password"])
            user.save()
            users[username] = user
            self.stdout.write(f"{'创建' if created else '更新'}账号：{user.display_name}")

        for item in data["reports"]:
            user = users[item["username"]]
            defaults = {
                key: item.get(key, "")
                for key in (
                    "week_summary",
                    "unfinished_work",
                    "next_week_plan",
                    "coordination_needed",
                    "risks",
                    "support_needed",
                )
            }
            weekly, created = WeeklyReport.objects.update_or_create(
                user=user,
                week_start=date.fromisoformat(item["week_start"]),
                defaults=defaults,
            )
            for day in item["day_plans"]:
                WeeklyDayPlan.objects.update_or_create(
                    weekly_report=weekly,
                    weekday=day["weekday"],
                    defaults={
                        key: day.get(key, "")
                        for key in (
                            "planned_work",
                            "expected_result",
                            "actual_completion",
                            "difficulty",
                            "status",
                        )
                    },
                )
            self.stdout.write(
                f"{'创建' if created else '更新'}周报：{user.display_name} · "
                f"{weekly.week_start} · {len(item['day_plans'])} 天"
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"导入完成：{len(users)} 个账号，{len(data['reports'])} 份周报。"
            )
        )

