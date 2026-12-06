"""要發到 LINE 群組的訊息文字。

自動推播（push_line_message，預設關閉）與各頁的「複製 LINE 訊息」共用這裡，
兩邊內容一致，改文案只改一處。格式是純文字：一項一行、段落間空一行，貼到群組才不會擠成一坨。
"""
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from apps.announcements.richtext import line_text

from .utils import fmt_dt

# 訊息標題：新增、異動，或只是轉貼（頁面上的複製按鈕）
NEW = 'new'
CHANGED = 'changed'

_EVENT_HEADS = {NEW: '🎼 新演出活動', CHANGED: '🎼 演出活動異動', None: '🎼 演出活動'}
_REHEARSAL_HEADS = {NEW: '📋 新增排練', CHANGED: '📋 排練資訊異動', None: '📋 排練資訊'}

# LINE 單則文字上限 5,000 字，留空間給標題與網址
_MAX_BODY = 4500


def absolute_url(path, request=None):
    """站內路徑 → 完整網址：優先用 .env 的 SITE_URL（正式站經 Tailscale 轉進來，request 看到的主機不一定對外可用）。"""
    if settings.SITE_URL:
        return settings.SITE_URL + path
    return request.build_absolute_uri(path) if request else path


def announcement_message(announcement, request=None):
    body = line_text(announcement.content)
    if len(body) > _MAX_BODY:
        body = body[:_MAX_BODY].rstrip() + '…（全文請看網站）'
    url = absolute_url(reverse('announcements:announcement_detail', args=[announcement.pk]), request)
    return f'📢 {announcement.title}\n\n{body}\n\n詳情：{url}'


def event_message(event, kind=None, request=None):
    url = absolute_url(reverse('events:event_detail', args=[event.pk]), request)
    return '\n'.join([
        f'{_EVENT_HEADS[kind]}：{event.name}',
        f'類型：{event.get_type_display()}',
        f'日期：{fmt_dt(event.performance_date)}',
        f'場地：{event.performance_venue.name}',
        '',
        f'詳情：{url}',
    ])


def rehearsal_message(rehearsal, kind=None, request=None):
    url = absolute_url(reverse('events:rehearsal_detail', args=[rehearsal.pk]), request)
    return '\n'.join([
        f'{_REHEARSAL_HEADS[kind]}：{rehearsal}',
        f'日期：{fmt_dt(rehearsal.date)}',
        f'地點：{rehearsal.venue.name}',
        '',
        f'詳情：{url}',
    ])


def extra_practice_message(practice, request=None):
    """團練後加練調查：時段、場地費（均攤）、說明、截止與回覆網址（排練詳情頁）。"""
    rehearsal = practice.rehearsal
    url = absolute_url(reverse('events:rehearsal_detail', args=[rehearsal.pk]), request)
    lines = [
        f'🎶 團練後加練調查：{timezone.localtime(rehearsal.date):%m/%d} {rehearsal}後',
        f'時段：{practice.start_time:%H:%M}–{practice.end_time:%H:%M}',
        f'場地費 {practice.room_fee} 元，參加的人均攤',
    ]
    if practice.note:
        lines.append(practice.note)
    lines += ['', f'請在 {fmt_dt(practice.deadline)} 前回覆要不要參加：', url]
    return '\n'.join(lines)

