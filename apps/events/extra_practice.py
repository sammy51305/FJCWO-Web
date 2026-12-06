"""團練後加練調查的統計（排練詳情頁、首頁共用；設計見 DESIGN「團練後加練調查」）。

對象與點名表相同：在團、排除管理員與槍手（客座團員）。
團員看得到誰要參加（名字＋備註）與每人約多少錢；「還沒回覆」的名單只給幹部，方便提醒。
"""
from apps.accounts.models import User

from .models import ExtraPractice, ExtraPracticeResponse


def eligible(user):
    """這個人能不能回覆加練調查（與點名表的對象一致）。"""
    return user.is_active and user.role not in (User.Role.ADMIN, User.Role.GUEST)


def build_extra_practice(rehearsal, user):
    """回傳給模板用的 dict；這場沒有設定加練時回傳 None。

    {'practice', 'joining': [回覆…（含 member）], 'not_joining_count', 'no_reply': [團員…]（只給幹部，否則 None）,
     'fee_per_person', 'mine': 自己的回覆或 None, 'can_respond'}
    """
    try:
        practice = rehearsal.extra_practice
    except ExtraPractice.DoesNotExist:
        return None

    responses = list(
        ExtraPracticeResponse.objects.filter(practice=practice)
        .select_related('member__instrument')
        .order_by('member__name')
    )
    joining = [r for r in responses if r.joining]
    no_reply = None
    if user.is_officer:
        replied = {r.member_id for r in responses}
        no_reply = list(
            User.objects.filter(is_active=True)
            .exclude(role__in=[User.Role.ADMIN, User.Role.GUEST])
            .exclude(pk__in=replied)
            .order_by('name')
        )
    return {
        'practice': practice,
        'joining': joining,
        'not_joining_count': len(responses) - len(joining),
        'no_reply': no_reply,
        'fee_per_person': practice.fee_per_person(len(joining)),
        'mine': next((r for r in responses if r.member_id == user.pk), None),
        'can_respond': practice.is_open and eligible(user),
    }
