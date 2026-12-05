import base64
import hashlib
import hmac
import json
import logging
import os

from django.http import HttpResponse, HttpResponseForbidden, HttpResponseNotFound
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)


@csrf_exempt  # LINE 伺服器不會帶 CSRF token，改用下方的簽章驗證確認來源
@require_POST
def line_webhook(request):
    """LINE webhook：只用來**取得群組 ID**（LINE 沒有介面可直接查）。

    Bot 被加進群組、或群組裡有人發言時，LINE 會把事件 POST 到這裡；
    我們只把事件類型與群組 ID 寫進 log（web.log），由幹部讀出後填進 .env 的
    `LINE_GROUP_ID_MEMBERS`／`LINE_GROUP_ID_OFFICERS`。不回覆、不存資料庫、不讀訊息內容。

    - 沒設 `LINE_CHANNEL_SECRET` → 404（功能關閉）
    - 簽章（`X-Line-Signature` = base64(HMAC-SHA256(channel secret, body))）不符 → 403
    - 其餘一律 200（LINE 後台「Verify」按鈕送的是空事件，也要回 200）
    """
    secret = os.environ.get('LINE_CHANNEL_SECRET', '')
    if not secret:
        return HttpResponseNotFound()

    body = request.body
    expected = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()
    if not hmac.compare_digest(expected, request.headers.get('X-Line-Signature', '')):
        logger.warning('LINE webhook: signature mismatch')
        return HttpResponseForbidden()

    try:
        events = json.loads(body.decode('utf-8')).get('events', [])
    except (ValueError, AttributeError):
        events = []
    for event in events:
        source = event.get('source') or {}
        if source.get('type') == 'group':
            logger.info('LINE webhook: %s from groupId=%s', event.get('type'), source.get('groupId'))
    return HttpResponse('OK')
