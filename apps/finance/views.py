from collections import defaultdict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.accounts.models import User
from apps.events.models import PerformanceEvent

from .models import FeePeriod, FinanceCategory, FinanceRecord, MembershipFee, PaymentConfig


@login_required
def membership_fee_report(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('/')

    # 期別主檔（附錄五 §9）：從新到舊
    periods = FeePeriod.objects.all()

    selected_period_id = request.GET.get('period', '')
    selected_period = None
    if selected_period_id:
        selected_period = periods.filter(pk=selected_period_id).first()
    elif periods:
        selected_period = periods.first()

    rows = []
    paid_count = reported_count = unpaid_count = no_record_count = 0

    if selected_period:
        members = (
            User.objects.filter(is_active=True)
            .exclude(role__in=[User.Role.ADMIN, User.Role.GUEST])
            .select_related('instrument')
            .order_by('instrument__category', 'instrument__name', 'name')
        )
        S = MembershipFee.Status
        fee_map = {
            f.member_id: f
            for f in MembershipFee.objects.filter(period=selected_period).select_related('collected_by')
        }
        for member in members:
            fee = fee_map.get(member.pk)
            # 無列、或已作廢 → 視為無紀錄（應繳未繳）
            if fee is None or fee.status == S.VOID:
                status = 'no_record'
                no_record_count += 1
            elif fee.status == S.PAID:
                status = 'paid'
                paid_count += 1
            elif fee.status == S.REPORTED:
                status = 'reported'
                reported_count += 1
            else:  # unpaid
                status = 'unpaid'
                unpaid_count += 1
            rows.append({'member': member, 'fee': fee, 'status': status})

    # 樂器篩選下拉：依表格順序（木管 → 銅管…）列出有人的樂器，沒設樂器的歸「未設定樂器」
    # （空值排序 SQLite 在前、PostgreSQL 在後，所以「未設定樂器」另外固定放最後）
    instruments = list(dict.fromkeys(
        r['member'].instrument.name for r in rows if r['member'].instrument
    ))
    if any(r['member'].instrument is None for r in rows):
        instruments.append('未設定樂器')

    return render(request, 'finance/membership_fee_report.html', {
        'periods': periods,
        'selected_period': selected_period,
        'rows': rows,
        'instruments': instruments,
        'paid_count': paid_count,
        'reported_count': reported_count,
        'unpaid_count': unpaid_count,
        'no_record_count': no_record_count,
    })


# ── 團費期別主檔（FeePeriod）CRUD ─────────────────────────────
# 幹部可新增/編輯期別；刪除限管理員（比照其他管理員限定刪除）。


def _parse_fee_period_form(request):
    """解析期別表單，回傳 (cleaned:dict, errors:list)。"""
    errors = []
    year_raw = request.POST.get('year', '').strip()
    term = request.POST.get('term', '')
    amount_raw = request.POST.get('amount', '').strip()

    try:
        year = int(year_raw)
        if year < 2000 or year > 2100:
            errors.append('年份需在 2000～2100 之間。')
    except (ValueError, TypeError):
        year = None
        errors.append('年份必須是數字。')

    if term not in FeePeriod.Term.values:
        errors.append('請選擇上期或下期。')

    try:
        amount = int(amount_raw)
        if amount < 1:
            errors.append('團費金額必須大於 0。')
    except (ValueError, TypeError):
        amount = None
        errors.append('團費金額必須是數字。')

    # 學生團費選填：留空＝學生也繳一般金額
    student_amount_raw = request.POST.get('student_amount', '').strip()
    student_amount = None
    if student_amount_raw:
        try:
            student_amount = int(student_amount_raw)
            if student_amount < 1:
                errors.append('學生團費必須大於 0（不適用請留空）。')
        except (ValueError, TypeError):
            errors.append('學生團費必須是數字。')

    cleaned = {
        'year': year, 'term': term, 'amount': amount, 'student_amount': student_amount,
        'start_date': parse_date(request.POST.get('start_date', '').strip() or ''),
        'end_date': parse_date(request.POST.get('end_date', '').strip() or ''),
    }
    return cleaned, errors


@login_required
def fee_period_list(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('/')
    periods = FeePeriod.objects.all()
    return render(request, 'finance/fee_period_list.html', {'periods': periods})


@login_required
def fee_period_create(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('finance:fee_period_list')

    if request.method == 'POST':
        cleaned, errors = _parse_fee_period_form(request)
        if not errors and FeePeriod.objects.filter(year=cleaned['year'], term=cleaned['term']).exists():
            errors.append('這個年份與期別已存在。')
        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, 'finance/fee_period_form.html', {
                'action': 'create', 'form_data': request.POST,
                'term_choices': FeePeriod.Term.choices,
            })
        FeePeriod.objects.create(created_by=request.user, **cleaned)
        messages.success(request, f'已新增期別 {cleaned["year"]} {dict(FeePeriod.Term.choices)[cleaned["term"]]}。')
        return redirect('finance:fee_period_list')

    return render(request, 'finance/fee_period_form.html', {
        'action': 'create', 'form_data': {}, 'term_choices': FeePeriod.Term.choices,
    })


@login_required
def fee_period_edit(request, pk):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('finance:fee_period_list')

    period = get_object_or_404(FeePeriod, pk=pk)
    if request.method == 'POST':
        cleaned, errors = _parse_fee_period_form(request)
        if not errors and FeePeriod.objects.filter(
                year=cleaned['year'], term=cleaned['term']).exclude(pk=period.pk).exists():
            errors.append('這個年份與期別已存在。')
        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, 'finance/fee_period_form.html', {
                'action': 'edit', 'period': period, 'form_data': request.POST,
                'term_choices': FeePeriod.Term.choices,
            })
        for k, v in cleaned.items():
            setattr(period, k, v)
        period.save()
        messages.success(request, '期別已更新。')
        return redirect('finance:fee_period_list')

    form_data = {
        'year': period.year, 'term': period.term, 'amount': period.amount,
        'student_amount': period.student_amount if period.student_amount is not None else '',
        'start_date': period.start_date.isoformat() if period.start_date else '',
        'end_date': period.end_date.isoformat() if period.end_date else '',
    }
    return render(request, 'finance/fee_period_form.html', {
        'action': 'edit', 'period': period, 'form_data': form_data,
        'term_choices': FeePeriod.Term.choices,
    })


@login_required
def fee_period_delete(request, pk):
    """刪除期別限管理員；已有繳費紀錄（PROTECT）時擋下。"""
    period = get_object_or_404(FeePeriod, pk=pk)
    if not (request.user.is_superuser or request.user.is_admin_role):
        messages.error(request, '權限不足，僅管理員可刪除期別。')
        return redirect('finance:fee_period_list')
    if request.method == 'POST':
        try:
            label = str(period)
            period.delete()
            messages.success(request, f'已刪除期別 {label}。')
        except ProtectedError:
            messages.error(request, '此期別已有繳費紀錄，無法刪除。')
    return redirect('finance:fee_period_list')


# ── 收支明細（FinanceRecord）前端 CRUD ─────────────────────────
# 幹部限定；刪除限管理員（財務資料敏感）。金額一律驗正數（>0）。


def _apply_finance_form(request, record):
    """把 POST 資料寫進 FinanceRecord（新建/既有皆可），回傳 errors 清單（全中文）。"""
    errors = []
    type_ = request.POST.get('type', '')
    category = request.POST.get('category', '')
    description = request.POST.get('description', '').strip()
    amount_raw = request.POST.get('amount', '').strip()
    date_raw = request.POST.get('date', '').strip()
    event_id = request.POST.get('related_event', '')

    if type_ not in FinanceRecord.Type.values:
        errors.append('請選擇收入或支出。')
    # 分類要是啟用中的；唯一例外是編輯舊紀錄時沿用它原本（之後被停用）的分類
    category_obj = FinanceCategory.objects.filter(code=category).first()
    keeps_current = record.pk and record.category_id == category
    if category_obj is None or not (category_obj.is_active or keeps_current):
        errors.append('請選擇分類。')
        category_obj = None
    elif category_obj.code == FinanceCategory.MEMBERSHIP_CODE and not keeps_current:
        # 團費收入由「團費登記／確認繳費」自動入帳；手動再記一筆會和自動的重複（2026-12 回饋）
        errors.append('團費收入會在「團費登記」或「確認繳費」時自動記入收支明細，'
                      '請改到團費收繳狀況登記，不要在這裡手動新增。')
        category_obj = None
    elif type_ in FinanceRecord.Type.values and not category_obj.fits(type_):
        errors.append(f'分類「{category_obj.name}」不能用在'
                      f'{FinanceRecord.Type(type_).label}，請改選其他分類。')
        category_obj = None
    if not description:
        errors.append('請填寫說明。')

    amount = None
    try:
        amount = int(amount_raw)
    except (ValueError, TypeError):
        errors.append('金額必須是數字。')
    else:
        if amount < 1:
            errors.append('金額必須大於 0。')

    date_val = parse_date(date_raw) if date_raw else None
    if not date_val:
        errors.append('請填寫有效日期。')

    if not errors:
        record.type = type_
        record.category = category_obj
        record.description = description
        record.amount = amount
        record.date = date_val
        record.related_event = (
            PerformanceEvent.objects.filter(pk=event_id).first() if event_id else None
        )
        file = request.FILES.get('attachment')
        if file:
            record.attachment = file
    return errors


def _finance_form_context(action, record=None, form_data=None):
    # 團費由系統自動入帳，選單不列（手動記會重複）；編輯既有的團費收入時才留著它原本的分類
    categories = FinanceCategory.objects.filter(is_active=True).exclude(
        code=FinanceCategory.MEMBERSHIP_CODE)
    if record is not None and record.pk:
        # 編輯舊紀錄：它原本的分類即使已停用也要留在選單裡，不然一存檔就被改掉
        categories = FinanceCategory.objects.filter(
            (Q(is_active=True) & ~Q(code=FinanceCategory.MEMBERSHIP_CODE))
            | Q(code=record.category_id))
    return {
        'action': action,
        'record': record,
        'form_data': form_data if form_data is not None else {},
        'events': PerformanceEvent.objects.order_by('-performance_date'),
        'type_choices': FinanceRecord.Type.choices,
        'categories': categories,
    }


@login_required
def finance_list(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('/')

    records = FinanceRecord.objects.select_related('created_by', 'related_event', 'category')
    type_filter = request.GET.get('type', '')
    if type_filter in FinanceRecord.Type.values:
        records = records.filter(type=type_filter)
    records = list(records.order_by('-date', '-id'))
    duplicates = duplicate_fee_incomes()
    for r in records:
        dup_fee = duplicates.get(r.pk)
        r.duplicate_of = dup_fee.finance_record if dup_fee else None

    income = sum(r.amount for r in records if r.type == FinanceRecord.Type.INCOME)
    expense = sum(r.amount for r in records if r.type == FinanceRecord.Type.EXPENSE)

    return render(request, 'finance/finance_list.html', {
        'records': records,
        'type_filter': type_filter,
        'income': income,
        'expense': expense,
        'balance': income - expense,
        'duplicate_count': len(duplicates),
    })


@login_required
def finance_create(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('finance:finance_list')

    if request.method == 'POST':
        record = FinanceRecord(created_by=request.user)
        errors = _apply_finance_form(request, record)
        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, 'finance/finance_form.html',
                          _finance_form_context('create', form_data=request.POST))
        record.save()
        messages.success(request, '已新增一筆收支紀錄。')
        return redirect('finance:finance_list')

    return render(request, 'finance/finance_form.html', _finance_form_context('create'))


@login_required
def finance_edit(request, pk):
    record = get_object_or_404(FinanceRecord, pk=pk)
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('finance:finance_list')

    if request.method == 'POST':
        errors = _apply_finance_form(request, record)
        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, 'finance/finance_form.html',
                          _finance_form_context('edit', record=record, form_data=request.POST))
        record.save()
        messages.success(request, '已更新收支紀錄。')
        return redirect('finance:finance_list')

    form_data = {
        'type': record.type,
        'category': record.category_id,
        'amount': record.amount,
        'date': record.date.isoformat() if record.date else '',
        'description': record.description,
        'related_event': str(record.related_event_id or ''),
    }
    return render(request, 'finance/finance_form.html',
                  _finance_form_context('edit', record=record, form_data=form_data))


@login_required
def finance_delete_duplicate(request, pk):
    """刪除「同一人同一期多出來的團費收入」，幹部可用（2026-12 回饋）。

    一般收支紀錄的刪除仍限管理員；這裡只刪 duplicate_fee_incomes() 認定的重複那筆，
    伺服器端重新判斷一次，不是重複的（例如已被接回團費）一律不刪。
    """
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('finance:finance_list')
    if request.method != 'POST':
        return redirect('finance:finance_list')
    record = get_object_or_404(FinanceRecord, pk=pk)
    fee = duplicate_fee_incomes().get(record.pk)
    if fee is None:
        messages.error(request, '這筆不是重複的團費收入，不能用這個按鈕刪除。')
        return redirect('finance:finance_list')
    desc, amount, date = record.description, record.amount, record.date
    record.delete()
    messages.success(
        request,
        f'已刪除重複的團費收入：{date:%Y/%m/%d}「{desc}」{amount:.0f} 元'
        f'（保留 {fee.finance_record.date:%Y/%m/%d} 那筆）。',
    )
    return redirect('finance:finance_list')


@login_required
def finance_delete(request, pk):
    """刪除收支紀錄限管理員（財務資料敏感，比照樂譜/團員/演出的刪除權限）。"""
    record = get_object_or_404(FinanceRecord, pk=pk)
    if not (request.user.is_superuser or request.user.is_admin_role):
        messages.error(request, '權限不足，僅管理員可刪除財務紀錄。')
        return redirect('finance:finance_list')

    if request.method == 'POST':
        record.delete()
        messages.success(request, '已刪除該筆收支紀錄。')
    return redirect('finance:finance_list')


@login_required
def receipt_download(request, pk):
    """下載收據掃描檔，幹部限定。"""
    record = get_object_or_404(FinanceRecord, pk=pk)
    if not request.user.is_officer:
        raise Http404
    if not record.attachment:
        raise Http404
    return FileResponse(
        record.attachment.open('rb'), as_attachment=True,
        filename=record.attachment.name.split('/')[-1],
    )


# ── 團費登記（MembershipFee）前端 ──────────────────────────────


def fee_income_description(fee):
    """團費自動收入的說明文字。_sync_fee_income 與重複檢查（find_unlinked_fee_income）共用，
    兩邊格式必須一致，才認得出「同一人同一期」的收入。"""
    return f'{fee.member.name}（{fee.period}）團費'


def find_unlinked_fee_income(fee):
    """收支明細裡「同一人同一期」、卻沒有接到任何團費的團費收入（說明文字相同、收入、團費分類）。

    來源通常是幹部在收支明細手動記了一筆團費，或連結斷掉後又補建了一筆（2026-12 回饋：
    同一人同一期的團費收入出現兩筆）。依日期、id 排序，較早的在前。
    """
    return (
        FinanceRecord.objects.filter(
            type=FinanceRecord.Type.INCOME,
            category=FinanceCategory.membership(),
            description=fee_income_description(fee),
            membership_fee__isnull=True,
        )
        .order_by('date', 'id')
    )


def duplicate_fee_incomes():
    """收支明細裡「同一人同一期多出來的團費收入」：說明文字指向某筆已繳團費、自己卻沒接到團費，
    而那筆團費已經連到另一筆收入。回傳 {多出來的收入 id: 那筆已繳團費}（團費已 select_related 它自己的收入）。

    判斷嚴格（必須有另一筆收入確實連在團費上），所以這些可以放心刪；
    收支明細清單（幹部可刪）與 sync_fee_income 指令共用這個判斷。
    """
    by_desc = {}
    paid = (
        MembershipFee.objects.filter(status=MembershipFee.Status.PAID, finance_record__isnull=False)
        .select_related('member', 'period', 'finance_record')
    )
    for fee in paid:
        by_desc.setdefault(fee_income_description(fee), fee)
    if not by_desc:
        return {}
    unlinked = FinanceRecord.objects.filter(
        type=FinanceRecord.Type.INCOME,
        category=FinanceCategory.membership(),
        membership_fee__isnull=True,
        description__in=list(by_desc),
    ).values_list('pk', 'description')
    return {pk: by_desc[desc] for pk, desc in unlinked}


def _sync_fee_income(fee, user):
    """
    依 fee 狀態同步對應的收支明細收入（附錄五 §9 P3，現金收付制）：
    - status=已繳：確保有一筆對應 FinanceRecord 收入（金額、日期=收款日 同步）
    - 其他狀態：移除既有對應收入（作廢/退回/未繳時不留帳）

    收入日期以「實際收款日」（paid_at）認列，故「當年度收支」按 FinanceRecord.date 篩年份即可，
    與期別的年份脫鉤（見附錄五 §9 收入認列一節）。

    防重複（2026-12 回饋：同一人同一期的團費收入多一筆）：
    - 鎖住這筆團費再讀一次 finance_record_id：重複送出、兩位幹部同時存檔時，
      後到的那個請求看得到先到的已建好的收入，只會更新、不會再建一筆
    - 沒有連結時，先找收支明細裡「同一人同一期、還沒接到團費」的團費收入（例如幹部手動記過），
      有就接上沿用，沒有才新建
    """
    if fee.pk is None:
        return
    with transaction.atomic():
        # 以資料庫為準：記憶體裡的 fee 可能是送出前讀的舊狀態（finance_record 還是空的）
        locked = MembershipFee.objects.select_for_update().get(pk=fee.pk)
        fee.finance_record_id = locked.finance_record_id
        if 'finance_record' in fee._state.fields_cache:
            del fee._state.fields_cache['finance_record']

        if fee.status == MembershipFee.Status.PAID:
            rec = fee.finance_record
            if rec is None:
                rec = find_unlinked_fee_income(fee).first()
            if rec is None:
                rec = FinanceRecord(
                    type=FinanceRecord.Type.INCOME,
                    category=FinanceCategory.membership(),
                    created_by=user,
                )
            rec.amount = fee.amount
            rec.date = fee.paid_at or timezone.localdate()
            rec.description = fee_income_description(fee)
            rec.save()
            if fee.finance_record_id != rec.pk:
                fee.finance_record = rec
                MembershipFee.objects.filter(pk=fee.pk).update(finance_record=rec)
        else:
            rec = fee.finance_record
            if rec is not None:
                fee.finance_record = None
                MembershipFee.objects.filter(pk=fee.pk).update(finance_record=None)
                rec.delete()


@login_required
def fee_edit(request):
    """
    團費登記／編輯（幹部限定）。以 member + period(FeePeriod) 定位一筆 MembershipFee
    （get_or_create），設定狀態（已繳/未繳）與收款幹部。
    金額由幹部在「一般團費／學生團費」二選一（期別有設學生團費時才有學生選項），
    預設依團員的「學生」註記帶入（2026-11-20：原本只能靠註記自動決定、幹部無法改）。
    從團費收繳報表每列進入。確認為已繳時自動同步一筆收支明細收入。
    """
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('finance:membership_fee_report')

    members = (
        User.objects.filter(is_active=True)
        .exclude(role__in=[User.Role.ADMIN, User.Role.GUEST])
        .order_by('instrument__category', 'instrument__name', 'name')
    )
    periods = FeePeriod.objects.all()

    if request.method == 'POST':
        member_id = request.POST.get('member', '')
        period_id = request.POST.get('period', '')
        paid = request.POST.get('paid') == 'on'
        paid_at_raw = request.POST.get('paid_at', '').strip()
        tier = request.POST.get('tier', '')
        M = MembershipFee.PaymentMethod
        method = M.TRANSFER if request.POST.get('payment_method') == M.TRANSFER else M.CASH
        account_last5 = request.POST.get('account_last5', '').strip()

        errors = []
        # 幹部代登記的轉帳，末五碼選填（幹部手上不一定有對方的轉出帳號）；有填就得是 5 位數字
        if paid and method == M.TRANSFER and account_last5 and not (
            account_last5.isdigit() and len(account_last5) == 5
        ):
            errors.append('匯款帳號末五碼請填 5 位數字，不知道可以留空。')
        member = User.objects.filter(pk=member_id).first() if member_id else None
        period = FeePeriod.objects.filter(pk=period_id).first() if period_id else None
        if not member:
            errors.append('請選擇團員。')
        if not period:
            errors.append('請選擇期別。')
        elif tier == 'student' and not period.student_amount:
            errors.append(f'「{period}」沒有設定學生團費，請先到「管理期別」設定，或改選一般團費。')

        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, 'finance/fee_form.html', {
                'members': members, 'periods': periods,
                'form_data': request.POST,
                'selected_period': period,
                'today': timezone.localdate().isoformat(),
            })

        paid_at = (parse_date(paid_at_raw) or timezone.localdate()) if paid else None
        S = MembershipFee.Status
        if tier == 'student':
            amount = period.student_amount
        elif tier == 'regular':
            amount = period.amount
        else:   # 舊表單沒有這個欄位：照團員的學生註記
            amount = period.amount_for(member)
        fee, _ = MembershipFee.objects.get_or_create(
            member=member, period=period, defaults={'amount': amount},
        )
        fee.amount = amount   # 金額快照：以期別當下的金額為準
        fee.status = S.PAID if paid else S.UNPAID
        fee.paid_at = paid_at
        # 現金：收款幹部記登記者本人；轉帳：沒有經手的幹部，改記末五碼供對帳。未繳則兩者都清空
        fee.payment_method = method if paid else M.CASH
        fee.collected_by = request.user if paid and method == M.CASH else None
        fee.account_last5 = account_last5 if paid and method == M.TRANSFER else ''
        fee.save()
        _sync_fee_income(fee, request.user)   # 已繳→產生收入；未繳→移除
        messages.success(request, f'已更新 {member.name} 的「{period}」團費紀錄。')
        return redirect(f"{reverse('finance:membership_fee_report')}?period={period.pk}")

    selected_member_id = request.GET.get('member', '')
    period_id = request.GET.get('period', '')
    fee = None
    if selected_member_id and period_id:
        fee = MembershipFee.objects.filter(member_id=selected_member_id, period_id=period_id).first()
    selected_period = periods.filter(pk=period_id).first() if period_id.isdigit() else None
    selected_member = members.filter(pk=selected_member_id).first() if selected_member_id.isdigit() else None
    # 預設的金額級距：已有紀錄看當初記的金額，沒有紀錄看團員的學生註記
    if fee and selected_period and selected_period.student_amount:
        tier = 'student' if fee.amount == selected_period.student_amount else 'regular'
    elif fee is None and selected_member and selected_member.is_student:
        tier = 'student'
    else:
        tier = 'regular'
    form_data = {
        'member': selected_member_id,
        'period': period_id,
        'paid': fee.is_paid if fee else False,
        'paid_at': fee.paid_at.isoformat() if fee and fee.paid_at else timezone.localdate().isoformat(),
        'tier': tier,
        'payment_method': fee.payment_method if fee else MembershipFee.PaymentMethod.CASH,
        'account_last5': fee.account_last5 if fee else '',
    }
    return render(request, 'finance/fee_form.html', {
        'members': members, 'periods': periods,
        'form_data': form_data,
        'selected_period': selected_period,
        'today': timezone.localdate().isoformat(),
    })


# ── 團員自助申報繳費（附錄五 §9 P2，現金）────────────────────────
# 團員在「我的團費」看各期狀態，對應繳未繳的期別申報（選收款幹部），
# 待確認狀態可自行撤回；一旦幹部確認為已繳即不可撤回。


@login_required
def my_fees(request):
    """團員檢視自己各期團費狀態，並可對應繳未繳的期別申報繳費。"""
    periods = FeePeriod.objects.all()
    fee_map = {
        f.period_id: f
        for f in MembershipFee.objects.filter(member=request.user).select_related('collected_by')
    }
    rows = []
    for period in periods:
        fee = fee_map.get(period.pk)
        rows.append({'period': period, 'fee': fee, 'amount_due': period.amount_for(request.user)})
    return render(request, 'finance/my_fees.html', {
        'rows': rows,
        'payment_config': PaymentConfig.objects.first(),
    })


@login_required
def fee_report_create(request, period_pk):
    """
    團員對某期申報繳費，兩種方式（附錄五 §9 P2 現金／P4 轉帳）：
    - 現金：選收款幹部。
    - 轉帳：頁面顯示樂團帳戶 QRCode 與帳號，填匯款末五碼供財務對帳。
    建立待確認（reported）紀錄，等幹部確認。
    """
    period = get_object_or_404(FeePeriod, pk=period_pk)
    existing = MembershipFee.objects.filter(member=request.user, period=period).first()
    officers = (
        User.objects.filter(is_active=True, role__in=[User.Role.OFFICER, User.Role.ADMIN])
        .order_by('name')
    )
    payment_config = PaymentConfig.objects.first()
    S = MembershipFee.Status
    M = MembershipFee.PaymentMethod

    # 已在待確認或已繳，不可重複申報（作廢的可重新申報）
    blocked = existing and existing.status in (S.REPORTED, S.PAID)

    if request.method == 'POST':
        method = request.POST.get('payment_method', M.CASH)
        collected_by_id = request.POST.get('collected_by', '')
        account_last5 = request.POST.get('account_last5', '').strip()
        officer = officers.filter(pk=collected_by_id).first() if collected_by_id else None

        errors = []
        if blocked:
            errors.append('您已申報或已繳納此期團費，無需重複申報。')
        elif method == M.TRANSFER:
            if not (account_last5.isdigit() and len(account_last5) == 5):
                errors.append('請填寫正確的匯款帳號末五碼（5 位數字）。')
        else:  # 現金
            method = M.CASH
            if not officer:
                errors.append('請選擇收款幹部。')

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            fee = existing or MembershipFee(member=request.user, period=period)
            fee.amount = period.amount_for(request.user)
            fee.status = S.REPORTED
            fee.payment_method = method
            fee.paid_at = None
            fee.result_seen = True
            if method == M.TRANSFER:
                fee.collected_by = None
                fee.account_last5 = account_last5
                note = f'轉帳（末五碼 {account_last5}）'
            else:
                fee.collected_by = officer
                fee.account_last5 = ''
                note = f'現金交予 {officer.name}'
            fee.save()
            messages.success(request, f'已申報「{period}」團費（{note}），等待幹部確認。')
            return redirect('finance:my_fees')

    return render(request, 'finance/fee_report_form.html', {
        'period': period, 'amount_due': period.amount_for(request.user),
        'officers': officers, 'existing': existing, 'blocked': blocked,
        'payment_config': payment_config,
    })


@login_required
def fee_report_withdraw(request, pk):
    """團員撤回自己的待確認申報（僅限本人、僅限 reported 狀態）。"""
    fee = get_object_or_404(MembershipFee, pk=pk)
    if fee.member_id != request.user.pk:
        messages.error(request, '權限不足。')
        return redirect('finance:my_fees')
    if request.method == 'POST':
        if fee.status == MembershipFee.Status.REPORTED:
            fee.delete()
            messages.success(request, '已撤回繳費申報。')
        else:
            messages.error(request, '此申報已被幹部處理，無法撤回。')
    return redirect('finance:my_fees')


# ── 幹部確認/作廢、管理員硬刪（附錄五 §9 P2）────────────────────


@login_required
def fee_review_list(request):
    """幹部確認團員申報的繳費（→已繳）或作廢（→void，登記錯）。比照請假審核。"""
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('finance:membership_fee_report')

    S = MembershipFee.Status
    if request.method == 'POST':
        fee_id = request.POST.get('fee_id')
        action = request.POST.get('action')
        fee = get_object_or_404(MembershipFee.objects.select_related('member', 'period'), pk=fee_id)
        if fee.status != S.REPORTED:
            messages.error(request, '此申報已處理，無法重複操作。')
            return redirect('finance:fee_review_list')
        if action == 'confirm':
            fee.status = S.PAID
            fee.paid_at = timezone.localdate()
            fee.amount = fee.period.amount_for(fee.member)   # 確認當下再快照一次期別金額（學生取學生團費）
            fee.result_seen = False
            fee.save()
            _sync_fee_income(fee, request.user)   # 自動入帳（收支明細收入）
            messages.success(request, f'已確認 {fee.member.name} 的「{fee.period}」繳費，已計入收支明細。')
        elif action == 'void':
            fee.status = S.VOID
            fee.result_seen = False
            fee.save()
            _sync_fee_income(fee, request.user)   # 移除先前若有的入帳
            messages.success(request, f'已作廢 {fee.member.name} 的「{fee.period}」申報。')
        return redirect('finance:fee_review_list')

    pending = (
        MembershipFee.objects.filter(status=S.REPORTED)
        .select_related('member', 'period', 'collected_by')
        .order_by('period__year', 'period__term', 'member__name')
    )
    reviewed = (
        MembershipFee.objects.filter(status__in=[S.PAID, S.VOID])
        .select_related('member', 'period', 'collected_by')
        .order_by('-id')[:30]
    )
    return render(request, 'finance/fee_review_list.html', {
        'pending': pending,
        'reviewed': reviewed,
    })


@login_required
def fee_delete(request, pk):
    """刪除團費紀錄，限管理員（比照 leave_delete）。可從審核頁或繳納報表進入。"""
    fee = get_object_or_404(MembershipFee.objects.select_related('member'), pk=pk)
    if not (request.user.is_superuser or request.user.is_admin_role):
        messages.error(request, '權限不足，僅管理員可刪除團費紀錄。')
        return redirect('finance:fee_review_list')
    next_url = request.POST.get('next') or reverse('finance:fee_review_list')
    if request.method == 'POST':
        name = fee.member.name
        rec = fee.finance_record   # 連動刪除自動產生的收入紀錄
        fee.delete()
        if rec is not None:
            rec.delete()
        messages.success(request, f'已刪除 {name} 的團費紀錄。')
    return redirect(next_url)


# ── 當年度收支報表（附錄五 §9 P3）─────────────────────────────
# 按收支明細日期的年份彙總收入/支出/結餘與分類明細，可列印。
# 團費收入已於「確認繳費」時自動計入收支明細，故此報表天然涵蓋團費。


@login_required
def annual_report(request):
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('/')

    years = sorted(
        {d.year for d in FinanceRecord.objects.values_list('date', flat=True)},
        reverse=True,
    )
    selected_year = request.GET.get('year', '')
    year = int(selected_year) if selected_year.isdigit() else (years[0] if years else None)

    income = expense = 0
    rows = []
    if year:
        cat = defaultdict(lambda: {'income': 0, 'expense': 0})
        for r in FinanceRecord.objects.filter(date__year=year).select_related('category'):
            if r.type == FinanceRecord.Type.INCOME:
                income += r.amount
                cat[r.category.name]['income'] += r.amount
            else:
                expense += r.amount
                cat[r.category.name]['expense'] += r.amount
        for c, v in cat.items():
            rows.append({
                'category': c,
                'income': v['income'],
                'expense': v['expense'],
            })
        rows.sort(key=lambda x: x['income'] + x['expense'], reverse=True)

    return render(request, 'finance/annual_report.html', {
        'years': years,
        'selected_year': year,
        'income': income,
        'expense': expense,
        'balance': income - expense,
        'rows': rows,
    })


@login_required
def payment_config_edit(request):
    """轉帳收款設定（幹部限定，附錄五 §9 P4）：上傳樂團帳戶 QRCode 與帳號文字。單一列 pk=1。"""
    if not request.user.is_officer:
        messages.error(request, '權限不足。')
        return redirect('finance:membership_fee_report')

    config, _ = PaymentConfig.objects.get_or_create(pk=1)
    if request.method == 'POST':
        config.bank_code = request.POST.get('bank_code', '').strip()
        config.bank_name = request.POST.get('bank_name', '').strip()
        config.account_name = request.POST.get('account_name', '').strip()
        # 帳號的 dash/空白由 model.save() 統一 normalize，這裡只去頭尾空白
        config.account_number = request.POST.get('account_number', '').strip()
        f = request.FILES.get('qrcode')
        if f:
            # 換新圖時順手刪掉舊檔，避免 media/payment/ 堆積孤兒檔
            if config.qrcode:
                config.qrcode.delete(save=False)
            config.qrcode = f
        config.save()
        messages.success(request, '轉帳收款設定已更新。')
        return redirect('finance:payment_config_edit')

    return render(request, 'finance/payment_config_form.html', {'config': config})
