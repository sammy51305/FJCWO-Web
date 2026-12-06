import json
import logging
import os
import urllib.error
import urllib.request

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

_LINE_PUSH_URL = 'https://api.line.me/v2/bot/message/push'
_WEEKDAYS = ['一', '二', '三', '四', '五', '六', '日']

# 推播對象（2026-11-30 起分群）：Bot 同時在「團員群」與「幹部群」，依內容送到其中一群。
MEMBERS = 'members'
OFFICERS = 'officers'


def line_group_id(audience: str = MEMBERS) -> str:
    """推播對象對應的 LINE 群組 ID，沒設定回傳空字串。

    - 團員群：`LINE_GROUP_ID_MEMBERS`；沒設時沿用舊的 `LINE_GROUP_ID`（分群前只有這一個設定，舊 .env 不用改）
    - 幹部群：`LINE_GROUP_ID_OFFICERS`；沒設就不推（**不會**退回團員群，避免幹部限定內容送到團員群）
    """
    if audience == OFFICERS:
        return os.environ.get('LINE_GROUP_ID_OFFICERS', '')
    return os.environ.get('LINE_GROUP_ID_MEMBERS', '') or os.environ.get('LINE_GROUP_ID', '')


def push_line_message(text: str, audience: str = MEMBERS) -> None:
    """推播純文字到指定對象的 LINE 群組；開關關閉或缺設定就跳過、失敗只記 log，不中斷主流程。

    所有推播都經過這裡，總開關 settings.LINE_PUSH_ENABLED 只在這裡檢查一次，呼叫端不用管。
    """
    if not settings.LINE_PUSH_ENABLED:
        return
    token = os.environ.get('LINE_CHANNEL_ACCESS_TOKEN', '')
    group_id = line_group_id(audience)
    if not token or not group_id:
        logger.warning('LINE notification skipped (%s): TOKEN or GROUP_ID not set', audience)
        return

    payload = json.dumps({
        'to': group_id,
        'messages': [{'type': 'text', 'text': text}],
    }).encode('utf-8')

    req = urllib.request.Request(
        _LINE_PUSH_URL,
        data=payload,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {token}',
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5):
            pass
    except Exception as e:
        logger.warning('LINE notification failed (%s): %s', audience, e)


_LINE_API = 'https://api.line.me/v2/bot'
_USAGE_CACHE_KEY = 'line_usage'
_USAGE_CACHE_SECONDS = 600


def _line_get(path: str, token: str) -> dict:
    req = urllib.request.Request(f'{_LINE_API}{path}', headers={'Authorization': f'Bearer {token}'})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode('utf-8'))


def line_usage():
    """LINE 本月訊息用量，給幹部在公告管理頁看還能推幾次（2026-12-05 需求）。

    **計費依收件人數**：推一則到 N 人的群組算 N 則（LINE 官方說明），所以列出各群組人數，
    「還能推幾次」＝剩餘則數 ÷ 群組人數。免費方案每月 200 則。
    回傳 {'limit': 上限或 None（不限）, 'used', 'remaining', 'groups': [{'label', 'members', 'pushes_left'}]}；
    推播開關關閉、沒設 token 或 LINE 查不到時回傳 None（頁面就不顯示，不影響其他功能）。
    結果快取 10 分鐘，避免每次開頁都打 LINE API。
    """
    from django.core.cache import cache

    if not settings.LINE_PUSH_ENABLED:
        return None
    token = os.environ.get('LINE_CHANNEL_ACCESS_TOKEN', '')
    if not token:
        return None
    cached = cache.get(_USAGE_CACHE_KEY)
    if cached is not None:
        return cached
    try:
        quota = _line_get('/message/quota', token)
        used = _line_get('/message/quota/consumption', token).get('totalUsage', 0)
        limit = quota.get('value') if quota.get('type') == 'limited' else None
        remaining = max(limit - used, 0) if limit is not None else None
        groups = []
        for audience, label in ((MEMBERS, '團員群'), (OFFICERS, '幹部群')):
            group_id = line_group_id(audience)
            if not group_id:
                groups.append({'label': label, 'members': None, 'pushes_left': None})
                continue
            members = _line_get(f'/group/{group_id}/members/count', token).get('count', 0)
            pushes_left = remaining // members if (remaining is not None and members) else None
            groups.append({'label': label, 'members': members, 'pushes_left': pushes_left})
    except Exception as e:
        logger.warning('LINE usage lookup failed: %s', e)
        return None
    usage = {'limit': limit, 'used': used, 'remaining': remaining, 'groups': groups}
    cache.set(_USAGE_CACHE_KEY, usage, _USAGE_CACHE_SECONDS)
    return usage


def fmt_dt(dt) -> str:
    """訊息裡的日期時間，一律換成本地時區（台灣）再格式化。

    資料庫存 UTC，直接 strftime 會差 8 小時（2026-12-06 發現：複製的排練通知時間比頁面早 8 小時）。
    """
    if timezone.is_aware(dt):
        dt = timezone.localtime(dt)
    weekday = _WEEKDAYS[dt.weekday()]
    return dt.strftime(f'%Y/%m/%d（週{weekday}）%H:%M')
