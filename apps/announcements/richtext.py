"""公告內容的格式化文字（rich text）處理。

編輯頁用 Quill 編輯器（static/vendor/quill-2.0.3/，自帶一份、不走 CDN），
送出的是 Quill 的 HTML。HTML 一律在「存檔」與「顯示」兩處都經過白名單過濾，
只留下編輯器工具列做得出來的格式，其餘（<script>、onerror=、javascript: 連結、
從 Word 貼上的雜亂樣式……）全部拿掉。

舊公告是純文字（不以 `<` 開頭），顯示時跳脫後一行轉成一個段落，不會被當成 HTML。
"""
import re
from html.parser import HTMLParser

import nh3
from django.utils.html import escape
from django.utils.safestring import mark_safe

ALLOWED_TAGS = {'p', 'br', 'strong', 'em', 'u', 's', 'span', 'ol', 'ul', 'li', 'a'}
# 字級 class 與顏色 style 會掛在「最外層的行內標籤」上：只有顏色時是 <span>，
# 同時有底線／粗體時 Quill 直接寫成 <u class="ql-size-large" style="color: …">，所以行內標籤都要放行
_INLINE_ATTRS = {'class', 'style'}
ALLOWED_ATTRIBUTES = {
    'p': {'class'},
    'li': {'class', 'data-list'},
    'span': _INLINE_ATTRS,
    'strong': _INLINE_ATTRS,
    'em': _INLINE_ATTRS,
    'u': _INLINE_ATTRS,
    's': _INLINE_ATTRS,
    'a': {'href'} | _INLINE_ATTRS,
}

# 只放行工具列做得出來的 class：字級、對齊、縮排，以及 Quill 清單符號的佔位 span
_ALLOWED_CLASS = re.compile(
    r'^ql-(?:size-(?:small|large|huge)|align-(?:center|right|justify)|indent-[1-8]|ui)$'
)
_ALLOWED_DATA_LIST = {'bullet', 'ordered'}
# 只放行文字顏色與底色，值只接受 #hex 或 rgb()/rgba()
_STYLE_DECL = re.compile(
    r'^\s*(color|background-color)\s*:\s*'
    r'(#[0-9a-fA-F]{3,8}|rgba?\(\s*[\d.\s,%]+\))\s*$'
)


def _attribute_filter(tag, attr, value):
    if attr == 'class':
        kept = [c for c in value.split() if _ALLOWED_CLASS.match(c)]
        return ' '.join(kept) or None
    if attr == 'style':
        kept = []
        for decl in value.split(';'):
            m = _STYLE_DECL.match(decl)
            if m:
                kept.append(f'{m.group(1)}: {m.group(2).strip()}')
        return '; '.join(kept) or None
    if attr == 'data-list':
        return value if value in _ALLOWED_DATA_LIST else None
    return value


def sanitize_html(raw):
    """把編輯器送來的 HTML 過濾成只剩白名單格式。"""
    return nh3.clean(
        raw or '',
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        attribute_filter=_attribute_filter,
        url_schemes={'http', 'https', 'mailto'},
        link_rel='noopener noreferrer',
        strip_comments=True,
    )


def is_rich(content):
    """新格式（HTML）以 `<` 開頭；舊公告是純文字。"""
    return (content or '').lstrip().startswith('<')


def clean_content(raw):
    """存檔前的處理：HTML 過濾白名單；純文字（瀏覽器沒跑 JS 時）原樣保留，顯示時再跳脫。"""
    raw = (raw or '').strip()
    return sanitize_html(raw).strip() if is_rich(raw) else raw


def plain_text(html):
    """取出 HTML 的純文字，用來判斷「內容是不是空的」（Quill 空白時會送 <p><br></p>）。"""
    text = nh3.clean(html or '', tags=set())
    return text.replace('&nbsp;', ' ').strip()


def render_content(content):
    """給模板用：新格式過濾後輸出 HTML，舊純文字跳脫後換行轉段落。"""
    if is_rich(content):
        return mark_safe(sanitize_html(content))
    # 舊純文字：比照 Quill 的寫法，一行一個 <p>、空行是 <p><br></p>，
    # 這樣顯示時的空行間距與在編輯器裡打開時一致
    lines = (content or '').replace('\r\n', '\n').split('\n')
    return mark_safe(''.join(f'<p>{escape(line) or "<br>"}</p>' for line in lines))


# ---- 轉成貼到 LINE 群組用的純文字（2026-12-05）----
# LINE 訊息只有純文字：粗體、顏色、字級都會消失，但「換行、空行、清單、縮排」要留住，
# 否則貼到群組會擠成一坨。對應規則：
#   <p>               一段一行；Quill 的空行 <p><br></p> 變成空行
#   ql-indent-N       行首補 N 個全形空白（LINE 會吃掉行首的半形空白，全形不會）
#   清單 <li>         項目符號「•」、編號清單「1.」；縮排層級各自編號，回到上層時下層重新算
#   <a href>          文字後面附網址（文字本身就是網址時不重複）
_INDENT = '　'


class _LineTextParser(HTMLParser):
    """逐段收集文字：每個 <p>／<li> 結束時輸出成一行（段內的 <br> 拆成多行，接續行對齊縮排）。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines = []
        self.buf = None        # 目前段落的文字片段；None＝不在段落裡
        self.prefix = ''       # 目前段落的行首（縮排＋清單符號）
        self.lists = []        # 巢狀的 <ol>／<ul>
        self.counters = {}     # 縮排層級 → 編號清單目前號碼
        self.href = None
        self.link_text = []
        self.in_ql_ui = 0      # Quill 清單符號的佔位 <span class="ql-ui">，不收文字

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('ol', 'ul'):
            self.lists.append(tag)
            self.counters = {}
        elif tag in ('p', 'li'):
            level = _indent_level(attrs)
            self.buf = []
            self.prefix = _INDENT * level + (self._list_mark(attrs, level) if tag == 'li' else '')
        elif tag == 'br' and self.buf is not None:
            self.buf.append('\n')
        elif tag == 'span' and 'ql-ui' in (attrs.get('class') or ''):
            self.in_ql_ui += 1
        elif tag == 'a':
            self.href = attrs.get('href')
            self.link_text = []

    def handle_endtag(self, tag):
        if tag in ('ol', 'ul') and self.lists:
            self.lists.pop()
        elif tag in ('p', 'li') and self.buf is not None:
            self._flush()
        elif tag == 'span' and self.in_ql_ui:
            self.in_ql_ui -= 1
        elif tag == 'a' and self.href is not None:
            text = ''.join(self.link_text).strip()
            if self.buf is not None and self.href not in (text, f'mailto:{text}'):
                self.buf.append(f'（{self.href}）')
            self.href = None

    def handle_data(self, data):
        if self.in_ql_ui:
            return
        if self.href is not None:
            self.link_text.append(data)
        if self.buf is not None:
            self.buf.append(data)

    def _list_mark(self, attrs, level):
        """清單符號：編號清單各縮排層級各自編號，回到上層時下層重新算。"""
        for deeper in [k for k in self.counters if k > level]:
            del self.counters[deeper]
        kind = attrs.get('data-list') or ('ordered' if self.lists[-1:] == ['ol'] else 'bullet')
        if kind != 'ordered':
            self.counters.pop(level, None)
            return '• '
        self.counters[level] = self.counters.get(level, 0) + 1
        return f'{self.counters[level]}. '

    def _flush(self):
        parts = ''.join(self.buf).replace('\xa0', ' ').split('\n')
        continuation = _INDENT * len(self.prefix)
        for i, part in enumerate(parts):
            part = part.rstrip()
            if i == 0:
                self.lines.append(self.prefix + part if part else '')
            elif part:
                self.lines.append(continuation + part)
            else:
                self.lines.append('')
        self.buf = None
        self.prefix = ''


def _indent_level(attrs):
    m = re.search(r'ql-indent-(\d)', attrs.get('class') or '')
    return int(m.group(1)) if m else 0


def line_text(content):
    """公告內容 → 貼到 LINE 用的純文字（見上方規則）。舊公告本來就是純文字，原樣回傳。"""
    if not is_rich(content):
        return (content or '').replace('\r\n', '\n').strip()
    parser = _LineTextParser()
    parser.feed(sanitize_html(content))
    parser.close()
    text = '\n'.join(parser.lines)
    return re.sub(r'\n{3,}', '\n\n', text).strip('\n')
