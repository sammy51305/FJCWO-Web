import base64
import io
import logging
import uuid
from collections import defaultdict

import qrcode
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import InstrumentFamily, User
from apps.notifications.utils import fmt_dt, push_line_message
from apps.public.models import Venue
from apps.scores.models import Score, normalize_drive_url, validate_drive_url

from .roll_call import build_expected, build_roll_call
from .models import (
    EventPartFolder, LeaveRequest, PerformanceAttendance, PerformanceEvent,
    Rehearsal, RehearsalAttendance, RehearsalQRToken, Setlist,
)


logger = logging.getLogger(__name__)


@login_required
def event_list(request):
    S = PerformanceEvent.Status
    base = PerformanceEvent.objects.select_related('performance_venue')

    upcoming = base.exclude(status__in=[S.FINISHED, S.CANCELLED]).order_by('performance_date')
    past = base.filter(status=S.FINISHED).order_by('-performance_date')
    can_view_cancelled = request.user.is_superuser or request.user.is_admin_role
    cancelled = base.filter(status=S.CANCELLED).order_by('-performance_date') if can_view_cancelled else None

    return render(request, 'events/event_list.html', {
        'upcoming': upcoming,
        'past': past,
        'cancelled': cancelled,
    })


@login_required
def event_detail(request, pk):
    event = get_object_or_404(
        PerformanceEvent.objects.select_related('performance_venue'),
        pk=pk
    )
    rehearsals = event.rehearsals.select_related('venue').order_by('sequence')
    setlists = event.setlists.select_related('score').order_by('order')

    # 我的出席意願（#13-6）。沒有紀錄 = 待確認，不預先建列——
    # 「還沒表態」本身就是要呈現的狀態，硬建一筆反而分不出「按過」與「沒按過」。
    my_attendance = None
    if request.user.is_authenticated:
        my_attendance = PerformanceAttendance.objects.filter(
            event=event, member=request.user
        ).first()

    return render(request, 'events/event_detail.html', {
        'event': event,
        'rehearsals': rehearsals,
        'setlists': setlists,
        'now': timezone.now(),
        'my_intent': my_attendance.intent if my_attendance else PerformanceAttendance.Intent.PENDING,
        'my_decline_reason': my_attendance.decline_reason if my_attendance else '',
    })


@login_required
def rehearsal_detail(request, pk):
    rehearsal = get_object_or_404(
        Rehearsal.objects.select_related('event', 'venue', 'summary_by'),
        pk=pk
    )
    qr_token = getattr(rehearsal, 'qr_token', None)
    return render(request, 'events/rehearsal_detail.html', {
        'rehearsal': rehearsal,
        'now': timezone.now(),
        'checkin_token': qr_token.token if qr_token and qr_token.is_valid() else None,
        'my_checkin': my_checkin(rehearsal, request.user),
        'expected': expected_for(rehearsal, request.user) if rehearsal.leave_open else None,
    })


def expected_for(rehearsal, user):
    """團員版「這場誰會來」（見 roll_call.build_expected），給提早到排椅子的團員看。

    幹部看完整點名表，不用這份；訪客（GUEST）不是團員，也不給看。
    """
    if rehearsal is None or user.is_officer or user.role == User.Role.GUEST:
        return None
    return build_expected(rehearsal)


def my_checkin(rehearsal, user):
    """這個人在這場排練已簽到的出席紀錄，沒簽到回傳 None。

    首頁與排練詳情頁用來決定顯示「我要簽到」按鈕還是「已簽到」：
    QR Code 還有效不代表這個人還沒簽（2026-11 回饋：簽到後按鈕還在）。
    """
    if rehearsal is None:
        return None
    return RehearsalAttendance.objects.filter(
        rehearsal=rehearsal, member=user, status=RehearsalAttendance.Status.PRESENT,
    ).first()


@login_required
def rehearsal_roll_call(request, pk):
    """單場排練點名表（幹部）：依樂器列出出席／請假／待審核／缺席／未簽到，見 roll_call.py。"""
    rehearsal = get_object_or_404(Rehearsal.objects.select_related('event', 'venue'), pk=pk)
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:rehearsal_detail', pk=pk)
    return render(request, 'events/rehearsal_roll_call.html', {
        'rehearsal': rehearsal,
        'roll_call': build_roll_call(rehearsal),
        'now': timezone.now(),
    })


# 補點名可以選的狀態（就是出席紀錄的三種）；「請假待審核／未簽到」是推算出來的，不能直接選
EDITABLE_STATUSES = RehearsalAttendance.Status.choices


@login_required
def rehearsal_roll_call_edit(request, pk):
    """
    補點名（幹部）：已開始的排練，直接設定每位團員的出席／請假／缺席。

    2026-12 需求：系統上線前的出席紀錄因當時團員還沒審核而沒匯入，要能手動補；
    也用在現場忘了簽到、事後更正。只能選「出席／請假／缺席」三種寫進 RehearsalAttendance；
    沒選的人不動（不會刪掉既有紀錄）。改成非出席時清掉簽到時間，免得點名表顯示矛盾。
    每筆異動記進 log（誰、何時、把誰從什麼改成什麼），事後查得到。
    """
    rehearsal = get_object_or_404(Rehearsal.objects.select_related('event', 'venue'), pk=pk)
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:rehearsal_detail', pk=pk)
    if rehearsal.date > timezone.now():
        messages.error(request, '排練還沒開始，不能補點名。請假請走請假申請。')
        return redirect('events:rehearsal_roll_call', pk=pk)

    roll_call = build_roll_call(rehearsal)
    records = {
        a.member_id: a for a in RehearsalAttendance.objects.filter(rehearsal=rehearsal)
    }
    valid = {code for code, _ in EDITABLE_STATUSES}

    if request.method == 'POST':
        changed = 0
        for person in roll_call['people']:
            member = person['member']
            value = request.POST.get(f'status_{member.pk}', '')
            if value not in valid:
                continue
            record = records.get(member.pk)
            old = record.status if record else None
            if old == value:
                continue
            if record is None:
                record = RehearsalAttendance(rehearsal=rehearsal, member=member)
            record.status = value
            if value != RehearsalAttendance.Status.PRESENT:
                record.checked_in_at = None
            record.save()
            changed += 1
            logger.info('補點名：%s（id=%s）把 %s（id=%s）在 %s 由 %s 改為 %s',
                        request.user.name, request.user.pk, member.name, member.pk,
                        rehearsal, old or '無紀錄', value)
        if changed:
            messages.success(request, f'已更新 {changed} 人的點名。')
        else:
            messages.info(request, '沒有任何變更。')
        return redirect('events:rehearsal_roll_call', pk=pk)

    people = sorted(roll_call['people'], key=lambda p: (p['inst_rank'], p['member'].name))
    for person in people:
        record = records.get(person['member'].pk)
        person['current'] = record.status if record else ''
    return render(request, 'events/rehearsal_roll_call_edit.html', {
        'rehearsal': rehearsal,
        'people': people,
        'choices': EDITABLE_STATUSES,
    })


@login_required
def rehearsal_journal(request):
    """
    團練日誌：已開始（含今天）的排練，新到舊，連到各場排練摘要。

    導覽列「團練 › 團練日誌」的入口。原本要讀排練摘要得逐層點
    演出活動 › 活動 › 排練，2026-09 幹部回饋「要有地方可以閱讀到團練日誌」。
    """
    rehearsals = (
        Rehearsal.objects
        .filter(date__lte=timezone.now())
        .select_related('event', 'venue')
        .order_by('-date')
    )
    page = Paginator(rehearsals, 20).get_page(request.GET.get('page'))
    return render(request, 'events/rehearsal_journal.html', {'page': page})


@login_required
def my_checkins(request):
    """
    我的簽到記錄：已開始的排練逐場列出自己的出席狀態，新到舊。

    導覽列「團練 › 我的簽到記錄」的入口。「簽到」是入口、不是清單，團員過去沒有地方
    回頭確認自己有沒有簽到成功。

    沒有出席紀錄列（團員沒掃碼、幹部也沒補登）一律顯示「未簽到」，
    不預先建列：與 PerformanceAttendance 的「沒有紀錄 = 還沒表態」同理，
    查詢時才補成顯示用的狀態，避免為每位團員每場排練灌一堆空列。
    """
    rehearsals = (
        Rehearsal.objects
        .filter(date__lte=timezone.now())
        .select_related('event', 'venue')
        .order_by('-date')
    )
    page = Paginator(rehearsals, 20).get_page(request.GET.get('page'))

    mine = {
        a.rehearsal_id: a
        for a in RehearsalAttendance.objects.filter(
            member=request.user, rehearsal__in=list(page.object_list),
        )
    }
    rows = [{'rehearsal': r, 'attendance': mine.get(r.pk)} for r in page.object_list]

    # 全部場次的出席統計（不只當頁）
    status_counts = dict(
        RehearsalAttendance.objects
        .filter(member=request.user, rehearsal__date__lte=timezone.now())
        .values_list('status')
        .annotate(n=Count('id'))
    )
    total = rehearsals.count()
    present = status_counts.get(RehearsalAttendance.Status.PRESENT, 0)
    leave = status_counts.get(RehearsalAttendance.Status.LEAVE, 0)

    return render(request, 'events/my_checkins.html', {
        'page': page,
        'rows': rows,
        'total': total,
        'present': present,
        'leave': leave,
    })


@login_required
def checkin_entry(request):
    """
    導覽列「團練 › 簽到」：找到目前 QR 有效的排練就導向簽到頁，沒有就說明原因。

    不重用首頁的 `_dashboard_rehearsal`：那是「今天哪一場」，這裡要的是
    「幹部現在開了簽到的是哪一場」，直接以 QR 有效性判斷最準。
    """
    now = timezone.now()
    rehearsal = (
        Rehearsal.objects
        .filter(qr_token__is_active=True, qr_token__expires_at__gte=now)
        .select_related('qr_token')
        .order_by('date')
        .first()
    )
    if rehearsal:
        return redirect('events:qr_checkin', token=rehearsal.qr_token.token)
    # 沒開簽到時導到「我的請假」而不是首頁：2026-11 團員回饋，想請假的人直覺會點
    # 「簽到」，以前要從演出活動逐層找排練才請得到假。請假頁上方就列近期排練可直接申請。
    messages.info(
        request,
        '目前沒有開放簽到的排練（幹部開啟 QR Code 後，這裡就能直接簽到）。'
        '要請假的話，可以在下方「近期排練」直接申請。'
    )
    return redirect('events:my_leave_requests')


@login_required
def leave_request_create(request, rehearsal_pk):
    rehearsal = get_object_or_404(Rehearsal.objects.select_related('event'), pk=rehearsal_pk)
    existing = LeaveRequest.objects.filter(member=request.user, rehearsal=rehearsal).first()

    if request.method == 'POST':
        reason = request.POST.get('reason', '').strip()
        # 截止是「排練當天 23:59」而非開始時刻（#13-7）。server 端擋，
        # 不只靠前端把按鈕改 disabled——避免直接 POST 到 URL 繞過。
        if not rehearsal.leave_open:
            messages.error(
                request,
                f'已超過請假截止時間（{timezone.localtime(rehearsal.leave_deadline):%Y/%m/%d} 23:59），'
                '無法再申請請假。'
            )
        elif not reason:
            messages.error(request, '請填寫請假原因。')
        elif existing:
            messages.error(request, '您已提交過此次排練的請假申請。')
        else:
            LeaveRequest.objects.create(
                member=request.user,
                rehearsal=rehearsal,
                reason=reason,
            )
            # #13-9：提示要在送出後再講一次——填表時那則 alert 已隨頁面離開
            messages.success(request, '請假申請已送出，記得另外通知自己的分部長。')
            return redirect('events:my_leave_requests')

    return render(request, 'events/leave_request_form.html', {
        'rehearsal': rehearsal,
        'existing': existing,
    })


@login_required
def my_leave_requests(request):
    leaves = list(
        LeaveRequest.objects
        .filter(member=request.user)
        .select_related('rehearsal__event', 'reviewed_by')
        .order_by('-rehearsal__date')
    )
    my_leave_by_rehearsal = {leave.rehearsal_id: leave for leave in leaves}

    # 近期可請假的排練（2026-11 團員回饋：請假入口藏在演出活動 › 排練裡找不到）。
    # 「還能請假」= 今天（含）之後的排練，與 Rehearsal.leave_open 的當天 23:59 截止一致；
    # 已取消／已結束的演出不列。
    today_start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    S = PerformanceEvent.Status
    upcoming = list(
        Rehearsal.objects
        .filter(date__gte=today_start)
        .exclude(event__status__in=[S.FINISHED, S.CANCELLED])
        .select_related('event', 'venue')
        .order_by('date')[:10]
    )
    for rehearsal in upcoming:
        rehearsal.my_leave = my_leave_by_rehearsal.get(rehearsal.pk)

    # 演出請假已於 2026-09-07 廢除（#13-6），演出改用出席意願三態，此頁只剩排練請假
    return render(request, 'events/my_leave_requests.html', {
        'leaves': leaves,
        'upcoming': upcoming,
    })


@login_required
def leave_cancel(request, pk):
    """
    團員撤銷自己的請假申請（2026-11 團員回饋）。

    - 只能撤銷自己的、狀態為待審核或已核准的申請；被拒絕的沒有東西可撤。
    - 截止與申請同一條：排練當天 23:59 之後不能撤（#13-7，過了就是過了）。
    - 直接刪除申請列，不另設「已撤銷」狀態：撤銷後等於沒請過，也才能再重新申請
      （unique_together 是 member + rehearsal）。
    - 已核准的申請在審核時會把出席紀錄寫成「請假」，撤銷時一併拿掉那筆，
      回到「無紀錄」；若已簽到（出席）則不動。
    """
    leave = get_object_or_404(
        LeaveRequest.objects.select_related('rehearsal'), pk=pk, member=request.user
    )
    if request.method != 'POST':
        return redirect('events:my_leave_requests')

    if leave.status == LeaveRequest.Status.REJECTED:
        messages.error(request, '已拒絕的申請不需要撤銷。')
    elif not leave.rehearsal.leave_open:
        messages.error(request, '已超過這場排練的請假截止時間，無法撤銷。')
    else:
        if leave.status == LeaveRequest.Status.APPROVED:
            RehearsalAttendance.objects.filter(
                rehearsal=leave.rehearsal, member=request.user,
                status=RehearsalAttendance.Status.LEAVE,
            ).delete()
        leave.delete()
        messages.success(request, '已撤銷請假申請。如果之前有跟分部長說過，記得也再通知分部長。')
    return redirect('events:my_leave_requests')


@login_required
def performance_intent_set(request, event_pk):
    """團員表態要不要參加這場演出（#13-6，取代原本的演出請假流程）。

    **不需幹部審核**——演出已視為該活動的最後一場排練、當成一次特別團練處理，
    不另外開審核流程（2026-08-12 定案）。團員自己按，幹部在統計頁看得到結果與原因。
    """
    event = get_object_or_404(PerformanceEvent, pk=event_pk)
    intent = request.POST.get('intent', '')
    reason = request.POST.get('decline_reason', '').strip()

    if request.method != 'POST' or intent not in PerformanceAttendance.Intent.values:
        return redirect('events:event_detail', pk=event.pk)

    # 表態截止與排練請假同一條規則：當天 23:59（#13-7）。
    # 兩者共用 models.day_end()，不會各自演化出不同的界線。
    if not event.intent_open:
        messages.error(
            request,
            f'已超過表態截止時間（{timezone.localtime(event.intent_deadline):%Y/%m/%d} 23:59），'
            '無法再變更出席意願。'
        )
        return redirect('events:event_detail', pk=event.pk)

    if intent == PerformanceAttendance.Intent.DECLINED and not reason:
        messages.error(request, '請填寫無法參加的原因。')
        return redirect('events:event_detail', pk=event.pk)

    attendance, _ = PerformanceAttendance.objects.get_or_create(
        event=event, member=request.user
    )
    attendance.intent = intent
    attendance.intent_at = timezone.now()
    # 改回「確認參加」時要清掉原因，否則統計頁會顯示上一次的說法
    attendance.decline_reason = reason if intent == PerformanceAttendance.Intent.DECLINED else ''
    attendance.save()

    messages.success(
        request,
        '已記錄您會參加這場演出。' if intent == PerformanceAttendance.Intent.CONFIRMED
        else '已記錄您無法參加，幹部會再與您聯繫。'
    )
    return redirect('events:event_detail', pk=event.pk)


@login_required
def performance_intent_report(request, pk):
    """演出出席意願統計（幹部限定），依聲部分組。

    **名單從團員表反推、不是掃 attendance 表**：沒表態的人根本沒有 attendance 列，
    而「待確認」正是幹部要追的對象，只掃 attendance 會把他們整批漏掉（#13-5）。
    """
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_list')

    event = get_object_or_404(PerformanceEvent, pk=pk)
    members = (
        User.objects
        .filter(is_active=True)
        .exclude(role__in=[User.Role.ADMIN, User.Role.GUEST])
        .select_related('section')
        .order_by('section__name', 'name')
    )
    # 一次查詢建 lookup table，避免逐位團員各查一次（N+1）
    attendances = {
        a.member_id: a for a in PerformanceAttendance.objects.filter(event=event)
    }

    groups = {}
    totals = {value: 0 for value in PerformanceAttendance.Intent.values}
    for member in members:
        attendance = attendances.get(member.pk)
        intent = attendance.intent if attendance else PerformanceAttendance.Intent.PENDING
        totals[intent] += 1
        groups.setdefault(member.section.name if member.section else '未分部', []).append({
            'member': member,
            'intent': intent,
            'decline_reason': attendance.decline_reason if attendance else '',
        })

    return render(request, 'events/performance_intent_report.html', {
        'event': event,
        'groups': sorted(groups.items()),
        'totals': totals,
        'total_count': len(members),
        'intent_choices': PerformanceAttendance.Intent.choices,
    })


@login_required
def leave_review_list(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_list')

    if request.method == 'POST':
        leave_id = request.POST.get('leave_id')
        action = request.POST.get('action')
        leave = get_object_or_404(LeaveRequest, pk=leave_id)
        if leave.status != LeaveRequest.Status.PENDING:
            messages.error(request, '此申請已審核，無法重複操作。')
            return redirect('events:leave_review_list')
        if action == 'approve':
            leave.status = LeaveRequest.Status.APPROVED
            leave.reviewed_by = request.user
            leave.reviewed_at = timezone.now()
            leave.result_seen = False
            leave.save()
            # 同步出席紀錄：核准請假 → 標記為請假
            # 若團員已 QR 簽到（PRESENT），保留簽到紀錄不覆寫
            attendance, _ = RehearsalAttendance.objects.get_or_create(
                rehearsal=leave.rehearsal,
                member=leave.member,
            )
            if attendance.status != RehearsalAttendance.Status.PRESENT:
                attendance.status = RehearsalAttendance.Status.LEAVE
                attendance.save()
            messages.success(request, f'已核准 {leave.member.name} 的請假申請。')
        elif action == 'reject':
            leave.status = LeaveRequest.Status.REJECTED
            leave.reviewed_by = request.user
            leave.reviewed_at = timezone.now()
            leave.result_seen = False
            leave.save()
            messages.success(request, f'已拒絕 {leave.member.name} 的請假申請。')
        return redirect('events:leave_review_list')

    pending = (
        LeaveRequest.objects
        .filter(status=LeaveRequest.Status.PENDING)
        .select_related('member', 'rehearsal__event')
        .order_by('rehearsal__date')
    )
    reviewed = (
        LeaveRequest.objects
        .exclude(status=LeaveRequest.Status.PENDING)
        .select_related('member', 'rehearsal__event', 'reviewed_by')
        .order_by('-reviewed_at')[:50]
    )
    return render(request, 'events/leave_review_list.html', {
        'pending': pending,
        'reviewed': reviewed,
    })


@login_required
def leave_delete(request, pk):
    """
    刪除請假申請紀錄，限管理員（admin 角色或 superuser）。
    沒有其他表格參照 LeaveRequest，不會有 PROTECT/CASCADE 顧慮，直接刪除即可。
    """
    leave = get_object_or_404(LeaveRequest, pk=pk)
    if not (request.user.is_superuser or request.user.is_admin_role):
        messages.error(request, '權限不足，僅管理員可刪除請假紀錄。')
        return redirect('events:leave_review_list')

    if request.method == 'POST':
        member_name = leave.member.name
        leave.delete()
        messages.success(request, f'已刪除 {member_name} 的請假紀錄。')
    return redirect('events:leave_review_list')


def _make_qr_data_url(url):
    img = qrcode.make(url)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    data = base64.b64encode(buf.getvalue()).decode()
    return f'data:image/png;base64,{data}'


@login_required
def qr_manage(request, pk):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_list')

    rehearsal = get_object_or_404(Rehearsal.objects.select_related('event', 'venue'), pk=pk)
    qr_token = getattr(rehearsal, 'qr_token', None)

    qr_image = None
    checkin_url = None
    if qr_token:
        checkin_url = request.build_absolute_uri(
            reverse('events:qr_checkin', args=[qr_token.token])
        )
        qr_image = _make_qr_data_url(checkin_url)

    attendances = (
        RehearsalAttendance.objects
        .filter(rehearsal=rehearsal)
        .select_related('member')
        .order_by('member__name')
    )

    return render(request, 'events/qr_manage.html', {
        'rehearsal': rehearsal,
        'qr_token': qr_token,
        'qr_image': qr_image,
        'checkin_url': checkin_url,
        'attendances': attendances,
    })


@login_required
def qr_generate(request, pk):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_list')

    if request.method != 'POST':
        return redirect('events:qr_manage', pk=pk)

    rehearsal = get_object_or_404(Rehearsal, pk=pk)
    try:
        hours = max(1, min(24, int(request.POST.get('hours', 4))))
    except (ValueError, TypeError):
        hours = 4
    expires_at = timezone.now() + timezone.timedelta(hours=hours)

    existing = RehearsalQRToken.objects.filter(rehearsal=rehearsal).first()
    if existing:
        existing.token = uuid.uuid4()
        existing.expires_at = expires_at
        existing.is_active = True
        existing.save()
        messages.success(request, f'QR Code 已重新產生，有效期限 {hours} 小時。')
    else:
        RehearsalQRToken.objects.create(
            rehearsal=rehearsal, expires_at=expires_at, is_active=True,
        )
        messages.success(request, f'QR Code 已產生，有效期限 {hours} 小時。')
    return redirect('events:qr_manage', pk=pk)


@login_required
def qr_toggle(request, pk):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_list')

    if request.method != 'POST':
        return redirect('events:qr_manage', pk=pk)

    rehearsal = get_object_or_404(Rehearsal, pk=pk)
    qr_token = get_object_or_404(RehearsalQRToken, rehearsal=rehearsal)
    qr_token.is_active = not qr_token.is_active
    qr_token.save()
    state = '啟用' if qr_token.is_active else '停用'
    messages.success(request, f'QR Code 已{state}。')
    return redirect('events:qr_manage', pk=pk)


@login_required
def qr_checkin(request, token):
    qr_token = get_object_or_404(RehearsalQRToken.objects.select_related('rehearsal__event', 'rehearsal__venue'), token=token)
    rehearsal = qr_token.rehearsal

    existing = RehearsalAttendance.objects.filter(
        rehearsal=rehearsal, member=request.user
    ).first()

    already_checked_in = (
        existing and existing.status == RehearsalAttendance.Status.PRESENT
    )

    return render(request, 'events/qr_checkin.html', {
        'qr_token': qr_token,
        'rehearsal': rehearsal,
        'is_valid': qr_token.is_valid(),
        'already_checked_in': already_checked_in,
        'existing': existing,
    })


@login_required
def qr_checkin_confirm(request, token):
    if request.method != 'POST':
        return redirect('events:qr_checkin', token=token)

    qr_token = get_object_or_404(RehearsalQRToken, token=token)

    if not qr_token.is_valid():
        messages.error(request, 'QR Code 已失效或過期，無法簽到。')
        return redirect('events:qr_checkin', token=token)

    attendance, _ = RehearsalAttendance.objects.get_or_create(
        rehearsal=qr_token.rehearsal,
        member=request.user,
    )
    if attendance.status == RehearsalAttendance.Status.PRESENT:
        messages.info(request, '您已完成簽到。')
    else:
        attendance.status = RehearsalAttendance.Status.PRESENT
        attendance.checked_in_at = timezone.now()
        attendance.save()
        messages.success(request, '簽到成功！')

    return redirect('events:qr_checkin', token=token)


@login_required
def leave_stats(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_list')

    # 選擇演出活動（預設最近一場）
    events = PerformanceEvent.objects.order_by('-performance_date')
    selected_event_id = request.GET.get('event', '')
    selected_event = None

    rehearsal_rows = []
    member_rows = []

    if not selected_event_id and events.exists():
        selected_event_id = str(events.first().pk)

    if selected_event_id:
        selected_event = events.filter(pk=selected_event_id).first()

    if selected_event:
        rehearsals = list(
            selected_event.rehearsals.order_by('sequence')
        )
        leaves = (
            LeaveRequest.objects
            .filter(rehearsal__event=selected_event)
            .select_related('member', 'rehearsal', 'reviewed_by')
        )

        # 每場排練的申請統計
        S = LeaveRequest.Status
        rehearsal_counts = defaultdict(lambda: {S.PENDING: 0, S.APPROVED: 0, S.REJECTED: 0})
        member_leave_map = defaultdict(list)  # member_id → [LeaveRequest, ...]

        for leave in leaves:
            rehearsal_counts[leave.rehearsal_id][leave.status] += 1
            member_leave_map[leave.member_id].append(leave)

        for rehearsal in rehearsals:
            counts = rehearsal_counts[rehearsal.pk]
            rehearsal_rows.append({
                'rehearsal': rehearsal,
                'pending': counts[S.PENDING],
                'approved': counts[S.APPROVED],
                'rejected': counts[S.REJECTED],
                'total': counts[S.PENDING] + counts[S.APPROVED] + counts[S.REJECTED],
            })

        # 每位有申請紀錄的團員統計，按申請次數遞減
        for member_id, member_leaves in member_leave_map.items():
            member = member_leaves[0].member
            approved = sum(1 for l in member_leaves if l.status == S.APPROVED)
            pending = sum(1 for l in member_leaves if l.status == S.PENDING)
            rejected = sum(1 for l in member_leaves if l.status == S.REJECTED)
            member_rows.append({
                'member': member,
                'total': len(member_leaves),
                'approved': approved,
                'pending': pending,
                'rejected': rejected,
            })
        member_rows.sort(key=lambda r: r['total'], reverse=True)

    return render(request, 'events/leave_stats.html', {
        'events': events,
        'selected_event': selected_event,
        'selected_event_id': selected_event_id,
        'rehearsal_rows': rehearsal_rows,
        'member_rows': member_rows,
    })


@login_required
def attendance_report(request, pk):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_detail', pk=pk)

    event = get_object_or_404(
        PerformanceEvent.objects.select_related('performance_venue'), pk=pk
    )
    rehearsals = list(event.rehearsals.select_related('venue').order_by('sequence'))
    members = list(
        User.objects.filter(is_active=True)
        .exclude(role__in=[User.Role.ADMIN, User.Role.GUEST])
        .select_related('instrument', 'section')
        .order_by('instrument__category', 'instrument__name', 'name')
    )

    attendance_map = {
        (a.rehearsal_id, a.member_id): a.status
        for a in RehearsalAttendance.objects.filter(
            rehearsal_id__in=[r.pk for r in rehearsals]
        )
    }

    def status_of(rehearsal, member):
        """取某人在某場排練的狀態。

        **已過請假截止、又沒有任何紀錄 → 視為缺席**（#13-7：過了就是過了，
        不留補請假路徑，狀態直接列為未出席）。還沒到截止的排練維持「無紀錄」——
        那代表「還沒發生」，標成缺席會誤導。

        用顯示層判斷而不是批次寫入資料：不必養一個排程去掃過期排練，
        而且哪天規則調整（例如改回可補請假），舊資料不會已經被寫死成缺席。
        """
        status = attendance_map.get((rehearsal.pk, member.pk))
        if status:
            return status
        return RehearsalAttendance.Status.ABSENT if not rehearsal.leave_open else None

    # 每場排練的統計數字
    for rehearsal in rehearsals:
        counts = {'present': 0, 'leave': 0, 'absent': 0}
        for member in members:
            s = status_of(rehearsal, member)
            if s:
                counts[s] += 1
        counts['no_record'] = len(members) - sum(counts.values())
        rehearsal.stats = counts

    # 每位團員的橫列資料
    member_rows = []
    for member in members:
        statuses = [status_of(r, member) for r in rehearsals]
        present_count = statuses.count('present')
        total = len(rehearsals)
        member_rows.append({
            'member': member,
            'statuses': statuses,
            'present_count': present_count,
            'total': total,
            'rate': round(present_count / total * 100) if total else 0,
        })

    return render(request, 'events/attendance_report.html', {
        'event': event,
        'rehearsals': rehearsals,
        'member_rows': member_rows,
    })


@login_required
def event_delete(request, pk):
    if not (request.user.is_superuser or request.user.is_admin_role):
        messages.error(request, '權限不足。')
        return redirect('events:event_detail', pk=pk)

    if request.method != 'POST':
        return redirect('events:event_detail', pk=pk)

    event = get_object_or_404(PerformanceEvent, pk=pk)
    name = event.name
    event.delete()
    messages.success(request, f'演出活動《{name}》已刪除。')
    return redirect('events:event_list')


@login_required
def event_create(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_list')

    venues = Venue.objects.filter(type=Venue.Type.PERFORMANCE).order_by('name')

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        event_type = request.POST.get('type', '')
        performance_date = request.POST.get('performance_date', '').strip()
        venue_id = request.POST.get('performance_venue', '')
        status = request.POST.get('status', PerformanceEvent.Status.PLANNING)

        errors = []
        if not name:
            errors.append('請填寫活動名稱。')
        if event_type not in PerformanceEvent.Type.values:
            errors.append('請選擇活動類型。')
        if not performance_date:
            errors.append('請填寫演出日期時間。')
        if not venue_id:
            errors.append('請選擇演出場地。')
        if status not in PerformanceEvent.Status.values:
            errors.append('請選擇活動狀態。')

        if not errors:
            try:
                dt = timezone.datetime.fromisoformat(performance_date)
                if timezone.is_naive(dt):
                    dt = timezone.make_aware(dt)
            except ValueError:
                errors.append('日期時間格式錯誤。')

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            venue = get_object_or_404(Venue, pk=venue_id)
            event = PerformanceEvent.objects.create(
                name=name,
                type=event_type,
                performance_date=dt,
                performance_venue=venue,
                status=status,
            )
            push_line_message(
                f'🎼 新演出活動：{event.name}\n'
                f'類型：{event.get_type_display()}\n'
                f'預定日期：{fmt_dt(event.performance_date)}'
            )
            messages.success(request, f'演出活動《{name}》已建立。')
            return redirect('events:event_detail', pk=event.pk)

    return render(request, 'events/event_form.html', {
        'action': 'create',
        'venues': venues,
        'type_choices': PerformanceEvent.Type.choices,
        'status_choices': PerformanceEvent.Status.choices,
    })


@login_required
def event_edit(request, pk):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_list')

    event = get_object_or_404(PerformanceEvent, pk=pk)
    venues = Venue.objects.filter(type=Venue.Type.PERFORMANCE).order_by('name')

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        event_type = request.POST.get('type', '')
        performance_date = request.POST.get('performance_date', '').strip()
        venue_id = request.POST.get('performance_venue', '')
        status = request.POST.get('status', '')

        errors = []
        if not name:
            errors.append('請填寫活動名稱。')
        if event_type not in PerformanceEvent.Type.values:
            errors.append('請選擇活動類型。')
        if not performance_date:
            errors.append('請填寫演出日期時間。')
        if not venue_id:
            errors.append('請選擇演出場地。')
        if status not in PerformanceEvent.Status.values:
            errors.append('請選擇活動狀態。')

        if not errors:
            try:
                dt = timezone.datetime.fromisoformat(performance_date)
                if timezone.is_naive(dt):
                    dt = timezone.make_aware(dt)
            except ValueError:
                errors.append('日期時間格式錯誤。')

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            venue = get_object_or_404(Venue, pk=venue_id)
            date_changed = (dt != event.performance_date or int(venue_id) != event.performance_venue_id)
            event.name = name
            event.type = event_type
            event.performance_date = dt
            event.performance_venue = venue
            event.status = status
            event.save()
            if date_changed:
                push_line_message(
                    f'🎼 演出活動異動：{event.name}\n'
                    f'日期：{fmt_dt(event.performance_date)}\n'
                    f'場地：{venue.name}'
                )
            messages.success(request, f'演出活動《{name}》已更新。')
            return redirect('events:event_detail', pk=event.pk)

    return render(request, 'events/event_form.html', {
        'action': 'edit',
        'event': event,
        'venues': venues,
        'type_choices': PerformanceEvent.Type.choices,
        'status_choices': PerformanceEvent.Status.choices,
    })


@login_required
def rehearsal_create(request, event_pk):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_list')

    event = get_object_or_404(PerformanceEvent, pk=event_pk)
    venues = Venue.objects.filter(type=Venue.Type.REHEARSAL).order_by('name')
    next_sequence = (event.rehearsals.order_by('-sequence').values_list('sequence', flat=True).first() or 0) + 1

    if request.method == 'POST':
        sequence = request.POST.get('sequence', '').strip()
        date = request.POST.get('date', '').strip()
        venue_id = request.POST.get('venue', '')

        errors = []
        if not sequence or not sequence.isdigit():
            errors.append('請填寫排練次數（正整數）。')
        if not date:
            errors.append('請填寫排練日期時間。')
        if not venue_id:
            errors.append('請選擇排練場地。')

        if not errors:
            try:
                dt = timezone.datetime.fromisoformat(date)
                if timezone.is_naive(dt):
                    dt = timezone.make_aware(dt)
            except ValueError:
                errors.append('日期時間格式錯誤。')

        if not errors and Rehearsal.objects.filter(event=event, sequence=int(sequence)).exists():
            errors.append(f'第 {sequence} 次排練已存在。')

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            venue = get_object_or_404(Venue, pk=venue_id)
            rehearsal = Rehearsal.objects.create(
                event=event,
                sequence=int(sequence),
                date=dt,
                venue=venue,
            )
            push_line_message(
                f'📋 新增排練：{rehearsal}\n'
                f'日期：{fmt_dt(rehearsal.date)}\n'
                f'地點：{venue.name}'
            )
            messages.success(request, f'第 {sequence} 次排練已新增。')
            return redirect('events:event_detail', pk=event.pk)

    return render(request, 'events/rehearsal_form.html', {
        'action': 'create',
        'event': event,
        'venues': venues,
        'next_sequence': next_sequence,
    })


@login_required
def rehearsal_edit(request, pk):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_list')

    rehearsal = get_object_or_404(Rehearsal.objects.select_related('event', 'venue'), pk=pk)
    event = rehearsal.event
    venues = Venue.objects.filter(type=Venue.Type.REHEARSAL).order_by('name')

    if request.method == 'POST':
        sequence = request.POST.get('sequence', '').strip()
        date = request.POST.get('date', '').strip()
        venue_id = request.POST.get('venue', '')

        errors = []
        if not sequence or not sequence.isdigit():
            errors.append('請填寫排練次數（正整數）。')
        if not date:
            errors.append('請填寫排練日期時間。')
        if not venue_id:
            errors.append('請選擇排練場地。')

        if not errors:
            try:
                dt = timezone.datetime.fromisoformat(date)
                if timezone.is_naive(dt):
                    dt = timezone.make_aware(dt)
            except ValueError:
                errors.append('日期時間格式錯誤。')

        if not errors and int(sequence) != rehearsal.sequence and \
                Rehearsal.objects.filter(event=event, sequence=int(sequence)).exists():
            errors.append(f'第 {sequence} 次排練已存在。')

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            venue = get_object_or_404(Venue, pk=venue_id)
            date_changed = (dt != rehearsal.date or int(venue_id) != rehearsal.venue_id)
            rehearsal.sequence = int(sequence)
            rehearsal.date = dt
            rehearsal.venue = venue
            rehearsal.save()
            if date_changed:
                push_line_message(
                    f'📋 排練資訊異動：{rehearsal}\n'
                    f'日期：{fmt_dt(rehearsal.date)}\n'
                    f'地點：{venue.name}'
                )
            messages.success(request, f'排練資訊已更新。')
            return redirect('events:event_detail', pk=event.pk)

    return render(request, 'events/rehearsal_form.html', {
        'action': 'edit',
        'event': event,
        'rehearsal': rehearsal,
        'venues': venues,
    })


@login_required
def setlist_manage(request, pk):
    """
    曲目單管理（幹部）。曲目一般從藏譜挑；特例（借來演一次、不入藏）可只填曲名＋原因，
    樂譜庫存頁會列出這些未入藏曲目讓幹部追蹤。
    """
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_detail', pk=pk)

    event = get_object_or_404(PerformanceEvent, pk=pk)

    if request.method == 'POST':
        action = request.POST.get('action')

        if action in ('add', 'add_unarchived'):
            order = request.POST.get('order', '').strip()
            item = Setlist(event=event)
            if action == 'add':
                score_id = request.POST.get('score_id')
                item.score = Score.objects.filter(pk=score_id).first() if score_id else None
                if score_id and item.score is None:
                    raise Http404
            else:
                item.unarchived_title = request.POST.get('unarchived_title', '').strip()
                item.unarchived_reason = request.POST.get('unarchived_reason', '').strip()

            error = None
            if not order.isdigit() or int(order) < 1:
                error = '請填寫演出順序。'
            elif Setlist.objects.filter(event=event, order=order).exists():
                error = f'演出順序 {order} 已被使用。'
            elif item.score and Setlist.objects.filter(event=event, score=item.score).exists():
                error = '此曲目已在曲目單中。'
            else:
                item.order = int(order)
                try:
                    item.full_clean()
                except ValidationError as e:
                    error = '、'.join(e.messages)
            if error:
                messages.error(request, error)
            else:
                item.save()
                messages.success(request, f'已新增《{item.display_title}》。')

        elif action == 'remove':
            item = get_object_or_404(Setlist, pk=request.POST.get('item_id'), event=event)
            title = item.display_title
            item.delete()
            messages.success(request, f'已移除《{title}》。')

        return redirect('events:setlist_manage', pk=pk)

    setlists = event.setlists.select_related('score').order_by('order')
    used_score_ids = [s.score_id for s in setlists if s.score_id]

    return render(request, 'events/setlist_manage.html', {
        'event': event,
        'setlists': setlists,
        'available_scores': Score.objects.order_by('title', 'arranger', 'version_note'),
        'used_score_ids': used_score_ids,
        'next_order': (setlists.last().order + 1) if setlists else 1,
    })


@login_required
def score_folders_manage(request, pk):
    """
    演出樂譜資料夾設定（幹部）：典藏資料夾（帳號 1）、總譜資料夾（帳號 2，A）、
    13 個族群資料夾（帳號 2，C）。族群連結全部選填，清空的格子會移除該族群的資料夾。
    """
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('events:event_detail', pk=pk)

    event = get_object_or_404(PerformanceEvent, pk=pk)
    families = list(InstrumentFamily.objects.order_by('pk'))
    existing = {f.family_id: f for f in event.part_folders.all()}

    if request.method == 'POST':
        errors = []
        event.archive_folder_url = normalize_drive_url(request.POST.get('archive_folder_url', ''))
        event.conductor_folder_url = normalize_drive_url(request.POST.get('conductor_folder_url', ''))
        for field in ('archive_folder_url', 'conductor_folder_url'):
            value = getattr(event, field)
            if value:
                try:
                    validate_drive_url(value)
                except ValidationError as e:
                    errors.append(f'{PerformanceEvent._meta.get_field(field).verbose_name}：{e.messages[0]}')

        urls = {}
        for fam in families:
            value = normalize_drive_url(request.POST.get(f'family_{fam.pk}', ''))
            if not value:
                continue
            try:
                validate_drive_url(value)
            except ValidationError as e:
                errors.append(f'{fam.name}：{e.messages[0]}')
                continue
            urls[fam.pk] = value

        if errors:
            for e in errors:
                messages.error(request, e)
            values = request.POST
        else:
            event.save(update_fields=['archive_folder_url', 'conductor_folder_url'])
            for fam in families:
                if fam.pk in urls:
                    EventPartFolder.objects.update_or_create(
                        event=event, family=fam, defaults={'drive_url': urls[fam.pk]})
                elif fam.pk in existing:
                    existing[fam.pk].delete()
            messages.success(request, f'已儲存樂譜資料夾（族群 {len(urls)} 個）。')
            return redirect('events:score_folders_manage', pk=pk)
    else:
        values = {
            'archive_folder_url': event.archive_folder_url,
            'conductor_folder_url': event.conductor_folder_url,
            **{f'family_{fid}': f.drive_url for fid, f in existing.items()},
        }

    categories = []
    for cat_value, cat_label in InstrumentFamily.Category.choices:
        rows = [
            {'family': fam, 'field': f'family_{fam.pk}', 'url': values.get(f'family_{fam.pk}', '')}
            for fam in families if fam.category == cat_value
        ]
        if rows:
            categories.append({'label': cat_label, 'rows': rows})

    return render(request, 'events/score_folders_manage.html', {
        'event': event,
        'categories': categories,
        'archive_folder_url': values.get('archive_folder_url', ''),
        'conductor_folder_url': values.get('conductor_folder_url', ''),
        'family_options': [{'field': f'family_{f.pk}', 'name': f.name} for f in families],
    })
