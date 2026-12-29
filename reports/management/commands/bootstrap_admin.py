import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create the initial administrator when environment variables are provided."

    def handle(self, *args, **options):
        username = os.getenv("DJANGO_SUPERUSER_USERNAME", "").strip()
        password = os.getenv("DJANGO_SUPERUSER_PASSWORD", "")
        if not username and not password:
            self.stdout.write("未配置初始管理员，跳过。")
            return
        if not username or not password:
            raise CommandError("初始管理员的用户名和密码必须同时配置。")

        user_model = get_user_model()
        if user_model.objects.filter(is_superuser=True).exists():
            self.stdout.write("已存在超级用户，跳过初始管理员创建。")
            return
        if user_model.objects.filter(username=username).exists():
            self.stdout.write(f"管理员 {username} 已存在，跳过。")
            return
        user_model.objects.create_superuser(
            username=username,
            email=os.getenv("DJANGO_SUPERUSER_EMAIL", ""),
            password=password,
            display_name=os.getenv("DJANGO_SUPERUSER_DISPLAY_NAME", "系统管理员"),
        )
        self.stdout.write(self.style.SUCCESS(f"管理员 {username} 创建成功。"))

