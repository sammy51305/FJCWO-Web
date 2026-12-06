"""「複製…訊息」＋「預覽」按鈕：{% load line_tags %}{% copy_line_button 物件 %}

依物件種類（公告／演出活動／排練）取 messages.py 的訊息文字，和自動推播的內容一致。
按鈕在 notifications/_copy_line_button.html，共用預覽小視窗在 _copy_line_modal.html（base.html 對幹部載入），
複製、懸停說明與預覽的行為在 static/js/copy-text.js。
"""
from django import template

from apps.announcements.models import Announcement
from apps.events.models import ExtraPractice, PerformanceEvent, Rehearsal

from ..messages import announcement_message, event_message, extra_practice_message, rehearsal_message

register = template.Library()

# 物件種類 → (訊息產生器, 按鈕文字, 懸停說明)。按鈕寫明複製的是什麼，說明講清楚內容與「已排成 LINE 格式」
# （2026-12-06 回饋：只寫「複製 LINE 訊息」看不出複製的是什麼，排練頁尤其看不懂）
_LINE_FORMAT = '已排成 LINE 訊息格式，按下後直接貼到群組'
_BUILDERS = {
    Announcement: (announcement_message, '複製公告訊息', _LINE_FORMAT),
    PerformanceEvent: (event_message, '複製演出訊息', f'演出名稱、類型、日期、場地的通知，{_LINE_FORMAT}'),
    Rehearsal: (rehearsal_message, '複製排練通知', f'這次排練的日期、地點通知，{_LINE_FORMAT}'),
    ExtraPractice: (extra_practice_message, '複製加練調查',
                    f'團練後加練的時段、場地費與回覆連結，{_LINE_FORMAT}'),
}


@register.inclusion_tag('notifications/_copy_line_button.html', takes_context=True)
def copy_line_button(context, obj):
    build, label, hint = _BUILDERS[type(obj)]
    return {
        'text': build(obj, request=context.get('request')),
        'label': label,
        'hint': hint,
        'uid': f'line-msg-{type(obj).__name__.lower()}-{obj.pk}',
    }
