import io
import json
import zipfile
from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .milestones import CTO_GROUP
from .models import Milestone, User
from .task_import import ImportProblem, extract


def archive(name, xml):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as package:
        package.writestr(name, xml)
    return stream.getvalue()


class FileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("owner")
        cls.cto = User.objects.create_user("tech")
        cls.cto.groups.add(Group.objects.create(name=CTO_GROUP))
        cls.dev = User.objects.create_user("dev", display_name="小陈")
        cls.other = User.objects.create_user("other", display_name="小张")
        cls.url = reverse("milestone_import")

    def setUp(self):
        self.client.force_login(self.owner)

    def preview(self, name, body, category="software", member=None):
        return self.client.post(self.url, {"category": category, "year": 2026,
            "file": SimpleUploadedFile(name, body.encode() if isinstance(body, str) else body),
            "engineer": (member or self.dev).pk})

    def confirm(self, page, rows=None, category=None):
        if rows is None:
            rows = [dict(index=i, **row) for i, row in enumerate(page.context["review"])]
        return self.client.post(self.url, {"action": "confirm", "category": category or page.context["category"],
                                "token": page.context["token"], "rows": json.dumps(rows)})

    def test_workbook_dates_and_preview(self):
        from openpyxl import Workbook
        book = Workbook()
        book.active.append(["远聆研发"])
        book.active.append(["任务名称", "负责人", "截止日期", "备注"])
        book.active.append(["蓝牙", "小陈、CTO", date(2027, 1, 13), "验收"])
        second = book.create_sheet()
        second.append(["截止时间", "任务"])
        second.append(["", "待排期"])
        second.append(["2027/1/20", "不导入"])
        hidden = book.create_sheet()
        hidden.append(["秘密"])
        hidden.sheet_state = "hidden"
        data = io.BytesIO()
        book.save(data)
        page = self.preview("任务.XLSX", data.getvalue(), "hardware")
        self.assertContains(page, "核对硬件任务")
        self.assertNotContains(page, "秘密")
        self.assertFalse(Milestone.objects.exists())
        first, second, last = page.context["review"]
        self.assertEqual(first["date"], "2027-01-13")
        self.assertEqual(first["ids"], [self.dev.pk, self.cto.pk])
        self.assertEqual(second["ids"], [self.dev.pk])
        self.assertFalse(second["date"])
        first.update(title="蓝牙配对", date="2027-01-15")
        self.assertEqual(self.confirm(page, [dict(index=0, **first), dict(index=1, **second)]).status_code, 302)
        self.assertEqual(Milestone.objects.count(), 2)
        item = Milestone.objects.get(title="蓝牙配对")
        self.assertEqual(item.date, date(2027, 1, 15))
        self.assertEqual(item.category, "hardware")
        self.assertEqual(item.assignees.count(), 2)
        self.assertEqual(Milestone.objects.get(title="待排期").date, None)
        self.assertIn("蓝牙配对", self.plan(self.dev))
        self.assertIn("蓝牙配对", self.plan(self.cto))
        self.client.force_login(self.owner)
        again = self.preview("重命名.xlsx", data.getvalue(), "hardware")
        self.assertEqual(again.context["duplicates"], 2)

    def plan(self, member):
        self.client.force_login(member)
        return str(self.client.get(reverse("weekly_workspace")).json()["records"])

    def test_docx_table_and_paragraphs(self):
        xml = """<w:document xmlns:w="urn:test"><w:body>
        <w:p><w:r><w:t>12月31日 </w:t></w:r><w:r><w:t>首版评审</w:t></w:r></w:p>
        <w:tbl><w:tr><w:tc><w:p><w:t>任务</w:t></w:p></w:tc><w:tc><w:p><w:t>截止日期</w:t></w:p></w:tc></w:tr>
        <w:tr><w:tc><w:p><w:t>设备总览</w:t></w:p></w:tc><w:tc><w:p><w:t>1.13</w:t></w:p></w:tc></w:tr></w:tbl>
        </w:body></w:document>"""
        page = self.preview("计划.docx", archive("word/document.xml", xml))
        self.assertEqual([x["date"] for x in page.context["review"]], ["2026-12-31", "2027-01-13"])
        self.assertEqual(self.confirm(page).status_code, 302)
        self.assertEqual(self.confirm(page).status_code, 302)
        self.assertEqual(Milestone.objects.count(), 2)

    def test_plain_html_and_text(self):
        page = self.preview("list.html", "<script>alert(0)</script><ul><li>12.31 首版</li><li>1/13 联调</li></ul>")
        self.assertNotContains(page, "alert(0)")
        self.assertEqual(page.context["total"], 2)
        page = self.preview("tasks.md", "# 计划\n- [ ] 2027-01-02 测试\n- 2月30日 待定\n普通段落\n- 待排期任务")
        a, b, c, d = page.context["review"]
        self.assertEqual(a["title"], "测试")
        self.assertFalse(b["date"])
        self.assertTrue(b["warning"])
        self.assertTrue(c["warning"])
        self.assertFalse(d["warning"])
        self.assertFalse(d["date"])
        self.assertFalse(Milestone.objects.exists())

    def test_ambiguous_and_unavailable_names(self):
        User.objects.create_user("another", display_name="小陈")
        page = self.preview("a.csv", "任务,负责人,截止日期\n测试,小陈,2027-1-1\n联调,陌生人,未定".encode("gb18030"))
        for row in page.context["review"]:
            self.assertFalse(row["ids"])
            self.assertTrue(row["warning"])
        self.confirm(page)
        self.assertFalse(Milestone.objects.exists())

    def test_guards(self):
        self.client.force_login(self.dev)
        page = self.preview("list.tsv", "任务\t负责人\t截止日\n蓝牙\tother\t1.13")
        row = page.context["review"][0]
        self.assertFalse(row["ids"])
        self.assertEqual(self.confirm(page, [dict(index=0, **{**row, "ids":[self.other.pk]})]).status_code, 403)
        self.assertEqual(self.confirm(page, category="company").status_code, 403)
        self.client.force_login(self.owner)
        self.assertEqual(self.confirm(page).status_code, 403)
        self.client.force_login(self.cto)
        page = self.preview("test.txt", "1月12日 联调")
        self.cto.groups.clear()
        self.assertEqual(self.confirm(page).status_code, 403)
        self.assertFalse(Milestone.objects.exists())

    def test_expiry_empty_and_invalid(self):
        page = self.preview("a.txt", "1月2日 联调")
        self.confirm(page, [])
        with patch("django.core.signing.time.time", return_value=8888888888):
            self.confirm(page)
        for filename in ("a.png", "a.docx", "a.pdf", "a.xlsx", "a.doc", "a.xls"):
            with self.assertRaises(ImportProblem):
                extract(SimpleUploadedFile(filename, b"invalid"), 2026)
        self.assertFalse(Milestone.objects.exists())

    def test_tagged_lines_and_html_table(self):
        text = "任务名称：配对\n负责人：小陈\n截止日期：12月31日\n备注：检查连接\n任务：验收\n截止日：1月2日"
        rows = self.preview("word.txt", text).context["review"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["who"], "小陈")
        self.assertIn("检查连接", rows[0]["details"])
        self.assertEqual(rows[1]["date"], "2027-01-02")
        table = "<table><tr><th><p>任务名称</p></th><th>日期</th></tr><tr><td>接口</td><td>1月3日</td></tr></table>"
        rows = self.preview("web.htm", table).context["review"]
        self.assertEqual([(row["title"], row["date"]) for row in rows], [("接口", "2026-01-03")])

    def test_company_files_do_not_enter_shared_plans(self):
        page = self.preview("test.csv", "任务,负责人,截止日\n融资,owner,1.13", "company", self.owner)
        self.assertEqual(self.confirm(page).status_code, 302)
        self.assertNotIn("融资", self.plan(self.owner))
        self.client.force_login(self.dev)
        self.assertNotContains(self.client.get(reverse("milestones")), "融资")

    def test_scanned_pdf_and_oversize(self):
        from pypdf import PdfWriter
        pdf = PdfWriter()
        pdf.add_blank_page(width=500, height=500)
        content = io.BytesIO()
        pdf.write(content)
        self.assertContains(self.preview("scan.pdf", content.getvalue()), "扫描件请先做文字识别")
        with self.assertRaises(ImportProblem):
            extract(SimpleUploadedFile("large.txt", b"x" * (8 * 1024**2 + 1)), 2026)

    def test_word_date_headings_ranges_and_merged_cells(self):
        xml = """<w:document xmlns:w="urn:test"><w:body>
        <w:p><w:t>2027 年 1 月 13 日（周三）</w:t></w:p>
        <w:p><w:t>设备总览</w:t></w:p><w:p><w:t>确认联调</w:t></w:p>
        <w:p><w:t>外壳颜色 待定</w:t></w:p>
        <w:p><w:t>１．２０</w:t></w:p><w:p><w:t>数据洞察</w:t></w:p>
        <w:p><w:t>2027年1月21日—1月23日 平台管理</w:t></w:p>
        <w:tbl><w:tr><w:tc><w:p><w:t>任务</w:t></w:p></w:tc><w:tc><w:p><w:t>预计完成日期</w:t></w:p></w:tc></w:tr>
        <w:tr><w:tc><w:p><w:t>甲</w:t></w:p></w:tc><w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr><w:p><w:t>2027/1/25</w:t></w:p></w:tc></w:tr>
        <w:tr><w:tc><w:p><w:t>乙</w:t></w:p></w:tc><w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc></w:tr>
        <w:tr><w:tc><w:p><w:t>丙</w:t></w:p></w:tc><w:tc><w:p/></w:tc></w:tr>
        </w:tbl></w:body></w:document>"""
        page = self.preview("日期.docx", archive("word/document.xml", xml))
        self.assertEqual([row["date"] for row in page.context["review"]],
                         ["2027-01-13", "2027-01-13", None, "2027-01-20", "2027-01-23",
                          "2027-01-25", "2027-01-25", None])
        self.assertContains(page, 'value="2027-01-13"', count=2)
