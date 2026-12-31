"""Map tables, lists and short paragraphs to reviewable milestone candidates."""
import re
from datetime import date, timedelta


class RowError(ValueError):
    pass


HEADINGS = {
    "title": ("任务名称", "任务名", "任务", "里程碑", "里程碑名称", "任务标题", "标题", "工作任务",
              "工作内容", "工作事项", "待办事项", "事项", "工作计划", "任务内容", "工作项", "目标",
              "工作目标", "项目名称", "功能名称", "任务描述", "task", "taskname", "title", "milestone", "name"),
    "due": ("截止日期", "截止日", "截至日期", "日期", "截止", "截止时间", "截至时间", "截止期限", "预计完成日期", "要求完成时间", "完成时限", "计划结束时间", "结束时间", "计划日期", "时间安排", "计划时间", "目标日期", "完成节点", "DDL", "ddl", "计划完成日期", "预计完成时间",
            "完成日期", "最晚完成日期", "结束日期", "时间节点", "计划完成时间", "预期完成时间", "完成时间",
            "时间", "交付时间", "交付日期", "deadline", "due", "duedate", "date", "enddate"),
    "who": ("负责人", "负责人员", "负责成员", "责任人", "执行人", "经办人", "指派给", "成员", "人员",
            "姓名", "负责人账号", "账号", "分配给", "assignee", "assignees", "owner", "responsible"),
    "omit": ("序号", "编号", "序", "id", "no", "序列", "#"),
}
LOOKUP = {value: key for key, names in HEADINGS.items() for value in names}
STAMP = re.compile(
    r"(?<![\dVv.])(?:(?P<year>\d{4})\s*[./年-]\s*)?"
    r"(?P<month>\d{1,2})\s*[./月-]\s*(?P<day>\d{1,2})(?!\d|\.\d)\s*[日号]?"
    r"(?:[ T]+\d{1,2}:\d{2}(?::\d{2})?)?"
)
NUMBER = re.compile(r"^\s*(?:[-*•·●□☐✓✔]+\s*(?:\[[ xX]\]\s*)?|\d{1,3}[、)）]|\d{1,3}\.\s+|[（(]\d+[）)])\s*")
OWNER = re.compile(r"(?:负责人|执行人|责任人|指派给|owner|assignee)(?:\s*[:：]\s*|\s+)([^\s;；|。()（）]+?)(?=[，,](?:截止|备注|说明|日期)|[\s;；|。()（）]|$)", re.I)
UNSET = {"", "-", "—", "无", "未定", "待定", "暂无", "待确认", "待安排", "tbd", "n/a", "未设置"}


def clean(value):
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(value)).strip()


def heading(name):
    return re.sub(r"\(.*?\)|（.*?）|[\s_*:：.]", "", name.lower())


def kind(name):
    return LOOKUP.get(heading(name))


def table_records(table):
    rows = [[clean(x) for x in row] for row in table]
    header = None
    for idx, values in enumerate(rows[:10]):
        if any(kind(v) == "title" for v in values) and (len(values) > 1 or idx == 0):
            header = idx
            if any(kind(v) in ("who", "due") for v in values):
                break
    if header is None:
        for values in rows:
            stripped = [v for v in values if v]
            if len(stripped) > 1 and stripped[0].isdigit() and len(stripped[0]) < 5:
                stripped.pop(0)
            if stripped:
                yield (" ".join(stripped), "", "", "", False)
        return
    names = rows[header]
    # Prefer the title over a separate description column.
    col = min((i for i, name in enumerate(names) if kind(name) == "title"),
              key=lambda i: HEADINGS["title"].index(heading(names[i])))
    for values in rows[header + 1:]:
        if not any(values) or values == names:
            continue
        desc = []
        title = values[col] if col < len(values) else ""
        due = who = ""
        for i, value in enumerate(values):
            if i == col or not value:
                continue
            label = names[i] if i < len(names) else ""
            field = kind(label)
            if field == "due" and not due:
                due = value
            elif field == "who":
                who = (who + "、" + value).strip("、")
            elif field != "omit":
                desc.append(f"{label} · {value}" if label else value)
        if title or due or who or desc:
            yield title, due, who, "\n".join(desc), True


def date_text(text):
    # Normalise only calendar typography, retaining the original task wording.
    text = text.translate(str.maketrans("０１２３４５６７８９．／－～", "0123456789./-~"))
    text = re.sub(r"[\u200b\ufeff\u00ad]", "", text)
    text = re.sub(r"(?<=\d)[‑–—−](?=\d)", "-", text)
    text = re.sub(r"(?<!\d)((?:19|20)\d{2})([01]\d)([0-3]\d)(?!\d)", r"\1-\2-\3", text)
    return text


def date_line(text):
    match = STAMP.search(text)
    if not match:
        return None
    prefix = text[:match.start()].strip("【[（( ：:　#")
    suffix = text[match.end():].strip(" 】]）) ：:　")
    suffix = re.sub(r"^[（(]?(?:周|星期)[一二三四五六日天]", "", suffix).strip(" ）) ：:")
    if suffix not in ("", "前", "截止", "之前"):
        return None
    if not prefix or kind(prefix) == "due":
        return match[0].strip(), bool(prefix)
    return None


def records(blocks):
    for block in blocks:
        if isinstance(block, list):
            yield from table_records(block)
        else:
            for line in block.splitlines():
                text = date_text(clean(line))
                if not text or text.startswith("#") or text in ("项目计划", "任务清单", "任务列表", "项目计划表"):
                    continue
                yield text, "", "", "", False


def grouped_fields(blocks):
    # A Word list may put a task and its labelled fields in consecutive paragraphs.
    pending = None
    for row in records(blocks):
        title, due, who, description, structured = row
        match = re.fullmatch(r"([^:：]{1,12})[:：]\s*(.+)", title)
        if pending and not structured and not pending[4] and match:
            label, value = match.groups()
            field = kind(label)
            if field == "due" and not pending[1]:
                pending[1] = value
                continue
            if field == "who" and not pending[2]:
                pending[2] = value
                continue
            if label in ("备注", "说明", "交付物", "详情", "验收标准"):
                pending[3] = (pending[3] + "\n" + title).strip()
                continue
        if pending:
            yield pending
        pending = list(row)
    if pending:
        yield pending


def candidates(blocks):
    rows = list(grouped_fields(blocks))
    shared = ""
    for i, row in enumerate(rows):
        title, due, who, description, structured = row
        title, due = date_text(title), date_text(due)
        if structured:
            shared = ""
        label = None if structured else date_line(title)
        if label and not due:
            # A date on its own above a list is a heading, not an empty task.
            shared = label[0]
            continue
        if not structured and not due and not STAMP.search(title):
            if shared and not re.search(r"待定|未定|暂无日期|无截止|待安排|未排期", title):
                due = shared
            elif i + 1 == len(rows) - 1 and not rows[i+1][4]:
                trailing = date_line(rows[i+1][0])
                if trailing:
                    due = trailing[0]
        yield title, due, who, description, structured


def normalize(blocks, year):
    result = []
    current_year, previous_month = year, None
    previous_table = False
    for title, due, who, description, structured in candidates(blocks):
        if previous_table and not structured:
            current_year, previous_month = year, None
        previous_table = structured
        warnings = []
        is_list_item = NUMBER.match(title)
        title = NUMBER.sub("", title).strip()
        if not structured:
            title = re.sub(r"^(任务名称|任务|里程碑|事项)\s*[:：]\s*", "", title)
            match = OWNER.search(title)
            if match:
                who = match[1].rstrip("，,")
                title = title[:match.start()] + " " + title[match.end():]
            match = re.search(r"(?:备注|说明|详情|交付物)\s*[:：]\s*(.*)", title)
            if match:
                description = (match[1] + "\n" + description).strip()
                title = title[:match.start()]
        if who.lower() in UNSET:
            who = ""
        stamp = None
        if due.lower() in UNSET:
            due = ""
        if due and re.fullmatch(r"\d{8}", due):
            due = f"{due[:4]}-{due[4:6]}-{due[6:]}"
        if due and re.fullmatch(r"\d{5}(?:\.0+)?", due):
            due = (date(1899, 12, 30) + timedelta(days=int(float(due)))).isoformat()
        stamps = list(STAMP.finditer(due or title))
        range_start = None
        if len(stamps) == 2:
            left, right = stamps
            gap = (due or title)[left.end():right.start()].strip()
            if re.fullmatch(r"(?:至|到|~|～|[-—–]+)", gap):
                range_start = left
                stamps = [right]
            elif re.search(r"(?:截止|截至|完成|结束|交付)(?:日期|时间|日)?\s*[:：]?$", gap):
                stamps = [right]
        if len(stamps) == 1:
            found = stamps[0]
            yyyy, mm, dd = found.groups()
            month, day = int(mm), int(dd)
            target = int(yyyy) if yyyy else current_year + int(previous_month == 12 and month == 1)
            if range_start and not yyyy:
                start_year, start_month, _ = range_start.groups()
                target = int(start_year or current_year) + int(int(start_month) == 12 and month == 1)
            try:
                if not 1901 <= target <= 9998:
                    raise ValueError
                stamp = date(target, month, day)
            except ValueError:
                warnings.append("请核对日期 " + (due or found[0])[:50])
            else:
                # An explicit year anchors subsequent dates within that list. A
                # separate free-text list after a table starts at the form year.
                current_year, previous_month = target, month
                if not due:
                    before = re.sub(r"(?:计划完成时间|截止日期|截止时间|截至|截止|到期|交付日期|完成日期|日期|due)\s*[:：]?\s*$",
                                    "", title[:(range_start or found).start()], flags=re.I)
                    after = re.sub(r"^\s*(?:前|截止|到期)", "", title[found.end():])
                    title = before + " " + after
        elif stamps or due:
            warnings.append("请核对截止日 " + (due[:50] if due else "（发现多个日期）"))
        title = re.sub(r"\s+", " ", title).strip(" \t，,。；;:：|、-—()（）")
        if not title:
            warnings.append("请补充任务名称")
        if len(title) > 100:
            description = title + "\n" + description
            title = title[:98] + "…"
            warnings.append("原文较长，请精简名称")
        if len(description) > 3000 or len(who) > 500:
            raise RowError("单项说明超过 3000 字或负责人过长，请拆分任务。")
        if not structured and not stamp and not who and not is_list_item and not warnings:
            warnings.append("未标日期的文本，请确认是任务")
        result.append({"title": title, "date": stamp, "details": description.strip(),
                       "who": who, "warning": " · ".join(warnings)})
        if len(result) > 300:
            raise RowError("一次最多识别 300 项，请分批导入。")
    if not result:
        raise RowError("没有识别到任务。请检查任务名称列，或将每项任务写在单独一行。")
    return result
