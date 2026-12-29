from datetime import timedelta

from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import DailyReport, User, WeeklyDraft, WeeklyReport


class CenterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse('center_api')
        cls.admin = User.objects.create_superuser(username='admin', password=None)
        cls.worker = User.objects.create_user('worker')
        cls.peer = User.objects.create_user('peer')
        cls.manager = User.objects.create_user('lead')
        cls.manager.groups.add(Group.objects.get(name='汇报管理员'))
        cls.today = timezone.localdate()
        cls.week = cls.today - timedelta(days=cls.today.weekday())
        cls.daily = DailyReport.objects.create(user=cls.worker, report_date=cls.today,
                                              planned_work='上报', tomorrow_plan='下个任务')
        cls.report = WeeklyReport.objects.create(user=cls.worker, week_start=cls.week,
                                                week_summary='公开成绩')
        cls.report.day_plans.create(weekday=0, planned_work='原计划')
        cls.draft = WeeklyDraft.objects.create(user=cls.worker, week_start=cls.week,
                                              payload={'plan0':'原计划','review2':'私人风险草稿'})

    def lookup(self, user):
        self.client.force_login(user)
        rows = self.client.get(self.url).json()['rows']
        return {r['kind']:r for r in rows}

    def post(self, r, action='save'):
        return self.client.post(self.url, {**r, 'action':action}, content_type='application/json')

    def test_requires_auth_and_csrf(self):
        self.assertEqual(self.client.get(self.url).status_code,302)
        c=Client(enforce_csrf_checks=True)
        c.force_login(self.admin)
        self.assertEqual(c.post(self.url).status_code,403)
        self.assertContains(c.get(reverse('center')), '汇报中心')
        self.assertContains(c.get(reverse('center')), 'center.js')

    def test_owner_sees_submissions_not_private_drafts(self):
        self.client.force_login(self.admin)
        page=self.client.get(self.url)
        self.assertIn('公开成绩',str(page.json()))
        self.assertNotIn('私人风险草稿',str(page.json()))
        self.assertTrue(page.json()['memberUrl'])
        self.assertEqual(len(page.json()['rows']),2)

    def test_peer_cannot_edit_or_delete(self):
        rows=self.lookup(self.peer)
        for r in rows.values():
            r['uid']=str(self.peer.id)
            for op in ('save','delete'):
                self.assertEqual(self.post(r,op).status_code,403)
        self.assertEqual(self.client.get(self.url).json()['memberUrl'],'')
        self.assertTrue(WeeklyReport.objects.filter(pk=self.report.pk).exists())

    def test_admin_edits_and_removes_daily(self):
        r=self.lookup(self.admin)['daily']
        r['data']['planned_work']='修订内容'
        self.assertEqual(self.post(r).status_code,200)
        self.daily.refresh_from_db()
        self.assertEqual(self.daily.planned_work,'修订内容')
        self.assertEqual(self.daily.user,self.worker)
        self.assertEqual(self.post(r,'delete').status_code,409)
        self.assertEqual(self.post(self.lookup(self.admin)['daily'],'delete').status_code,200)
        self.assertFalse(DailyReport.objects.exists())

    def test_manager_updates_weekly_without_publishing_draft(self):
        r=self.lookup(self.manager)['weekly']
        r['data'].update({'plan0':'新计划','review0':'修订成绩','state0':'4'})
        self.assertEqual(self.post(r).status_code,200)
        self.report.refresh_from_db()
        self.draft.refresh_from_db()
        self.assertEqual(self.report.day_plans.get(weekday=0).planned_work,'新计划')
        self.assertEqual(self.report.week_summary,'修订成绩')
        self.assertEqual(self.report.risks,'')
        self.assertEqual(self.draft.payload['review2'],'私人风险草稿')
        self.assertEqual(self.draft.payload['plan0'],'新计划')
        self.assertEqual(self.client.get(self.url).json()['memberUrl'],'')
        self.manager.groups.clear()
        self.assertEqual(self.post(r,'delete').status_code,403)

    def test_delete_shared_week_preserves_private_changes(self):
        r=self.lookup(self.admin)['weekly']
        self.assertEqual(self.post(r,'delete').status_code,200)
        self.assertFalse(WeeklyReport.objects.exists())
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.payload['review2'],'私人风险草稿')

    def test_daily_create_and_export_fields(self):
        self.client.force_login(self.peer)
        data={'day':str(self.today),'uid':str(self.admin.pk),'data':{'state':'2','planned_work':'成果','tomorrow_plan':'计划','expected_result':'交付','difficulty':'风险'}}
        self.assertEqual(self.post(data).status_code,200)
        self.assertEqual(self.post(data).status_code,409)
        self.assertEqual(DailyReport.objects.get(user=self.peer).expected_result,'交付')
        data['day']=str(self.today+timedelta(days=1))
        self.assertEqual(self.post(data).status_code,400)

    def test_disabled_account_and_history(self):
        self.worker.is_active=False
        self.worker.save()
        self.assertEqual(len(self.lookup(self.admin)),2)
        self.assertEqual(len(self.lookup(self.peer)),0)
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get(self.url).status_code,302)
