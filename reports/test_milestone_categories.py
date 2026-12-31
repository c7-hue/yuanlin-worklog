import json
from datetime import date

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .models import Milestone, User


class CategoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("owner")
        cls.manager = User.objects.create_user("manager")
        cls.manager.groups.add(Group.objects.get(name="汇报管理员"))
        cls.engineer = User.objects.create_user("engineer", job_title="软件工程师")

    def test_private_items_stay_out_of_reports_and_staff_routes(self):
        for category in ["software", "hardware", "company"]:
            item = Milestone.objects.create(title=f"task-{category}", category=category, date=date(2027, 1, 4))
            item.assignees.add(self.manager)
        Milestone.objects.create(title="secret-pending", category="company")
        for who in [self.owner, self.manager, self.engineer]:
            self.client.force_login(who)
            page = self.client.get(reverse("milestones"))
            self.assertContains(page, "task-hardware")
            self.assertContains(page, "task-software")
            self.assertContains(page, "task-company", count=int(who != self.engineer))
            self.assertContains(self.client.get(reverse("milestones"), {"pending": "1"}),
                                "secret-pending", count=int(who != self.engineer))
            records = str(self.client.get(reverse("weekly_workspace")).json())
            self.assertNotIn("task-company", records)
        self.assertEqual(self.client.get(reverse("milestones"), {"category": "company"}).status_code, 403)
        self.assertNotContains(self.client.get(reverse("milestone_import")), "公司发展")
        item.assignees.add(self.engineer)
        self.assertEqual(self.client.post(reverse("milestone_complete", args=[item.pk])).status_code, 403)

    def test_pending_to_scheduled(self):
        self.client.force_login(self.owner)
        data = dict(title="测试工作", category="hardware", assignees=[self.engineer.pk], status="planned")
        self.client.post(reverse("milestone_create"), data)
        item = Milestone.objects.get()
        self.client.force_login(self.engineer)
        self.assertNotContains(self.client.get(reverse("milestones")), data["title"])
        self.assertContains(self.client.get(reverse("milestones"), {"pending": "1"}), data["title"])
        self.assertFalse(self.client.get(reverse("weekly_workspace")).json()["records"])
        self.assertEqual(self.client.post(reverse("milestone_complete", args=[item.pk])).status_code, 403)
        self.client.force_login(self.owner)
        self.client.post(reverse("milestone_edit", args=[item.pk]), dict(data, date="2027-01-04"))
        self.client.force_login(self.engineer)
        self.assertIn(data["title"], str(self.client.get(reverse("weekly_workspace")).json()["records"]))

    def test_snapshot_import_once(self):
        self.client.force_login(self.owner)
        groups = [["甲 12.30", "#abc", [["测试", [["任务", "描述"]]]]],
                  ["乙", "#abc", [["第二项1.2", []], ["未定", []]]]]
        body = json.dumps([[["演示", "项目"], groups, []]])
        for _ in range(2):
            file = SimpleUploadedFile("map.html", f'<script id="snapshot">{body}</script>'.encode())
            response = self.import_and_confirm(dict(file=file, engineer=self.engineer.pk, year=2026))
            self.assertEqual(response.status_code, 302)
        items = self.engineer.assigned_milestones.all()
        self.assertEqual(items.count(), 3)
        self.assertIsNone(items.get(title="未定").date)
        self.assertEqual(items.get(title="第二项").date, date(2027, 1, 2))

    def import_and_confirm(self, data):
        url = reverse("milestone_import")
        page = self.client.post(url, data)
        if page.status_code != 200 or not page.context.get("review"):
            return page
        rows = [dict(index=i, **row) for i, row in enumerate(page.context["review"])]
        return self.client.post(url, {"category": page.context["category"], "action": "confirm",
                                     "token": page.context["token"], "rows": json.dumps(rows)})

    def upload(self, category, assignee):
        body = json.dumps([[["演示", "测试"], [["测试任务 12.30", "#abc", [["测试", []]]]], []]])
        file = SimpleUploadedFile("tasks.html", f'<script id="snapshot">{body}</script>'.encode())
        return self.import_and_confirm({
            "file": file, "engineer": assignee.pk, "year": 2026, "category": category,
        })

    def test_import_roles_and_categories(self):
        for actor in (self.engineer, self.manager):
            self.client.force_login(actor)
            self.assertContains(self.client.get(reverse("milestones")), "导入任务")
            self.assertEqual(self.client.get(reverse("milestone_import"), {"category":"company"}).status_code, 403)
            self.assertEqual(self.upload("company", actor).status_code, 403)
            self.assertEqual(self.upload("hardware", self.owner).status_code, 200)
            self.assertFalse(Milestone.objects.exists())
        self.client.force_login(self.engineer)
        for category in ("hardware", "software"):
            self.assertEqual(self.upload(category, self.engineer).status_code, 302)
            self.assertEqual(self.upload(category, self.engineer).status_code, 302)
        self.assertEqual(self.engineer.assigned_milestones.count(), 2)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("milestone_import")), "公司发展")
        self.assertEqual(self.upload("company", self.engineer).status_code, 200)
        self.assertFalse(Milestone.objects.filter(category="company").exists())
        self.assertEqual(self.upload("company", self.manager).status_code, 302)
        self.assertEqual(self.manager.assigned_milestones.get().category, "company")
        self.client.force_login(self.manager)
        self.assertNotIn("测试任务", str(self.client.get(reverse("weekly_workspace")).json()))

    def revoke(self, member, scope):
        url = reverse("milestone_create") + "?sections=1"
        rows = self.client.get(url).context["rows"]
        grant = next(key for user, grants in rows if user == member for field, _, key in grants if field == scope)
        return self.client.post(url, dict(member=member.pk, action="revoke", scope=scope, grant=grant))

    def test_cto_grant_replace_revoke(self):
        url = reverse("milestone_import")
        cto = User.objects.create_user("tech", job_title="CTO")
        grant = {"action":"set_cto", "account":cto.pk}
        self.client.force_login(cto)
        self.assertNotContains(self.client.get(url), "CTO 授权")
        self.assertEqual(self.client.post(url, grant).status_code, 403)
        self.assertEqual(self.upload("software", self.engineer).status_code, 200)
        self.assertFalse(Milestone.objects.exists())
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(url), "CTO 授权")
        self.assertEqual(self.client.post(url, grant).status_code, 302)
        self.assertContains(self.client.get(url), "CTO 授权 · tech")
        self.client.force_login(cto)
        for category in ("software", "hardware"):
            self.assertEqual(self.upload(category, self.engineer).status_code, 302)
        self.assertEqual(self.engineer.assigned_milestones.count(), 2)
        self.assertEqual(self.upload("company", self.manager).status_code, 403)
        self.assertEqual(self.client.get(url, {"category":"company"}).status_code, 403)
        self.assertNotContains(self.client.get(reverse("milestones")), "公司发展")
        self.client.force_login(self.owner)
        self.client.post(url, dict(grant, account=self.manager.pk))
        self.client.force_login(cto)
        self.assertEqual(self.upload("hardware", self.owner).status_code, 200)
        self.client.force_login(self.manager)
        self.assertEqual(self.upload("company", self.manager).status_code, 403)
        self.assertEqual(self.upload("hardware", self.owner).status_code, 302)
        self.client.force_login(self.owner)
        self.revoke(self.manager, "cto")
        self.client.force_login(self.manager)
        self.assertEqual(self.upload("hardware", self.owner).status_code, 200)

    def test_self_creation_and_revocation(self):
        create = reverse("milestone_create")
        settings = create + "?sections=1"
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("milestones")), "负责板块")
        self.assertContains(self.client.get(settings), "未分配")
        grant = dict(member=self.engineer.pk, section="software")
        self.assertEqual(self.client.post(settings, grant).status_code, 302)
        self.client.force_login(self.engineer)
        self.assertContains(self.client.get(reverse("milestones")), "新增里程碑")
        self.assertEqual(self.client.post(settings, dict(grant, section="both")).status_code, 403)
        page = self.client.get(create)
        self.assertNotContains(page, "公司发展")
        self.assertNotContains(page, "硬件")
        data = dict(category="software", title="蓝牙配对", status="planned", date="2027-01-04")
        for change in (dict(category="hardware"), dict(category="company"), dict(assignees=self.owner.pk), dict(status="done")):
            self.assertEqual(self.client.post(create, dict(data, **change)).status_code, 200)
        self.assertFalse(Milestone.objects.exists())
        self.assertEqual(self.client.post(create, data).status_code, 302)
        item = Milestone.objects.get()
        self.assertEqual(item.creator, self.engineer)
        self.assertEqual(item.assignees.get(), self.engineer)
        self.assertIn("蓝牙配对", str(self.client.get(reverse("weekly_workspace")).json()["records"]))
        for action in ("edit", "delete"):
            self.assertEqual(self.client.post(reverse("milestone_"+action, args=[item.pk]), data).status_code, 403)
        self.client.force_login(self.owner)
        self.revoke(self.engineer, "sections")
        self.client.force_login(self.engineer)
        self.assertEqual(self.client.post(create, data).status_code, 403)
        self.assertEqual(item.assignees.get(), self.engineer)

    def test_cto_section_assignment(self):
        create = reverse("milestone_create")
        self.client.force_login(self.owner)
        hw = User.objects.create_user("hw")
        for member, section in [(self.engineer, "software"), (hw,"hardware")]:
            self.client.post(create+"?sections=1", dict(member=member.pk,section=section))
        self.client.post(reverse("milestone_import"), dict(action="set_cto", account=self.manager.pk))
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(create), "硬件")
        data = dict(category="hardware", title="样机", status="planned", assignees=[hw.pk])
        for change in (dict(category="company"), dict(assignees=[hw.pk,self.engineer.pk]), dict(assignees=[])):
            self.assertEqual(self.client.post(create, dict(data, **change)).status_code, 200)
        self.assertFalse(Milestone.objects.exists())
        self.assertEqual(self.client.post(create,data).status_code,302)
        self.assertIsNone(hw.assigned_milestones.get().date)
        self.assertEqual(self.client.post(create,dict(data,category="software",assignees=[self.engineer.pk,self.manager.pk])).status_code,302)
        self.assertEqual(self.engineer.assigned_milestones.get().assignees.count(),2)
        self.client.force_login(hw)
        self.assertEqual(self.client.post(create,data).status_code,302)
        self.assertEqual(hw.assigned_milestones.count(),2)

    def test_timeline_earliest_deadline_first(self):
        self.client.force_login(self.engineer)
        for title, deadline in [
            ("平台管理", date(2027, 1, 23)), ("数据洞察", date(2027, 1, 20)),
            ("设备总览", date(2027, 1, 13)), ("设备联调", date(2027, 1, 13)),
            ("年末评审", date(2026, 12, 31)), ("待定甲", None), ("待定乙", None),
        ]:
            Milestone.objects.create(title=title, date=deadline, category="software")
        url = reverse("milestones")
        expected = ["年末评审", "设备总览", "设备联调", "数据洞察", "平台管理"]
        for filters in ({}, {"category": "software"}, {"status": "planned"}):
            with self.subTest(filters=filters):
                page = self.client.get(url, filters)
                self.assertEqual([entry.title for entry in page.context["items"]], expected)
                html = page.content.decode()
                positions = [html.index(f"<h3>{title}</h3>") for title in expected]
                self.assertEqual(positions, sorted(positions))
                self.assertLess(html.index("2026 年"), html.index("2027 年"))
        pending = self.client.get(url, {"pending": "1"})
        self.assertEqual([entry.title for entry in pending.context["items"]], ["待定甲", "待定乙"])

    def test_revoke_only_selected_grant(self):
        settings = reverse("milestone_create") + "?sections=1"
        self.client.force_login(self.owner)
        self.client.post(settings, dict(member=self.manager.pk, section="hardware"))
        self.client.post(reverse("milestone_import"), dict(action="set_cto", account=self.manager.pk))
        page = self.client.get(settings)
        self.assertContains(page, "确认取消授权", count=2)
        self.assertNotContains(page, "取消板块授权")
        self.client.force_login(self.manager)
        self.assertEqual(self.client.post(settings, dict(action="revoke", member=self.manager.pk, scope="cto")).status_code, 403)
        self.client.force_login(self.owner)
        self.revoke(self.manager, "cto")
        self.assertEqual(self.manager.groups.count(), 2)
        self.assertTrue(self.manager.groups.filter(name="汇报管理员").exists())
        self.revoke(self.manager, "sections")
        self.assertEqual(self.manager.groups.count(), 1)
        self.assertNotContains(self.client.get(settings), "确认取消授权")
