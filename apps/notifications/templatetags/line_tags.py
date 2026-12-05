"""「複製 LINE 訊息」按鈕：{% load line_tags %}{% copy_line_button 物件 %}

依物件種類（公告／演出活動／排練）取 messages.py 的訊息文字，和自動推播的內容一致。
按鈕與預覽的樣子在 notifications/_copy_line_button.html，複製動作在 static/js/copy-text.js。
"""
from django import template

from apps.announcements.models import Announcement
from apps.events.models import PerformanceEvent, Rehearsal

from ..messages import announcement_message, event_message, rehearsal_message

register = template.Library()

_BUILDERS = {
    Announcement: announcement_message,
    PerformanceEvent: event_message,
    Rehearsal: rehearsal_message,
}


@register.inclusion_tag('notifications/_copy_line_button.html', takes_context=True)
def copy_line_button(context, obj):
    text = _BUILDERS[type(obj)](obj, request=context.get('request'))
    return {'text': text, 'uid': f'line-msg-{type(obj).__name__.lower()}-{obj.pk}'}
