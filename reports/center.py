"""The reporting centre reads submitted records only, never private draft fields."""
import json
from datetime import date

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from django.utils import timezone

from .models import DailyReport, WeeklyReport, WeeklyDraft, User
from .workspace import STATUS, clean, published, submit, WorkspaceError


@login_required
@require_GET
def index(request):
    return render(request, 'reports/center.html')


def role(user):
    if user.is_superuser and user.is_staff:
        return "owner"
    if user.groups.filter(name="汇报管理员").exists():
        return "manager"
    return "staff"


def describe(user, owner):
    result = dict(id=str(user.pk), name=user.name, dept=user.department,
                  role=role(user), active=user.is_active)
    if owner:
        result['email'] = user.username
    return result


def serialize(record):
    is_daily = isinstance(record, DailyReport)
    if is_daily:
        data = dict(work=record.today_work, goal=record.expected_result,
                    next=record.tomorrow_plan, issue=record.blockers,
                    state=str(STATUS.index(record.status)))
    else:
        data = published(record)
    return {
        'id': ('d' if is_daily else 'w') + str(record.pk),
        'uid': str(record.user_id), 'kind': 'daily' if is_daily else 'weekly',
        'day': str(record.report_date if is_daily else record.week_start),
        'data': data, 'version': record.updated_at.isoformat(),
    }


def overview(user):
    access = role(user)
    people = User.objects.prefetch_related('groups').order_by('display_name', 'username')
    if access == 'staff':
        people = people.filter(is_active=True)
    members = [describe(p, access == 'owner') for p in people]
    ids = [m['id'] for m in members]
    rows = [serialize(r) for r in DailyReport.objects.filter(user_id__in=ids)]
    rows.extend(serialize(r) for r in WeeklyReport.objects.filter(
        user_id__in=ids).prefetch_related("day_plans"))
    return JsonResponse(dict(
        me=str(user.pk), members=members, rows=rows, planUrl=reverse('weekly_create'),
        memberUrl=reverse('admin:reports_user_changelist') if access == 'owner' else '',
        dashboard=reverse('dashboard'), django=True,
    ))


def daily_save(obj, data):
    keys = {'work': 'today_work', 'goal': 'expected_result',
            'next': 'tomorrow_plan', 'issue': 'blockers'}
    for k, field in keys.items():
        text = data.get(k, '')
        if not isinstance(text, str) or len(text) > 5000 or '\x00' in text:
            raise WorkspaceError("请检查各项内容，每项最多 5000 字。")
        setattr(obj, field, text)
    if not obj.today_work.strip() or not obj.tomorrow_plan.strip():
        raise WorkspaceError("实际成果和下一步计划不能为空。")
    if data.get('state') not in ('1', '2', '3', '4'):
        raise WorkspaceError("请选择完成状态。")
    obj.status = STATUS[int(data['state'])]
    obj.save()


def weekly_save(obj, data, draft):
    before = published(obj)
    values = clean(data, obj.week_start, 'draft')
    has_plan = any(values[f'plan{i}'].strip() for i in range(5))
    has_review = any(values[f'review{i}'].strip() for i in range(5))
    if not has_plan and not has_review:
        raise WorkspaceError('请保留至少一项工作计划或复盘内容。')
    if has_review and obj.week_start > timezone.localdate():
        raise WorkspaceError('未来工作周暂不能提交复盘。')
    submit(obj, values, 'plan')
    submit(obj, values, 'review')
    if not has_review:
        obj.review_date = None
        obj.save(update_fields=['review_date'])
    if draft:
        # Preserve private changes. Only refresh values matching the prior publication.
        current = published(obj)
        for key, value in current.items():
            if draft.payload.get(key, '') == before.get(key, ''):
                draft.payload[key] = value
        draft.save()


@transaction.atomic
def write(actor, body):
    if not isinstance(body, dict) or body.get('action') not in ('delete', 'save'):
        return JsonResponse({'message': '仅可保存或删除汇报。'}, status=400)
    rid = body.get('id')
    deleting = body['action'] == 'delete'
    draft = None
    if rid:
        if not isinstance(rid, str) or rid[0] not in ('d','w') or not rid[1:].isdigit() or len(rid)>19:
            raise WorkspaceError('汇报编号无效。')
        model = DailyReport if rid[0] == 'd' else WeeklyReport
        query = model.objects.filter(pk=int(rid[1:]))
        uid = query.values_list('user_id', flat=True).first()
        if uid is None:
            return JsonResponse({'message': '此汇报已被删除。'}, status=404)
        if actor.pk != uid and role(actor) not in ('owner','manager'):
            return JsonResponse({'message': '无权修改其他人的汇报。'}, status=403)
        User.objects.select_for_update().get(pk=uid)
        obj = query.select_for_update().filter(user_id=uid).first()
        if not obj or obj.updated_at.isoformat() != body.get('version'):
            return JsonResponse({'message': '记录已更新，请刷新后再试。'}, status=409)
        if model is WeeklyReport:
            draft = WeeklyDraft.objects.select_for_update().filter(
                user_id=uid, week_start=obj.week_start).first()
    else:
        if deleting:
            raise WorkspaceError("未选择汇报。")
        day = date.fromisoformat(body['day'])
        if day > timezone.localdate() or day.year < 1900:
            raise WorkspaceError("请选择今天或过去的日期。")
        obj = DailyReport(user=actor, report_date=day)
    if deleting:
        if draft:
            if draft.payload.get('planDone') and draft.payload.get('reviewDone'):
                draft.delete()
            else:
                old = published(obj)
                private = {k: v for k,v in draft.payload.items() if v and old.get(k) != v}
                if private:
                    draft.payload = private
                    draft.save()
                else:
                    draft.delete()
        obj.delete()
    else:
        if not isinstance(body.get('data'), dict):
            raise WorkspaceError('请填写汇报内容。')
        if isinstance(obj, DailyReport):
            daily_save(obj, body['data'])
        else:
            weekly_save(obj, body['data'], draft)
    return JsonResponse({'ok': True})


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def api(request):
    if request.method == 'GET':
        return overview(request.user)
    try:
        return write(request.user, json.loads(request.body))
    except WorkspaceError as error:
        return JsonResponse({'message': str(error)}, status=400)
    except IntegrityError:
        return JsonResponse({'message': '当天已有日报，请在记录中选择编辑。'}, status=409)
    except (ValueError, TypeError, KeyError, OverflowError):
        return JsonResponse({'message': '请检查日期和表格内容。'}, status=400)
