import base64
import json
import time
import urllib.parse
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import InstrumentFamily, InstrumentType, User

# 2026-08-29（#13-1）起，個人資料表單的必填欄位變成七個。測試不重複列這七個欄位，
# 統一由這裡產生，日後必填規則再變只要改這一處。
def profile_post(**overrides):
    """回傳一份通過驗證的個人資料 POST payload，需要改哪格就傳哪格。"""
    data = {
        'name': '測試人員',
        'email': 'profile@test.local',
        'birth_date': '2000-01-15',
        'address': '新北市新莊區中正路 510 號',
        'phone': '0912345678',
        'line_id': 'test_line_id',
        'national_id': 'A123456789',
    }
    data.update(overrides)
    return data



class LoginThrottleTest(TestCase):
    """登入失敗次數限制：同一帳號連續失敗 5 次鎖 15 分鐘，網站登入頁與 /admin/ 都適用"""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()   # 計數存在記憶體快取，測試之間不能互相影響
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(
            username='throttled', email='throttled@test.local',
            password='testpass123', name='被鎖團員', role=User.Role.MEMBER,
        )
        self.login_url = reverse('accounts:login')

    def _fail(self, times, username='throttled'):
        for _ in range(times):
            self.client.post(self.login_url, {'username': username, 'password': 'wrong'})

    def _login(self, password='testpass123', username='throttled'):
        return self.client.post(self.login_url, {'username': username, 'password': password})

    def test_four_failures_still_allow_login(self):
        """失敗 4 次還沒到上限，密碼對仍可登入"""
        self._fail(4)
        r = self._login()
        self.assertRedirects(r, '/', fetch_redirect_response=False)

    def test_five_failures_lock_even_correct_password(self):
        """失敗 5 次後鎖住：密碼正確也登不進去，並顯示「次數過多」而非「帳號或密碼錯誤」"""
        self._fail(5)
        r = self._login()
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '登入失敗次數過多')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_success_resets_counter(self):
        """登入成功就歸零：之後再失敗 4 次仍可登入"""
        self._fail(4)
        self._login()
        self.client.logout()
        self._fail(4)
        r = self._login()
        self.assertRedirects(r, '/', fetch_redirect_response=False)

    def test_username_case_and_spaces_count_as_same_account(self):
        """帳號大小寫、前後空白不同仍算同一個帳號，不能換個寫法繞過"""
        self._fail(3, username='Throttled')
        self._fail(2, username=' THROTTLED ')
        r = self._login()
        self.assertContains(r, '登入失敗次數過多')

    def test_lock_is_per_account(self):
        """鎖的是被猜的那個帳號，其他人不受影響（正式站所有人 IP 都是 127.0.0.1，不能以 IP 鎖）"""
        User.objects.create_user(
            username='other', email='other@test.local',
            password='testpass123', name='其他團員', role=User.Role.MEMBER,
        )
        self._fail(5)
        r = self._login(username='other')
        self.assertRedirects(r, '/', fetch_redirect_response=False)

    def test_lock_expires(self):
        """鎖定時間到了就自動解鎖"""
        from django.core.cache import cache
        self._fail(5)
        cache.clear()   # 模擬 15 分鐘到期（快取項目過期）
        r = self._login()
        self.assertRedirects(r, '/', fetch_redirect_response=False)

    def test_admin_login_is_throttled_too(self):
        """/admin/ 登入同樣計數與鎖定：管理員帳號是最高權限，更不能被無限猜"""
        User.objects.create_superuser(
            username='boss', email='boss@test.local', password='testpass123', name='管理員',
        )
        admin_login = reverse('admin:login')
        for _ in range(5):
            self.client.post(admin_login, {'username': 'boss', 'password': 'wrong'})
        self.client.post(admin_login, {'username': 'boss', 'password': 'testpass123'})
        self.assertNotIn('_auth_user_id', self.client.session)


class LoginLogoutTest(TestCase):
    """登入 / 登出"""

    def setUp(self):
        self.user = User.objects.create_user(
            username='testuser',
            email='test@test.local',
            password='testpass123',
            name='測試團員',
            role=User.Role.MEMBER,
        )
        self.login_url = reverse('accounts:login')
        self.logout_url = reverse('accounts:logout')

    # ── T01 登入頁面 ─────────────────────────────────────────

    def test_login_page_accessible(self):
        """登入頁 200"""
        r = self.client.get(self.login_url)
        self.assertEqual(r.status_code, 200)

    def test_login_page_shows_form(self):
        """登入頁含表單欄位"""
        r = self.client.get(self.login_url)
        self.assertContains(r, 'name="username"')
        self.assertContains(r, 'name="password"')

    def test_already_authenticated_redirects(self):
        """已登入時再訪登入頁應導向首頁"""
        self.client.force_login(self.user)
        r = self.client.get(self.login_url)
        self.assertRedirects(r, '/', fetch_redirect_response=False)

    # ── T02 登入流程 ─────────────────────────────────────────

    def test_valid_login_redirects(self):
        """正確帳密登入後導向首頁"""
        r = self.client.post(self.login_url, {
            'username': 'testuser',
            'password': 'testpass123',
        })
        self.assertRedirects(r, '/', fetch_redirect_response=False)

    def test_valid_login_with_next(self):
        """登入後導向 next 參數指定頁面"""
        r = self.client.post(
            f'{self.login_url}?next=/events/',
            {'username': 'testuser', 'password': 'testpass123'},
        )
        self.assertRedirects(r, '/events/', fetch_redirect_response=False)

    def test_invalid_login_shows_error(self):
        """錯誤密碼停留在登入頁，並顯示錯誤訊息（原本模板沒印 non_field_errors，打錯密碼畫面毫無提示）"""
        r = self.client.post(self.login_url, {
            'username': 'testuser',
            'password': 'wrongpassword',
        })
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'alert-danger')

    def test_invalid_login_no_session(self):
        """錯誤密碼不建立登入 session"""
        self.client.post(self.login_url, {
            'username': 'testuser',
            'password': 'wrongpassword',
        })
        self.assertNotIn('_auth_user_id', self.client.session)

    # ── T03 登出 ─────────────────────────────────────────────

    def test_logout_redirects_to_home(self):
        """登出後導向首頁"""
        self.client.force_login(self.user)
        r = self.client.post(self.logout_url)
        self.assertRedirects(r, '/', fetch_redirect_response=False)

    def test_logout_clears_session(self):
        """登出後 session 清除"""
        self.client.force_login(self.user)
        self.client.post(self.logout_url)
        self.assertNotIn('_auth_user_id', self.client.session)


class SessionTimeoutTest(TestCase):
    """登入閒置逾時：期限 8 小時，且每次請求都往後延（滑動視窗）"""

    def setUp(self):
        self.user = User.objects.create_user(
            username='timeout_user', email='timeout@test.local',
            password='testpass123', name='逾時測試', role=User.Role.MEMBER,
        )

    def test_session_age_is_eight_hours(self):
        """設定值為 8 小時，且開啟每次請求續期"""
        from django.conf import settings
        self.assertEqual(settings.SESSION_COOKIE_AGE, 8 * 60 * 60)
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)

    def test_login_cookie_expires_in_eight_hours(self):
        """登入後發出的 session cookie 效期是 8 小時"""
        self.client.post(reverse('accounts:login'), {
            'username': 'timeout_user', 'password': 'testpass123',
        })
        self.assertEqual(self.client.cookies['sessionid']['max-age'], 8 * 60 * 60)

    def test_activity_extends_session(self):
        """有操作就延長：把 session 期限改成快到期，再發一次請求應被推回約 8 小時後"""
        from django.contrib.sessions.models import Session
        self.client.force_login(self.user)
        key = self.client.session.session_key
        Session.objects.filter(session_key=key).update(
            expire_date=timezone.now() + timezone.timedelta(minutes=5)
        )
        self.client.get(reverse('accounts:profile'))
        remaining = Session.objects.get(session_key=key).expire_date - timezone.now()
        self.assertGreater(remaining.total_seconds(), 7 * 60 * 60)

    def test_expired_session_requires_login(self):
        """閒置超過期限：session 過期後被導向登入頁"""
        from django.contrib.sessions.models import Session
        self.client.force_login(self.user)
        key = self.client.session.session_key
        Session.objects.filter(session_key=key).update(
            expire_date=timezone.now() - timezone.timedelta(minutes=1)
        )
        r = self.client.get(reverse('accounts:profile'))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse('accounts:login'), r['Location'])


class ProfileTest(TestCase):
    """個人資料頁面"""

    def setUp(self):
        self.user = User.objects.create_user(
            username='profileuser',
            email='profile@test.local',
            password='testpass123',
            name='資料測試',
            role=User.Role.MEMBER,
        )
        self.url = reverse('accounts:profile')

    # ── T04 個人資料存取控制 ─────────────────────────────────

    def test_unauthenticated_redirects(self):
        """未登入應導向登入頁"""
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_authenticated_can_view(self):
        """登入後可看到個人資料頁"""
        self.client.force_login(self.user)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)

    def test_profile_shows_current_name(self):
        """頁面顯示現有姓名"""
        self.client.force_login(self.user)
        r = self.client.get(self.url)
        self.assertContains(r, '資料測試')

    # ── T05 個人資料儲存 ─────────────────────────────────────

    def test_valid_profile_update(self):
        """POST 正確資料後儲存並導向個人資料頁"""
        self.client.force_login(self.user)
        r = self.client.post(self.url, profile_post(
            name='新姓名', email='new@test.local', grad_year=2022,
        ))
        self.assertRedirects(r, self.url, fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, '新姓名')
        self.assertEqual(self.user.phone, '0912345678')


class MemberDirectoryTest(TestCase):
    """團員通訊錄"""

    def setUp(self):
        self.family = InstrumentFamily.objects.create(
            name='長笛族', category=InstrumentFamily.Category.WOODWIND
        )
        self.instrument = InstrumentType.objects.create(
            name='長笛', family=self.family
        )
        self.member = User.objects.create_user(
            username='dir_member',
            email='dirmember@test.local',
            password='testpass123',
            name='通訊錄團員',
            role=User.Role.MEMBER,
            phone='0911111111',
            instrument=self.family,
        )
        self.officer = User.objects.create_user(
            username='dir_officer',
            email='dirofficer@test.local',
            password='testpass123',
            name='負責審核的幹部',
            role=User.Role.OFFICER,
        )
        # 搜尋「應被排除」的斷言不能用登入者（self.officer）自己的名字，
        # 因為導覽列一定會顯示登入者本人姓名（見 base.html），跟篩選結果無關，另建一個第三方團員來驗證
        self.unrelated_member = User.objects.create_user(
            username='dir_unrelated',
            email='dir_unrelated@test.local',
            password='testpass123',
            name='不相關的團員',
            role=User.Role.MEMBER,
        )
        self.url = reverse('accounts:member_directory')

    # ── T06 通訊錄存取控制 ───────────────────────────────────

    def test_unauthenticated_redirects(self):
        """未登入應導向登入頁"""
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_member_can_view_directory(self):
        """一般 member 可進入通訊錄"""
        self.client.force_login(self.member)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)

    # ── T07 通訊錄資料可見性 ─────────────────────────────────

    def test_member_sees_names(self):
        """所有登入者皆可看到姓名"""
        self.client.force_login(self.member)
        r = self.client.get(self.url)
        self.assertContains(r, '通訊錄團員')

    def test_member_cannot_see_phone(self):
        """一般 member 看不到電話"""
        self.client.force_login(self.member)
        r = self.client.get(self.url)
        self.assertNotContains(r, '0911111111')

    def test_officer_can_see_phone(self):
        """幹部可看到電話"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, '0911111111')

    def test_officer_can_see_email(self):
        """幹部可看到 email"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, 'dirmember@test.local')

    def test_admin_excluded_from_directory(self):
        """管理員帳號不出現在通訊錄"""
        admin = User.objects.create_user(
            username='dir_admin',
            email='diradmin@test.local',
            password='testpass123',
            name='管理員本人',
            role=User.Role.ADMIN,
        )
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertNotContains(r, '管理員本人')

    # ── 搜尋／篩選 ──────────────────────────────────────

    def test_search_by_name(self):
        """依姓名搜尋"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url, {'q': '通訊錄團員'})
        self.assertContains(r, '通訊錄團員')
        self.assertNotContains(r, '不相關的團員')

    def test_default_hides_inactive_members(self):
        """預設（無篩選）只顯示在團團員，不顯示已退團的人"""
        inactive = User.objects.create_user(
            username='dir_inactive', email='dir_inactive@test.local',
            password='x', name='已退團的人', role=User.Role.MEMBER, is_active=False,
        )
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertNotContains(r, '已退團的人')

    def test_status_inactive_filter_shows_only_retired(self):
        """status=inactive 只顯示已退團的人"""
        User.objects.create_user(
            username='dir_inactive2', email='dir_inactive2@test.local',
            password='x', name='已退團的人2', role=User.Role.MEMBER, is_active=False,
        )
        self.client.force_login(self.officer)
        r = self.client.get(self.url, {'status': 'inactive'})
        self.assertContains(r, '已退團的人2')
        self.assertNotContains(r, '通訊錄團員')

    def test_member_cannot_use_status_filter(self):
        """一般團員無法用 status 參數看到已退團的人（權限只給幹部）"""
        User.objects.create_user(
            username='dir_inactive3', email='dir_inactive3@test.local',
            password='x', name='已退團的人3', role=User.Role.MEMBER, is_active=False,
        )
        self.client.force_login(self.member)
        r = self.client.get(self.url, {'status': 'inactive'})
        self.assertNotContains(r, '已退團的人3')


class MemberEditTest(TestCase):
    """幹部編輯團員資料"""

    def setUp(self):
        self.family = InstrumentFamily.objects.create(
            name='豎笛族', category=InstrumentFamily.Category.WOODWIND
        )
        self.other_family = InstrumentFamily.objects.create(
            name='薩克斯風族', category=InstrumentFamily.Category.WOODWIND
        )
        self.officer = User.objects.create_user(
            username='edit_m_officer', password='x', name='編輯幹部',
            email='edit_m_officer@test.local', role=User.Role.OFFICER,
        )
        self.member = User.objects.create_user(
            username='edit_m_member', password='x', name='被編輯的人',
            email='edit_m_member@test.local', role=User.Role.MEMBER, instrument=self.family,
        )
        self.other_member = User.objects.create_user(
            username='edit_m_other', password='x', name='一般團員',
            email='edit_m_other@test.local', role=User.Role.MEMBER,
        )
        self.superuser = User.objects.create_superuser(
            username='edit_m_super', password='x', name='超級管理員', email='edit_m_super@test.local',
        )
        self.url = reverse('accounts:member_edit', args=[self.member.pk])

    def test_unauthenticated_redirects_to_login(self):
        """未登入應導向登入頁"""
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_member_redirects_with_error_message(self):
        """一般團員無法編輯他人資料"""
        self.client.force_login(self.other_member)
        r = self.client.get(self.url, follow=True)
        self.assertRedirects(r, reverse('accounts:member_directory'))
        self.assertContains(r, '權限不足')

    def test_officer_get_returns_200_with_prefilled_data(self):
        """幹部 GET 應正常顯示表單，且既有資料已預先帶入"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'value="被編輯的人"')

    def test_officer_post_updates_member(self):
        """幹部送出修改後的資料應成功更新"""
        self.client.force_login(self.officer)
        r = self.client.post(self.url, profile_post(
            name='改名後的人', email=self.member.email,
            role=User.Role.MEMBER, instrument=self.other_family.pk, grad_year=2024,
        ))
        self.assertRedirects(r, reverse('accounts:member_directory'))
        self.member.refresh_from_db()
        self.assertEqual(self.member.name, '改名後的人')
        self.assertEqual(self.member.instrument, self.other_family)

    def test_officer_can_promote_to_officer_role(self):
        """一般幹部可以把團員改成幹部角色"""
        self.client.force_login(self.officer)
        self.client.post(self.url, profile_post(
            name=self.member.name, email=self.member.email, role=User.Role.OFFICER,
        ))
        self.member.refresh_from_db()
        self.assertEqual(self.member.role, User.Role.OFFICER)

    def test_regular_officer_cannot_grant_admin_role(self):
        """一般幹部（非管理員）不能把角色設為管理員"""
        self.client.force_login(self.officer)
        self.client.post(self.url, profile_post(
            name=self.member.name, email=self.member.email, role=User.Role.ADMIN,
        ))
        self.member.refresh_from_db()
        self.assertEqual(self.member.role, User.Role.MEMBER)

    def test_superuser_can_grant_admin_role(self):
        """超級管理員可以把角色設為管理員"""
        self.client.force_login(self.superuser)
        self.client.post(self.url, profile_post(
            name=self.member.name, email=self.member.email, role=User.Role.ADMIN,
        ))
        self.member.refresh_from_db()
        self.assertEqual(self.member.role, User.Role.ADMIN)

    def test_invalid_pk_returns_404(self):
        """不存在的團員 pk 應回 404"""
        self.client.force_login(self.officer)
        r = self.client.get(reverse('accounts:member_edit', args=[99999]))
        self.assertEqual(r.status_code, 404)


class MemberStatusTest(TestCase):
    """團員退團／恢復在團狀態（軟刪除）"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='status_officer', password='x', name='狀態幹部',
            email='status_officer@test.local', role=User.Role.OFFICER,
        )
        self.member = User.objects.create_user(
            username='status_member', password='x', name='要退團的人',
            email='status_member@test.local', role=User.Role.MEMBER,
        )
        self.other_member = User.objects.create_user(
            username='status_other', password='x', name='一般團員',
            email='status_other@test.local', role=User.Role.MEMBER,
        )

    def test_officer_can_deactivate_member(self):
        """幹部可將團員標記為退團，is_active 變 False"""
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:member_deactivate', args=[self.member.pk]))
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_active)

    def test_deactivate_does_not_delete_record(self):
        """退團不會真的刪除資料"""
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:member_deactivate', args=[self.member.pk]))
        self.assertTrue(User.objects.filter(pk=self.member.pk).exists())

    def test_officer_cannot_deactivate_self(self):
        """幹部不能把自己標記為退團"""
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:member_deactivate', args=[self.officer.pk]))
        self.officer.refresh_from_db()
        self.assertTrue(self.officer.is_active)

    def test_member_cannot_deactivate_others(self):
        """一般團員無法將他人標記為退團"""
        self.client.force_login(self.other_member)
        self.client.post(reverse('accounts:member_deactivate', args=[self.member.pk]))
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_active)

    def test_officer_can_reactivate_member(self):
        """幹部可將已退團的團員恢復在團"""
        self.member.is_active = False
        self.member.save()
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:member_reactivate', args=[self.member.pk]))
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_active)


class MemberResetPasswordTest(TestCase):
    """幹部重設團員臨時密碼並重寄（團員沒收到帳密信／忘記密碼）"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='rp_officer', password='x', name='重設幹部',
            email='rp_officer@test.local', role=User.Role.OFFICER,
        )
        self.other_officer = User.objects.create_user(
            username='rp_officer2', password='x', name='另一位幹部',
            email='rp_officer2@test.local', role=User.Role.OFFICER,
        )
        self.admin = User.objects.create_user(
            username='rp_admin', password='x', name='重設管理員',
            email='rp_admin@test.local', role=User.Role.ADMIN,
        )
        self.member = User.objects.create_user(
            username='rp_member', password='oldpass123', name='沒收到信的人',
            email='rp_member@test.local', role=User.Role.MEMBER,
        )
        self.url = reverse('accounts:member_reset_password', args=[self.member.pk])

    def _reset(self, who, target=None):
        self.client.force_login(who)
        url = reverse('accounts:member_reset_password', args=[(target or self.member).pk])
        return self.client.post(url, follow=True)

    def _messages(self, r):
        return ' '.join(str(m) for m in r.context['messages'])

    def _shown_password(self, r):
        return self._messages(r).split('臨時密碼：')[1].split('。')[0]

    def test_officer_resets_member_password(self):
        """幹部重設後：舊密碼失效、強制改密碼、畫面顯示新臨時密碼並寄信"""
        r = self._reset(self.officer)
        self.member.refresh_from_db()
        self.assertFalse(self.member.check_password('oldpass123'))
        self.assertTrue(self.member.must_change_password)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['rp_member@test.local'])
        self.assertIn('重設', mail.outbox[0].subject)
        # 寄信成功也要在畫面顯示（信可能進垃圾信匣），且顯示的必須是帳號現在的密碼
        shown = self._shown_password(r)
        self.assertTrue(self.member.check_password(shown))
        self.assertIn(shown, mail.outbox[0].body)

    def test_reset_invalidates_existing_session(self):
        """重設後，對方原本的登入狀態立即失效"""
        victim = self.client_class()
        victim.force_login(self.member)
        self.assertEqual(victim.get(reverse('accounts:profile')).status_code, 200)
        self._reset(self.officer)
        r = victim.get(reverse('accounts:profile'))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse('accounts:login'), r['Location'])

    def test_member_without_email_shows_password_only(self):
        """沒有 Email：不寄信，但畫面仍顯示臨時密碼"""
        self.member.email = None
        self.member.save()
        r = self._reset(self.officer)
        self.assertEqual(len(mail.outbox), 0)
        self.assertIn('沒有 Email', self._messages(r))
        self.assertTrue(self.member.__class__.objects.get(pk=self.member.pk)
                        .check_password(self._shown_password(r)))

    def test_mail_failure_still_shows_password(self):
        """寄信失敗：密碼仍顯示在畫面，且密碼確實已重設"""
        with mock.patch('apps.accounts.utils.send_mail', side_effect=Exception('smtp down')):
            r = self._reset(self.officer)
        self.assertIn('寄信失敗', self._messages(r))
        self.member.refresh_from_db()
        self.assertTrue(self.member.must_change_password)
        self.assertTrue(self.member.check_password(self._shown_password(r)))

    def test_reset_then_login_forces_password_change(self):
        """用新臨時密碼可登入，且被導向設定新密碼頁"""
        r = self._reset(self.officer)
        c = self.client_class()
        self.assertTrue(c.login(username='rp_member', password=self._shown_password(r)))
        r = c.get(reverse('accounts:member_directory'))
        self.assertRedirects(r, reverse('accounts:change_password'), fetch_redirect_response=False)

    def test_get_does_not_reset(self):
        """GET 不會重設密碼"""
        self.client.force_login(self.officer)
        self.client.get(self.url)
        self.member.refresh_from_db()
        self.assertTrue(self.member.check_password('oldpass123'))

    def test_member_cannot_reset(self):
        """一般團員無權重設別人的密碼"""
        other = User.objects.create_user(
            username='rp_other', password='x', name='路人', email='rp_other@test.local',
            role=User.Role.MEMBER,
        )
        self._reset(other)
        self.member.refresh_from_db()
        self.assertTrue(self.member.check_password('oldpass123'))
        self.assertEqual(len(mail.outbox), 0)

    def test_anonymous_redirected_to_login(self):
        """未登入導向登入頁"""
        r = self.client.post(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse('accounts:login'), r['Location'])

    def test_cannot_reset_self(self):
        """不能重設自己的密碼"""
        self._reset(self.officer, self.officer)
        self.officer.refresh_from_db()
        self.assertTrue(self.officer.check_password('x'))

    def test_officer_cannot_reset_other_officer_or_admin(self):
        """一般幹部不能重設幹部或管理員的密碼（防止接管高權限帳號）"""
        self._reset(self.officer, self.other_officer)
        self._reset(self.officer, self.admin)
        self.other_officer.refresh_from_db()
        self.admin.refresh_from_db()
        self.assertTrue(self.other_officer.check_password('x'))
        self.assertTrue(self.admin.check_password('x'))
        self.assertEqual(len(mail.outbox), 0)

    def test_admin_can_reset_officer_but_not_admin_or_superuser(self):
        """管理員可重設幹部；但管理員與 superuser 帳號一律不能由此重設"""
        su = User.objects.create_superuser(
            username='rp_su', password='x', name='超級', email='rp_su@test.local',
        )
        another_admin = User.objects.create_user(
            username='rp_admin2', password='x', name='管理員二', email='rp_a2@test.local',
            role=User.Role.ADMIN,
        )
        self._reset(self.admin, self.other_officer)
        self.other_officer.refresh_from_db()
        self.assertFalse(self.other_officer.check_password('x'))
        self._reset(self.admin, another_admin)
        self._reset(self.admin, su)
        another_admin.refresh_from_db()
        su.refresh_from_db()
        self.assertTrue(another_admin.check_password('x'))
        self.assertTrue(su.check_password('x'))

    def test_cannot_reset_guest(self):
        """槍手沒有登入能力，不能重設（不會被誤開通登入）"""
        guest = User.objects.create_user(username='rp_guest', name='槍手', role=User.Role.GUEST)
        guest.set_unusable_password()
        guest.save()
        self._reset(self.officer, guest)
        guest.refresh_from_db()
        self.assertFalse(guest.has_usable_password())

    def test_cannot_reset_inactive_member(self):
        """已退團的帳號不重設"""
        self.member.is_active = False
        self.member.save()
        self._reset(self.officer)
        self.member.refresh_from_db()
        self.assertTrue(self.member.check_password('oldpass123'))

    def test_directory_shows_reset_button_only_for_officer(self):
        """通訊錄：幹部看得到重設按鈕，一般團員看不到"""
        self.client.force_login(self.officer)
        self.assertContains(self.client.get(reverse('accounts:member_directory')), self.url)
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(reverse('accounts:member_directory')), self.url)


class MemberDeleteTest(TestCase):
    """團員帳號刪除：僅無任何關聯紀錄時允許真的刪除"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='del_officer', password='x', name='刪除幹部',
            email='del_officer@test.local', role=User.Role.OFFICER,
        )
        self.member = User.objects.create_user(
            username='del_member', password='x', name='要刪除的人',
            email='del_member@test.local', role=User.Role.MEMBER,
        )
        self.other_member = User.objects.create_user(
            username='del_other', password='x', name='一般團員',
            email='del_other@test.local', role=User.Role.MEMBER,
        )

    def test_officer_can_delete_member_with_no_history(self):
        """沒有任何關聯紀錄的帳號（例如剛新增打錯）可以真的被刪除"""
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:member_delete', args=[self.member.pk]))
        self.assertFalse(User.objects.filter(pk=self.member.pk).exists())

    def test_member_with_related_records_cannot_be_deleted(self):
        """已有關聯紀錄（如出席紀錄）的帳號不可刪除，應顯示錯誤訊息並保留資料"""
        from apps.events.models import PerformanceEvent, Rehearsal, RehearsalAttendance
        from apps.public.models import Venue

        venue = Venue.objects.create(name='測試場地', type='rehearsal')
        event = PerformanceEvent.objects.create(
            name='測試演出', type='concert', performance_date=timezone.now(), performance_venue=venue,
        )
        rehearsal = Rehearsal.objects.create(event=event, sequence=1, date=timezone.now(), venue=venue)
        RehearsalAttendance.objects.create(rehearsal=rehearsal, member=self.member, status='present')

        self.client.force_login(self.officer)
        r = self.client.post(reverse('accounts:member_delete', args=[self.member.pk]), follow=True)
        self.assertTrue(User.objects.filter(pk=self.member.pk).exists())
        self.assertContains(r, '無法直接刪除')

    def test_officer_cannot_delete_self(self):
        """幹部不能刪除自己的帳號"""
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:member_delete', args=[self.officer.pk]))
        self.assertTrue(User.objects.filter(pk=self.officer.pk).exists())

    def test_member_cannot_delete_others(self):
        """一般團員無法刪除他人帳號"""
        self.client.force_login(self.other_member)
        self.client.post(reverse('accounts:member_delete', args=[self.member.pk]))
        self.assertTrue(User.objects.filter(pk=self.member.pk).exists())

    # ── 管理員強制刪除 ────────────────────────────────────
    # 一般幹部受限於「無關聯紀錄才能刪」，但管理員（admin 角色或 superuser）
    # 可以跳過這層限制，方便清除測試/除錯過程中產生、卻已牽連其他資料的帳號。

    def test_admin_can_force_delete_member_with_related_records(self):
        """管理員可強制刪除已有關聯紀錄（如出席紀錄）的帳號，一般幹部做不到這件事"""
        from apps.events.models import PerformanceEvent, Rehearsal, RehearsalAttendance
        from apps.public.models import Venue

        admin = User.objects.create_user(
            username='del_admin', password='x', name='刪除管理員',
            email='del_admin@test.local', role=User.Role.ADMIN,
        )
        venue = Venue.objects.create(name='測試場地2', type='rehearsal')
        event = PerformanceEvent.objects.create(
            name='測試演出2', type='concert', performance_date=timezone.now(), performance_venue=venue,
        )
        rehearsal = Rehearsal.objects.create(event=event, sequence=1, date=timezone.now(), venue=venue)
        RehearsalAttendance.objects.create(rehearsal=rehearsal, member=self.member, status='present')

        self.client.force_login(admin)
        self.client.post(reverse('accounts:member_delete', args=[self.member.pk]))
        self.assertFalse(User.objects.filter(pk=self.member.pk).exists())

    def test_superuser_can_force_delete_member_with_related_records(self):
        """superuser 一樣可以強制刪除有關聯紀錄的帳號"""
        from apps.events.models import PerformanceEvent, Rehearsal, RehearsalAttendance
        from apps.public.models import Venue

        superuser = User.objects.create_superuser(
            username='del_super', password='x', name='刪除超級管理員', email='del_super@test.local',
        )
        venue = Venue.objects.create(name='測試場地3', type='rehearsal')
        event = PerformanceEvent.objects.create(
            name='測試演出3', type='concert', performance_date=timezone.now(), performance_venue=venue,
        )
        rehearsal = Rehearsal.objects.create(event=event, sequence=1, date=timezone.now(), venue=venue)
        RehearsalAttendance.objects.create(rehearsal=rehearsal, member=self.member, status='present')

        self.client.force_login(superuser)
        self.client.post(reverse('accounts:member_delete', args=[self.member.pk]))
        self.assertFalse(User.objects.filter(pk=self.member.pk).exists())

    def test_admin_cannot_bypass_protected_relation(self):
        """
        即使是管理員，PROTECT 關聯（如發布過公告）是資料庫層級的硬限制，無法繞過，
        應顯示友善錯誤訊息並保留資料，而不是讓伺服器噴 500。
        """
        from apps.announcements.models import Announcement

        admin = User.objects.create_user(
            username='del_admin2', password='x', name='刪除管理員2',
            email='del_admin2@test.local', role=User.Role.ADMIN,
        )
        Announcement.objects.create(
            title='測試公告', content='內容', visibility=Announcement.Visibility.PUBLIC,
            created_by=self.member,
        )

        self.client.force_login(admin)
        r = self.client.post(reverse('accounts:member_delete', args=[self.member.pk]), follow=True)
        self.assertTrue(User.objects.filter(pk=self.member.pk).exists())
        self.assertContains(r, '無法自動處理的關聯資料')


class UserRoleTest(TestCase):
    """User 角色與權限屬性"""

    # ── T08 is_officer ───────────────────────────────────────

    def test_member_is_not_officer(self):
        """member 角色 is_officer 為 False"""
        user = User.objects.create_user(
            username='role_member', password='x', name='', role=User.Role.MEMBER
        )
        self.assertFalse(user.is_officer)

    def test_officer_is_officer(self):
        """officer 角色 is_officer 為 True"""
        user = User.objects.create_user(
            username='role_officer', password='x', name='', role=User.Role.OFFICER
        )
        self.assertTrue(user.is_officer)

    def test_admin_is_officer(self):
        """admin 角色 is_officer 為 True"""
        user = User.objects.create_user(
            username='role_admin', password='x', name='', role=User.Role.ADMIN
        )
        self.assertTrue(user.is_officer)

    def test_superuser_is_officer(self):
        """superuser 帳號 is_officer 為 True（不論 role）"""
        user = User.objects.create_user(
            username='role_super', password='x', name='',
            role=User.Role.MEMBER, is_superuser=True,
        )
        self.assertTrue(user.is_officer)

    # ── T09 is_staff 自動設定 ────────────────────────────────

    def test_admin_role_sets_is_staff(self):
        """admin 角色儲存後 is_staff 自動為 True"""
        user = User.objects.create_user(
            username='staff_admin', password='x', name='', role=User.Role.ADMIN
        )
        self.assertTrue(user.is_staff)

    def test_admin_role_sets_is_superuser(self):
        """
        admin 角色儲存後 is_superuser 自動為 True。
        is_staff 只讓使用者能登入 Django Admin，但沒有 is_superuser 的話
        不會自動授予任何 model 權限，導致進入後台卻什麼都操作不了（403）。
        設計目標「admin 有完整控制權」需要兩個旗標同時為 True。
        """
        user = User.objects.create_user(
            username='super_admin', password='x', name='', role=User.Role.ADMIN
        )
        self.assertTrue(user.is_superuser)

    def test_superuser_sets_is_staff(self):
        """superuser 儲存後 is_staff 自動為 True"""
        user = User.objects.create_superuser(
            username='staff_super', password='x', name=''
        )
        self.assertTrue(user.is_staff)

    def test_member_does_not_set_is_staff(self):
        """member 角色 is_staff 不自動設為 True"""
        user = User.objects.create_user(
            username='staff_member', password='x', name='', role=User.Role.MEMBER
        )
        self.assertFalse(user.is_staff)


class RegistrationTest(TestCase):
    """入團申請系統（原「校友報到申請」，#13-2 改名）"""

    def setUp(self):
        self.family = InstrumentFamily.objects.create(
            name='小號族', category=InstrumentFamily.Category.BRASS
        )
        self.instrument = InstrumentType.objects.create(
            name='小號', family=self.family
        )
        self.officer = User.objects.create_user(
            username='reg_officer',
            email='reg_officer@test.local',
            password='testpass123',
            name='審核幹部',
            role=User.Role.OFFICER,
        )
        self.apply_url = reverse('accounts:registration_apply')
        self.status_url = reverse('accounts:registration_status')
        self.review_url = reverse('accounts:registration_review')

    # ── T00 顯示名稱（#13-2）─────────────────────────────────

    def test_apply_page_uses_new_wording(self):
        """
        #13-2：對外顯示一律叫「入團申請」，不再是「校友報到申請」。
        原名容易讓還沒畢業的在校生以為自己不能申請。
        """
        r = self.client.get(self.apply_url)
        self.assertContains(r, '入團申請')
        self.assertNotContains(r, '校友報到')

    def test_review_page_uses_new_wording(self):
        """幹部端的審核頁同樣改名，避免兩邊叫法不一致"""
        self.client.force_login(self.officer)
        r = self.client.get(self.review_url)
        self.assertContains(r, '入團申請審核')
        self.assertNotContains(r, '校友報到')

    # ── T10 申請表單（公開）──────────────────────────────────

    def test_apply_page_accessible_without_login(self):
        """申請頁面不需登入"""
        r = self.client.get(self.apply_url)
        self.assertEqual(r.status_code, 200)

    def test_valid_apply_creates_registration(self):
        """正確送出申請應建立 Registration 記錄"""
        from .models import Registration
        r = self.client.post(self.apply_url, profile_post(
            name='測試申請人', email='apply@test.local',
            instrument=self.family.pk, grad_year=2021,
        ))
        self.assertRedirects(r, self.status_url, fetch_redirect_response=False)
        self.assertEqual(Registration.objects.count(), 1)
        reg = Registration.objects.get()
        self.assertEqual(reg.status, Registration.Status.PENDING)

    def test_duplicate_pending_apply_blocked(self):
        """同一 Email 已有待審核申請時，再次送出應被擋下"""
        from .models import Registration
        Registration.objects.create(
            name='第一次', instrument=self.family,
            grad_year=110, email='dup@test.local',
        )
        self.client.post(self.apply_url, profile_post(
            name='第二次', email='dup@test.local', instrument=self.family.pk,
        ))
        self.assertEqual(Registration.objects.count(), 1)

    def test_duplicate_pending_apply_blocked_case_insensitive(self):
        """Email 只差大小寫仍視為同一人，不能藉此繞過待審核的重複檢查"""
        from .models import Registration
        Registration.objects.create(
            name='第一次', instrument=self.family, email='dup@test.local',
        )
        self.client.post(self.apply_url, profile_post(
            name='第二次', email='Dup@Test.local', instrument=self.family.pk,
        ))
        self.assertEqual(Registration.objects.count(), 1)

    def test_apply_blocked_when_email_already_has_account(self):
        """
        申請已核准、帳號已建好的人再送一次申請，應被擋下並提示聯絡幹部重設密碼。
        實際案例：團員沒收到帳密信，以為申請沒過又重送一份，審核列表因而多出廢單。
        """
        from .models import Registration
        Registration.objects.create(
            name='已核准', instrument=self.family, email='approved@test.local',
            status=Registration.Status.APPROVED,
        )
        User.objects.create_user(
            username='approved_member', email='approved@test.local',
            password='x', name='已核准', role=User.Role.MEMBER,
        )
        r = self.client.post(self.apply_url, profile_post(
            name='已核准', email='APPROVED@test.local', instrument=self.family.pk,
        ))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '已有團員帳號')
        self.assertContains(r, '重設密碼')
        self.assertEqual(Registration.objects.count(), 1)

    def test_rejected_applicant_can_apply_again(self):
        """被拒絕過（沒有帳號）的人可以重新申請，避免新規則誤擋"""
        from .models import Registration
        Registration.objects.create(
            name='被拒', instrument=self.family, email='rejected@test.local',
            status=Registration.Status.REJECTED,
        )
        self.client.post(self.apply_url, profile_post(
            name='被拒', email='rejected@test.local', instrument=self.family.pk,
        ))
        self.assertEqual(Registration.objects.count(), 2)

    # ── T11 狀態查詢（公開）──────────────────────────────────

    def test_status_page_accessible_without_login(self):
        """狀態查詢頁不需登入"""
        r = self.client.get(self.status_url)
        self.assertEqual(r.status_code, 200)

    def test_status_query_shows_own_records(self):
        """以 Email 查詢可看到對應申請紀錄"""
        from .models import Registration
        Registration.objects.create(
            name='查詢測試', instrument=self.family,
            grad_year=110, email='status@test.local',
        )
        r = self.client.post(self.status_url, {'email': 'status@test.local'})
        self.assertContains(r, '查詢測試')

    # ── T12 幹部審核 ─────────────────────────────────────────

    def test_member_cannot_access_review(self):
        """一般團員無法進入審核頁"""
        member = User.objects.create_user(
            username='reg_member', password='x', name='', role=User.Role.MEMBER
        )
        self.client.force_login(member)
        r = self.client.get(self.review_url)
        self.assertRedirects(r, reverse('accounts:member_directory'), fetch_redirect_response=False)

    def test_officer_can_access_review(self):
        """幹部可進入審核頁"""
        self.client.force_login(self.officer)
        r = self.client.get(self.review_url)
        self.assertEqual(r.status_code, 200)

    def test_officer_can_approve_registration(self):
        """幹部核准後狀態變 approved"""
        from .models import Registration
        reg = Registration.objects.create(
            name='待核准', instrument=self.family,
            grad_year=110, email='approve@test.local',
        )
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'reg_id': reg.pk, 'action': 'approve'})
        reg.refresh_from_db()
        self.assertEqual(reg.status, Registration.Status.APPROVED)
        self.assertEqual(reg.reviewed_by, self.officer)

    def test_approve_creates_user_account(self):
        """
        核准申請時應真的建立對應的 User 帳號（而不只是改申請狀態），
        姓名/Email/畢業年份/電話需與申請資料一致，樂器對應到族群（InstrumentFamily）。
        """
        from .models import Registration
        reg = Registration.objects.create(
            name='新會員', instrument=self.family,
            grad_year=115, email='newuser@test.local', phone='0911222333',
        )
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'reg_id': reg.pk, 'action': 'approve'})

        user = User.objects.get(email='newuser@test.local')
        self.assertEqual(user.name, '新會員')
        self.assertEqual(user.grad_year, 115)
        self.assertEqual(user.phone, '0911222333')
        self.assertEqual(user.instrument, self.family)
        self.assertEqual(user.role, User.Role.MEMBER)
        # 帳號用臨時密碼建立，必須強制對方登入後自行改密碼
        self.assertTrue(user.must_change_password)

    def test_approve_sends_temp_password_email(self):
        """核准申請後應寄送一封含帳號密碼的信到申請者 Email"""
        from .models import Registration
        reg = Registration.objects.create(
            name='收信測試', instrument=self.family,
            grad_year=115, email='mail_test@test.local',
        )
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'reg_id': reg.pk, 'action': 'approve'})

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('mail_test@test.local', mail.outbox[0].to)

    def test_approve_with_existing_email_does_not_create_duplicate(self):
        """Email 已被其他帳號使用時，核准應被擋下，不建立重複帳號，申請狀態維持 pending"""
        from .models import Registration
        User.objects.create_user(
            username='existing', password='x', name='已存在的人',
            email='dupemail@test.local', role=User.Role.MEMBER,
        )
        reg = Registration.objects.create(
            name='撞 Email 的人', instrument=self.family,
            grad_year=110, email='dupemail@test.local',
        )
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'reg_id': reg.pk, 'action': 'approve'})

        reg.refresh_from_db()
        self.assertEqual(reg.status, Registration.Status.PENDING)
        self.assertEqual(User.objects.filter(email='dupemail@test.local').count(), 1)

    def test_officer_can_reject_registration(self):
        """幹部拒絕後狀態變 rejected"""
        from .models import Registration
        reg = Registration.objects.create(
            name='待拒絕', instrument=self.family,
            grad_year=110, email='reject@test.local',
        )
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'reg_id': reg.pk, 'action': 'reject'})
        reg.refresh_from_db()
        self.assertEqual(reg.status, Registration.Status.REJECTED)


class RegistrationManageTest(TestCase):
    """入團申請的完整管理功能：查詢、重新審核、新增、編輯、刪除"""

    def setUp(self):
        self.family = InstrumentFamily.objects.create(
            name='長號族', category=InstrumentFamily.Category.BRASS
        )
        self.instrument = InstrumentType.objects.create(name='長號', family=self.family)
        # Registration.instrument 指向族群，故編輯測試要有第二個「族群」可切換
        self.other_family = InstrumentFamily.objects.create(
            name='低音號族', category=InstrumentFamily.Category.BRASS
        )
        self.officer = User.objects.create_user(
            username='mng_officer', password='x', name='管理幹部',
            email='mng_officer@test.local', role=User.Role.OFFICER,
        )
        self.member = User.objects.create_user(
            username='mng_member', password='x', name='一般團員',
            email='mng_member@test.local', role=User.Role.MEMBER,
        )
        self.admin = User.objects.create_user(
            username='mng_admin', password='x', name='管理員',
            email='mng_admin@test.local', role=User.Role.ADMIN,
        )
        self.review_url = reverse('accounts:registration_review')
        self.create_url = reverse('accounts:registration_create')

    # ── 查詢／篩選 ──────────────────────────────────────

    def test_search_by_name(self):
        """依姓名關鍵字搜尋"""
        from .models import Registration
        Registration.objects.create(
            name='搜尋目標', instrument=self.family, grad_year=110, email='findme@test.local',
        )
        Registration.objects.create(
            name='不相關的人', instrument=self.family, grad_year=110, email='other@test.local',
        )
        self.client.force_login(self.officer)
        r = self.client.get(self.review_url, {'q': '搜尋目標'})
        self.assertContains(r, '搜尋目標')
        self.assertNotContains(r, '不相關的人')

    def test_filter_by_status(self):
        """依審核狀態篩選"""
        from .models import Registration
        Registration.objects.create(
            name='待審的人', instrument=self.family, grad_year=110,
            email='pending_person@test.local', status=Registration.Status.PENDING,
        )
        Registration.objects.create(
            name='已拒絕的人', instrument=self.family, grad_year=110,
            email='rejected_person@test.local', status=Registration.Status.REJECTED,
        )
        self.client.force_login(self.officer)
        r = self.client.get(self.review_url, {'status': 'rejected'})
        self.assertContains(r, '已拒絕的人')
        self.assertNotContains(r, '待審的人')

    def test_review_order_pending_first_then_approved_then_rejected(self):
        """列表排序：待審核 → 已核准 → 已拒絕；同狀態內最新申請在前"""
        from .models import Registration
        S = Registration.Status
        specs = [
            ('拒絕甲', S.REJECTED), ('核准甲', S.APPROVED), ('待審甲', S.PENDING),
            ('拒絕乙', S.REJECTED), ('核准乙', S.APPROVED), ('待審乙', S.PENDING),
        ]
        for i, (name, status) in enumerate(specs):
            Registration.objects.create(
                name=name, instrument=self.family, grad_year=110,
                email=f'order{i}@test.local', status=status,
            )
        self.client.force_login(self.officer)
        r = self.client.get(self.review_url)
        names = [reg.name for reg in r.context['registrations']]
        self.assertEqual(
            names, ['待審乙', '待審甲', '核准乙', '核准甲', '拒絕乙', '拒絕甲']
        )

    # ── 重新開放審核 ────────────────────────────────────

    def test_reopen_rejected_registration(self):
        """已拒絕的申請可重新開放為待審核"""
        from .models import Registration
        reg = Registration.objects.create(
            name='想再給機會', instrument=self.family, grad_year=110,
            email='reopen@test.local', status=Registration.Status.REJECTED,
            reviewed_by=self.officer, reviewed_at=timezone.now(),
        )
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'reg_id': reg.pk, 'action': 'reopen'})
        reg.refresh_from_db()
        self.assertEqual(reg.status, Registration.Status.PENDING)
        self.assertIsNone(reg.reviewed_by)

    def test_cannot_reopen_approved_registration(self):
        """已核准的申請不能被重新開放（帳號已建立，狀態不該再變動）"""
        from .models import Registration
        reg = Registration.objects.create(
            name='已核准的人', instrument=self.family, grad_year=110,
            email='already_approved@test.local', status=Registration.Status.APPROVED,
        )
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'reg_id': reg.pk, 'action': 'reopen'})
        reg.refresh_from_db()
        self.assertEqual(reg.status, Registration.Status.APPROVED)

    # ── 新增申請紀錄 ────────────────────────────────────

    def test_member_cannot_access_create(self):
        """
        一般團員無法新增申請紀錄。權限檢查導向 registration_review，
        但團員在那邊一樣沒有權限，會再被導向通訊錄，所以最終落點是通訊錄頁。
        """
        self.client.force_login(self.member)
        r = self.client.get(self.create_url, follow=True)
        self.assertRedirects(r, reverse('accounts:member_directory'))
        self.assertContains(r, '權限不足')

    def test_officer_post_creates_registration(self):
        """幹部送出有效資料應成功建立申請紀錄，狀態預設待審核"""
        from .models import Registration
        self.client.force_login(self.officer)
        r = self.client.post(self.create_url, profile_post(
            name='電話報到的人', email='phonecall@test.local',
            instrument=self.family.pk, grad_year=2023,
        ))
        self.assertRedirects(r, self.review_url)
        reg = Registration.objects.get(email='phonecall@test.local')
        self.assertEqual(reg.name, '電話報到的人')
        self.assertEqual(reg.status, Registration.Status.PENDING)

    def test_create_empty_name_does_not_create_record(self):
        """姓名空白時應擋下，不建立紀錄"""
        from .models import Registration
        self.client.force_login(self.officer)
        self.client.post(self.create_url, profile_post(
            name='', email='blank_name@test.local', instrument=self.family.pk,
        ))
        self.assertFalse(Registration.objects.filter(email='blank_name@test.local').exists())

    # ── 編輯申請紀錄 ────────────────────────────────────

    def test_officer_post_edits_registration(self):
        """幹部編輯應更新資料，不影響審核狀態"""
        from .models import Registration
        reg = Registration.objects.create(
            name='打錯字的人', instrument=self.family, grad_year=110, email='typo@test.local',
        )
        edit_url = reverse('accounts:registration_edit', args=[reg.pk])
        self.client.force_login(self.officer)
        r = self.client.post(edit_url, profile_post(
            name='修正後的姓名', email='typo@test.local',
            instrument=self.other_family.pk, grad_year=2022,
        ))
        self.assertRedirects(r, self.review_url)
        reg.refresh_from_db()
        self.assertEqual(reg.name, '修正後的姓名')
        self.assertEqual(reg.instrument, self.other_family)
        self.assertEqual(reg.status, Registration.Status.PENDING)

    def test_edit_invalid_pk_returns_404(self):
        """不存在的申請 pk 應回 404"""
        self.client.force_login(self.officer)
        r = self.client.get(reverse('accounts:registration_edit', args=[99999]))
        self.assertEqual(r.status_code, 404)

    # ── 刪除申請紀錄 ────────────────────────────────────

    def test_admin_can_delete_pending_registration(self):
        """待審核的申請紀錄可被管理員刪除"""
        from .models import Registration
        reg = Registration.objects.create(
            name='要刪除的人', instrument=self.family, grad_year=110, email='todelete@test.local',
        )
        self.client.force_login(self.admin)
        self.client.post(reverse('accounts:registration_delete', args=[reg.pk]))
        self.assertFalse(Registration.objects.filter(pk=reg.pk).exists())

    def test_admin_can_delete_approved_registration(self):
        """
        已核准的申請紀錄也可刪除（2026-09-09 依幹部要求放寬）。
        原本擋掉是為了保留稽核軌跡，但測試資料與重複申請都會卡在這裡清不掉。
        """
        from .models import Registration
        reg = Registration.objects.create(
            name='已核准可刪', instrument=self.family, grad_year=110,
            email='approved_del@test.local', status=Registration.Status.APPROVED,
        )
        self.client.force_login(self.admin)
        self.client.post(reverse('accounts:registration_delete', args=[reg.pk]))
        self.assertFalse(Registration.objects.filter(pk=reg.pk).exists())

    def test_deleting_approved_registration_keeps_the_user_account(self):
        """
        刪申請紀錄不等於刪帳號——核准時建立的 User 必須留著。
        兩者是各自獨立的資料，要停用團員得走團員管理的退團。
        """
        from .models import Registration
        account = User.objects.create_user(
            username='kept_account', password='x', name='已建立的團員',
            email='kept@test.local', role=User.Role.MEMBER,
        )
        reg = Registration.objects.create(
            name='已建立的團員', instrument=self.family, grad_year=110,
            email='kept@test.local', status=Registration.Status.APPROVED,
        )
        self.client.force_login(self.admin)
        self.client.post(reverse('accounts:registration_delete', args=[reg.pk]))
        self.assertFalse(Registration.objects.filter(pk=reg.pk).exists())
        self.assertTrue(User.objects.filter(pk=account.pk).exists())

    def test_officer_cannot_delete_registration(self):
        """
        刪除收成管理員限定（2026-09-09）。全站刪除一律是管理員的事
        （團員、演出、場地、樂譜皆然），入團申請原本是唯一的例外。
        """
        from .models import Registration
        reg = Registration.objects.create(
            name='幹部不能刪這個', instrument=self.family, grad_year=110,
            email='officer_cant@test.local',
        )
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:registration_delete', args=[reg.pk]))
        self.assertTrue(Registration.objects.filter(pk=reg.pk).exists())

    def test_delete_button_hidden_from_officer(self):
        """幹部在審核頁看不到刪除按鈕（不是只有後端擋）"""
        from .models import Registration
        reg = Registration.objects.create(
            name='列表上的人', instrument=self.family, grad_year=110,
            email='in_list@test.local',
        )
        self.client.force_login(self.officer)
        r = self.client.get(self.review_url)
        self.assertNotContains(r, reverse('accounts:registration_delete', args=[reg.pk]))

    def test_delete_button_visible_to_admin(self):
        """管理員在審核頁看得到刪除按鈕"""
        from .models import Registration
        reg = Registration.objects.create(
            name='列表上的人', instrument=self.family, grad_year=110,
            email='in_list2@test.local',
        )
        self.client.force_login(self.admin)
        r = self.client.get(self.review_url)
        self.assertContains(r, reverse('accounts:registration_delete', args=[reg.pk]))

    def test_member_cannot_delete_registration(self):
        """一般團員無法刪除申請紀錄"""
        from .models import Registration
        reg = Registration.objects.create(
            name='團員不能刪這個', instrument=self.family, grad_year=110, email='member_cant@test.local',
        )
        self.client.force_login(self.member)
        self.client.post(reverse('accounts:registration_delete', args=[reg.pk]))
        self.assertTrue(Registration.objects.filter(pk=reg.pk).exists())


class MemberCreateTest(TestCase):
    """幹部手動新增團員帳號（不透過入團申請）"""

    def setUp(self):
        self.family = InstrumentFamily.objects.create(
            name='豎笛族', category=InstrumentFamily.Category.WOODWIND
        )
        self.officer = User.objects.create_user(
            username='mc_officer', password='x', name='新增團員幹部',
            email='mc_officer@test.local', role=User.Role.OFFICER,
        )
        self.member = User.objects.create_user(
            username='mc_member', password='x', name='一般團員',
            email='mc_member@test.local', role=User.Role.MEMBER,
        )
        self.url = reverse('accounts:member_create')

    # ── 存取控制 ────────────────────────────────────────

    def test_unauthenticated_redirects_to_login(self):
        """未登入應導向登入頁"""
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_member_redirects_with_error_message(self):
        """一般團員應被導回通訊錄並顯示權限不足"""
        self.client.force_login(self.member)
        r = self.client.get(self.url, follow=True)
        self.assertRedirects(r, reverse('accounts:member_directory'))
        self.assertContains(r, '權限不足')

    def test_officer_get_returns_200(self):
        """幹部 GET 應正常顯示表單"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)

    # ── POST 新增團員 ────────────────────────────────────
    # 表單不收帳號/密碼/角色欄位：帳號由 Email 自動產生、密碼是隨機臨時密碼、
    # 角色固定為 MEMBER（幹部不能透過這個表單直接開幹部/管理員帳號）。

    def test_officer_post_creates_member(self):
        """幹部送出有效資料應成功建立帳號（角色固定 member），並導向通訊錄"""
        self.client.force_login(self.officer)
        r = self.client.post(self.url, profile_post(
            name='手動新增的人', email='manual@test.local', instrument=self.family.pk,
        ))
        self.assertRedirects(r, reverse('accounts:member_directory'))
        user = User.objects.get(email='manual@test.local')
        self.assertEqual(user.name, '手動新增的人')
        self.assertEqual(user.instrument, self.family)
        self.assertEqual(user.role, User.Role.MEMBER)
        self.assertTrue(user.must_change_password)

    def test_created_username_derived_from_email(self):
        """帳號應依 Email 前綴自動產生，不需要幹部手動輸入"""
        self.client.force_login(self.officer)
        self.client.post(self.url, profile_post(
            name='帳號產生測試', email='autoname@test.local',
        ))
        user = User.objects.get(email='autoname@test.local')
        self.assertEqual(user.username, 'autoname')

    def test_duplicate_email_does_not_create_record(self):
        """Email 已被使用時應擋下，不建立記錄"""
        self.client.force_login(self.officer)
        self.client.post(self.url, profile_post(
            name='重複 Email 測試',
            email=self.officer.email,  # 與既有幹部帳號的 email 重複
        ))
        self.assertEqual(User.objects.filter(email=self.officer.email).count(), 1)

    def test_post_sends_temp_password_email(self):
        """建立帳號後應寄送一封含帳號密碼的信到指定 Email"""
        self.client.force_login(self.officer)
        self.client.post(self.url, profile_post(
            name='收信測試', email='member_mail_test@test.local',
        ))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('member_mail_test@test.local', mail.outbox[0].to)


class ForcePasswordChangeTest(TestCase):
    """强制設定新密碼流程（must_change_password + middleware + change_password view）"""

    def setUp(self):
        self.user = User.objects.create_user(
            username='needs_reset', password='temp12345', name='待改密碼團員',
            email='needs_reset@test.local', role=User.Role.MEMBER,
            must_change_password=True,
        )
        self.normal_user = User.objects.create_user(
            username='normal_user', password='pass12345', name='正常團員',
            email='normal_user@test.local', role=User.Role.MEMBER,
        )
        self.change_url = reverse('accounts:change_password')

    def test_must_change_password_user_redirected_to_change_password(self):
        """must_change_password=True 的使用者訪問任何頁面都會被導向設定密碼頁"""
        self.client.force_login(self.user)
        r = self.client.get(reverse('accounts:member_directory'))
        self.assertRedirects(r, self.change_url, fetch_redirect_response=False)

    def test_normal_user_not_redirected(self):
        """一般使用者（must_change_password=False）不受影響，正常瀏覽"""
        self.client.force_login(self.normal_user)
        r = self.client.get(reverse('accounts:member_directory'))
        self.assertEqual(r.status_code, 200)

    def test_change_password_page_itself_is_exempt(self):
        """避免無限重導向：設定密碼頁本身不會被 middleware 再次攔截"""
        self.client.force_login(self.user)
        r = self.client.get(self.change_url)
        self.assertEqual(r.status_code, 200)

    def test_successful_change_clears_flag_and_updates_password(self):
        """成功設定新密碼後，must_change_password 應變 False，且新密碼可用來登入"""
        self.client.force_login(self.user)
        r = self.client.post(self.change_url, {
            'new_password1': 'brandnewpass456',
            'new_password2': 'brandnewpass456',
        })
        self.assertRedirects(r, '/', fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertFalse(self.user.must_change_password)
        self.assertTrue(self.user.check_password('brandnewpass456'))

    def test_mismatched_passwords_rejected(self):
        """兩次輸入不一致應被擋下，flag 維持 True"""
        self.client.force_login(self.user)
        self.client.post(self.change_url, {
            'new_password1': 'brandnewpass456',
            'new_password2': 'somethingelse789',
        })
        self.user.refresh_from_db()
        self.assertTrue(self.user.must_change_password)

    def test_weak_password_rejected(self):
        """太弱的密碼（Django 內建驗證器擋下）應被拒絕，flag 維持 True"""
        self.client.force_login(self.user)
        self.client.post(self.change_url, {
            'new_password1': '12345678',
            'new_password2': '12345678',
        })
        self.user.refresh_from_db()
        self.assertTrue(self.user.must_change_password)

    def test_redirected_user_still_reaches_change_password_after_login(self):
        """
        整合情境：使用臨時密碼登入 → 任何頁面都被導向設定密碼頁 → 完成後恢復正常瀏覽。
        確認「登入需要真正的密碼」這道防線存在——沒帶對密碼一樣登入失敗。
        """
        r = self.client.post(reverse('accounts:login'), {
            'username': 'needs_reset', 'password': 'wrong-password',
        })
        self.assertEqual(r.status_code, 200)  # 沒有導向，代表登入失敗，留在登入頁

        r = self.client.post(reverse('accounts:login'), {
            'username': 'needs_reset', 'password': 'temp12345',
        }, follow=True)
        self.assertRedirects(r, self.change_url)


class MemberDirectoryReportTest(TestCase):
    """
    團員通訊錄列印報表（/accounts/directory/report/）

    幹部限定（含電話／Email）；依樂器族群分組；沿用通訊錄的 status 篩選，預設只印在團名單。
    """

    def setUp(self):
        self.family = InstrumentFamily.objects.create(
            name='長笛族', category=InstrumentFamily.Category.WOODWIND
        )
        self.flute = InstrumentType.objects.create(name='長笛', family=self.family)

        self.officer = User.objects.create_user(
            username='report_officer', email='report_officer@test.local', password='x',
            name='名冊測試幹部', role=User.Role.OFFICER,
        )
        self.plain_member = User.objects.create_user(
            username='report_member', email='report_member@test.local', password='x',
            name='一般團員', role=User.Role.MEMBER,
        )
        # 在團團員（有電話/Email，用來驗證報表內容）
        self.active_member = User.objects.create_user(
            username='report_active', email='report_active@test.local', password='x',
            name='在團笛手', role=User.Role.MEMBER, phone='0912345678',
            instrument=self.family,
        )
        # 已退團團員（用第三方姓名，避免和登入者本人姓名混淆）
        self.inactive_member = User.objects.create_user(
            username='report_inactive', email='report_inactive@test.local', password='x',
            name='已退團笛手', role=User.Role.MEMBER, instrument=self.family, is_active=False,
        )
        self.url = reverse('accounts:member_directory_report')

    # ── 存取控制 ────────────────────────────────────────

    def test_unauthenticated_redirects(self):
        """未登入應導向登入頁"""
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_member_forbidden(self):
        """一般團員無權限（含電話/Email），應導回通訊錄並顯示權限不足"""
        self.client.force_login(self.plain_member)
        r = self.client.get(self.url, follow=True)
        self.assertRedirects(r, reverse('accounts:member_directory'))
        self.assertContains(r, '權限不足')

    def test_officer_can_view(self):
        """幹部可開啟報表"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)

    # ── 報表內容 ────────────────────────────────────────

    def test_shows_active_member_contact(self):
        """報表顯示在團團員的姓名、電話與 Email"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, '在團笛手')
        self.assertContains(r, '0912345678')
        self.assertContains(r, 'report_active@test.local')

    def test_grouped_by_category(self):
        """依樂器族群分類分組（在團笛手屬木管，應出現分類標題）"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, '木管')

    def test_has_print_button(self):
        """報表頁應有觸發瀏覽器列印的按鈕"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, 'window.print()')

    # ── status 篩選 ─────────────────────────────────────

    def test_default_excludes_inactive(self):
        """預設只印在團名單，不含已退團團員"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertNotContains(r, '已退團笛手')

    def test_status_inactive_shows_inactive(self):
        """status=inactive 時只列已退團團員"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url, {'status': 'inactive'})
        self.assertContains(r, '已退團笛手')
        self.assertNotContains(r, '在團笛手')

    def test_status_all_shows_both(self):
        """status=all 時在團與已退團都列出"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url, {'status': 'all'})
        self.assertContains(r, '在團笛手')
        self.assertContains(r, '已退團笛手')


class GuestManageTest(TestCase):
    """
    客座團員（槍手）管理（/accounts/guests/…）

    槍手＝role=GUEST 的 User（純名冊、不可登入）。涵蓋 CRUD、轉正，以及兩條資安邊界：
    槍手不可登入系統、槍手不混入團員通訊錄。
    """

    def setUp(self):
        self.family = InstrumentFamily.objects.create(
            name='薩克斯風族', category=InstrumentFamily.Category.WOODWIND
        )
        self.officer = User.objects.create_user(
            username='guest_officer', email='guest_officer@test.local', password='x',
            name='槍手管理幹部', role=User.Role.OFFICER,
        )
        self.plain_member = User.objects.create_user(
            username='guest_plain', email='guest_plain@test.local', password='x',
            name='一般團員', role=User.Role.MEMBER,
        )

    def _make_guest(self, name='槍手甲', **kw):
        g = User(username=f'g_{name}', name=name, role=User.Role.GUEST, is_active=True, **kw)
        g.set_unusable_password()
        g.save()
        return g

    # ── 存取控制 ────────────────────────────────────────

    def test_list_unauthenticated_redirects(self):
        """未登入應導向登入頁"""
        r = self.client.get(reverse('accounts:guest_list'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_list_member_forbidden(self):
        """一般團員無權限進入客座團員管理"""
        self.client.force_login(self.plain_member)
        r = self.client.get(reverse('accounts:guest_list'), follow=True)
        self.assertContains(r, '權限不足')

    def test_officer_can_view_list(self):
        """幹部可開啟客座團員列表"""
        self.client.force_login(self.officer)
        r = self.client.get(reverse('accounts:guest_list'))
        self.assertEqual(r.status_code, 200)

    # ── 新增 ────────────────────────────────────────────

    def test_create_guest(self):
        """新增槍手：role=GUEST、is_active、不可登入、空 email 存 NULL"""
        self.client.force_login(self.officer)
        r = self.client.post(reverse('accounts:guest_create'), {
            'name': '客座小明', 'from_band': '隔壁樂團',
            'instrument': self.family.pk, 'phone': '0900000000', 'email': '',
        })
        self.assertRedirects(r, reverse('accounts:guest_list'))
        g = User.objects.get(name='客座小明')
        self.assertEqual(g.role, User.Role.GUEST)
        self.assertTrue(g.is_active)
        self.assertFalse(g.has_usable_password())  # 關鍵：不可登入
        self.assertIsNone(g.email)                 # 空 email 存 NULL（避免違反 unique）
        self.assertEqual(g.from_band, '隔壁樂團')

    def test_create_requires_name(self):
        """姓名空白不建立"""
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:guest_create'), {'name': ''})
        self.assertFalse(User.objects.filter(role=User.Role.GUEST).exists())

    def test_create_duplicate_email_blocked(self):
        """填了已被使用的 email 應擋下"""
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:guest_create'), {
            'name': '撞號槍手', 'email': self.officer.email,
        })
        self.assertFalse(User.objects.filter(name='撞號槍手').exists())

    # ── 編輯 ────────────────────────────────────────────

    def test_edit_guest(self):
        """編輯槍手基本資料"""
        g = self._make_guest()
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:guest_edit', args=[g.pk]), {
            'name': '槍手乙', 'from_band': '新樂團',
        })
        g.refresh_from_db()
        self.assertEqual(g.name, '槍手乙')
        self.assertEqual(g.from_band, '新樂團')

    # ── 轉正 ────────────────────────────────────────────

    def test_promote_guest_to_member(self):
        """轉正：role→member、補 email、開通登入、標記強制改密碼"""
        g = self._make_guest()
        self.client.force_login(self.officer)
        r = self.client.post(reverse('accounts:guest_promote', args=[g.pk]), {
            'email': 'promoted@test.local',
        })
        self.assertRedirects(r, reverse('accounts:member_directory'))
        g.refresh_from_db()
        self.assertEqual(g.role, User.Role.MEMBER)
        self.assertEqual(g.email, 'promoted@test.local')
        self.assertTrue(g.has_usable_password())  # 轉正後可登入
        self.assertTrue(g.must_change_password)

    def test_promote_requires_email(self):
        """轉正未填 email 應擋下，維持槍手身分"""
        g = self._make_guest()
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:guest_promote', args=[g.pk]), {'email': ''})
        g.refresh_from_db()
        self.assertEqual(g.role, User.Role.GUEST)

    # ── 刪除 ────────────────────────────────────────────

    def test_delete_guest_without_records(self):
        """無關聯紀錄的槍手可直接刪除"""
        g = self._make_guest()
        self.client.force_login(self.officer)
        r = self.client.post(reverse('accounts:guest_delete', args=[g.pk]))
        self.assertRedirects(r, reverse('accounts:guest_list'))
        self.assertFalse(User.objects.filter(pk=g.pk).exists())

    # ── 資安：槍手不可登入 ───────────────────────────────

    def test_guest_cannot_login_even_with_password(self):
        """即使槍手被設了可用密碼，登入表單仍顯式擋下（confirm_login_allowed）"""
        User.objects.create_user(
            username='login_guest', email='login_guest@test.local',
            password='guestpass123', name='想登入的槍手', role=User.Role.GUEST,
        )
        r = self.client.post(reverse('accounts:login'), {
            'username': 'login_guest', 'password': 'guestpass123',
        })
        self.assertEqual(r.status_code, 200)  # 沒導向 = 登入失敗，留在登入頁
        self.assertFalse(r.wsgi_request.user.is_authenticated)

    # ── 資安：通訊錄分流 ─────────────────────────────────

    def test_guest_excluded_from_directory(self):
        """槍手不得出現在團員通訊錄"""
        self._make_guest(name='隱形槍手')
        self.client.force_login(self.officer)
        r = self.client.get(reverse('accounts:member_directory'))
        self.assertNotContains(r, '隱形槍手')

    def test_guest_shown_in_guest_list(self):
        """槍手出現在客座團員列表"""
        self._make_guest(name='列表槍手')
        self.client.force_login(self.officer)
        r = self.client.get(reverse('accounts:guest_list'))
        self.assertContains(r, '列表槍手')


class SensitiveProfileFieldsTest(TestCase):
    """#13-1 必填欄位大改：七個必填、三個選填、敏感個資遮蔽、核准時整批帶進帳號"""

    def setUp(self):
        from .models import InstrumentFamily, InstrumentType, Registration, SectionType
        self.Registration = Registration
        self.family = InstrumentFamily.objects.create(
            name='木管族', category=InstrumentFamily.Category.WOODWIND
        )
        self.instrument = InstrumentType.objects.create(name='長笛', family=self.family)
        self.section = SectionType.objects.create(name='第一部')
        self.officer = User.objects.create_user(
            username='sens_officer', email='sens_officer@test.local', password='x',
            name='審核幹部', role=User.Role.OFFICER,
        )
        self.apply_url = reverse('accounts:registration_apply')

    # ── 必填 ────────────────────────────────────────────

    def test_each_required_field_blocks_submission_when_blank(self):
        """七個必填欄位少任何一個都擋下，不建立紀錄"""
        for field in ('name', 'email', 'birth_date', 'address', 'phone', 'line_id', 'national_id'):
            with self.subTest(missing=field):
                self.client.post(self.apply_url, profile_post(
                    **{field: '', 'email': f'{field}@test.local'} if field != 'email' else {'email': ''}
                ))
                self.assertFalse(
                    self.Registration.objects.filter(name='測試人員').exists(),
                    f'{field} 空白時仍建立了紀錄',
                )

    def test_instrument_section_grad_year_are_optional(self):
        """樂器／聲部／畢業年份留空仍可送出（#13-1 改為選填）"""
        r = self.client.post(self.apply_url, profile_post(email='optional@test.local'))
        self.assertEqual(r.status_code, 302)
        reg = self.Registration.objects.get(email='optional@test.local')
        self.assertIsNone(reg.instrument)
        self.assertIsNone(reg.section)
        self.assertIsNone(reg.grad_year)

    def test_section_is_saved_when_provided(self):
        """Registration 新增的聲部欄位有收到就要存下來"""
        self.client.post(self.apply_url, profile_post(
            email='sec@test.local', section=self.section.pk,
        ))
        self.assertEqual(
            self.Registration.objects.get(email='sec@test.local').section, self.section
        )

    # ── 身分證字號 ──────────────────────────────────────

    def test_invalid_national_id_blocked(self):
        """證號格式錯誤應擋下（每組用不同 email，免得一組漏接汙染後面幾組）"""
        for i, bad in enumerate(('123456789', 'A12345678', 'A12345678X', 'ABC1234567')):
            with self.subTest(national_id=bad):
                email = f'bad{i}@test.local'
                self.client.post(self.apply_url, profile_post(
                    email=email, national_id=bad,
                ))
                self.assertFalse(self.Registration.objects.filter(email=email).exists())

    def test_residence_permit_number_accepted(self):
        """居留證統一證號（2 英文字母 + 8 數字）要收得下——團裡有港澳團員"""
        self.client.post(self.apply_url, profile_post(
            email='arc@test.local', national_id='AB12345678',
        ))
        self.assertEqual(
            self.Registration.objects.get(email='arc@test.local').national_id, 'AB12345678'
        )

    def test_officer_may_leave_national_id_blank(self):
        """幹部端可留空：既無身分證也無居留證的境外團員（公開申請頁仍必填）"""
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:registration_create'), profile_post(
            email='no_id@test.local', national_id='',
        ))
        self.assertEqual(
            self.Registration.objects.get(email='no_id@test.local').national_id, ''
        )

    def test_alumni_info_stored_as_typed(self):
        """入學年／科系原文照存，不自動拆成畢業年份（格式太雜，自動解析會產生錯資料）"""
        self.client.post(self.apply_url, profile_post(
            email='alumni@test.local', alumni_info='99級/織品系',
        ))
        reg = self.Registration.objects.get(email='alumni@test.local')
        self.assertEqual(reg.alumni_info, '99級/織品系')
        self.assertIsNone(reg.grad_year)

    def test_national_id_stored_uppercase(self):
        """小寫字首一律轉大寫，避免同號碼因大小寫被當成兩筆"""
        self.client.post(self.apply_url, profile_post(
            email='lower@test.local', national_id='a123456789',
        ))
        self.assertEqual(
            self.Registration.objects.get(email='lower@test.local').national_id, 'A123456789'
        )

    def test_masked_national_id_shows_last_four_only(self):
        """遮蔽值只留末四碼（列表／報表用）"""
        user = User.objects.create_user(
            username='masked', email='masked@test.local', password='x',
            name='遮蔽測試', national_id='A123456789',
        )
        self.assertEqual(user.masked_national_id, '******6789')

    def test_masked_national_id_empty_when_not_filled(self):
        """沒填身分證字號時遮蔽值為空字串，不會變成一排星號"""
        user = User.objects.create_user(
            username='nomask', email='nomask@test.local', password='x', name='未填',
        )
        self.assertEqual(user.masked_national_id, '')

    # ── 敏感欄位不外流 ──────────────────────────────────

    def test_directory_does_not_expose_sensitive_fields(self):
        """通訊錄不顯示身分證字號、住址、生日的完整值（決定一）"""
        User.objects.create_user(
            username='dir_member', email='dir_member@test.local', password='x',
            name='通訊錄測試', national_id='A123456789',
            address='新北市新莊區中正路 510 號', birth_date='2000-01-15',
        )
        self.client.force_login(self.officer)
        r = self.client.get(reverse('accounts:member_directory'))
        self.assertContains(r, '通訊錄測試')
        self.assertNotContains(r, 'A123456789')
        self.assertNotContains(r, '新北市新莊區中正路 510 號')

    def test_directory_report_does_not_expose_sensitive_fields(self):
        """名冊報表同樣不顯示敏感個資"""
        User.objects.create_user(
            username='rep_member', email='rep_member@test.local', password='x',
            name='報表測試', national_id='A123456789',
            address='新北市新莊區中正路 510 號',
        )
        self.client.force_login(self.officer)
        r = self.client.get(reverse('accounts:member_directory_report'))
        self.assertContains(r, '報表測試')
        self.assertNotContains(r, 'A123456789')
        self.assertNotContains(r, '新北市新莊區中正路 510 號')

    # ── 核准建帳號時整批帶過去 ──────────────────────────

    def test_approval_copies_sensitive_fields_to_user(self):
        """核准申請建立帳號時，四個新欄位要一起帶進 User，不能漏"""
        import datetime as dt
        reg = self.Registration.objects.create(
            name='核准測試', email='approve_copy@test.local',
            instrument=self.family, section=self.section, grad_year=2020,
            phone='0911222333', birth_date=dt.date(1999, 5, 20),
            address='台北市中正區某路 1 號', national_id='B234567890', line_id='line_abc',
        )
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:registration_review'), {
            'reg_id': reg.pk, 'action': 'approve',
        })
        user = User.objects.get(email='approve_copy@test.local')
        self.assertEqual(user.birth_date, dt.date(1999, 5, 20))
        self.assertEqual(user.address, '台北市中正區某路 1 號')
        self.assertEqual(user.national_id, 'B234567890')
        self.assertEqual(user.line_id, 'line_abc')
        self.assertEqual(user.section, self.section)
        # 申請單與帳號都存樂器族群，核准時直接帶過去
        self.assertEqual(user.instrument, self.family)
        self.assertEqual(user.alumni_info, reg.alumni_info)

    def test_approval_works_when_instrument_is_blank(self):
        """樂器改選填後，沒填樂器的申請也要能核准（不能在 reg.instrument.family 炸掉）"""
        reg = self.Registration.objects.create(
            name='沒填樂器', email='no_inst@test.local', phone='0911000000',
        )
        self.client.force_login(self.officer)
        self.client.post(reverse('accounts:registration_review'), {
            'reg_id': reg.pk, 'action': 'approve',
        })
        user = User.objects.get(email='no_inst@test.local')
        self.assertIsNone(user.instrument)

    # ── 既有帳號不被擋（決定三）──────────────────────────

    def test_existing_member_without_new_fields_can_use_system(self):
        """既有帳號這些欄位是空的，仍可正常登入使用（不做 middleware 強制補填）"""
        member = User.objects.create_user(
            username='legacy', email='legacy@test.local', password='testpass123',
            name='既有團員', role=User.Role.MEMBER,
        )
        self.client.force_login(member)
        self.assertEqual(self.client.get(reverse('public:index')).status_code, 200)
        self.assertEqual(self.client.get(reverse('accounts:profile')).status_code, 200)


class FieldEncryptionTest(TestCase):
    """#13-1 決定二：敏感個資在資料庫裡是密文"""

    SENSITIVE = ('national_id', 'address', 'birth_date')

    def setUp(self):
        import datetime as dt
        self.raw = {
            'national_id': 'A123456789',
            'address': '新北市新莊區中正路 510 號',
            'birth_date': dt.date(1999, 5, 20),
        }
        self.user = User.objects.create_user(
            username='enc_user', email='enc_user@test.local', password='x',
            name='加密測試', **self.raw,
        )

    def _raw_column(self, column, table='accounts_user', pk=None):
        """繞過 ORM 直接讀欄位原始內容——ORM 會自動解密，看不出有沒有真的加密。"""
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute(
                f'SELECT {column} FROM {table} WHERE id = %s', [pk or self.user.pk]
            )
            return cursor.fetchone()[0]

    def test_orm_returns_plaintext(self):
        """透過 ORM 讀出來是明文，view 與 template 不需要知道有加密這回事"""
        user = User.objects.get(pk=self.user.pk)
        for field, expected in self.raw.items():
            with self.subTest(field=field):
                self.assertEqual(getattr(user, field), expected)

    def test_database_stores_ciphertext(self):
        """資料庫裡存的不是明文——這是加密的重點，DB 或備份外流時才擋得住"""
        for field in self.SENSITIVE:
            with self.subTest(field=field):
                stored = self._raw_column(field)
                self.assertNotIn(str(self.raw[field]), stored)
                self.assertTrue(stored.startswith('gAAAAA'))   # Fernet 的密文前綴

    def test_blank_values_stay_blank(self):
        """沒填的欄位維持空字串，不加密——否則「沒填」在 DB 裡會看起來像有資料"""
        User.objects.create_user(
            username='enc_blank', email='enc_blank@test.local', password='x', name='沒填',
        )
        blank = User.objects.get(username='enc_blank')
        self.assertEqual(blank.national_id, '')
        self.assertEqual(blank.address, '')
        self.assertIsNone(blank.birth_date)

    def test_birth_date_round_trips_as_date_object(self):
        """生日存密文，但 Python 端仍拿得到 date 物件（不是字串）"""
        import datetime as dt
        user = User.objects.get(pk=self.user.pk)
        self.assertIsInstance(user.birth_date, dt.date)
        self.assertEqual(user.birth_date.year, 1999)

    def test_registration_fields_encrypted_too(self):
        """申請單的同三個欄位一樣加密——資料在核准前就已經存在 DB 裡了"""
        from .models import Registration
        reg = Registration.objects.create(
            name='申請人', email='enc_reg@test.local',
            national_id='B234567890', address='台北市中正區某路 1 號',
            birth_date='2000-03-15',
        )
        stored = self._raw_column('national_id', 'accounts_registration', reg.pk)
        self.assertNotIn('B234567890', stored)
        self.assertEqual(Registration.objects.get(pk=reg.pk).national_id, 'B234567890')

    def test_unreadable_value_does_not_crash(self):
        """換過金鑰或手動改過 DB 的壞資料回傳空字串，不讓整個列表 500"""
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute(
                'UPDATE accounts_user SET national_id = %s WHERE id = %s',
                ['這不是密文', self.user.pk],
            )
        self.assertEqual(User.objects.get(pk=self.user.pk).national_id, '')

    def test_masking_still_works_on_encrypted_field(self):
        """遮蔽是在解密後的值上做的，加密不影響末四碼顯示"""
        self.assertEqual(User.objects.get(pk=self.user.pk).masked_national_id, '******6789')

    def test_directory_still_hides_sensitive_data(self):
        """加密後通訊錄依然不外洩明文（可見範圍與加密是兩層，互補不重疊）"""
        officer = User.objects.create_user(
            username='enc_officer', email='enc_officer@test.local', password='x',
            name='幹部', role=User.Role.OFFICER,
        )
        self.client.force_login(officer)
        r = self.client.get(reverse('accounts:member_directory'))
        self.assertNotContains(r, 'A123456789')
        self.assertNotContains(r, '新北市新莊區中正路 510 號')


CSV_HEADER = (
    '時間戳記,姓名,身分證字號 Ex.A123456789,出生年月日,聯絡電話（手機）,'
    '電子信箱(Email),通訊地址,LINE ID 用於後續加入正式團員群組,'
    '輔大入學年 / 就讀科系,報名第一聲部,報名第二聲部(選填)'
)


def csv_upload(*rows, header=CSV_HEADER):
    """組一份 Google 表單樣式的 CSV 上傳檔（UTF-8 with BOM，與實際匯出一致）。"""
    from django.core.files.uploadedfile import SimpleUploadedFile
    content = (header + '\n' + '\n'.join(rows) + '\n').encode('utf-8-sig')
    return SimpleUploadedFile('responses.csv', content, content_type='text/csv')


class RegistrationImportTest(TestCase):
    """#11 校友名單批次匯入：CSV 解析、錯誤列報告、冪等、批次核准"""

    def setUp(self):
        from .models import InstrumentFamily, Registration
        self.Registration = Registration
        self.family = InstrumentFamily.objects.create(
            name='豎笛', category=InstrumentFamily.Category.WOODWIND
        )
        InstrumentFamily.objects.create(
            name='打擊樂', category=InstrumentFamily.Category.PERCUSSION
        )
        self.officer = User.objects.create_user(
            username='imp_officer', email='imp_officer@test.local', password='x',
            name='匯入幹部', role=User.Role.OFFICER,
        )
        self.member = User.objects.create_user(
            username='imp_member', email='imp_member@test.local', password='x',
            name='一般團員', role=User.Role.MEMBER,
        )
        self.url = reverse('accounts:registration_import')
        self.review_url = reverse('accounts:registration_review')

    def _upload(self, *rows, **kwargs):
        self.client.force_login(self.officer)
        return self.client.post(self.url, {'csv_file': csv_upload(*rows, **kwargs)})

    # ── 存取控制 ────────────────────────────────────────────

    def test_requires_officer(self):
        """一般團員不能匯入"""
        self.client.force_login(self.member)
        r = self.client.get(self.url, follow=True)
        self.assertContains(r, '權限不足')

    def test_unauthenticated_redirects(self):
        """未登入導向登入頁"""
        r = self.client.get(self.url)
        self.assertRedirects(r, f'/accounts/login/?next={self.url}', fetch_redirect_response=False)

    # ── 正常匯入 ────────────────────────────────────────────

    def test_import_creates_pending_registration(self):
        """匯入建立待審核的申請紀錄，不直接建帳號、不寄信"""
        from django.core import mail
        self._upload(
            '2026-08-21,林某某,A228977070,1990/6/10,0912361857,'
            'lin@test.local,新北市新莊區,line_lin,99級/織品系,豎笛,無'
        )
        reg = self.Registration.objects.get(email='lin@test.local')
        self.assertEqual(reg.status, self.Registration.Status.PENDING)
        self.assertEqual(reg.name, '林某某')
        self.assertEqual(reg.national_id, 'A228977070')
        self.assertEqual(reg.line_id, 'line_lin')
        self.assertEqual(reg.alumni_info, '99級/織品系')
        self.assertEqual(reg.instrument, self.family)
        self.assertFalse(User.objects.filter(email='lin@test.local').exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_instrument_alias_is_mapped(self):
        """「打擊樂器」要對到系統的「打擊樂」族群"""
        self._upload(
            '2026-08-21,鼓手,A123456789,1990/1/1,0900000000,'
            'drum@test.local,台北市,line_d,100級,打擊樂器,無'
        )
        self.assertEqual(
            self.Registration.objects.get(email='drum@test.local').instrument.name, '打擊樂'
        )

    def test_unknown_instrument_left_blank_and_reported(self):
        """對不上的樂器留空並列在備註，不猜也不擋匯入（樂器是選填）"""
        r = self._upload(
            '2026-08-21,某人,A123456789,1990/1/1,0900000000,'
            'unknown@test.local,台北市,line_u,100級,月琴,無'
        )
        self.assertIsNone(self.Registration.objects.get(email='unknown@test.local').instrument)
        self.assertContains(r, '對不上系統樂器族群')

    def test_date_formats_parsed(self):
        """表單的日期格式不統一，斜線與橫線都要吃得下"""
        import datetime as dt
        self._upload(
            '2026-08-21,甲,A123456789,1990/6/10,0900000001,a@test.local,北市,l1,99級,豎笛,無',
            '2026-08-21,乙,B123456789,1991-07-11,0900000002,b@test.local,北市,l2,99級,豎笛,無',
        )
        self.assertEqual(self.Registration.objects.get(email='a@test.local').birth_date,
                         dt.date(1990, 6, 10))
        self.assertEqual(self.Registration.objects.get(email='b@test.local').birth_date,
                         dt.date(1991, 7, 11))

    # ── 錯誤列一律報告、不靜默略過 ──────────────────────────

    def test_row_without_email_is_skipped_with_reason(self):
        """缺 Email 的列略過並說明原因——這是實際回覆裡最常見的缺漏"""
        r = self._upload(
            '2026-08-21,沒信箱的人,A123456789,1990/1/1,0900000000,,台北市,line_x,99級,豎笛,無'
        )
        self.assertEqual(self.Registration.objects.count(), 0)
        self.assertContains(r, '缺 Email')
        self.assertContains(r, '沒信箱的人')

    def test_duplicate_email_within_file_skipped(self):
        """同一份檔案裡 Email 重複，只收第一筆"""
        r = self._upload(
            '2026-08-21,第一次,A123456789,1990/1/1,0900000001,same@test.local,北市,l1,99級,豎笛,無',
            '2026-08-22,第二次,A123456789,1990/1/1,0900000002,same@test.local,北市,l2,99級,豎笛,無',
        )
        self.assertEqual(self.Registration.objects.filter(email='same@test.local').count(), 1)
        self.assertContains(r, 'Email 重複')

    def test_email_with_existing_account_skipped(self):
        """已有系統帳號的 Email 不重複建申請"""
        r = self._upload(
            '2026-08-21,已有帳號,A123456789,1990/1/1,0900000000,'
            'imp_member@test.local,北市,l1,99級,豎笛,無'
        )
        self.assertEqual(self.Registration.objects.count(), 0)
        self.assertContains(r, '已有系統帳號')

    def test_reimporting_same_file_is_idempotent(self):
        """重複匯入同一份檔案不會產生重複資料——幹部修好錯誤列後可整份重傳"""
        row = ('2026-08-21,冪等測試,A123456789,1990/1/1,0900000000,'
               'idem@test.local,北市,l1,99級,豎笛,無')
        self._upload(row)
        r = self._upload(row)
        self.assertEqual(self.Registration.objects.filter(email='idem@test.local').count(), 1)
        self.assertContains(r, '已有申請紀錄')

    def test_missing_required_column_rejects_whole_file(self):
        """缺必要欄位是整份檔案的問題，不是單列問題"""
        r = self._upload('2026-08-21,某人', header='時間戳記,姓名')
        self.assertContains(r, '找不到「電子信箱」欄位')
        self.assertEqual(self.Registration.objects.count(), 0)

    def test_blank_lines_ignored(self):
        """空白列略過，不當成錯誤"""
        r = self._upload(
            '2026-08-21,有資料,A123456789,1990/1/1,0900000000,ok@test.local,北市,l1,99級,豎笛,無',
            ',,,,,,,,,,',
        )
        self.assertEqual(self.Registration.objects.count(), 1)
        self.assertNotContains(r, '缺姓名')

    # ── 批次核准 ────────────────────────────────────────────

    def _make_pending(self, email, name='待核准'):
        return self.Registration.objects.create(
            name=name, email=email, phone='0900000000',
            instrument=self.family, national_id='A123456789',
        )

    def test_bulk_approve_creates_accounts_and_sends_mail(self):
        """批次核准建立帳號並寄出臨時密碼信"""
        from django.core import mail
        a = self._make_pending('bulk_a@test.local', '甲')
        b = self._make_pending('bulk_b@test.local', '乙')
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {
            'action': 'bulk_approve', 'reg_ids': [a.pk, b.pk],
        })
        self.assertTrue(User.objects.filter(email='bulk_a@test.local').exists())
        self.assertTrue(User.objects.filter(email='bulk_b@test.local').exists())
        a.refresh_from_db()
        self.assertEqual(a.status, self.Registration.Status.APPROVED)
        self.assertEqual(a.reviewed_by, self.officer)
        self.assertEqual(len(mail.outbox), 2)

    def test_bulk_approve_copies_sensitive_fields(self):
        """批次核准與單筆核准走同一套邏輯，敏感欄位一樣要帶進帳號"""
        reg = self._make_pending('bulk_copy@test.local')
        reg.address = '新北市新莊區中正路 510 號'
        reg.line_id = 'copy_line'
        reg.save()
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'action': 'bulk_approve', 'reg_ids': [reg.pk]})
        user = User.objects.get(email='bulk_copy@test.local')
        self.assertEqual(user.national_id, 'A123456789')
        self.assertEqual(user.address, '新北市新莊區中正路 510 號')
        self.assertEqual(user.line_id, 'copy_line')

    def test_bulk_approve_one_failure_does_not_block_others(self):
        """一筆失敗不影響其他筆——300 筆裡有幾筆撞號是常態，整批 rollback 幫不上忙"""
        ok = self._make_pending('bulk_ok@test.local', '正常')
        clash = self._make_pending('imp_member@test.local', '撞號')
        self.client.force_login(self.officer)
        r = self.client.post(self.review_url, {
            'action': 'bulk_approve', 'reg_ids': [ok.pk, clash.pk],
        }, follow=True)
        self.assertTrue(User.objects.filter(email='bulk_ok@test.local').exists())
        clash.refresh_from_db()
        self.assertEqual(clash.status, self.Registration.Status.PENDING)
        self.assertContains(r, '撞號')

    def test_bulk_approve_without_selection_warns(self):
        """沒勾任何一筆就送出要給提示，不要靜默無事發生"""
        self.client.force_login(self.officer)
        r = self.client.post(self.review_url, {'action': 'bulk_approve'}, follow=True)
        self.assertContains(r, '請先勾選')

    def test_bulk_approve_requires_officer(self):
        """一般團員不能批次核准"""
        reg = self._make_pending('bulk_perm@test.local')
        self.client.force_login(self.member)
        self.client.post(self.review_url, {'action': 'bulk_approve', 'reg_ids': [reg.pk]})
        self.assertFalse(User.objects.filter(email='bulk_perm@test.local').exists())


class StudentFlagTest(TestCase):
    """團員「學生」標記（學生團費適用）：幹部可在新增／編輯團員時勾選，與角色分開"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='stu_officer', password='x', name='學生標記幹部',
            email='stu_officer@test.local', role=User.Role.OFFICER,
        )
        self.member = User.objects.create_user(
            username='stu_member', password='x', name='學生團員',
            email='stu_member@test.local', role=User.Role.MEMBER,
        )
        self.client.force_login(self.officer)

    def test_default_not_student(self):
        """新帳號預設不是學生"""
        self.assertFalse(self.member.is_student)

    def test_edit_checks_and_unchecks_student(self):
        """編輯團員：勾選設為學生、取消勾選設回非學生；勾選狀態會預先帶入表單"""
        url = reverse('accounts:member_edit', args=[self.member.pk])
        self.client.post(url, profile_post(name='學生團員', email='stu_member@test.local',
                                           role='member', is_student='1'))
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_student)
        self.assertTrue(self.client.get(url).context['form_data']['is_student'])

        self.client.post(url, profile_post(name='學生團員', email='stu_member@test.local', role='member'))
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_student)

    def test_student_can_also_be_officer(self):
        """學生與角色互不影響：幹部也可以是學生"""
        url = reverse('accounts:member_edit', args=[self.member.pk])
        self.client.post(url, profile_post(name='學生團員', email='stu_member@test.local',
                                           role='officer', is_student='1'))
        self.member.refresh_from_db()
        self.assertEqual((self.member.role, self.member.is_student), (User.Role.OFFICER, True))

    def test_create_with_student(self):
        """新增團員時勾選學生"""
        self.client.post(reverse('accounts:member_create'), profile_post(
            name='新學生', email='new_student@test.local', is_student='1',
        ))
        self.assertTrue(User.objects.get(email='new_student@test.local').is_student)


class GoogleLoginTest(TestCase):
    """Google 帳號登入：只登入既有帳號、以已驗證 email 首次綁定 sub、state/nonce 防護"""

    CLIENT_ID = 'test-client-id.apps.googleusercontent.com'

    def setUp(self):
        self.user = User.objects.create_user(
            username='gmember', email='Member@Gmail.com', password='testpass123',
            name='Google 團員', role=User.Role.MEMBER,
        )
        self.login_url = reverse('accounts:login')
        self.start_url = reverse('accounts:google_login')
        self.callback_url = reverse('accounts:google_callback')
        patcher = override_settings(
            GOOGLE_OAUTH_CLIENT_ID=self.CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET='secret',
        )
        patcher.enable()
        self.addCleanup(patcher.disable)

    def _start(self, next_url=None):
        """走第一步，回傳 session 裡存的 state / nonce。"""
        url = self.start_url + (f'?next={next_url}' if next_url else '')
        r = self.client.get(url)
        self.assertEqual(r.status_code, 302)
        return r, self.client.session['google_oauth']

    def _claims(self, nonce, **overrides):
        claims = {
            'iss': 'https://accounts.google.com', 'aud': self.CLIENT_ID,
            'exp': time.time() + 300, 'sub': 'google-sub-001', 'nonce': nonce,
            'email': 'member@gmail.com', 'email_verified': True,
        }
        claims.update(overrides)
        return claims

    def _callback(self, stored, claims=None, state=None):
        with mock.patch('apps.accounts.google_auth._exchange_code', return_value=claims) as m:
            r = self.client.get(self.callback_url, {
                'state': stored['state'] if state is None else state, 'code': 'auth-code',
            })
        return r, m

    # ── 開關與第一步 ─────────────────────────────────────────

    def test_disabled_without_credentials(self):
        """沒設 client id/secret：按鈕不顯示、兩個網址 404"""
        with override_settings(GOOGLE_OAUTH_CLIENT_ID='', GOOGLE_OAUTH_CLIENT_SECRET=''):
            self.assertNotContains(self.client.get(self.login_url), '使用 Google 帳號登入')
            self.assertEqual(self.client.get(self.start_url).status_code, 404)
            self.assertEqual(self.client.get(self.callback_url).status_code, 404)

    def test_login_page_shows_button_when_enabled(self):
        """設定齊全時登入頁顯示 Google 按鈕"""
        self.assertContains(self.client.get(self.login_url), '使用 Google 帳號登入')

    def test_start_redirects_to_google_with_pkce(self):
        """第一步導向 Google，帶 state / nonce / PKCE / 正確 redirect_uri"""
        r, stored = self._start()
        parsed = urllib.parse.urlparse(r['Location'])
        params = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(parsed.netloc, 'accounts.google.com')
        self.assertEqual(params['client_id'], [self.CLIENT_ID])
        self.assertEqual(params['state'], [stored['state']])
        self.assertEqual(params['nonce'], [stored['nonce']])
        self.assertEqual(params['code_challenge_method'], ['S256'])
        self.assertEqual(params['redirect_uri'], ['http://testserver' + self.callback_url])

    # ── 成功路徑 ─────────────────────────────────────────────

    def test_first_login_binds_by_verified_email(self):
        """首次登入：email 不分大小寫比對成功 → 登入並寫入 google_sub"""
        _, stored = self._start()
        r, m = self._callback(stored, self._claims(stored['nonce']))
        self.assertRedirects(r, '/', fetch_redirect_response=False)
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)
        self.user.refresh_from_db()
        self.assertEqual(self.user.google_sub, 'google-sub-001')
        # PKCE verifier 有傳給換 token 的步驟
        self.assertEqual(m.call_args.args[2], stored['verifier'])

    def test_bound_user_matched_by_sub_even_if_email_changed(self):
        """已綁定：只認 sub，Google 那邊的 email 改了照樣登入"""
        self.user.google_sub = 'google-sub-001'
        self.user.save()
        _, stored = self._start()
        self._callback(stored, self._claims(stored['nonce'], email='new@gmail.com'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)

    def test_next_is_honoured_and_validated(self):
        """登入後回到 next；外站網址一律改回首頁"""
        _, stored = self._start(next_url='/events/')
        r, _ = self._callback(stored, self._claims(stored['nonce']))
        self.assertEqual(r['Location'], '/events/')

        self.client.logout()
        _, stored = self._start(next_url='https://evil.example.com/')
        r, _ = self._callback(stored, self._claims(stored['nonce']))
        self.assertEqual(r['Location'], '/')

    # ── 拒絕路徑 ─────────────────────────────────────────────

    def _assert_rejected(self, r):
        self.assertRedirects(r, self.login_url, fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_unknown_email_rejected_and_no_account_created(self):
        """比對不到團員資料：拒絕，且不會自動建帳號"""
        _, stored = self._start()
        count = User.objects.count()
        r, _ = self._callback(stored, self._claims(stored['nonce'], email='stranger@gmail.com'))
        self._assert_rejected(r)
        self.assertEqual(User.objects.count(), count)

    def test_unverified_email_rejected(self):
        """Google 未驗證的 email 不拿來比對"""
        _, stored = self._start()
        r, _ = self._callback(stored, self._claims(stored['nonce'], email_verified=False))
        self._assert_rejected(r)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.google_sub)

    def test_user_bound_to_other_google_account_not_rebound(self):
        """團員已綁別的 Google 帳號：不自動改綁"""
        self.user.google_sub = 'another-sub'
        self.user.save()
        _, stored = self._start()
        r, _ = self._callback(stored, self._claims(stored['nonce']))
        self._assert_rejected(r)
        self.user.refresh_from_db()
        self.assertEqual(self.user.google_sub, 'another-sub')

    def test_inactive_user_rejected(self):
        """停用帳號不能用 Google 登入"""
        self.user.is_active = False
        self.user.save()
        _, stored = self._start()
        r, _ = self._callback(stored, self._claims(stored['nonce']))
        self._assert_rejected(r)

    def test_guest_rejected_and_not_bound(self):
        """槍手（role=guest）即使 email 相符或已有綁定，也不能用 Google 登入"""
        self.user.role = User.Role.GUEST
        self.user.save()
        _, stored = self._start()
        r, _ = self._callback(stored, self._claims(stored['nonce']))
        self._assert_rejected(r)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.google_sub)

        self.user.google_sub = 'google-sub-001'
        self.user.save()
        _, stored = self._start()
        r, _ = self._callback(stored, self._claims(stored['nonce']))
        self._assert_rejected(r)

    def test_state_mismatch_rejected_without_token_exchange(self):
        """state 不符：直接拒絕，不去換 token"""
        _, stored = self._start()
        r, m = self._callback(stored, self._claims(stored['nonce']), state='forged')
        self._assert_rejected(r)
        m.assert_not_called()

    def test_callback_without_session_rejected(self):
        """沒走第一步就直接打 callback：拒絕"""
        r, m = self._callback({'state': 'x'}, None)
        self._assert_rejected(r)
        m.assert_not_called()

    def test_nonce_mismatch_rejected(self):
        """id_token 的 nonce 與 session 不符：拒絕"""
        _, stored = self._start()
        r, _ = self._callback(stored, self._claims('wrong-nonce'))
        self._assert_rejected(r)

    def test_user_cancelled_on_google(self):
        """使用者在 Google 頁面取消：回登入頁"""
        self._start()
        r = self.client.get(self.callback_url, {'error': 'access_denied'})
        self._assert_rejected(r)

    # ── id_token 驗證 ────────────────────────────────────────

    def _id_token(self, **claims):
        body = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b'=').decode()
        return f'header.{body}.signature'

    # ── 個人資料頁手動綁定 / 解除 ────────────────────────────

    def _start_link(self):
        r = self.client.post(reverse('accounts:google_link'))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('https://accounts.google.com/'))
        return self.client.session['google_oauth']

    def test_link_binds_any_google_account_to_current_user(self):
        """已登入者可綁定 email 不同的 Google 帳號，之後能用它登入"""
        self.client.force_login(self.user)
        stored = self._start_link()
        r, _ = self._callback(stored, self._claims(
            stored['nonce'], sub='personal-sub', email='someone-else@gmail.com'))
        self.assertRedirects(r, reverse('accounts:profile'), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual(self.user.google_sub, 'personal-sub')

        self.client.logout()
        _, stored = self._start()
        self._callback(stored, self._claims(stored['nonce'], sub='personal-sub',
                                            email='someone-else@gmail.com'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)

    def test_link_rejects_google_account_owned_by_other_user(self):
        """Google 帳號已綁在別人身上：不可搶綁"""
        User.objects.create_user(username='other', email='o@test.local', password='x',
                                 name='別人', google_sub='taken-sub')
        self.client.force_login(self.user)
        stored = self._start_link()
        self._callback(stored, self._claims(stored['nonce'], sub='taken-sub'))
        self.user.refresh_from_db()
        self.assertIsNone(self.user.google_sub)

    def test_link_requires_login_and_post(self):
        """綁定需登入、且只收 POST"""
        url = reverse('accounts:google_link')
        self.assertEqual(self.client.post(url).status_code, 302)  # 導去登入
        self.assertNotIn('google_oauth', self.client.session)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_unlink_clears_google_sub(self):
        """解除綁定清空 google_sub；個人資料頁依狀態顯示按鈕"""
        self.user.google_sub = 'google-sub-001'
        self.user.save()
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('accounts:profile')), '解除綁定')
        self.client.post(reverse('accounts:google_unlink'))
        self.user.refresh_from_db()
        self.assertIsNone(self.user.google_sub)
        self.assertContains(self.client.get(reverse('accounts:profile')), '綁定 Google 帳號')

    def test_decode_id_token_validates_claims(self):
        """iss / aud / exp 任一不符都拋 GoogleAuthError"""
        from .google_auth import GoogleAuthError, _decode_id_token
        good = self._claims('n')
        self.assertEqual(_decode_id_token(self._id_token(**good))['sub'], 'google-sub-001')
        for bad in ({'iss': 'https://evil.example.com'}, {'aud': 'other-client'},
                    {'exp': time.time() - 10}, {'sub': ''}):
            with self.subTest(bad=bad), self.assertRaises(GoogleAuthError):
                _decode_id_token(self._id_token(**{**good, **bad}))


class TempPasswordEmailTest(TestCase):
    """帳號密碼信附上網站登入網址（取自 .env 的 SITE_URL，換網址只改 .env）"""

    def setUp(self):
        self.user = User.objects.create_user(
            username='site_url_test', email='site_url@test.local', password='x',
            name='網址測試員', role=User.Role.MEMBER,
        )

    def _send(self):
        from .utils import send_temp_password_email
        self.assertTrue(send_temp_password_email(self.user, 'site_url_test', 'TempPass99'))
        return mail.outbox[-1].body

    @override_settings(SITE_URL='https://fjcwo.example.org')
    def test_includes_login_url_when_site_url_set(self):
        """有設 SITE_URL：信裡附上「網址＋登入頁路徑」，帳號與臨時密碼照常附上"""
        body = self._send()
        self.assertIn('登入網址：https://fjcwo.example.org/accounts/login/', body)
        self.assertIn('site_url_test', body)
        self.assertIn('TempPass99', body)

    @override_settings(SITE_URL='')
    def test_omits_login_url_when_site_url_empty(self):
        """沒設 SITE_URL：不附網址那一行，也不亂猜網址"""
        body = self._send()
        self.assertNotIn('登入網址', body)
        self.assertIn('TempPass99', body)


@override_settings(SITE_URL='https://band.example.test')
class ForgotPasswordTest(TestCase):
    """忘記密碼：寄重設連結（不是直接改密碼）、不透露 Email 是否存在、限槍手與次數、點連結設定新密碼"""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(
            username='forgot_member', email='Forgot@Test.local', password='Old-pass-123',
            name='忘記密碼團員', role=User.Role.MEMBER, must_change_password=True)
        self.url = reverse('accounts:password_reset')

    def _link(self):
        import re

        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r'https://band\.example\.test(/accounts/password/reset/\S+/)', mail.outbox[0].body)
        self.assertIsNotNone(match, mail.outbox[0].body)
        return match.group(1)

    def test_login_page_links_to_forgot_password(self):
        """登入頁有「忘記密碼？」連結，頁面不需登入"""
        self.assertContains(self.client.get(reverse('accounts:login')), self.url)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_sends_link_with_username_and_keeps_password(self):
        """Email 不分大小寫比對；信裡有 SITE_URL 開頭的連結與帳號；寄信時密碼還沒改"""
        r = self.client.post(self.url, {'email': 'forgot@test.local'})
        self.assertRedirects(r, reverse('accounts:password_reset_sent'))
        self.assertIn('forgot_member', mail.outbox[0].body)
        self.assertIn('重設密碼', mail.outbox[0].subject)
        self._link()
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Old-pass-123'))

    def test_unknown_email_same_response_no_mail(self):
        """查無此 Email：畫面一樣導到「已寄出」，但不寄信（不透露哪些 Email 是團員）"""
        r = self.client.post(self.url, {'email': 'nobody@test.local'})
        self.assertRedirects(r, reverse('accounts:password_reset_sent'))
        self.assertEqual(len(mail.outbox), 0)

    def test_guest_and_inactive_get_no_mail(self):
        """槍手與已退團不寄"""
        User.objects.create_user(username='fp_guest', email='guest@test.local', password='x',
                                 name='槍手', role=User.Role.GUEST)
        User.objects.create_user(username='fp_left', email='left@test.local', password='x',
                                 name='退團', is_active=False)
        self.client.post(self.url, {'email': 'guest@test.local'})
        self.client.post(self.url, {'email': 'left@test.local'})
        self.assertEqual(len(mail.outbox), 0)

    def test_rate_limited_per_email(self):
        """同一 Email 一小時最多寄 3 封，超過畫面照常但不寄"""
        for _ in range(5):
            r = self.client.post(self.url, {'email': 'forgot@test.local'})
            self.assertRedirects(r, reverse('accounts:password_reset_sent'))
        self.assertEqual(len(mail.outbox), 3)

    def test_set_new_password_via_link(self):
        """點連結設定新密碼：密碼更新、清掉強制改密碼、解除登入鎖定，可用新密碼登入；連結用過即失效"""
        from . import login_throttle

        for _ in range(login_throttle.MAX_FAILURES):
            login_throttle.record_failure('forgot_member')
        self.assertTrue(login_throttle.is_locked('forgot_member'))
        self.client.post(self.url, {'email': 'forgot@test.local'})
        link = self._link()
        r = self.client.get(link)          # Django 先把 token 換進 session，再導到 set-password 網址
        set_url = r['Location']
        r = self.client.get(set_url)
        self.assertContains(r, 'forgot_member')
        r = self.client.post(set_url, {'new_password1': 'Brand-new-456', 'new_password2': 'Brand-new-456'})
        self.assertRedirects(r, reverse('accounts:password_reset_complete'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Brand-new-456'))
        self.assertFalse(self.user.must_change_password)
        self.assertFalse(login_throttle.is_locked('forgot_member'))
        self.assertTrue(self.client.login(username='forgot_member', password='Brand-new-456'))
        self.client.logout()
        r = self.client.get(link, follow=True)
        self.assertContains(r, '連結已失效')

    def test_bad_token_shows_invalid(self):
        """亂改的連結顯示失效，提供重新申請"""
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode

        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        r = self.client.get(reverse('accounts:password_reset_confirm', args=[uid, 'bad-token']))
        self.assertContains(r, '連結已失效')

    def test_mail_failure_does_not_500(self):
        """寄信失敗不會變成錯誤頁，畫面照常"""
        with mock.patch('django.core.mail.EmailMultiAlternatives.send', side_effect=OSError('smtp down')):
            r = self.client.post(self.url, {'email': 'forgot@test.local'})
        self.assertRedirects(r, reverse('accounts:password_reset_sent'))


class CsrfFailureTest(TestCase):
    """CSRF 驗證失敗：登入頁過期導回重新登入、已登入直接放行、其他表單顯示中文說明；登入頁不被快取"""

    def setUp(self):
        from django.test import Client

        from django.core.cache import cache
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(
            username='csrf_member', email='csrf@test.local', password='Pass-word-123', name='CSRF 團員')
        self.client = Client(enforce_csrf_checks=True)
        self.login_url = reverse('accounts:login')

    def _stale_post(self, url, data):
        """模擬舊頁面：瀏覽器有 CSRF cookie，但表單裡的碼是舊的（已被換掉）"""
        self.client.get(self.login_url)          # 拿到 csrftoken cookie
        return self.client.post(url, {**data, 'csrfmiddlewaretoken': 'x' * 64})

    def test_login_page_not_cached(self):
        """登入頁帶 no-store，按上一頁時瀏覽器會重新載入、拿到新的 CSRF 碼"""
        r = self.client.get(self.login_url)
        self.assertIn('no-store', r['Cache-Control'])

    def test_stale_login_form_redirects_back_with_message(self):
        """舊登入頁送出：不顯示 403，導回新的登入頁（保留 next）並提示再登入一次；沒有登入成功"""
        r = self._stale_post(self.login_url + '?next=/events/',
                             {'username': 'csrf_member', 'password': 'Pass-word-123'})
        self.assertRedirects(r, self.login_url + '?next=%2Fevents%2F', fetch_redirect_response=False)
        r = self.client.get(r['Location'])
        self.assertContains(r, '登入頁已過期')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_stale_login_form_when_already_logged_in_goes_through(self):
        """另一個分頁已經登入：舊登入頁送出直接放行到目的頁"""
        self.client.force_login(self.user)
        r = self._stale_post(self.login_url + '?next=/events/',
                             {'username': 'csrf_member', 'password': 'Pass-word-123'})
        self.assertRedirects(r, '/events/', fetch_redirect_response=False)

    def test_external_next_is_ignored(self):
        """next 指向外站時不跟著跳"""
        self.client.force_login(self.user)
        r = self._stale_post(self.login_url + '?next=https://evil.example/', {'username': 'x', 'password': 'y'})
        self.assertRedirects(r, '/', fetch_redirect_response=False)

    def test_other_forms_show_friendly_403(self):
        """其他表單 CSRF 失敗：維持 403、不重送，顯示中文說明"""
        self.client.force_login(self.user)
        r = self._stale_post(reverse('accounts:profile'), {'name': '改名'})
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, '頁面已過期', status_code=403)
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, 'CSRF 團員')

    def test_valid_login_still_works(self):
        """正常登入（帶正確 CSRF 碼）不受影響"""
        self.client.get(self.login_url)
        token = self.client.cookies['csrftoken'].value
        r = self.client.post(self.login_url, {'username': 'csrf_member', 'password': 'Pass-word-123',
                                              'csrfmiddlewaretoken': token})
        self.assertRedirects(r, '/', fetch_redirect_response=False)
