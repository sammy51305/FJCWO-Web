"""單場排練的即時點名表：依樂器列出每位團員現在的狀態。

排練詳情頁的「點名表」與幹部首頁下方的區塊共用這裡（DESIGN §4.x 排練點名表）。

與「出席統計」（attendance_report，整場演出 × 所有排練）不同的地方：
出席統計的狀態格只看 RehearsalAttendance，**待審核的請假只另計次數、不標在人身上**（核准時才寫成「請假」）。
點名表多看 LeaveRequest，把還沒審的請假也標出來，幹部才看得到「現在誰說了不來」。

每人一個狀態，優先序由高到低：
    出席（已簽到）> 請假（已核准）> 請假待審核 > 缺席 > 未簽到
- 已簽到就算出席，即使還留著一筆待審請假（人都來了）。
- 「缺席」＝出席紀錄寫成缺席，或請假截止已過仍無任何紀錄——與出席統計的規則相同（#13-7）。
- 「未簽到」＝截止前、還沒有紀錄也沒請假：可能還沒到、也可能忘了簽到。
- 被拒絕的請假不另成一類，照上面規則落在缺席／未簽到。
"""

from apps.accounts.models import InstrumentFamily, User

from .models import LeaveRequest, RehearsalAttendance

PRESENT = 'present'
LEAVE = 'leave'
PENDING = 'pending'
ABSENT = 'absent'
UNCONFIRMED = 'unconfirmed'

# (代碼, 標籤, Bootstrap 顏色)；也是表格欄位的順序
STATUSES = (
    (PRESENT, '出席', 'success'),
    (LEAVE, '請假', 'warning'),
    (PENDING, '請假待審核', 'info'),
    (ABSENT, '缺席', 'danger'),
    (UNCONFIRMED, '未簽到', 'secondary'),
)

_CATEGORY_ORDER = [c for c, _ in InstrumentFamily.Category.choices]


def build_roll_call(rehearsal):
    """回傳 {'rows': [...], 'totals': [...], 'member_count': n}。

    rows：每個樂器一列（依 木管 → 銅管 → 打擊 → 其他 → 未設定樂器），
        {'instrument': 名稱, 'cells': [[團員…] 依 STATUSES 順序]}
    totals：[(代碼, 標籤, 顏色, 人數)]，依 STATUSES 順序
    """
    members = list(
        User.objects.filter(is_active=True)
        .exclude(role__in=[User.Role.ADMIN, User.Role.GUEST])
        .select_related('instrument')
        .order_by('name')
    )
    attendance = {
        a.member_id: a
        for a in RehearsalAttendance.objects.filter(rehearsal=rehearsal)
    }
    pending_ids = set(
        LeaveRequest.objects.filter(rehearsal=rehearsal, status=LeaveRequest.Status.PENDING)
        .values_list('member_id', flat=True)
    )
    leave_open = rehearsal.leave_open

    def status_of(member):
        record = attendance.get(member.pk)
        if record and record.status == RehearsalAttendance.Status.PRESENT:
            return PRESENT
        if record and record.status == RehearsalAttendance.Status.LEAVE:
            return LEAVE
        if member.pk in pending_ids:
            return PENDING
        if record or not leave_open:
            return ABSENT
        return UNCONFIRMED

    codes = [code for code, _, _ in STATUSES]
    groups = {}          # 樂器族群（或 None）→ {代碼: [團員]}
    for member in members:
        member.roll_status = status_of(member)
        member.checked_in_at = getattr(attendance.get(member.pk), 'checked_in_at', None)
        groups.setdefault(member.instrument, {code: [] for code in codes})[member.roll_status].append(member)

    def sort_key(instrument):
        if instrument is None:
            return (len(_CATEGORY_ORDER), '')
        return (_CATEGORY_ORDER.index(instrument.category), instrument.name)

    ordered = sorted(groups, key=sort_key)
    rows = [
        {
            'instrument': instrument.name if instrument else '未設定樂器',
            'category': instrument.category if instrument else '',
            'cells': [groups[instrument][code] for code in codes],
            'count': sum(len(v) for v in groups[instrument].values()),
        }
        for instrument in ordered
    ]
    totals = [
        (code, label, color, sum(len(groups[i][code]) for i in groups))
        for code, label, color in STATUSES
    ]
    # 名單檢視（每人一列，可在頁面上點欄位排序）。rank 是排序用的數字：樂器依上面的列順序、狀態依 STATUSES 順序
    labels = {code: (label, color) for code, label, color in STATUSES}
    people = []
    for inst_rank, instrument in enumerate(ordered):
        for status_rank, code in enumerate(codes):
            for m in groups[instrument][code]:
                people.append({
                    'member': m,
                    'instrument': instrument.name if instrument else '未設定樂器',
                    'category': instrument.category if instrument else '',
                    'inst_rank': inst_rank,
                    'status': code,
                    'status_rank': status_rank,
                    'label': labels[code][0],
                    'color': labels[code][1],
                })
    categories = [
        (value, label) for value, label in InstrumentFamily.Category.choices
        if any(r['category'] == value for r in rows)
    ]
    return {'rows': rows, 'totals': totals, 'member_count': len(members),
            'people': people, 'categories': categories}


# 團員版「今天誰會來」：給提早到排椅子的團員看（2026-11-30 需求）。
# 只分「會來」與「不會來」兩類，不會來的只給人數、不列名字，也不帶請假原因——
# 誰請假、為什麼請假是幹部才看得到的資訊（完整點名表仍限幹部）。
COMING = (PRESENT, UNCONFIRMED)


def build_expected(rehearsal):
    """回傳 {'rows': [...], 'coming': n, 'away': n}。

    rows：每個樂器一列（順序同點名表），
        {'instrument': 名稱, 'members': [會來的團員（已簽到者 roll_status == PRESENT）],
         'away': 不會來的人數}
    「會來」＝已簽到＋還沒簽到也沒請假；「不會來」＝請假（含待審核）與缺席。
    """
    roll_call = build_roll_call(rehearsal)
    coming_idx = [i for i, (code, _, _) in enumerate(STATUSES) if code in COMING]
    rows = []
    for row in roll_call['rows']:
        members = sorted(
            (m for i in coming_idx for m in row['cells'][i]),
            key=lambda m: m.name,
        )
        away = row['count'] - len(members)
        rows.append({'instrument': row['instrument'], 'members': members, 'away': away})
    coming = sum(len(r['members']) for r in rows)
    return {'rows': rows, 'coming': coming, 'away': roll_call['member_count'] - coming}


def rehearsal_choices(url_for):
    """點名表的排練切換下拉：全部排練新到舊，每場附上切換用的網址（url_for(pk) 決定要切到哪一頁）。"""
    from .models import Rehearsal

    choices = list(Rehearsal.objects.select_related('event').order_by('-date'))
    for r in choices:
        r.switch_url = url_for(r.pk)
    return choices
