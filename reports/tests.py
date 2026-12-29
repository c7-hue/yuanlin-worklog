from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import DailyReportForm, LoginForm, WeeklyReportForm
from .models import DailyReport, User, WeeklyDayPlan, WeeklyReport


class ReportViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="zhangsan",
            password="a-secure-test-password",
            display_name="张三",
            department="产品部",
        )
        cls.other = User.objects.create_user(
            username="lisi",
            password="a-secure-test-password",
            display_name="李四",
            department="研发部",
        )
        cls.today = timezone.localdate()
        cls.week_start = cls.today - timedelta(days=cls.today.weekday())

    def setUp(self):
        self.client.force_login(self.user)

    def daily_data(self, **overrides):
        data = {
            "report_date": self.today.isoformat(),
            "planned_work": "完成需求评审与原型设计",
            "expected_result": "可评审的产品原型与需求文档",
            "tomorrow_plan": "推进开发联调",
            "difficulty": "需要确认接口文档",
            "status": "partial",
        }
        data.update(overrides)
        return data

    def weekly_data(self, **overrides):
        data = {
            "week_start": self.week_start.isoformat(),
            "week_summary": "完成本周产品目标",
            "unfinished_work": "数据看板尚未完成，原因是接口延期",
            "next_week_plan": "完成下个迭代",
            "coordination_needed": "需要产品与研发确认接口时间",
            "risks": "接口时间存在风险",
            "support_needed": "需要负责人协调一名后端支持",
        }
        data.update(
            {
                "day_plans-TOTAL_FORMS": "5",
                "day_plans-INITIAL_FORMS": "0",
                "day_plans-MIN_NUM_FORMS": "0",
                "day_plans-MAX_NUM_FORMS": "5",
            }
        )
        for weekday in range(5):
            data[f"day_plans-{weekday}-weekday"] = str(weekday)
            data[f"day_plans-{weekday}-status"] = "not_started"
            data[f"day_plans-{weekday}-planned_work"] = (
                "完成周一计划" if weekday == 0 else ""
            )
            data[f"day_plans-{weekday}-expected_result"] = ""
            data[f"day_plans-{weekday}-actual_completion"] = ""
            data[f"day_plans-{weekday}-difficulty"] = ""
        data.update(overrides)
        return data

    def test_login_is_required(self):
        self.client.logout()
        response = self.client.get(reverse("dashboard"))
        self.assertRedirects(
            response, f"{reverse('login')}?next={reverse('dashboard')}"
        )

    def test_dashboard_renders_for_member(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "张三")
        self.assertContains(response, "我的记录")

    def test_login_page_renders(self):
        self.client.logout()
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "欢迎回来")

    def test_login_keeps_original_dashboard_redirect(self):
        self.client.logout()
        response = self.client.post(
            reverse("login"),
            {"username": self.user.username, "password": "a-secure-test-password"},
        )
        self.assertRedirects(response, reverse("dashboard"))

    def test_history_and_edit_pages_render(self):
        daily = DailyReport.objects.create(
            user=self.user,
            report_date=self.today,
            planned_work="完成页面检查",
            tomorrow_plan="检查移动端",
        )
        weekly = WeeklyReport.objects.create(
            user=self.user,
            week_start=self.week_start,
            week_summary="本周总结",
            next_week_plan="下周计划",
        )
        for url in (
            reverse("history"),
            reverse("daily_edit", args=[daily.id]),
            reverse("weekly_edit", args=[weekly.id]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_new_daily_form_uses_html_date_value(self):
        response = self.client.get(reverse("daily_create"))
        self.assertContains(response, f'value="{self.today.isoformat()}"')

    def test_create_daily_report(self):
        response = self.client.post(reverse("daily_create"), self.daily_data())
        self.assertRedirects(response, reverse("dashboard"))
        report = DailyReport.objects.get(user=self.user)
        self.assertEqual(report.planned_work, "完成需求评审与原型设计")
        self.assertEqual(report.expected_result, "可评审的产品原型与需求文档")
        self.assertEqual(report.status, "partial")
        self.assertEqual(report.report_date, self.today)

    def test_duplicate_daily_report_is_rejected(self):
        DailyReport.objects.create(
            user=self.user,
            report_date=self.today,
            planned_work="已有日报",
            tomorrow_plan="已有计划",
        )
        response = self.client.post(reverse("daily_create"), self.daily_data())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(DailyReport.objects.filter(user=self.user).count(), 1)

    def test_future_daily_report_is_rejected(self):
        response = self.client.post(
            reverse("daily_create"),
            self.daily_data(report_date=(self.today + timedelta(days=1)).isoformat()),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("report_date", response.context["form"].errors)

    def test_member_cannot_edit_another_members_daily_report(self):
        report = DailyReport.objects.create(
            user=self.other,
            report_date=self.today,
            planned_work="李四的工作",
            tomorrow_plan="李四的计划",
        )
        response = self.client.get(reverse("daily_edit", args=[report.id]))
        self.assertEqual(response.status_code, 404)

    def test_member_cannot_delete_another_members_weekly_report(self):
        report = WeeklyReport.objects.create(
            user=self.other,
            week_start=self.week_start,
            week_summary="李四的总结",
            next_week_plan="李四的计划",
        )
        response = self.client.post(reverse("weekly_delete", args=[report.id]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(WeeklyReport.objects.filter(pk=report.pk).exists())

    def test_team_daily_shows_other_members_reports(self):
        DailyReport.objects.create(
            user=self.other,
            report_date=self.today,
            planned_work="完成后端接口",
            tomorrow_plan="编写自动化测试",
        )
        response = self.client.get(reverse("team_daily"))
        self.assertContains(response, "李四")
        self.assertContains(response, "完成后端接口")

    def test_all_four_members_can_read_shared_history(self):
        third = User.objects.create_user(username="wangwu", password="test-password")
        fourth = User.objects.create_user(username="zhaoliu", password="test-password")
        historical_date = self.today - timedelta(days=14)
        historical_week = self.week_start - timedelta(days=7)
        DailyReport.objects.create(
            user=self.other,
            report_date=historical_date,
            planned_work="历史日报：完成架构设计",
            expected_result="架构设计文档",
            tomorrow_plan="推进开发",
        )
        WeeklyReport.objects.create(
            user=self.other,
            week_start=historical_week,
            week_summary="历史周报：完成核心模块",
            unfinished_work="性能优化延后",
            next_week_plan="完成性能优化",
            support_needed="需要负责人协调测试资源",
        )
        for member in (self.user, self.other, third, fourth):
            with self.subTest(member=member.username):
                self.client.force_login(member)
                daily_response = self.client.get(
                    reverse("team_daily"), {"date": historical_date.isoformat()}
                )
                self.assertContains(daily_response, "历史日报：完成架构设计")
                self.assertContains(daily_response, "架构设计文档")
                weekly_response = self.client.get(
                    reverse("team_weekly"), {"week": historical_week.isoformat()}
                )
                self.assertContains(weekly_response, "历史周报：完成核心模块")
                self.assertContains(weekly_response, "需要负责人协调测试资源")

    def test_week_start_must_be_monday(self):
        form = WeeklyReportForm(
            data=self.weekly_data(
                week_start=(self.week_start + timedelta(days=1)).isoformat()
            )
        )
        self.assertFalse(form.is_valid())
        self.assertIn("week_start", form.errors)

    def test_create_weekly_report(self):
        response = self.client.post(reverse("weekly_create"), self.weekly_data())
        self.assertRedirects(response, reverse("dashboard"))
        self.assertTrue(
            WeeklyReport.objects.filter(
                user=self.user, week_start=self.week_start
            ).exists()
        )
        weekly = WeeklyReport.objects.get(user=self.user, week_start=self.week_start)
        self.assertTrue(
            WeeklyDayPlan.objects.filter(
                weekly_report=weekly, weekday=0, planned_work="完成周一计划"
            ).exists()
        )

    def test_duplicate_weekly_report_is_rejected(self):
        WeeklyReport.objects.create(
            user=self.user,
            week_start=self.week_start,
            week_summary="已有周报",
            next_week_plan="已有计划",
        )
        response = self.client.post(reverse("weekly_create"), self.weekly_data())
        self.assertEqual(response.status_code, 200)
        self.assertIn("week_start", response.context["form"].errors)
        self.assertEqual(WeeklyReport.objects.filter(user=self.user).count(), 1)

    def test_team_weekly_contains_summary_and_daily_details(self):
        WeeklyReport.objects.create(
            user=self.other,
            week_start=self.week_start,
            week_summary="本周完成核心功能",
            next_week_plan="下周完成验收",
        )
        DailyReport.objects.create(
            user=self.other,
            report_date=self.week_start,
            planned_work="完成登录功能",
            tomorrow_plan="完成汇报功能",
        )
        response = self.client.get(reverse("team_weekly"))
        self.assertContains(response, "本周完成核心功能")
        self.assertContains(response, "完成登录功能")
        self.assertEqual(response.context["weekly_count"], 1)
        self.assertEqual(response.context["daily_count"], 1)

    def test_daily_csv_export_has_bom_and_report_content(self):
        DailyReport.objects.create(
            user=self.user,
            report_date=self.today,
            planned_work="导出测试",
            tomorrow_plan="继续测试",
        )
        response = self.client.get(reverse("export_daily"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"\xef\xbb\xbf"))
        self.assertIn("导出测试", response.content.decode("utf-8-sig"))

    def test_weekly_csv_export_includes_members_without_report(self):
        response = self.client.get(reverse("export_weekly"))
        content = response.content.decode("utf-8-sig")
        self.assertIn("张三", content)
        self.assertIn("李四", content)
        self.assertIn("未提交", content)

    def test_health_check(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})


class ReportFormTests(TestCase):
    def test_login_inputs_share_the_same_style(self):
        form = LoginForm()
        self.assertEqual(form.fields["username"].widget.attrs.get("class"), "form-control")
        self.assertEqual(form.fields["password"].widget.attrs.get("class"), "form-control")

    def test_daily_form_requires_work_and_plan(self):
        form = DailyReportForm(data={"report_date": timezone.localdate()})
        self.assertFalse(form.is_valid())
        self.assertIn("planned_work", form.errors)
        self.assertIn("tomorrow_plan", form.errors)

