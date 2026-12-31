import json
import logging
import re
from datetime import timedelta
from html import unescape
from urllib.error import HTTPError, URLError
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import DailyReport, PurchaseRequest, ShoppingItem, User, WeeklyReport

logger = logging.getLogger(__name__)


def clipped(value, limit=1200):
    return str(value or "")[:limit]


def user_context(user):
    today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())
    lines = [f"当前用户：{user.name}", f"今天日期：{today.isoformat()}"]
    recent_daily = user.daily_reports.all()[:5]
    if recent_daily:
        lines.append("最近日报（仅用于本次回答）：")
        for report in recent_daily:
            lines.append(
                f"- {report.report_date}：完成：{clipped(report.planned_work)}；"
                f"下一步：{clipped(report.tomorrow_plan, 500)}；"
                f"状态：{report.get_status_display()}"
            )
    weekly = (
        user.weekly_reports.filter(week_start=week_start)
        .prefetch_related("day_plans")
        .first()
    )
    if weekly:
        lines.append(f"本周（{week_start}）周计划：")
        for day in weekly.day_plans.all():
            lines.append(
                f"- {day.get_weekday_display()}：{clipped(day.planned_work, 700)}；"
                f"预期交付：{clipped(day.expected_result, 400)}"
            )
        if weekly.week_summary:
            lines.append(f"本周复盘：{clipped(weekly.week_summary)}")
    else:
        lines.append("本周尚未填写周报。")
    purchases = user.purchases.all()[:5]
    if purchases:
        lines.append("本人最近采购申请：")
        for purchase in purchases:
            detail = purchase.detail if isinstance(purchase.detail, dict) else {}
            items = detail.get("items", [])
            item_names = "、".join(
                str(item.get("item", "")) for item in items if isinstance(item, dict)
            )
            lines.append(
                f"- {purchase.submitted:%Y-%m-%d}：{item_names}；"
                f"金额 {purchase.cents / 100:.2f} 元；状态：{purchase.get_status_display()}；"
                f"用途：{clipped(detail.get('purpose'), 400)}"
            )
    return "\n".join(lines)


def clean_history(raw_history):
    if not isinstance(raw_history, list):
        raise ValueError("对话记录格式错误")
    history = []
    for item in raw_history[-8:]:
        if not isinstance(item, dict):
            raise ValueError("对话记录格式错误")
        role = item.get("role")
        content = item.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            raise ValueError("对话记录格式错误")
        if len(content) > 3000 or "\0" in content:
            raise ValueError("单条对话内容过长")
        history.append({"role": role, "content": content})
    return history


def should_include_team(message):
    keywords = ("团队", "公司", "大家", "所有人", "成员", "同事", "汇总", "统计", "全员")
    return any(keyword in message for keyword in keywords) or bool(
        mentioned_members(message)
    )


def mentioned_members(message):
    """Resolve names and common Chinese title mentions without broadening access."""
    folded = message.casefold()
    matched = []
    for user in User.objects.filter(is_active=True).order_by("id"):
        names = (user.display_name, user.first_name, user.username)
        if any(name and name.casefold() in folded for name in names):
            matched.append(user)
            continue
        surname = user.name[:1]
        if surname and any(
            f"{surname}{title}" in message for title in ("总", "经理", "老师")
        ):
            matched.append(user)
    return matched


def team_context(message=""):
    lines = ["以下为当前用户有权限查看的团队已保存内容，不包含账号凭据："]
    today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())
    members = mentioned_members(message)
    daily_query = DailyReport.objects.select_related("user").order_by(
        "-report_date", "-updated_at"
    )
    if members:
        daily_query = daily_query.filter(user__in=members)
    daily = daily_query[:30]
    for report in daily:
        lines.append(
            f"- 团队日报 {report.report_date} / {report.user.name}："
            f"工作：{clipped(report.planned_work, 700)}；"
            f"交付物：{clipped(report.expected_result, 300)}；"
            f"下一步：{clipped(report.tomorrow_plan, 300)}；"
            f"状态：{report.get_status_display()}"
        )

    if "今天" in message:
        members_for_today = members or list(User.objects.filter(is_active=True))
        reported_ids = set(
            DailyReport.objects.filter(
                user__in=members_for_today, report_date=today
            ).values_list("user_id", flat=True)
        )
        for member in members_for_today:
            if member.id not in reported_ids:
                lines.append(f"- {today} / {member.name}：今天尚未填写日报。")

    weekly_query = (
        WeeklyReport.objects.select_related("user")
        .prefetch_related("day_plans")
        .order_by("-week_start", "-updated_at")
    )
    if members:
        weekly_query = weekly_query.filter(user__in=members)
    weekly = weekly_query[:12]
    for report in weekly:
        summary = report.week_summary or report.coordination_needed
        if summary:
            lines.append(
                f"- 团队周报 {report.week_start} / {report.user.name}：{clipped(summary, 700)}"
            )
        if report.week_start == week_start and today.weekday() <= 4:
            # 读取本周全部已填写的日计划(不只今天),用户写的内容助手都应可见
            for day in report.day_plans.all():
                if not day.planned_work:
                    continue
                lines.append(
                    f"- 本周周计划 {report.week_start} {day.get_weekday_display()} / "
                    f"{report.user.name}（计划，不代表已完成）："
                    f"{clipped(day.planned_work, 700)}；"
                    f"预期交付：{clipped(day.expected_result, 300)}"
                )
        if members and "周" in message:
            for day in report.day_plans.all():
                lines.append(
                    f"- 周计划 {report.week_start} / {report.user.name} / "
                    f"{day.get_weekday_display()}（计划）：{clipped(day.planned_work, 500)}"
                )
    purchases = PurchaseRequest.objects.select_related("applicant").order_by("-submitted")[:5]
    for purchase in purchases:
        detail = purchase.detail if isinstance(purchase.detail, dict) else {}
        lines.append(
            f"- 团队采购 {purchase.applicant.name}：{clipped(detail.get('purpose'), 400)}；"
            f"{purchase.cents / 100:.2f} 元；{purchase.get_status_display()}"
        )
    shopping = ShoppingItem.objects.filter(status=ShoppingItem.Status.PENDING).select_related("created_by")[:10]
    for item in shopping:
        lines.append(
            f"- 待购物品 {item.name}：数量 {item.quantity}；"
            f"预计单价 {item.estimated_price_yuan} 元；{item.notes[:300]}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 联网搜索（后备方案）
#
# 生产环境的 Kimi 端点（api.kimi.com/coding/v1）已明确拒绝 Moonshot 内置的
# $web_search 工具（实测 HTTP 400: "builtin_function $web_search is no longer
# supported on /v1/chat/completions"），而 DuckDuckGo 免 key 接口在服务器所在
# 网络不可达，因此采用后备方案：服务端抓取 Bing 搜索结果页，提取标题与摘要后
# 注入 system 上下文，再请模型基于结果回答。
# 搜索任何环节失败都返回空字符串，由 chat() 静默降级为普通对话，不影响主流程。
# ---------------------------------------------------------------------------
BING_SEARCH_URL = "https://www.bing.com/search"

WEB_SEARCH_KEYWORDS = (
    "新闻", "热搜", "头条", "时事", "热点", "天气", "股价", "汇率", "金价",
    "油价", "票房", "比分", "赛程", "最新", "实时", "联网", "搜索", "搜一下",
    "帮我查", "查一下", "百度", "谷歌", "必应", "微博", "地震", "台风",
    "限行", "放假",
)


def needs_web_search(message):
    """粗略判断问题是否需要实时网络信息（命中关键词才触发，避免每次对话都检索）。"""
    capability_tokens = ("你可以", "你能", "现在可以", "能不能", "你会不会", "能否", "是否可以")
    asks_capability = any(token in message for token in capability_tokens)
    if asks_capability and ("联网" in message or "搜索" in message):
        # 用户在问助手自身能力（如“你现在可以搜索网络吗”），无需真正检索
        return False
    return any(keyword in message for keyword in WEB_SEARCH_KEYWORDS)


def strip_html(fragment):
    text = re.sub(r"<[^>]+>", "", fragment)
    return unescape(text).strip()


def web_search(query, limit=5):
    """抓取 Bing 搜索结果并格式化为上下文文本；任何失败都返回空字符串。"""
    query = str(query or "").strip()[:300]
    if not query:
        return ""
    url = f"{BING_SEARCH_URL}?q={quote_plus(query)}&setlang=zh-CN&mkt=zh-CN"
    search_request = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
            ),
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
    )
    try:
        with urlopen(search_request, timeout=10) as response:
            page = response.read(1_000_000).decode("utf-8", errors="replace")
    except (HTTPError, URLError, TimeoutError, ValueError, OSError):
        logger.warning("Web search request failed", exc_info=True)
        return ""
    lines = []
    for block in re.findall(r'<li class="b_algo"[^>]*>(.*?)</li>', page, re.S)[:limit]:
        title_match = re.search(
            r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S
        )
        if not title_match:
            continue
        href, title = title_match.group(1), strip_html(title_match.group(2))
        snippet_match = re.search(r"<p[^>]*>(.*?)</p>", block, re.S)
        snippet = strip_html(snippet_match.group(1)) if snippet_match else ""
        lines.append(
            f"{len(lines) + 1}. {title} — {clipped(snippet, 200)}（{href}）"
        )
    if not lines:
        logger.warning("Web search returned no parseable results")
        return ""
    header = (
        "以下为联网搜索（Bing）实时结果，仅供回答当前问题参考；"
        "请基于结果回答并说明信息来自联网搜索，不要编造结果之外的实时信息："
    )
    return clipped(header + "\n" + "\n".join(lines), 2000)


@login_required
@require_POST
def chat(request):
    if not settings.KIMI_API_KEY:
        return JsonResponse({"message": "AI 小助手暂未配置，请联系管理员。"}, status=503)
    try:
        body = json.loads(request.body)
        message = body.get("message", "").strip()
        if not message or len(message) > 3000 or "\0" in message:
            raise ValueError("请输入 1–3000 字的问题")
        history = clean_history(body.get("history", []))
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
        return JsonResponse({"message": str(error) or "请检查输入内容。"}, status=400)

    system_prompt = """你是“远聆”，远聆创新科技团队工作汇报平台的 AI 小助手。
请始终用简体中文回答，语气亲切、专业、简洁。你可以帮助用户：
1. 根据提供的本人日报和周报数据整理、起草日报或周报；
2. 拆解工作计划、提炼交付物、提示风险与协调事项；
3. 解答迹点平台的使用问题；
4. 协助整理采购申请，引导用户补充物品、数量、单价、用途、原因和采购时间；
5. 提供一般办公和写作建议。
不得编造用户已经完成的工作、数据或成果。信息不足时，请说明需要补充什么。
    日报和周计划必须区分：周计划是安排，不代表已经完成；没有当天日报时要明确说明，再提供当天周计划。
你只能提供建议和文本，不能直接保存、修改或删除任何汇报，也不能批准采购或付款。需要用户提供更多事实时，请提出简短的问题。
你只有只读权限，不得执行 SQL 或修改任何数据。团队信息只能来自上述明确提供的已保存内容。
以下上下文仅属于当前登录用户，不要向其他人透露，也不要把计划描述为已完成的成果。
你现在具备联网搜索能力：当用户询问新闻、天气、汇率、股价、最新动态等实时信息时，系统会自动联网检索，并以“以下为联网搜索（Bing）实时结果”的格式把结果提供给你。请优先依据搜索结果回答，并注明信息来自联网搜索；不要声称自己不能联网。若本次没有提供搜索结果，说明未触发联网检索或检索失败，此时不要编造实时信息，可按已有知识回答并提示信息可能不是最新的。"""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "system", "content": user_context(request.user)},
        *history,
        {"role": "user", "content": message},
    ]
    if should_include_team(message):
        messages.insert(2, {"role": "system", "content": team_context(message)})
    if needs_web_search(message):
        search_context = web_search(message)
        if search_context:
            # 注入到用户问题之前；检索失败时 search_context 为空，自动降级为普通对话
            messages.insert(len(messages) - 1, {"role": "system", "content": search_context})
    payload = json.dumps(
        {
            "model": settings.KIMI_MODEL,
            "messages": messages,
            "max_tokens": 3000,
            "stream": False,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    api_request = Request(
        settings.KIMI_BASE_URL.rstrip("/") + "/chat/completions",
        data=payload,
        headers={
            "Authorization": f"Bearer {settings.KIMI_API_KEY}",
            "Content-Type": "application/json",
            "User-Agent": "Jidian-Worklog/1.0",
        },
        method="POST",
    )
    try:
        with urlopen(api_request, timeout=60) as response:
            result = json.loads(response.read().decode("utf-8"))
        content = result["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if not content.strip():
            raise ValueError("Empty assistant response")
        return JsonResponse({"reply": content.strip()})
    except HTTPError as error:
        logger.warning("Kimi API returned HTTP %s", error.code)
    except (URLError, TimeoutError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        logger.warning("Kimi API request or response failed", exc_info=True)
    return JsonResponse(
        {"message": "远聆暂时无法连接 AI 服务，请稍后再试。"}, status=502
    )
