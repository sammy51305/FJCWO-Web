import json
import logging
import os
import urllib.error
import urllib.request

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
    """推播純文字到指定對象的 LINE 群組；缺設定就跳過、失敗只記 log，不中斷主流程。"""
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


def fmt_dt(dt) -> str:
    weekday = _WEEKDAYS[dt.weekday()]
    return dt.strftime(f'%Y/%m/%d（週{weekday}）%H:%M')
