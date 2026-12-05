import base64
import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch

from django.test import TestCase
from django.urls import reverse

from apps.notifications.utils import MEMBERS, OFFICERS, line_group_id, push_line_message


class PushLineMessageTest(TestCase):

    @patch.dict('os.environ', {
        'LINE_CHANNEL_ACCESS_TOKEN': 'test-token',
        'LINE_GROUP_ID': 'test-group',
    })
    @patch('apps.notifications.utils.urllib.request.urlopen')
    def test_sends_request_when_credentials_set(self, mock_urlopen):
        mock_urlopen.return_value.__enter__ = lambda s: s
        mock_urlopen.return_value.__exit__ = MagicMock(return_value=False)
        push_line_message('測試訊息')
        mock_urlopen.assert_called_once()

    @patch.dict('os.environ', {
        'LINE_CHANNEL_ACCESS_TOKEN': '',
        'LINE_GROUP_ID': 'test-group',
    })
    @patch('apps.notifications.utils.urllib.request.urlopen')
    def test_skips_when_token_missing(self, mock_urlopen):
        push_line_message('測試訊息')
        mock_urlopen.assert_not_called()

    @patch.dict('os.environ', {
        'LINE_CHANNEL_ACCESS_TOKEN': 'test-token',
        'LINE_GROUP_ID': '',
    })
    @patch('apps.notifications.utils.urllib.request.urlopen')
    def test_skips_when_group_id_missing(self, mock_urlopen):
        push_line_message('測試訊息')
        mock_urlopen.assert_not_called()

    @patch.dict('os.environ', {
        'LINE_CHANNEL_ACCESS_TOKEN': 'test-token',
        'LINE_GROUP_ID': 'test-group',
    })
    @patch('apps.notifications.utils.urllib.request.urlopen', side_effect=Exception('timeout'))
    def test_silent_fail_on_error(self, mock_urlopen):
        push_line_message('測試訊息')


class LineGroupRoutingTest(TestCase):
    """分群推播：團員群／幹部群各自的 ID，團員群可沿用舊設定，幹部群沒設就不推"""

    def _sent_to(self, mock_urlopen):
        request = mock_urlopen.call_args[0][0]
        return json.loads(request.data.decode('utf-8'))['to']

    @patch.dict('os.environ', {'LINE_GROUP_ID': 'old', 'LINE_GROUP_ID_MEMBERS': '', 'LINE_GROUP_ID_OFFICERS': ''})
    def test_members_falls_back_to_old_setting(self):
        """只有舊的 LINE_GROUP_ID 時，團員群用它；幹部群沒設就是空的（不退回團員群）"""
        self.assertEqual(line_group_id(MEMBERS), 'old')
        self.assertEqual(line_group_id(OFFICERS), '')

    @patch.dict('os.environ', {'LINE_GROUP_ID': 'old', 'LINE_GROUP_ID_MEMBERS': 'mem', 'LINE_GROUP_ID_OFFICERS': 'off'})
    def test_new_settings_take_priority(self):
        """新設定優先於舊的 LINE_GROUP_ID"""
        self.assertEqual(line_group_id(MEMBERS), 'mem')
        self.assertEqual(line_group_id(OFFICERS), 'off')

    @patch.dict('os.environ', {
        'LINE_CHANNEL_ACCESS_TOKEN': 'tok', 'LINE_GROUP_ID_MEMBERS': 'mem', 'LINE_GROUP_ID_OFFICERS': 'off',
    })
    @patch('apps.notifications.utils.urllib.request.urlopen')
    def test_push_goes_to_audience_group(self, mock_urlopen):
        """推播送到指定對象的群組；沒指定就是團員群"""
        push_line_message('給幹部', audience=OFFICERS)
        self.assertEqual(self._sent_to(mock_urlopen), 'off')
        push_line_message('給團員')
        self.assertEqual(self._sent_to(mock_urlopen), 'mem')

    @patch.dict('os.environ', {
        'LINE_CHANNEL_ACCESS_TOKEN': 'tok', 'LINE_GROUP_ID': 'old', 'LINE_GROUP_ID_MEMBERS': '',
        'LINE_GROUP_ID_OFFICERS': '',
    })
    @patch('apps.notifications.utils.urllib.request.urlopen')
    def test_officer_push_skipped_without_officer_group(self, mock_urlopen):
        """幹部群沒設定時，幹部限定的推播直接跳過，不會送到團員群"""
        push_line_message('給幹部', audience=OFFICERS)
        mock_urlopen.assert_not_called()


class AnnouncementLineRoutingTest(TestCase):
    """發布公告時依可見範圍推播：幹部限定 → 幹部群，公開／團員限定 → 團員群"""

    def setUp(self):
        from apps.accounts.models import User
        from apps.announcements.models import Announcement

        self.Announcement = Announcement
        self.officer = User.objects.create_user(
            username='line_officer', email='line_officer@test.local', password='x',
            name='推播幹部', role=User.Role.OFFICER)
        self.client.force_login(self.officer)

    def _publish(self, visibility):
        a = self.Announcement.objects.create(
            title=f'公告{visibility}', content='內容', visibility=visibility, created_by=self.officer)
        with patch('apps.announcements.views.push_line_message') as push:
            self.client.post(reverse('announcements:announcement_publish', args=[a.pk]))
        return push

    def test_officer_only_goes_to_officer_group(self):
        """幹部限定公告送幹部群"""
        push = self._publish(self.Announcement.Visibility.OFFICER_ONLY)
        push.assert_called_once()
        self.assertEqual(push.call_args.kwargs['audience'], OFFICERS)

    def test_member_only_and_public_go_to_member_group(self):
        """團員限定與公開公告送團員群"""
        for visibility in (self.Announcement.Visibility.MEMBER_ONLY, self.Announcement.Visibility.PUBLIC):
            push = self._publish(visibility)
            push.assert_called_once()
            self.assertEqual(push.call_args.kwargs['audience'], MEMBERS)


class LineWebhookTest(TestCase):
    """LINE webhook：驗簽章後把群組 ID 記進 log（取得群組 ID 用），不回覆、不存資料"""

    SECRET = 'test-channel-secret'

    def setUp(self):
        self.url = reverse('notifications:line_webhook')

    def _post(self, payload, signature=None):
        body = json.dumps(payload).encode('utf-8')
        if signature is None:
            signature = base64.b64encode(
                hmac.new(self.SECRET.encode(), body, hashlib.sha256).digest()).decode()
        return self.client.post(self.url, data=body, content_type='application/json',
                                HTTP_X_LINE_SIGNATURE=signature)

    @patch.dict('os.environ', {'LINE_CHANNEL_SECRET': SECRET})
    def test_logs_group_id_with_valid_signature(self):
        """簽章正確：群組事件的 groupId 寫進 log；個人 ID 不記"""
        payload = {'events': [
            {'type': 'join', 'source': {'type': 'group', 'groupId': 'Cgroup123'}},
            {'type': 'message', 'source': {'type': 'user', 'userId': 'Uperson'}},
        ]}
        with self.assertLogs('apps.notifications.views', level='INFO') as logs:
            r = self._post(payload)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(any('groupId=Cgroup123' in line for line in logs.output))
        self.assertFalse(any('Uperson' in line for line in logs.output))

    @patch.dict('os.environ', {'LINE_CHANNEL_SECRET': SECRET})
    def test_rejects_bad_signature(self):
        """簽章不符回 403"""
        r = self._post({'events': []}, signature='forged')
        self.assertEqual(r.status_code, 403)

    @patch.dict('os.environ', {'LINE_CHANNEL_SECRET': SECRET})
    def test_verify_button_empty_events_ok(self):
        """LINE 後台的「Verify」送空事件，要回 200"""
        self.assertEqual(self._post({'destination': 'x', 'events': []}).status_code, 200)

    @patch.dict('os.environ', {'LINE_CHANNEL_SECRET': ''})
    def test_disabled_without_secret(self):
        """沒設 LINE_CHANNEL_SECRET 時功能關閉，回 404"""
        self.assertEqual(self._post({'events': []}, signature='x').status_code, 404)

    @patch.dict('os.environ', {'LINE_CHANNEL_SECRET': SECRET})
    def test_get_not_allowed(self):
        """只收 POST"""
        self.assertEqual(self.client.get(self.url).status_code, 405)


class LineUsageTest(TestCase):
    """LINE 本月用量：剩餘則數 ÷ 群組人數＝還能推幾次；沒 token 或查詢失敗回 None；公告管理頁顯示"""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)

    @staticmethod
    def _fake_api(path, token):
        return {
            '/message/quota': {'type': 'limited', 'value': 200},
            '/message/quota/consumption': {'totalUsage': 20},
            '/group/mem/members/count': {'count': 45},
        }[path]

    @patch.dict('os.environ', {'LINE_CHANNEL_ACCESS_TOKEN': 'tok', 'LINE_GROUP_ID_MEMBERS': 'mem',
                               'LINE_GROUP_ID_OFFICERS': '', 'LINE_GROUP_ID': ''})
    def test_remaining_and_pushes_left(self):
        """200 則用了 20、團員群 45 人 → 剩 180、約還能推 4 次；幹部群未設定"""
        from apps.notifications.utils import line_usage

        with patch('apps.notifications.utils._line_get', side_effect=self._fake_api) as api:
            usage = line_usage()
            line_usage()  # 第二次走快取
        self.assertEqual(api.call_count, 3)
        self.assertEqual((usage['limit'], usage['used'], usage['remaining']), (200, 20, 180))
        self.assertEqual(usage['groups'][0], {'label': '團員群', 'members': 45, 'pushes_left': 4})
        self.assertIsNone(usage['groups'][1]['members'])

    @patch.dict('os.environ', {'LINE_CHANNEL_ACCESS_TOKEN': ''})
    def test_none_without_token(self):
        """沒設 token 不查、回 None"""
        from apps.notifications.utils import line_usage

        with patch('apps.notifications.utils._line_get') as api:
            self.assertIsNone(line_usage())
        api.assert_not_called()

    @patch.dict('os.environ', {'LINE_CHANNEL_ACCESS_TOKEN': 'tok'})
    def test_none_on_api_error(self):
        """LINE 查詢失敗回 None，不丟例外"""
        from apps.notifications.utils import line_usage

        with patch('apps.notifications.utils._line_get', side_effect=Exception('timeout')):
            self.assertIsNone(line_usage())

    @patch.dict('os.environ', {'LINE_CHANNEL_ACCESS_TOKEN': 'tok', 'LINE_GROUP_ID_MEMBERS': 'mem',
                               'LINE_GROUP_ID_OFFICERS': '', 'LINE_GROUP_ID': ''})
    def test_manage_page_shows_usage(self):
        """公告管理頁顯示用量與還能推幾次"""
        from apps.accounts.models import User

        officer = User.objects.create_user(
            username='usage_officer', email='usage_officer@test.local', password='x',
            name='用量幹部', role=User.Role.OFFICER)
        self.client.force_login(officer)
        with patch('apps.notifications.utils._line_get', side_effect=self._fake_api):
            r = self.client.get(reverse('announcements:announcement_manage'))
        self.assertContains(r, 'LINE 本月訊息用量')
        self.assertContains(r, '約還能推 4 次')
