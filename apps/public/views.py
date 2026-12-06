from datetime import datetime, time

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .models import AboutSection, CharterContent, Venue, VenueTimeSlot

# 正式站要擋的是「登入後才看得到的內部路徑」，不是整站——關於百韻、組織章程、
# 公開公告這些本來就希望被搜尋得到。測試站則整站禁止（見 robots_txt）。
_ROBOTS_DISALLOWED_PREFIXES = (
    '/admin/',
    '/accounts/',
    '/events/',
    '/scores/',
    '/assets/',
    '/finance/',
)


def robots_txt(request):
    """`/robots.txt`。測試站整站禁止收錄，正式站只擋內部路徑。

    以 `ROBOTS_NOINDEX` 環境變數切換，而不是寫死——同一份程式碼會同時部署到
    測試站與正式站，寫死「全站禁止」會讓正式站的公開頁也搜尋不到。
    """
    if settings.ROBOTS_NOINDEX:
        lines = ['User-agent: *', 'Disallow: /']
    else:
        lines = ['User-agent: *']
        lines += [f'Disallow: {prefix}' for prefix in _ROBOTS_DISALLOWED_PREFIXES]
    return HttpResponse('\n'.join(lines) + '\n', content_type='text/plain')

_WEEKDAY_FIELDS = ['is_sun', 'is_mon', 'is_tue', 'is_wed', 'is_thu', 'is_fri', 'is_sat']


def _parse_time(value):
    try:
        return datetime.strptime(value, '%H:%M').time()
    except (ValueError, TypeError):
        return None


def _dashboard_rehearsal(now):
    """首頁「下次排練」卡片要顯示哪一場，以及它是否已經開始。

    不能只用 `date > now`——排練開始時刻一過，卡片就跳成下一場，而團員最需要
    簽到、看排練日誌的時間點正好在那之後（2026-09-19 幹部回饋：「我想要排練的
    時候簽到，但沒有找到簽到按鈕或 QR code」）。

    比照請假截止 `day_end` 的慣例（見 `apps/events/models.py`）：**當天這場整天
    都留在首頁**，隔天才換下一場。`Rehearsal` 沒有結束時間欄位，用「當天」當邊界
    是刻意的推導，與 #13-7 同一套邏輯，不另立第二種時間慣例。

    同一天有多場時取**最近開始的那場**——晚上七點的排練進行中時，要顯示的是它，
    不是早上九點那場。
    """
    from apps.events.models import Rehearsal

    today_start = timezone.make_aware(
        datetime.combine(timezone.localdate(), time.min),
        timezone.get_current_timezone(),
    )
    qs = Rehearsal.objects.select_related('event', 'venue')

    started = qs.filter(date__gte=today_start, date__lte=now).order_by('-date').first()
    if started:
        return started, True
    return qs.filter(date__gt=now).order_by('date').first(), False


def index(request):
    context = {}
    if request.user.is_authenticated:
        from apps.events.models import LeaveRequest
        # 下次排練（當天這場整天都留著，不會一開始就跳成下一場）
        rehearsal, started = _dashboard_rehearsal(timezone.now())
        context['next_rehearsal'] = rehearsal
        context['next_rehearsal_started'] = started
        # 簽到入口：幹部開了有效的 QR Code 時，團員不用自己掃碼、直接點按鈕進簽到頁
        # （2026-09-19 回饋：「找不到簽到按鈕或 QR code」）。
        qr_token = getattr(rehearsal, 'qr_token', None) if rehearsal else None
        context['checkin_token'] = qr_token.token if qr_token and qr_token.is_valid() else None
        # 已簽到就不再顯示「我要簽到」：QR Code 有效不代表這個人還沒簽（2026-11 回饋）
        from apps.events.views import my_checkin
        context['my_checkin'] = my_checkin(rehearsal, request.user)
        # 團練後加練調查：這場有設定才顯示，團員可直接在首頁回覆
        if rehearsal:
            from apps.events.extra_practice import build_extra_practice
            context['extra'] = build_extra_practice(rehearsal, request.user)
        # 下載音樂會譜：尚未結束、未取消的演出（最近的 3 場），各連到依樂器篩選的分譜下載頁
        from apps.events.models import PerformanceEvent
        context['download_events'] = list(
            PerformanceEvent.objects
            .exclude(status__in=[PerformanceEvent.Status.FINISHED, PerformanceEvent.Status.CANCELLED])
            .order_by('performance_date')[:3]
        )
        # 我的待審請假
        context['pending_leaves'] = (
            LeaveRequest.objects
            .filter(member=request.user, status=LeaveRequest.Status.PENDING)
            .select_related('rehearsal__event')
            .order_by('rehearsal__date')
        )
        # 我的請假審核結果（核准/拒絕後尚未在首頁看過的通知）
        reviewed_leaves = list(
            LeaveRequest.objects
            .filter(member=request.user, result_seen=False)
            .exclude(status=LeaveRequest.Status.PENDING)
            .select_related('rehearsal__event')
            .order_by('-reviewed_at')
        )
        context['reviewed_leaves'] = reviewed_leaves
        if reviewed_leaves:
            LeaveRequest.objects.filter(
                pk__in=[leave.pk for leave in reviewed_leaves]
            ).update(result_seen=True)
        # 演出請假已於 2026-09-07 廢除（#13-6）：演出改用出席意願三態、團員自行表態、
        # 不經審核，因此首頁不再有「待審／審核結果」這類通知。
        # 我的團費審核結果（幹部確認/作廢後尚未在首頁看過的通知）
        from apps.finance.models import MembershipFee
        reviewed_fees = list(
            MembershipFee.objects
            .filter(member=request.user, result_seen=False,
                    status__in=[MembershipFee.Status.PAID, MembershipFee.Status.VOID])
            .select_related('period')
            .order_by('-id')
        )
        context['reviewed_fees'] = reviewed_fees
        if reviewed_fees:
            MembershipFee.objects.filter(
                pk__in=[fee.pk for fee in reviewed_fees]
            ).update(result_seen=True)
        # 幹部：待我處理的事項（入團申請、排練請假、團費確認；集中成一塊，見 #12）
        if request.user.is_officer:
            from apps.accounts.models import Registration
            context['pending_registrations_count'] = Registration.objects.filter(
                status=Registration.Status.PENDING
            ).count()
            # 全團待審排練請假（供幹部審核）——與上方「我的待審請假」是不同視角，別混用
            context['pending_leaves_count'] = LeaveRequest.objects.filter(
                status=LeaveRequest.Status.PENDING
            ).count()
            context['pending_fees_count'] = MembershipFee.objects.filter(
                status=MembershipFee.Status.REPORTED
            ).count()
            # 首頁下方：排練即時點名表，依樂器列出出席／請假／待審核／缺席／未簽到。
            # 預設今天或下次那場；?rehearsal=<pk> 可切換回看其他週（2026-12-06 回饋）。沒有下一場時預設最近一場。
            from apps.events.models import Rehearsal
            from apps.events.roll_call import build_roll_call, rehearsal_choices
            picked = request.GET.get('rehearsal', '')
            roll_rehearsal = (
                Rehearsal.objects.select_related('event', 'venue').filter(pk=picked).first()
                if picked.isdigit() else None
            ) or rehearsal or Rehearsal.objects.select_related('event', 'venue').order_by('-date').first()
            if roll_rehearsal:
                context['roll_call'] = build_roll_call(roll_rehearsal)
                context['roll_call_rehearsal'] = roll_rehearsal
                index_url = reverse('public:index')
                context['rehearsal_choices'] = rehearsal_choices(
                    lambda pk: f'{index_url}?rehearsal={pk}#roll-call-card')
        else:
            # 團員：同一場排練「誰會來」（只列會來的人，請假只給人數），提早到的人排椅子用
            from apps.events.views import expected_for
            context['expected'] = expected_for(rehearsal, request.user)
    return render(request, 'public/index.html', context)


def about(request):
    sections = AboutSection.objects.filter(is_visible=True)
    return render(request, 'public/about.html', {'sections': sections})


def rules(request):
    charter = CharterContent.objects.first()
    return render(request, 'public/rules.html', {'charter': charter})


@login_required
def rules_edit(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('public:rules')

    charter, _ = CharterContent.objects.get_or_create(pk=1)

    if request.method == 'POST':
        content = request.POST.get('content', '').strip()
        charter.content = content
        charter.save()
        messages.success(request, '組織章程已更新。')
        return redirect('public:rules')

    return render(request, 'public/rules_edit.html', {'charter': charter})


@login_required
def about_manage(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('public:about')

    sections = AboutSection.objects.all()
    return render(request, 'public/about_manage.html', {'sections': sections})


def _apply_about_form(request, section):
    """把 POST 資料寫進 section（新建或既有皆可），回傳 errors 清單；有錯時 section 不存檔。

    照片：上傳新圖會換掉舊檔（舊檔一併刪除，免得 media/public/about/ 堆積孤兒檔）；
    勾「移除照片」則清空。實際刪檔延到驗證通過、存檔前才做，驗證失敗不會先把舊照片刪掉。
    """
    title = request.POST.get('title', '').strip()
    content = request.POST.get('content', '').strip()
    order = request.POST.get('order', '0').strip()
    layout = request.POST.get('layout', AboutSection.Layout.TEXT)

    section.title = title
    section.content = content
    section.is_visible = request.POST.get('is_visible') == 'on'
    section.layout = layout
    section.person_name = request.POST.get('person_name', '').strip()
    section.person_title = request.POST.get('person_title', '').strip()
    section.credentials = request.POST.get('credentials', '').strip()

    errors = []
    if not title:
        errors.append('請填寫標題。')
    if not content:
        errors.append('請填寫內容。')
    if not order.isdigit():
        errors.append('顯示順序請填入數字。')
    else:
        section.order = int(order)
    if layout not in AboutSection.Layout.values:
        errors.append('排版選項不正確。')
    elif layout == AboutSection.Layout.PROFILE and not section.person_name:
        errors.append('人物介紹請填寫姓名。')

    photo = request.FILES.get('photo')
    if photo:
        # 用 ImageField 的表單欄位驗證：Pillow 真的打得開才收，避免把任意檔案放上公開路徑
        try:
            photo = forms.ImageField().clean(photo)
        except forms.ValidationError:
            errors.append('照片請上傳圖片檔（JPG、PNG 等）。')
            photo = None
    if errors:
        return errors

    if photo:
        if section.photo:
            section.photo.delete(save=False)
        section.photo = photo
    elif request.POST.get('remove_photo') == 'on' and section.photo:
        section.photo.delete(save=False)
        section.photo = ''
    section.save()
    return []


@login_required
def about_create(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('public:about')

    section = AboutSection()
    if request.method == 'POST':
        errors = _apply_about_form(request, section)
        if not errors:
            messages.success(request, f'區塊《{section.title}》已新增。')
            return redirect('public:about_manage')
        for e in errors:
            messages.error(request, e)
    else:
        section.order = (AboutSection.objects.order_by('-order').values_list('order', flat=True).first() or 0) + 1

    return render(request, 'public/about_form.html', {
        'action': 'create',
        'section': section,
        'layouts': AboutSection.Layout.choices,
    })


@login_required
def about_edit(request, pk):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('public:about')

    section = get_object_or_404(AboutSection, pk=pk)
    if request.method == 'POST':
        errors = _apply_about_form(request, section)
        if not errors:
            messages.success(request, f'區塊《{section.title}》已更新。')
            return redirect('public:about_manage')
        for e in errors:
            messages.error(request, e)

    return render(request, 'public/about_form.html', {
        'action': 'edit',
        'section': section,
        'layouts': AboutSection.Layout.choices,
    })


@login_required
def about_delete(request, pk):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('public:about')

    if request.method != 'POST':
        return redirect('public:about_manage')

    section = get_object_or_404(AboutSection, pk=pk)
    title = section.title
    if section.photo:
        section.photo.delete(save=False)
    section.delete()
    messages.success(request, f'區塊《{title}》已刪除。')
    return redirect('public:about_manage')


def _apply_venue_form(request, venue):
    """把 POST 資料寫進 venue 實例（新建或既有皆可），回傳 errors 清單"""
    name = request.POST.get('name', '').strip()
    venue_type = request.POST.get('type', '')
    capacity = request.POST.get('capacity', '').strip()

    errors = []
    if not name:
        errors.append('請填寫場地名稱。')
    if venue_type not in Venue.Type.values:
        errors.append('請選擇場地類別。')

    capacity_value = None
    if capacity:
        try:
            capacity_value = int(capacity)
        except ValueError:
            errors.append('容納人數格式錯誤。')

    venue.name = name
    venue.type = venue_type
    venue.address = request.POST.get('address', '').strip()
    venue.capacity = capacity_value
    venue.phone = request.POST.get('phone', '').strip()
    venue.google_map_url = request.POST.get('google_map_url', '').strip()
    venue.contact_person = request.POST.get('contact_person', '').strip()
    venue.contact_phone = request.POST.get('contact_phone', '').strip()
    venue.transportation = request.POST.get('transportation', '').strip()
    venue.motorcycle_parking = request.POST.get('motorcycle_parking', '')
    venue.car_parking = request.POST.get('car_parking', '')
    venue.notes = request.POST.get('notes', '').strip()

    return errors


def _venue_form_context():
    return {
        'type_choices': Venue.Type.choices,
        'parking_choices': Venue.ParkingStatus.choices,
    }


@login_required
def venue_list(request):
    """場地管理列表：幹部可查詢/篩選，新增/編輯；管理員可刪除"""
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('public:index')

    venues = Venue.objects.all()

    query = request.GET.get('q', '').strip()
    type_filter = request.GET.get('type', '')

    if query:
        venues = venues.filter(Q(name__icontains=query) | Q(address__icontains=query))
    if type_filter in Venue.Type.values:
        venues = venues.filter(type=type_filter)

    # 每個場地被幾場演出／排練用到。這頁本身只是主檔，看不出「建這筆要幹嘛」，
    # 標出使用次數才看得出它跟演出活動的關聯，也順便解釋了為什麼有些場地刪不掉
    # （被引用時 PROTECT 會擋下）。`distinct=True` 不能省：兩個 annotate 各自 JOIN，
    # 不去重的話 1 場演出 × 2 場排練會兩邊都算成 2。
    venues = venues.annotate(
        event_count=Count('performance_events', distinct=True),
        rehearsal_count=Count('rehearsals', distinct=True),
    ).prefetch_related('time_slots').order_by('name')

    return render(request, 'public/venue_list.html', {
        'venues': venues,
        'query': query,
        'type_filter': type_filter,
        'type_choices': Venue.Type.choices,
        # 區分「一筆都還沒建」與「搜尋不到」——兩者要給的提示完全不同
        'has_any_venue': Venue.objects.exists(),
    })


@login_required
def venue_create(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('public:venue_list')

    if request.method == 'POST':
        venue = Venue()
        errors = _apply_venue_form(request, venue)

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            venue.save()
            messages.success(request, f'場地《{venue.name}》已新增，可在下方新增時段。')
            return redirect('public:venue_edit', pk=venue.pk)

        return render(request, 'public/venue_form.html', {
            'action': 'create',
            'form_data': request.POST,
            **_venue_form_context(),
        })

    return render(request, 'public/venue_form.html', {
        'action': 'create',
        'form_data': {},
        **_venue_form_context(),
    })


@login_required
def venue_edit(request, pk):
    venue = get_object_or_404(Venue, pk=pk)
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('public:venue_list')

    if request.method == 'POST' and 'add_timeslot' in request.POST:
        start_time = _parse_time(request.POST.get('start_time', ''))
        end_time = _parse_time(request.POST.get('end_time', ''))
        fee = request.POST.get('fee', '').strip()
        weekdays = {field: request.POST.get(field) == 'on' for field in _WEEKDAY_FIELDS}

        errors = []
        if not start_time or not end_time:
            errors.append('請填寫正確的開始／結束時間（格式 HH:MM）。')
        if not any(weekdays.values()):
            errors.append('請至少勾選一個星期。')

        fee_value = None
        if fee:
            try:
                fee_value = int(fee)
            except ValueError:
                errors.append('費用格式錯誤。')

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            VenueTimeSlot.objects.create(
                venue=venue, start_time=start_time, end_time=end_time, fee=fee_value, **weekdays
            )
            messages.success(request, '已新增時段。')
        return redirect('public:venue_edit', pk=venue.pk)

    if request.method == 'POST':
        errors = _apply_venue_form(request, venue)

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            venue.save()
            messages.success(request, f'場地《{venue.name}》已更新。')
            return redirect('public:venue_list')

        return render(request, 'public/venue_form.html', {
            'action': 'edit',
            'venue': venue,
            'form_data': request.POST,
            'time_slots': venue.time_slots.all(),
            **_venue_form_context(),
        })

    form_data = {
        'name': venue.name,
        'type': venue.type,
        'address': venue.address,
        'capacity': venue.capacity,
        'phone': venue.phone,
        'google_map_url': venue.google_map_url,
        'contact_person': venue.contact_person,
        'contact_phone': venue.contact_phone,
        'transportation': venue.transportation,
        'motorcycle_parking': venue.motorcycle_parking,
        'car_parking': venue.car_parking,
        'notes': venue.notes,
    }

    return render(request, 'public/venue_form.html', {
        'action': 'edit',
        'venue': venue,
        'form_data': form_data,
        'time_slots': venue.time_slots.all(),
        **_venue_form_context(),
    })


@login_required
def venue_timeslot_delete(request, pk):
    slot = get_object_or_404(VenueTimeSlot, pk=pk)
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('public:venue_list')

    if request.method == 'POST':
        venue_pk = slot.venue_id
        slot.delete()
        messages.success(request, '已刪除時段。')
        return redirect('public:venue_edit', pk=venue_pk)
    return redirect('public:venue_list')


@login_required
def venue_delete(request, pk):
    """刪除場地限管理員（admin 角色或 superuser）；若已被演出/排練引用（PROTECT）會被資料庫擋下"""
    venue = get_object_or_404(Venue, pk=pk)
    if not (request.user.is_superuser or request.user.is_admin_role):
        messages.error(request, '權限不足，僅管理員可刪除場地。')
        return redirect('public:venue_list')

    if request.method == 'POST':
        name = venue.name
        try:
            venue.delete()
            messages.success(request, f'已刪除場地《{name}》。')
        except ProtectedError:
            messages.error(request, f'場地《{name}》已被演出活動或排練引用，請先處理相關紀錄後再刪除。')
    return redirect('public:venue_list')
