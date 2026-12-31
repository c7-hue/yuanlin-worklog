"""Preview task files without storing the original document. Recheck permissions on confirm."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from datetime import date

from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction

from .assignments import refresh_assignments, schedule
from .models import Milestone
from .task_reader import MAX_FILE, SUFFIXES


class ImportProblem(ValueError):
    pass


def extract(upload, year):
    ext = Path(upload.name).suffix[1:].lower()
    if ext not in SUFFIXES:
        raise ImportProblem("暂不支持该格式。图片和扫描件请先转为文字或表格。")
    if upload.size > MAX_FILE:
        raise ImportProblem("文件不能超过 8 MB，请拆分后再试。")
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).with_name("task_reader.py")), ext, str(year)],
            input=upload.read(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=14,
            env={"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}, check=True,
        )
        result = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ImportProblem("解析超时或文档过于复杂，请拆分后再试。") from exc
    if "error" in result:
        raise ImportProblem(result["error"])
    return result["rows"]


def match_people(text, members, default, cto_ids):
    if not text:
        return ([default.pk] if default else []), ""
    ids = []
    for name in re.split(r"[,，、;；/&＋+\n]+", text):
        key = name.strip().lstrip("@").casefold()
        if not key:
            continue
        if key == "cto":
            matches = [u.pk for u in members if u.pk in cto_ids]
        else:
            matches = [u.pk for u in members if key in
                       (u.username.casefold(), u.name.strip().casefold(), u.job_title.strip().casefold())]
        if len(matches) != 1:
            return [], "请手动核对负责人"
        if matches[0] not in ids:
            ids.append(matches[0])
    return ids, ""


def preview(rows, user, category, members, default, cto_ids):
    keys = []
    for row in rows:
        who = row.get("who", "")
        ids, hint = match_people(who, members, default, cto_ids)
        row["ids"] = ids
        row["warning"] = " · ".join(x for x in (row.get("warning"), hint) if x)
        # Preserve existing map identities; ordinary documents use normalized task content.
        key = row.pop("source_key", None)
        if not key:
            identity = ["file-v1", row["title"], row["date"], row["details"], who or ids]
            key = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()
        if category != Milestone.Category.SOFTWARE:
            key = hashlib.sha256(f"{category}:{key}".encode()).hexdigest()
        keys.append(key)
    seen = set(Milestone.objects.filter(source_key__in=keys).values_list("source_key", flat=True))
    for row, key in zip(rows, keys):
        row["duplicate"] = key in seen
        seen.add(key)
    token = signing.dumps([user.pk, category, keys], salt="milestone-import-v1", compress=True)
    return {"review": rows, "token": token, "people": members, "total": len(rows),
            "duplicates": sum(r["duplicate"] for r in rows)}


def validated(request, category, allowed):
    try:
        uid, section, keys = signing.loads(request.POST.get("token", ""), salt="milestone-import-v1", max_age=1800)
    except signing.BadSignature as exc:
        raise ImportProblem("预览已失效，请重新上传文件。") from exc
    if uid != request.user.pk or section != category:
        raise PermissionDenied
    try:
        rows = json.loads(request.POST.get("rows", ""))
    except (ValueError, RecursionError):
        raise ImportProblem("无法读取确认结果，请启用 JavaScript 后重试。")
    if not isinstance(rows, list) or not 1 <= len(rows) <= len(keys):
        raise ImportProblem("请至少勾选一项任务。")
    output = []
    indices = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ImportProblem("任务内容无效，请重新预览。")
        index = row.get("index")
        if type(index) is not int or not 0 <= index < len(keys) or index in indices:
            raise ImportProblem("任务序号无效，请重新预览。")
        indices.add(index)
        title, details = row.get("title"), row.get("details", "")
        if not isinstance(title, str) or not isinstance(details, str) or "\0" in title + details:
            raise ImportProblem("任务名称或说明无效。")
        title = " ".join(title.split())
        if not 1 <= len(title) <= 100 or len(details) > 3000:
            raise ImportProblem(f"第 {index + 1} 项请填写 1 至 100 字的名称，说明最多 3000 字。")
        try:
            due = date.fromisoformat(row["date"]) if row.get("date") else None
            if due and not 1901 <= due.year <= 9998:
                raise ValueError
        except (ValueError, TypeError):
            raise ImportProblem(f"第 {index + 1} 项截止日期无效。")
        ids = row.get("ids")
        if not isinstance(ids, list) or not ids:
            raise ImportProblem(f"请为第 {index + 1} 项指定负责人。")
        if any(type(pk) is not int or pk not in allowed for pk in ids):
            raise PermissionDenied
        output.append((keys[index], dict(title=title, date=due, details=details.strip()), set(ids)))
    return output


@transaction.atomic
def save_tasks(request, category, allowed):
    tasks = validated(request, category, set(allowed.values_list("pk", flat=True)))
    scheduled = pending = 0
    pairs = set()
    for key, fields, ids in tasks:
        item, created = Milestone.objects.get_or_create(
            source_key=key, defaults={**fields, "creator": request.user, "category": category})
        if not created:
            continue
        item.assignees.add(*ids)
        if item.date:
            scheduled += 1
            if category != Milestone.Category.COMPANY:
                pairs.update((pk, day) for pk in ids for day in schedule(item.date))
        else:
            pending += 1
    if pairs:
        refresh_assignments(pairs)
    return scheduled, pending, len(tasks) - scheduled - pending
