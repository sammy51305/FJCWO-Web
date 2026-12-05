"""「複製 LINE 訊息」按鈕：{% load line_tags %}{% copy_line_button 物件 %}

依物件種類（公告／演出活動／排練）取 messages.py 的訊息文字，和自動推播的內容一致。
按鈕與預覽的樣子在 notifications/_copy_line_button.html，複製動作在 static/js/copy-text.js。
"""
from django import template

from apps.announcements.models import Announcement
from apps.events.models import PerformanceEvent, Rehearsal

from ..messages import announcement_message, event_message, rehearsal_message

register = template.Library()

# 物件種類 → (訊息產生器, 按鈕文字)。按鈕寫明複製的是什麼（2026-12-06 回饋：只寫「複製 LINE 訊息」看不出內容）
_BUILDERS = {
    Announcement: (announcement_message, '複製公告到 LINE'),
    PerformanceEvent: (event_message, '複製演出資訊到 LINE'),
    Rehearsal: (rehearsal_message, '複製排練資訊到 LINE'),
}


@register.inclusion_tag('notifications/_copy_line_button.html', takes_context=True)
def copy_line_button(context, obj):
    build, label = _BUILDERS[type(obj)]
    return {
        'text': build(obj, request=context.get('request')),
        'label': label,
        'uid': f'line-msg-{type(obj).__name__.lower()}-{obj.pk}',
    }
