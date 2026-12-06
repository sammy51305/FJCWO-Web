from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import datetime, timedelta

from apps.accounts.models import SectionType, User
from apps.public.models import Venue
from .models import (
    LeaveRequest, PerformanceAttendance, PerformanceEvent,
    Rehearsal, RehearsalAttendance,
)


class LeaveRequestTestCase(TestCase):
    """請假申請功能整合測試"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='test_member',
            email='member@test.local',
            password='testpass123',
            name='測試團員',
            role=User.Role.MEMBER,
        )
        self.officer = User.objects.create_user(
            username='test_officer',
            email='officer@test.local',
            password='testpass123',
            name='測試幹部',
            role=User.Role.OFFICER,
        )
        self.admin = User.objects.create_user(
            username='test_admin',
            email='admin@test.local',
            password='testpass123',
            name='測試管理員',
            role=User.Role.ADMIN,
        )
        self.venue = Venue.objects.create(name='測試場地', type='rehearsal')
        self.event = PerformanceEvent.objects.create(
            name='測試音樂會',
            type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.venue,
        )
        self.rehearsal = Rehearsal.objects.create(
            event=self.event,
            sequence=1,
            date=timezone.now() + timedelta(days=7),
            venue=self.venue,
        )
        self.leave_url = reverse('events:leave_request_create', args=[self.rehearsal.pk])
        self.mine_url = reverse('events:my_attendance')
        self.review_url = reverse('events:leave_review_list')

    # ── T01 存取控制 ────────────────────────────────────────

    def test_unauthenticated_redirects_to_login(self):
        """未登入應導向登入頁"""
        r = self.client.get(self.leave_url)
        self.assertRedirects(r, f'/accounts/login/?next={self.leave_url}', fetch_redirect_response=False)

    def test_unauthenticated_mine_redirects(self):
        """未登入存取我的請假應導向登入頁"""
        r = self.client.get(self.mine_url)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    # ── T02 申請表單顯示 ─────────────────────────────────────

    def test_member_can_view_leave_form(self):
        """member 可看到申請表單"""
        self.client.force_login(self.member)
        r = self.client.get(self.leave_url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '請假原因')

    def test_form_shows_rehearsal_info(self):
        """申請表單顯示排練資訊"""
        self.client.force_login(self.member)
        r = self.client.get(self.leave_url)
        self.assertContains(r, self.event.name)

    # ── T02b 分部長提示（#13-9）──────────────────────────────

    def test_form_shows_section_leader_reminder(self):
        """
        #13-9：請假表單要提醒團員另外通知分部長。
        系統只把申請送到幹部審核，不會通知分部長（分部長本身系統還沒有這個概念，見 #14）。
        """
        self.client.force_login(self.member)
        r = self.client.get(self.leave_url)
        self.assertContains(r, '記得另外通知自己的分部長')

    def test_success_message_repeats_section_leader_reminder(self):
        """送出後導向請假紀錄頁，提示要再講一次——表單上那則已隨頁面離開"""
        self.client.force_login(self.member)
        r = self.client.post(self.leave_url, {'reason': '有考試'}, follow=True)
        self.assertContains(r, '記得另外通知自己的分部長')

    # ── T03 送出空白原因 ─────────────────────────────────────

    def test_empty_reason_is_rejected(self):
        """空白原因不建立資料，停留在表單"""
        self.client.force_login(self.member)
        r = self.client.post(self.leave_url, {'reason': ''})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 0)

    def test_whitespace_reason_is_rejected(self):
        """純空白原因不建立資料"""
        self.client.force_login(self.member)
        r = self.client.post(self.leave_url, {'reason': '   '})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 0)

    # ── T04 正常送出 ─────────────────────────────────────────

    def test_valid_leave_request_created(self):
        """正常送出建立 LeaveRequest，初始狀態為 pending"""
        self.client.force_login(self.member)
        r = self.client.post(self.leave_url, {'reason': '有考試，無法出席'})
        self.assertRedirects(r, self.mine_url, fetch_redirect_response=False)
        self.assertEqual(LeaveRequest.objects.count(), 1)
        leave = LeaveRequest.objects.get()
        self.assertEqual(leave.member, self.member)
        self.assertEqual(leave.rehearsal, self.rehearsal)
        self.assertEqual(leave.reason, '有考試，無法出席')
        self.assertEqual(leave.status, LeaveRequest.Status.PENDING)

    # ── T05 重複申請 ─────────────────────────────────────────

    def test_duplicate_request_blocked(self):
        """同一排練不能重複申請"""
        self.client.force_login(self.member)
        self.client.post(self.leave_url, {'reason': '第一次申請'})
        r = self.client.post(self.leave_url, {'reason': '重複申請'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 1)

    # ── T06 我的請假紀錄 ─────────────────────────────────────

    def test_my_attendance_shows_own_leave(self):
        """我的出席：近期排練顯示自己的請假原因與狀態，看不到別人的"""
        LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='我的請假原因')
        self.client.force_login(self.member)
        r = self.client.get(self.mine_url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '我的請假原因')
        self.assertContains(r, '請假・待審核')

    def test_my_attendance_without_leave_offers_apply(self):
        """沒有申請時，近期排練顯示「申請請假」"""
        self.client.force_login(self.member)
        r = self.client.get(self.mine_url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, reverse('events:leave_request_create', args=[self.rehearsal.pk]))

    # ── T07 member 無法進審核頁 ──────────────────────────────

    def test_member_cannot_access_review_page(self):
        """一般 member 存取審核頁應被導向演出活動列表"""
        self.client.force_login(self.member)
        r = self.client.get(self.review_url)
        self.assertRedirects(r, reverse('events:event_list'), fetch_redirect_response=False)

    # ── T08 幹部可進審核頁 ───────────────────────────────────

    def test_officer_can_view_review_page(self):
        """幹部可進入審核頁"""
        self.client.force_login(self.officer)
        r = self.client.get(self.review_url)
        self.assertEqual(r.status_code, 200)

    def test_review_page_shows_pending_requests(self):
        """審核頁顯示待審核申請"""
        LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='待審核測試')
        self.client.force_login(self.officer)
        r = self.client.get(self.review_url)
        self.assertContains(r, '待審核測試')

    # ── T09 幹部核准 ─────────────────────────────────────────

    def test_officer_can_approve(self):
        """幹部核准後狀態變 approved，記錄 reviewed_by 與 reviewed_at"""
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='請假')
        self.client.force_login(self.officer)
        r = self.client.post(self.review_url, {'leave_id': leave.pk, 'action': 'approve'})
        self.assertRedirects(r, self.review_url, fetch_redirect_response=False)
        leave.refresh_from_db()
        self.assertEqual(leave.status, LeaveRequest.Status.APPROVED)
        self.assertEqual(leave.reviewed_by, self.officer)
        self.assertIsNotNone(leave.reviewed_at)

    # ── T10 幹部拒絕 ─────────────────────────────────────────

    def test_officer_can_reject(self):
        """幹部拒絕後狀態變 rejected"""
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='請假')
        self.client.force_login(self.officer)
        r = self.client.post(self.review_url, {'leave_id': leave.pk, 'action': 'reject'})
        self.assertRedirects(r, self.review_url, fetch_redirect_response=False)
        leave.refresh_from_db()
        self.assertEqual(leave.status, LeaveRequest.Status.REJECTED)
        self.assertEqual(leave.reviewed_by, self.officer)

    def test_approve_marks_result_unseen(self):
        """核准後 result_seen 應變 False，讓首頁能偵測到這是團員還沒看過的新結果"""
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='請假')
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'leave_id': leave.pk, 'action': 'approve'})
        leave.refresh_from_db()
        self.assertFalse(leave.result_seen)

    def test_reject_marks_result_unseen(self):
        """拒絕後 result_seen 應變 False"""
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='請假')
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'leave_id': leave.pk, 'action': 'reject'})
        leave.refresh_from_db()
        self.assertFalse(leave.result_seen)

    # ── 刪除請假紀錄：限管理員 ───────────────────────────────

    def test_officer_cannot_delete_leave(self):
        """一般幹部無法刪除請假紀錄"""
        leave = LeaveRequest.objects.create(
            member=self.member, rehearsal=self.rehearsal, reason='請假',
            status=LeaveRequest.Status.APPROVED,
        )
        self.client.force_login(self.officer)
        r = self.client.post(reverse('events:leave_delete', args=[leave.pk]), follow=True)
        self.assertTrue(LeaveRequest.objects.filter(pk=leave.pk).exists())
        self.assertContains(r, '權限不足')

    def test_admin_can_delete_leave(self):
        """管理員可刪除請假紀錄"""
        leave = LeaveRequest.objects.create(
            member=self.member, rehearsal=self.rehearsal, reason='請假',
            status=LeaveRequest.Status.APPROVED,
        )
        self.client.force_login(self.admin)
        self.client.post(reverse('events:leave_delete', args=[leave.pk]))
        self.assertFalse(LeaveRequest.objects.filter(pk=leave.pk).exists())

    def test_member_cannot_delete_leave(self):
        """一般團員無法刪除請假紀錄"""
        leave = LeaveRequest.objects.create(
            member=self.member, rehearsal=self.rehearsal, reason='請假',
            status=LeaveRequest.Status.APPROVED,
        )
        self.client.force_login(self.member)
        self.client.post(reverse('events:leave_delete', args=[leave.pk]))
        self.assertTrue(LeaveRequest.objects.filter(pk=leave.pk).exists())

    # ── T11 核准同步出席紀錄 ──────────────────────────────────

    def test_approve_creates_leave_attendance(self):
        """核准請假後自動建立出席紀錄並標記為請假"""
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='請假')
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'leave_id': leave.pk, 'action': 'approve'})
        attendance = RehearsalAttendance.objects.get(rehearsal=self.rehearsal, member=self.member)
        self.assertEqual(attendance.status, RehearsalAttendance.Status.LEAVE)

    def test_approve_updates_existing_attendance_to_leave(self):
        """核准請假時若已有出席紀錄，狀態應更新為請假"""
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal, member=self.member,
            status=RehearsalAttendance.Status.ABSENT,
        )
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='請假')
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'leave_id': leave.pk, 'action': 'approve'})
        attendance = RehearsalAttendance.objects.get(rehearsal=self.rehearsal, member=self.member)
        self.assertEqual(attendance.status, RehearsalAttendance.Status.LEAVE)

    def test_approve_does_not_overwrite_present_attendance(self):
        """核准請假時若團員已 QR 簽到（PRESENT），出席紀錄不應被覆寫為請假"""
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal, member=self.member,
            status=RehearsalAttendance.Status.PRESENT,
        )
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='請假')
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'leave_id': leave.pk, 'action': 'approve'})
        attendance = RehearsalAttendance.objects.get(rehearsal=self.rehearsal, member=self.member)
        self.assertEqual(attendance.status, RehearsalAttendance.Status.PRESENT)

    def test_reject_does_not_change_attendance(self):
        """拒絕請假不應影響出席紀錄"""
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='請假')
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'leave_id': leave.pk, 'action': 'reject'})
        self.assertFalse(RehearsalAttendance.objects.filter(rehearsal=self.rehearsal, member=self.member).exists())

    # ── T12 已審核區顯示 ─────────────────────────────────────

    def test_reviewed_section_shows_after_action(self):
        """核准/拒絕後已審核區顯示對應標籤"""
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='請假')
        self.client.force_login(self.officer)
        self.client.post(self.review_url, {'leave_id': leave.pk, 'action': 'approve'})
        r = self.client.get(self.review_url)
        self.assertContains(r, '核准')


class EventViewsTest(TestCase):
    """演出活動 / 排練頁面"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='ev_member',
            email='ev_member@test.local',
            password='testpass123',
            name='活動測試團員',
            role=User.Role.MEMBER,
        )
        self.venue = Venue.objects.create(name='測試場地', type='rehearsal')
        self.event = PerformanceEvent.objects.create(
            name='2026 測試音樂會',
            type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.venue,
            status=PerformanceEvent.Status.CONFIRMED,
        )
        self.past_event = PerformanceEvent.objects.create(
            name='2025 已結束音樂會',
            type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() - timedelta(days=30),
            performance_venue=self.venue,
            status=PerformanceEvent.Status.FINISHED,
        )
        self.rehearsal = Rehearsal.objects.create(
            event=self.event,
            sequence=1,
            date=timezone.now() + timedelta(days=7),
            venue=self.venue,
            summary_progress='第一樂章進度良好',
            summary_notes='請攜帶樂器',
        )

    # ── T01 演出活動列表 ─────────────────────────────────────

    def test_event_list_requires_login(self):
        """未登入應導向登入頁"""
        r = self.client.get(reverse('events:event_list'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_event_list_accessible(self):
        """登入後可看到活動列表"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_list'))
        self.assertEqual(r.status_code, 200)

    def test_event_list_shows_upcoming(self):
        """列表顯示即將到來的活動"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_list'))
        self.assertContains(r, '2026 測試音樂會')

    def test_event_list_shows_past(self):
        """列表顯示已結束的活動"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_list'))
        self.assertContains(r, '2025 已結束音樂會')

    # ── T02 演出活動詳情 ─────────────────────────────────────

    def test_event_detail_requires_login(self):
        """未登入應導向登入頁"""
        r = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_event_detail_accessible(self):
        """登入後可看到活動詳情"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertEqual(r.status_code, 200)

    def test_event_detail_shows_name(self):
        """活動詳情顯示活動名稱"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertContains(r, '2026 測試音樂會')

    def test_event_detail_shows_rehearsals(self):
        """活動詳情顯示排練列表"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertContains(r, '第 1 次')

    def test_event_detail_404_on_invalid_pk(self):
        """不存在的活動 pk 應回 404"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_detail', args=[99999]))
        self.assertEqual(r.status_code, 404)

    def test_event_detail_has_leave_shortcut_for_future_rehearsal(self):
        """
        活動詳情頁的排練列表應直接提供請假捷徑連結，
        不需要先點進排練詳情頁才能申請請假。
        """
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertContains(r, reverse('events:leave_request_create', args=[self.rehearsal.pk]))

    def test_event_detail_leave_shortcut_disabled_for_past_rehearsal(self):
        """已結束排練的請假捷徑應為停用狀態，不可點擊申請"""
        past_rehearsal = Rehearsal.objects.create(
            event=self.event,
            sequence=99,
            date=timezone.now() - timedelta(days=1),
            venue=self.venue,
        )
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertNotContains(r, reverse('events:leave_request_create', args=[past_rehearsal.pk]))

    # ── T03 排練詳情 ─────────────────────────────────────────

    def test_rehearsal_detail_requires_login(self):
        """未登入應導向登入頁"""
        r = self.client.get(reverse('events:rehearsal_detail', args=[self.rehearsal.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_rehearsal_detail_accessible(self):
        """登入後可看到排練詳情"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_detail', args=[self.rehearsal.pk]))
        self.assertEqual(r.status_code, 200)

    def test_rehearsal_detail_shows_summary(self):
        """排練詳情顯示摘要內容"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_detail', args=[self.rehearsal.pk]))
        self.assertContains(r, '第一樂章進度良好')

    def test_rehearsal_detail_shows_notes(self):
        """排練詳情顯示給團員備註"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_detail', args=[self.rehearsal.pk]))
        self.assertContains(r, '請攜帶樂器')

    def test_rehearsal_detail_has_leave_button(self):
        """排練詳情含申請請假按鈕"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_detail', args=[self.rehearsal.pk]))
        self.assertContains(r, '申請請假')

    def test_rehearsal_detail_404_on_invalid_pk(self):
        """不存在的排練 pk 應回 404"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_detail', args=[99999]))
        self.assertEqual(r.status_code, 404)

    def test_rehearsal_detail_leave_button_disabled_for_past(self):
        """過了截止的排練，按鈕換成停用樣式（#13-8：文字也換，不只變淡）"""
        past_rehearsal = Rehearsal.objects.create(
            event=self.event,
            sequence=99,
            date=timezone.now() - timedelta(days=1),
            venue=self.venue,
        )
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_detail', args=[past_rehearsal.pk]))
        self.assertContains(r, '請假已截止')
        self.assertContains(r, 'disabled')

    def test_rehearsal_detail_leave_button_active_for_future(self):
        """未來排練的申請請假按鈕應為可用連結（不含 disabled title）"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_detail', args=[self.rehearsal.pk]))
        self.assertContains(r, '申請請假')
        self.assertNotContains(r, '排練已結束')


class QRCodeTest(TestCase):
    """QR Code 簽到系統"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='qr_member',
            email='qr_member@test.local',
            password='testpass123',
            name='QR 測試團員',
            role=User.Role.MEMBER,
        )
        self.officer = User.objects.create_user(
            username='qr_officer',
            email='qr_officer@test.local',
            password='testpass123',
            name='QR 測試幹部',
            role=User.Role.OFFICER,
        )
        self.venue = Venue.objects.create(name='QR 測試場地', type='rehearsal')
        self.event = PerformanceEvent.objects.create(
            name='QR 測試音樂會',
            type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.venue,
        )
        self.rehearsal = Rehearsal.objects.create(
            event=self.event,
            sequence=1,
            date=timezone.now() + timedelta(days=7),
            venue=self.venue,
        )
        self.manage_url = reverse('events:qr_manage', args=[self.rehearsal.pk])
        self.generate_url = reverse('events:qr_generate', args=[self.rehearsal.pk])

    # ── T01 存取控制 ────────────────────────────────────────

    def test_member_cannot_access_qr_manage(self):
        """一般團員無法進入 QR 管理頁"""
        self.client.force_login(self.member)
        r = self.client.get(self.manage_url)
        self.assertRedirects(r, reverse('events:event_list'), fetch_redirect_response=False)

    def test_officer_can_access_qr_manage(self):
        """幹部可進入 QR 管理頁"""
        self.client.force_login(self.officer)
        r = self.client.get(self.manage_url)
        self.assertEqual(r.status_code, 200)

    def test_unauthenticated_qr_manage_redirects(self):
        """未登入應導向登入頁"""
        r = self.client.get(self.manage_url)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    # ── T02 產生 QR Code ─────────────────────────────────────

    def test_qr_generate_invalid_hours_falls_back_to_default(self):
        """傳入非整數的 hours 不應引發 500，應回落為預設值"""
        from .models import RehearsalQRToken
        self.client.force_login(self.officer)
        r = self.client.post(self.generate_url, {'hours': 'abc'})
        self.assertRedirects(r, self.manage_url, fetch_redirect_response=False)
        self.assertTrue(RehearsalQRToken.objects.filter(rehearsal=self.rehearsal).exists())

    def test_qr_generate_hours_clamped_to_max(self):
        """hours 超過 24 應被截斷為 24"""
        from .models import RehearsalQRToken
        from django.utils import timezone as tz
        self.client.force_login(self.officer)
        self.client.post(self.generate_url, {'hours': 999})
        token = RehearsalQRToken.objects.get(rehearsal=self.rehearsal)
        diff = token.expires_at - tz.now()
        self.assertLessEqual(diff.total_seconds(), 24 * 3600 + 5)

    def test_qr_generate_creates_token(self):
        """POST qr_generate 應建立 RehearsalQRToken"""
        from .models import RehearsalQRToken
        self.client.force_login(self.officer)
        self.client.post(self.generate_url, {'hours': 4})
        self.assertTrue(RehearsalQRToken.objects.filter(rehearsal=self.rehearsal).exists())

    def test_qr_generate_token_is_active(self):
        """新產生的 token is_active 為 True"""
        from .models import RehearsalQRToken
        self.client.force_login(self.officer)
        self.client.post(self.generate_url, {'hours': 4})
        token = RehearsalQRToken.objects.get(rehearsal=self.rehearsal)
        self.assertTrue(token.is_active)

    def test_qr_regenerate_changes_uuid(self):
        """重新產生 QR Code 時 UUID 應改變"""
        from .models import RehearsalQRToken
        self.client.force_login(self.officer)
        self.client.post(self.generate_url, {'hours': 4})
        first_token = RehearsalQRToken.objects.get(rehearsal=self.rehearsal).token
        self.client.post(self.generate_url, {'hours': 4})
        second_token = RehearsalQRToken.objects.get(rehearsal=self.rehearsal).token
        self.assertNotEqual(first_token, second_token)

    # ── T03 簽到流程 ─────────────────────────────────────────

    def _token(self):
        from .models import RehearsalQRToken
        self.client.force_login(self.officer)
        self.client.post(self.generate_url, {'hours': 4})
        return RehearsalQRToken.objects.get(rehearsal=self.rehearsal)

    def test_qr_checkin_opens_and_checks_in(self):
        """打開有效 token 的簽到頁就完成簽到（2026-12-06 起不用再按確認），顯示簽到成功"""
        from .models import RehearsalAttendance
        token = self._token()
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:qr_checkin', args=[token.token]))
        self.assertContains(r, '簽到成功')
        self.assertNotContains(r, '確認簽到')
        record = RehearsalAttendance.objects.get(rehearsal=self.rehearsal, member=self.member)
        self.assertEqual(record.status, RehearsalAttendance.Status.PRESENT)
        self.assertIsNotNone(record.checked_in_at)

    def test_qr_checkin_after_login_redirect(self):
        """沒登入掃碼 → 導到登入頁，next 帶回簽到頁（登入後回來即簽到）"""
        token = self._token()
        self.client.logout()
        url = reverse('events:qr_checkin', args=[token.token])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 302)
        self.assertIn(f'next={url}', r['Location'])

    def test_qr_checkin_already_checked_in_keeps_time(self):
        """已簽到的人再開：顯示已完成簽到，簽到時間不變"""
        from .models import RehearsalAttendance
        token = self._token()
        self.client.force_login(self.member)
        url = reverse('events:qr_checkin', args=[token.token])
        self.client.get(url)
        first = RehearsalAttendance.objects.get(rehearsal=self.rehearsal, member=self.member).checked_in_at
        r = self.client.get(url)
        self.assertContains(r, '已完成簽到')
        self.assertEqual(
            RehearsalAttendance.objects.get(rehearsal=self.rehearsal, member=self.member).checked_in_at, first)

    def test_qr_checkin_invalid_token_does_not_check_in(self):
        """QR 停用時打開不會簽到，顯示原因"""
        from .models import RehearsalAttendance
        token = self._token()
        token.is_active = False
        token.save()
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:qr_checkin', args=[token.token]))
        self.assertContains(r, 'QR Code 已停用')
        self.assertFalse(RehearsalAttendance.objects.filter(rehearsal=self.rehearsal, member=self.member).exists())

    def test_qr_checkin_leave_becomes_present(self):
        """原本是請假（例如核准後還是來了）掃碼後改為出席"""
        from .models import RehearsalAttendance
        token = self._token()
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal, member=self.member, status=RehearsalAttendance.Status.LEAVE)
        self.client.force_login(self.member)
        self.client.get(reverse('events:qr_checkin', args=[token.token]))
        self.assertEqual(
            RehearsalAttendance.objects.get(rehearsal=self.rehearsal, member=self.member).status,
            RehearsalAttendance.Status.PRESENT)

    def test_old_confirm_url_redirects(self):
        """舊的確認網址轉回簽到頁"""
        token = self._token()
        self.client.force_login(self.member)
        r = self.client.post(f'/events/checkin/{token.token}/confirm/')
        self.assertRedirects(r, reverse('events:qr_checkin', args=[token.token]),
                             status_code=302, fetch_redirect_response=False)

    # ── T04 停用/啟用 ─────────────────────────────────────────

    def test_qr_toggle_disables_active_token(self):
        """對啟用中的 token 呼叫 toggle 應停用"""
        from .models import RehearsalQRToken
        self.client.force_login(self.officer)
        self.client.post(self.generate_url, {'hours': 4})
        token = RehearsalQRToken.objects.get(rehearsal=self.rehearsal)
        self.assertTrue(token.is_active)
        toggle_url = reverse('events:qr_toggle', args=[self.rehearsal.pk])
        self.client.post(toggle_url)
        token.refresh_from_db()
        self.assertFalse(token.is_active)

    def test_qr_toggle_reenables_inactive_token(self):
        """對已停用的 token 呼叫 toggle 應重新啟用"""
        from .models import RehearsalQRToken
        self.client.force_login(self.officer)
        self.client.post(self.generate_url, {'hours': 4})
        token = RehearsalQRToken.objects.get(rehearsal=self.rehearsal)
        token.is_active = False
        token.save()
        toggle_url = reverse('events:qr_toggle', args=[self.rehearsal.pk])
        self.client.post(toggle_url)
        token.refresh_from_db()
        self.assertTrue(token.is_active)

    # ── T07 團員簽到入口（不必自己掃碼）──────────────────────────

    def test_detail_shows_checkin_button_when_token_valid(self):
        """幹部開了有效 QR 後，團員在排練詳情頁看得到「我要簽到」並連到簽到頁"""
        from .models import RehearsalQRToken
        token = RehearsalQRToken.objects.create(
            rehearsal=self.rehearsal, expires_at=timezone.now() + timedelta(hours=4),
        )
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_detail', args=[self.rehearsal.pk]))
        self.assertContains(r, '我要簽到')
        self.assertContains(r, reverse('events:qr_checkin', args=[token.token]))

    def test_detail_hides_checkin_button_without_or_with_expired_token(self):
        """沒有 QR、或 QR 已停用／過期時，不顯示「我要簽到」"""
        from .models import RehearsalQRToken
        self.client.force_login(self.member)
        url = reverse('events:rehearsal_detail', args=[self.rehearsal.pk])
        self.assertNotContains(self.client.get(url), '我要簽到')
        RehearsalQRToken.objects.create(
            rehearsal=self.rehearsal, expires_at=timezone.now() + timedelta(hours=4),
            is_active=False,
        )
        self.assertNotContains(self.client.get(url), '我要簽到')

    def test_home_shows_checkin_button_for_todays_rehearsal(self):
        """首頁「下次排練」卡片：該場有有效 QR 時顯示「我要簽到」"""
        from .models import RehearsalQRToken
        RehearsalQRToken.objects.create(
            rehearsal=self.rehearsal, expires_at=timezone.now() + timedelta(hours=4),
        )
        self.client.force_login(self.member)
        r = self.client.get(reverse('public:index'))
        self.assertContains(r, '我要簽到')


class SetlistManageTest(TestCase):
    """演出曲目管理：從藏譜加入、未入藏特例曲目、移除"""

    def setUp(self):
        from apps.scores.models import Score
        self.officer = User.objects.create_user(
            username='sl_officer',
            email='sl_officer@test.local',
            password='testpass123',
            name='曲目測試幹部',
            role=User.Role.OFFICER,
        )
        self.member = User.objects.create_user(
            username='sl_member',
            email='sl_member@test.local',
            password='testpass123',
            name='曲目測試團員',
            role=User.Role.MEMBER,
        )
        self.venue = Venue.objects.create(name='曲目測試場地', type='rehearsal')
        self.event = PerformanceEvent.objects.create(
            name='曲目測試音樂會',
            type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.venue,
        )
        self.score = Score.objects.create(
            title='測試藏譜', drive_url='https://drive.google.com/drive/folders/sl'
        )
        self.url = reverse('events:setlist_manage', args=[self.event.pk])

    # ── T01 存取控制 ────────────────────────────────────────

    def test_member_cannot_access(self):
        """一般團員無法進入曲目管理頁"""
        self.client.force_login(self.member)
        r = self.client.get(self.url)
        self.assertRedirects(r, reverse('events:event_detail', args=[self.event.pk]), fetch_redirect_response=False)

    def test_officer_can_access(self):
        """幹部可進入曲目管理頁"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)

    # ── T02 新增曲目 ─────────────────────────────────────────

    def test_add_score_succeeds(self):
        """從藏譜加入應成功建立 Setlist"""
        from .models import Setlist
        self.client.force_login(self.officer)
        self.client.post(self.url, {'action': 'add', 'score_id': self.score.pk, 'order': 1})
        self.assertTrue(Setlist.objects.filter(event=self.event, score=self.score).exists())

    def test_add_nonexistent_score_404(self):
        """不存在的藏譜 pk 回 404，不建立 Setlist"""
        from .models import Setlist
        self.client.force_login(self.officer)
        r = self.client.post(self.url, {'action': 'add', 'score_id': 99999, 'order': 1})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(Setlist.objects.filter(event=self.event).exists())

    def test_duplicate_order_blocked(self):
        """演出順序重複時應顯示錯誤，不建立第二筆"""
        from .models import Setlist
        from apps.scores.models import Score
        self.client.force_login(self.officer)
        self.client.post(self.url, {'action': 'add', 'score_id': self.score.pk, 'order': 1})
        score2 = Score.objects.create(title='另一首', drive_url='https://drive.google.com/drive/folders/x')
        self.client.post(self.url, {'action': 'add', 'score_id': score2.pk, 'order': 1})
        self.assertEqual(Setlist.objects.filter(event=self.event).count(), 1)

    def test_add_unarchived_with_reason(self):
        """未入藏特例：只填曲名＋原因即可加入，score 為空"""
        from .models import Setlist
        self.client.force_login(self.officer)
        self.client.post(self.url, {
            'action': 'add_unarchived', 'unarchived_title': '借來的曲子',
            'unarchived_reason': '向友團借譜', 'order': 1,
        })
        item = Setlist.objects.get(event=self.event)
        self.assertIsNone(item.score)
        self.assertEqual(item.display_title, '借來的曲子')

    def test_add_unarchived_requires_reason(self):
        """未入藏曲目沒填原因被擋下"""
        from .models import Setlist
        self.client.force_login(self.officer)
        self.client.post(self.url, {
            'action': 'add_unarchived', 'unarchived_title': '借來的曲子',
            'unarchived_reason': '', 'order': 1,
        })
        self.assertFalse(Setlist.objects.filter(event=self.event).exists())

    def test_unarchived_listed_with_badge(self):
        """曲目單頁顯示未入藏曲目與「未入藏」標記"""
        from .models import Setlist
        Setlist.objects.create(event=self.event, unarchived_title='借來的曲子',
                               unarchived_reason='向友團借譜', order=1)
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, '借來的曲子')
        self.assertContains(r, '未入藏')

    # ── T03 移除曲目 ─────────────────────────────────────────

    def test_remove_score_deletes_setlist(self):
        """移除曲目應刪除對應 Setlist"""
        from .models import Setlist
        item = Setlist.objects.create(event=self.event, score=self.score, order=1)
        self.client.force_login(self.officer)
        self.client.post(self.url, {'action': 'remove', 'item_id': item.pk})
        self.assertFalse(Setlist.objects.filter(pk=item.pk).exists())


class SetlistModelTest(TestCase):
    """Setlist.clean()：藏譜與未入藏曲名二擇一，未入藏需填原因；演出標籤格式"""

    def setUp(self):
        from apps.scores.models import Score
        venue = Venue.objects.create(name='曲目模型場地', type='performance')
        self.event = PerformanceEvent.objects.create(
            name='輔韻之聲', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.make_aware(datetime(2027, 1, 24, 19, 30)),
            performance_venue=venue,
        )
        self.score = Score.objects.create(title='藏譜曲', drive_url='https://drive.google.com/drive/folders/m')

    def _clean(self, **kw):
        from django.core.exceptions import ValidationError
        from .models import Setlist
        item = Setlist(event=self.event, order=1, **kw)
        try:
            item.full_clean()
            return None
        except ValidationError as e:
            return e

    def test_score_only_passes(self):
        self.assertIsNone(self._clean(score=self.score))

    def test_neither_fails(self):
        self.assertIsNotNone(self._clean())

    def test_both_fails(self):
        self.assertIsNotNone(self._clean(score=self.score, unarchived_title='x', unarchived_reason='y'))

    def test_unarchived_without_reason_fails(self):
        self.assertIsNotNone(self._clean(unarchived_title='借來的'))

    def test_event_tag_uses_local_date_and_name(self):
        """演出標籤 = 本地日期（年月日）＋活動名稱，例如 20270124輔韻之聲"""
        self.assertEqual(self.event.tag, '20270124輔韻之聲')


class ScoreFoldersManageTest(TestCase):
    """演出樂譜資料夾設定（幹部）：總譜／典藏／族群資料夾連結"""

    DRIVE = 'https://drive.google.com/drive/folders/'

    def setUp(self):
        from apps.accounts.models import InstrumentFamily
        self.officer = User.objects.create_user(
            username='sf_officer', email='sf_officer@test.local', password='x',
            name='資料夾幹部', role=User.Role.OFFICER,
        )
        self.member = User.objects.create_user(
            username='sf_member', email='sf_member@test.local', password='x',
            name='資料夾團員', role=User.Role.MEMBER,
        )
        venue = Venue.objects.create(name='資料夾場地', type='performance')
        self.event = PerformanceEvent.objects.create(
            name='資料夾音樂會', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30), performance_venue=venue,
        )
        self.flute = InstrumentFamily.objects.create(name='長笛族', category='woodwind')
        self.brass = InstrumentFamily.objects.create(name='小號族', category='brass')
        self.url = reverse('events:score_folders_manage', args=[self.event.pk])

    def test_member_cannot_access(self):
        """一般團員被導回活動詳情頁"""
        self.client.force_login(self.member)
        r = self.client.get(self.url)
        self.assertRedirects(r, reverse('events:event_detail', args=[self.event.pk]), fetch_redirect_response=False)

    def test_officer_get_groups_families_by_category(self):
        """幹部 GET：每個族群一格，依類別分組，並提示 Drive 資料夾命名"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, f'name="family_{self.flute.pk}"')
        self.assertContains(r, '木管')
        self.assertContains(r, self.event.tag)

    def test_post_saves_folders_and_normalizes(self):
        """POST 儲存總譜／典藏與族群連結；/u/1/ 帳號編號會被拿掉"""
        from .models import EventPartFolder
        self.client.force_login(self.officer)
        self.client.post(self.url, {
            'conductor_folder_url': 'https://drive.google.com/drive/u/1/folders/cond',
            'archive_folder_url': self.DRIVE + 'arch',
            f'family_{self.flute.pk}': self.DRIVE + 'flute',
            f'family_{self.brass.pk}': '',
        })
        self.event.refresh_from_db()
        self.assertEqual(self.event.conductor_folder_url, self.DRIVE + 'cond')
        self.assertEqual(self.event.archive_folder_url, self.DRIVE + 'arch')
        self.assertEqual(EventPartFolder.objects.get(event=self.event, family=self.flute).drive_url,
                         self.DRIVE + 'flute')
        self.assertFalse(EventPartFolder.objects.filter(event=self.event, family=self.brass).exists())

    def test_clearing_removes_family_folder(self):
        """再次送出時清空的族群格子會移除該族群資料夾"""
        from .models import EventPartFolder
        EventPartFolder.objects.create(event=self.event, family=self.flute, drive_url=self.DRIVE + 'old')
        self.client.force_login(self.officer)
        self.client.post(self.url, {f'family_{self.flute.pk}': ''})
        self.assertFalse(EventPartFolder.objects.filter(event=self.event).exists())

    def test_non_google_url_rejected_nothing_saved(self):
        """任一格不是 Google 連結就整批不存，並帶回已填的值"""
        from .models import EventPartFolder
        self.client.force_login(self.officer)
        r = self.client.post(self.url, {
            'conductor_folder_url': 'https://example.com/x',
            f'family_{self.flute.pk}': self.DRIVE + 'flute',
        })
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, self.DRIVE + 'flute')
        self.assertFalse(EventPartFolder.objects.exists())
        self.event.refresh_from_db()
        self.assertEqual(self.event.conductor_folder_url, '')


class AttendanceReportTest(TestCase):
    """出席統計（原排練出席報表）"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='ar_officer', email='ar_officer@test.local',
            password='testpass123', name='出席幹部', role=User.Role.OFFICER,
        )
        self.member = User.objects.create_user(
            username='ar_member', email='ar_member@test.local',
            password='testpass123', name='出席團員', role=User.Role.MEMBER,
        )
        self.venue = Venue.objects.create(name='出席測試場地', type='rehearsal')
        self.event = PerformanceEvent.objects.create(
            name='出席測試音樂會',
            type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.venue,
        )
        self.rehearsal = Rehearsal.objects.create(
            event=self.event, sequence=1,
            date=timezone.now() - timedelta(days=7),
            venue=self.venue,
        )
        self.url = reverse('events:attendance_report', args=[self.event.pk])

    # ── T01 存取控制 ────────────────────────────────────────

    def test_unauthenticated_redirects(self):
        """未登入應導向登入頁"""
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_member_redirects(self):
        """一般團員應被導回活動詳情"""
        self.client.force_login(self.member)
        r = self.client.get(self.url)
        self.assertRedirects(r, reverse('events:event_detail', args=[self.event.pk]),
                             fetch_redirect_response=False)

    def test_officer_can_access(self):
        """幹部可進入出席統計"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)

    def test_invalid_event_returns_404(self):
        """不存在的活動 pk 應回 404"""
        self.client.force_login(self.officer)
        r = self.client.get(reverse('events:attendance_report', args=[99999]))
        self.assertEqual(r.status_code, 404)

    # ── T02 資料正確性 ──────────────────────────────────────

    def test_shows_rehearsal_in_report(self):
        """報表應顯示排練序號"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, '第 1 次')

    def test_shows_member_name(self):
        """報表應顯示團員姓名"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, '出席團員')

    def test_present_count_correct(self):
        """出席紀錄存在時統計數字應正確"""
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal,
            member=self.member,
            status=RehearsalAttendance.Status.PRESENT,
        )
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        rehearsals = r.context['rehearsals']
        self.assertEqual(rehearsals[0].stats['present'], 1)
        self.assertEqual(rehearsals[0].stats['leave'], 0)
        # #13-7：這場排練已過截止，沒有紀錄的其他團員一律算缺席（過了就是過了）
        self.assertEqual(rehearsals[0].stats['no_record'], 0)

    def test_leave_status_counted_separately(self):
        """請假與缺席各自計入不同欄位"""
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal,
            member=self.member,
            status=RehearsalAttendance.Status.LEAVE,
        )
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        rehearsals = r.context['rehearsals']
        self.assertEqual(rehearsals[0].stats['leave'], 1)
        self.assertEqual(rehearsals[0].stats['present'], 0)

    def test_no_record_only_for_rehearsals_before_deadline(self):
        """「無紀錄」只保留給還沒過截止的排練（#13-7）。

        過了截止仍無紀錄 → 算缺席，因為已經不可能再請假了；
        還沒到截止的則代表「還沒發生」，標成缺席會誤導。
        """
        future = Rehearsal.objects.create(
            event=self.event, sequence=98,
            date=timezone.now() + timedelta(days=5), venue=self.venue,
        )
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        by_seq = {x.sequence: x.stats for x in r.context['rehearsals']}
        self.assertGreaterEqual(by_seq[future.sequence]['no_record'], 1)
        self.assertEqual(by_seq[future.sequence]['absent'], 0)
        # 已過截止的那場（setUp 建的）反過來：沒有無紀錄、全部算缺席
        self.assertEqual(by_seq[self.rehearsal.sequence]['no_record'], 0)

    def test_member_row_rate_calculated(self):
        """個人出席率應正確計算"""
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal,
            member=self.member,
            status=RehearsalAttendance.Status.PRESENT,
        )
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        member_rows = r.context['member_rows']
        member_row = next(row for row in member_rows if row['member'] == self.member)
        self.assertEqual(member_row['present_count'], 1)
        self.assertEqual(member_row['total'], 1)
        self.assertEqual(member_row['rate'], 100)


class LeaveStatsTest(TestCase):
    """出席統計裡的請假申請數（原「請假統計」2026-12-05 併入），舊網址轉到出席統計"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='ls_officer', email='ls_officer@test.local',
            password='testpass123', name='統計幹部', role=User.Role.OFFICER,
        )
        self.member = User.objects.create_user(
            username='ls_member', email='ls_member@test.local',
            password='testpass123', name='統計團員', role=User.Role.MEMBER,
        )
        self.venue = Venue.objects.create(name='統計測試場地', type='rehearsal')
        self.event = PerformanceEvent.objects.create(
            name='統計測試音樂會',
            type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.venue,
        )
        self.rehearsal = Rehearsal.objects.create(
            event=self.event, sequence=1,
            date=timezone.now() + timedelta(days=7),
            venue=self.venue,
        )
        self.report_url = reverse('events:attendance_report', args=[self.event.pk])

    def test_old_url_redirects_to_event_report(self):
        """舊「請假統計」網址帶 ?event= 時轉到該活動的出席統計"""
        self.client.force_login(self.officer)
        r = self.client.get(f'/events/leave/stats/?event={self.event.pk}')
        self.assertRedirects(r, self.report_url, fetch_redirect_response=False)

    def test_old_url_defaults_to_latest_event(self):
        """固定入口（導覽列）與舊網址：沒指定或參數不合法時轉到最近一場"""
        later = PerformanceEvent.objects.create(
            name='更晚的演出', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=90), performance_venue=self.venue)
        self.client.force_login(self.officer)
        for url in ('/events/leave/stats/', '/events/leave/stats/?event=abc',
                    reverse('events:attendance_report_latest')):
            r = self.client.get(url)
            self.assertRedirects(r, reverse('events:attendance_report', args=[later.pk]),
                                 fetch_redirect_response=False)

    def test_entry_points_for_officer(self):
        """出席統計的入口：導覽列（報表、審核）、請假審核頁、演出活動頁；團員導覽列沒有"""
        latest = reverse('events:attendance_report_latest')
        self.client.force_login(self.officer)
        self.assertContains(self.client.get(reverse('public:index')), f'href="{latest}"', count=2)
        self.assertContains(self.client.get(reverse('events:leave_review_list')), f'href="{latest}"', count=3)
        self.assertContains(self.client.get(reverse('events:event_detail', args=[self.event.pk])), self.report_url)
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(reverse('public:index')), f'href="{latest}"')

    def test_member_cannot_see_report(self):
        """一般團員看不到出席統計（被導回活動頁）"""
        self.client.force_login(self.member)
        r = self.client.get(self.report_url)
        self.assertRedirects(r, reverse('events:event_detail', args=[self.event.pk]), fetch_redirect_response=False)

    def test_pending_leave_counted_per_rehearsal(self):
        """各場排練列出待審核的請假數（核准的才算進「請假」）"""
        LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='待審')
        self.client.force_login(self.officer)
        r = self.client.get(self.report_url)
        self.assertEqual(r.context['rehearsals'][0].stats['pending_leave'], 1)
        self.assertEqual(r.context['rehearsals'][0].stats['leave'], 0)

    def test_member_leave_counts(self):
        """每位團員列出請假申請的核准／待審／拒絕次數"""
        r2 = Rehearsal.objects.create(event=self.event, sequence=2, venue=self.venue,
                                      date=timezone.now() + timedelta(days=14))
        r3 = Rehearsal.objects.create(event=self.event, sequence=3, venue=self.venue,
                                      date=timezone.now() + timedelta(days=21))
        LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='a',
                                    status=LeaveRequest.Status.APPROVED)
        LeaveRequest.objects.create(member=self.member, rehearsal=r2, reason='b')
        LeaveRequest.objects.create(member=self.member, rehearsal=r3, reason='c',
                                    status=LeaveRequest.Status.REJECTED)
        self.client.force_login(self.officer)
        r = self.client.get(self.report_url)
        row = next(row for row in r.context['member_rows'] if row['member'] == self.member)
        self.assertEqual((row['leaves']['approved'], row['leaves']['pending'], row['leaves']['rejected']), (1, 1, 1))
        self.assertContains(r, '請假申請')

    def test_event_switch_lists_events(self):
        """上方可切換演出活動"""
        other = PerformanceEvent.objects.create(
            name='另一場演出', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=60), performance_venue=self.venue)
        self.client.force_login(self.officer)
        r = self.client.get(self.report_url)
        self.assertContains(r, reverse('events:attendance_report', args=[other.pk]))
        self.assertContains(r, '出席統計')


class LeaveRequestPastRehearsalTest(TestCase):
    """過期排練的請假申請 server-side 阻擋"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='past_member',
            email='past@test.local',
            password='testpass123',
            name='過期測試員',
            role=User.Role.MEMBER,
        )
        self.venue = Venue.objects.create(name='過期測試場地', type='rehearsal')
        self.event = PerformanceEvent.objects.create(
            name='過期測試音樂會',
            type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.venue,
        )
        self.past_rehearsal = Rehearsal.objects.create(
            event=self.event,
            sequence=1,
            date=timezone.now() - timedelta(days=1),
            venue=self.venue,
        )
        self.leave_url = reverse('events:leave_request_create', args=[self.past_rehearsal.pk])

    def test_post_to_past_rehearsal_is_blocked(self):
        """直接 POST 到已結束排練的請假 URL 應被擋下，不建立資料"""
        self.client.force_login(self.member)
        r = self.client.post(self.leave_url, {'reason': '想繞過前端限制'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 0)


class EventManageTest(TestCase):
    """演出活動前端建立與編輯"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='em_member', email='em_member@test.local',
            password='testpass123', name='活動測試團員', role=User.Role.MEMBER,
        )
        self.officer = User.objects.create_user(
            username='em_officer', email='em_officer@test.local',
            password='testpass123', name='活動測試幹部', role=User.Role.OFFICER,
        )
        self.perf_venue = Venue.objects.create(name='活動測試演出場地', type='performance')
        self.create_url = reverse('events:event_create')

    def _valid_post_data(self):
        return {
            'name': '新測試音樂會',
            'type': PerformanceEvent.Type.CONCERT,
            'performance_date': '2027-06-01T14:00',
            'performance_venue': self.perf_venue.pk,
            'status': PerformanceEvent.Status.PLANNING,
        }

    # ── T01 存取控制 ────────────────────────────────────────

    def test_unauthenticated_create_redirects(self):
        """未登入應導向登入頁"""
        r = self.client.get(self.create_url)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_member_cannot_create(self):
        """一般團員應被擋下並導回活動列表"""
        self.client.force_login(self.member)
        r = self.client.get(self.create_url)
        self.assertRedirects(r, reverse('events:event_list'), fetch_redirect_response=False)

    def test_officer_can_view_create_form(self):
        """幹部可看到新增活動表單"""
        self.client.force_login(self.officer)
        r = self.client.get(self.create_url)
        self.assertEqual(r.status_code, 200)

    # ── T02 新增演出活動 ─────────────────────────────────────

    def test_valid_post_creates_event(self):
        """正確 POST 建立 PerformanceEvent 並導向詳情頁"""
        self.client.force_login(self.officer)
        r = self.client.post(self.create_url, self._valid_post_data())
        self.assertEqual(PerformanceEvent.objects.count(), 1)
        event = PerformanceEvent.objects.get()
        self.assertRedirects(r, reverse('events:event_detail', args=[event.pk]),
                             fetch_redirect_response=False)

    def test_empty_name_blocked(self):
        """空名稱應被擋下，不建立活動"""
        self.client.force_login(self.officer)
        data = self._valid_post_data()
        data['name'] = ''
        r = self.client.post(self.create_url, data)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(PerformanceEvent.objects.count(), 0)

    def test_cancelled_event_excluded_from_upcoming(self):
        """已取消的活動不應出現在 upcoming 列表"""
        PerformanceEvent.objects.create(
            name='已取消音樂會', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.perf_venue,
            status=PerformanceEvent.Status.CANCELLED,
        )
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_list'))
        self.assertNotContains(r, '已取消音樂會')

    def test_admin_role_can_view_cancelled_events(self):
        """role=admin（非 superuser）也應看得到已取消活動清單，跟 event_delete 的權限一致"""
        admin = User.objects.create_user(
            username='em_admin', email='em_admin@test.local',
            password='testpass123', name='活動測試管理員', role=User.Role.ADMIN,
        )
        PerformanceEvent.objects.create(
            name='管理員可見的已取消活動', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.perf_venue,
            status=PerformanceEvent.Status.CANCELLED,
        )
        self.client.force_login(admin)
        r = self.client.get(reverse('events:event_list'))
        self.assertContains(r, '管理員可見的已取消活動')

    # ── T03 編輯演出活動 ─────────────────────────────────────

    def test_officer_can_edit_event(self):
        """幹部可編輯活動，資料庫正確更新"""
        event = PerformanceEvent.objects.create(
            name='舊名稱', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.perf_venue,
        )
        self.client.force_login(self.officer)
        data = self._valid_post_data()
        data['name'] = '新名稱'
        self.client.post(reverse('events:event_edit', args=[event.pk]), data)
        event.refresh_from_db()
        self.assertEqual(event.name, '新名稱')

    def test_edit_invalid_pk_returns_404(self):
        """不存在的 pk 應回 404"""
        self.client.force_login(self.officer)
        r = self.client.get(reverse('events:event_edit', args=[99999]))
        self.assertEqual(r.status_code, 404)


class EventDeleteTest(TestCase):
    """演出活動刪除（管理員限定）"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='del_member', email='del_member@test.local',
            password='testpass123', name='刪除測試團員', role=User.Role.MEMBER,
        )
        self.officer = User.objects.create_user(
            username='del_officer', email='del_officer@test.local',
            password='testpass123', name='刪除測試幹部', role=User.Role.OFFICER,
        )
        self.admin = User.objects.create_user(
            username='del_admin', email='del_admin@test.local',
            password='testpass123', name='刪除測試管理員', role=User.Role.ADMIN,
        )
        self.venue = Venue.objects.create(name='刪除測試演出場地', type='performance')
        self.rehearsal_venue = Venue.objects.create(name='刪除測試排練場地', type='rehearsal')
        self.event = PerformanceEvent.objects.create(
            name='待刪除音樂會', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.venue,
        )
        self.delete_url = reverse('events:event_delete', args=[self.event.pk])

    # ── T01 存取控制 ────────────────────────────────────────

    def test_member_cannot_delete(self):
        """一般團員無法刪除活動，活動仍存在"""
        self.client.force_login(self.member)
        self.client.post(self.delete_url)
        self.assertTrue(PerformanceEvent.objects.filter(pk=self.event.pk).exists())

    def test_officer_cannot_delete(self):
        """幹部無法刪除活動，活動仍存在"""
        self.client.force_login(self.officer)
        self.client.post(self.delete_url)
        self.assertTrue(PerformanceEvent.objects.filter(pk=self.event.pk).exists())

    def test_get_request_does_not_delete(self):
        """管理員 GET 請求不刪除活動"""
        self.client.force_login(self.admin)
        self.client.get(self.delete_url)
        self.assertTrue(PerformanceEvent.objects.filter(pk=self.event.pk).exists())

    # ── T02 刪除功能 ─────────────────────────────────────────

    def test_admin_post_deletes_event(self):
        """管理員 POST 後活動從資料庫移除，並導回列表"""
        self.client.force_login(self.admin)
        r = self.client.post(self.delete_url)
        self.assertFalse(PerformanceEvent.objects.filter(pk=self.event.pk).exists())
        self.assertRedirects(r, reverse('events:event_list'), fetch_redirect_response=False)

    def test_delete_cascades_rehearsals(self):
        """刪除活動應一併刪除所有排練"""
        Rehearsal.objects.create(
            event=self.event, sequence=1,
            date=timezone.now() + timedelta(days=7),
            venue=self.rehearsal_venue,
        )
        self.client.force_login(self.admin)
        self.client.post(self.delete_url)
        self.assertEqual(Rehearsal.objects.filter(event=self.event).count(), 0)

    # ── T03 刪除按鈕位置：列表頁而非詳情頁 ──────────────────
    # 刪除功能從活動詳情頁搬到 /events 列表頁，三個分類（即將到來/過去活動/已取消）都可直接操作

    def test_delete_form_appears_in_event_list_for_admin(self):
        """管理員在列表頁應看到指向 event_delete 的刪除表單"""
        self.client.force_login(self.admin)
        r = self.client.get(reverse('events:event_list'))
        self.assertContains(r, self.delete_url)

    def test_delete_form_not_appears_in_event_list_for_officer(self):
        """一般幹部在列表頁不應看到刪除表單"""
        self.client.force_login(self.officer)
        r = self.client.get(reverse('events:event_list'))
        self.assertNotContains(r, self.delete_url)

    def test_delete_form_appears_in_event_detail_for_admin(self):
        """管理員在詳情頁也應看到刪除表單，不是只能在列表頁操作"""
        self.client.force_login(self.admin)
        r = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertContains(r, self.delete_url)

    def test_delete_form_not_appears_in_event_detail_for_officer(self):
        """一般幹部在詳情頁不應看到刪除表單"""
        self.client.force_login(self.officer)
        r = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertNotContains(r, self.delete_url)


class RehearsalManageTest(TestCase):
    """排練前端建立與編輯"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='rm_member', email='rm_member@test.local',
            password='testpass123', name='排練測試團員', role=User.Role.MEMBER,
        )
        self.officer = User.objects.create_user(
            username='rm_officer', email='rm_officer@test.local',
            password='testpass123', name='排練測試幹部', role=User.Role.OFFICER,
        )
        self.perf_venue = Venue.objects.create(name='排練測試演出場地', type='performance')
        self.rehearsal_venue = Venue.objects.create(name='排練測試排練場地', type='rehearsal')
        self.event = PerformanceEvent.objects.create(
            name='排練測試音樂會', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=60),
            performance_venue=self.perf_venue,
        )
        self.create_url = reverse('events:rehearsal_create', args=[self.event.pk])

    def _valid_post_data(self):
        return {
            'sequence': 1,
            'date': '2027-05-01T19:00',
            'venue': self.rehearsal_venue.pk,
        }

    # ── T01 存取控制 ────────────────────────────────────────

    def test_unauthenticated_create_redirects(self):
        """未登入應導向登入頁"""
        r = self.client.get(self.create_url)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_member_cannot_create_rehearsal(self):
        """一般團員應被擋下並導回活動列表"""
        self.client.force_login(self.member)
        r = self.client.get(self.create_url)
        self.assertRedirects(r, reverse('events:event_list'), fetch_redirect_response=False)

    def test_officer_can_view_create_form(self):
        """幹部可看到新增排練表單"""
        self.client.force_login(self.officer)
        r = self.client.get(self.create_url)
        self.assertEqual(r.status_code, 200)

    # ── T02 新增排練 ─────────────────────────────────────────

    def test_valid_post_creates_rehearsal(self):
        """正確 POST 建立 Rehearsal 並導向活動詳情頁"""
        self.client.force_login(self.officer)
        r = self.client.post(self.create_url, self._valid_post_data())
        self.assertEqual(Rehearsal.objects.filter(event=self.event).count(), 1)
        self.assertRedirects(r, reverse('events:event_detail', args=[self.event.pk]),
                             fetch_redirect_response=False)

    def test_duplicate_sequence_blocked(self):
        """重複的排練次數應被擋下，不建立第二筆"""
        Rehearsal.objects.create(
            event=self.event, sequence=1,
            date=timezone.now() + timedelta(days=7),
            venue=self.rehearsal_venue,
        )
        self.client.force_login(self.officer)
        r = self.client.post(self.create_url, self._valid_post_data())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Rehearsal.objects.filter(event=self.event).count(), 1)

    def test_empty_date_blocked(self):
        """空日期應被擋下，不建立排練"""
        self.client.force_login(self.officer)
        data = self._valid_post_data()
        data['date'] = ''
        r = self.client.post(self.create_url, data)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Rehearsal.objects.filter(event=self.event).count(), 0)

    # ── T03 編輯排練 ─────────────────────────────────────────

    def test_officer_can_edit_rehearsal(self):
        """幹部可編輯排練，sequence 正確更新至資料庫"""
        rehearsal = Rehearsal.objects.create(
            event=self.event, sequence=1,
            date=timezone.now() + timedelta(days=7),
            venue=self.rehearsal_venue,
        )
        self.client.force_login(self.officer)
        self.client.post(
            reverse('events:rehearsal_edit', args=[rehearsal.pk]),
            {'sequence': 2, 'date': '2027-05-15T19:00', 'venue': self.rehearsal_venue.pk},
        )
        rehearsal.refresh_from_db()
        self.assertEqual(rehearsal.sequence, 2)


class PerformanceIntentTestCase(TestCase):
    """演出出席意願三態（#13-6：廢除演出請假，演出視為最後一場排練）"""

    def setUp(self):
        self.section = SectionType.objects.create(name='第一部')
        self.member = User.objects.create_user(
            username='pi_member', email='pi_member@test.local',
            password='testpass123', name='意願測試團員', role=User.Role.MEMBER,
            section=self.section,
        )
        self.other = User.objects.create_user(
            username='pi_other', email='pi_other@test.local',
            password='testpass123', name='沒表態的人', role=User.Role.MEMBER,
            section=self.section,
        )
        self.officer = User.objects.create_user(
            username='pi_officer', email='pi_officer@test.local',
            password='testpass123', name='意願測試幹部', role=User.Role.OFFICER,
        )
        self.venue = Venue.objects.create(name='意願測試場地', type='performance')
        self.event = PerformanceEvent.objects.create(
            name='意願測試音樂會', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.venue,
        )
        self.set_url = reverse('events:performance_intent_set', args=[self.event.pk])
        self.report_url = reverse('events:performance_intent_report', args=[self.event.pk])

    def _intent_of(self, user):
        return PerformanceAttendance.objects.get(event=self.event, member=user).intent

    # ── 表態 ────────────────────────────────────────────────

    def test_unauthenticated_redirects_to_login(self):
        """未登入無法表態"""
        r = self.client.post(self.set_url, {'intent': 'confirmed'})
        self.assertRedirects(r, f'/accounts/login/?next={self.set_url}', fetch_redirect_response=False)

    def test_confirm_attendance(self):
        """按確認參加 → intent=confirmed，並記下表態時間"""
        self.client.force_login(self.member)
        self.client.post(self.set_url, {'intent': 'confirmed'})
        attendance = PerformanceAttendance.objects.get(event=self.event, member=self.member)
        self.assertEqual(attendance.intent, PerformanceAttendance.Intent.CONFIRMED)
        self.assertIsNotNone(attendance.intent_at)

    def test_decline_requires_reason(self):
        """不參加一定要填原因，否則不記錄"""
        self.client.force_login(self.member)
        self.client.post(self.set_url, {'intent': 'declined', 'decline_reason': ''})
        self.assertFalse(
            PerformanceAttendance.objects.filter(event=self.event, member=self.member).exists()
        )

    def test_decline_with_reason(self):
        """不參加＋原因 → intent=declined 並存下原因"""
        self.client.force_login(self.member)
        self.client.post(self.set_url, {'intent': 'declined', 'decline_reason': '當天有課'})
        attendance = PerformanceAttendance.objects.get(event=self.event, member=self.member)
        self.assertEqual(attendance.intent, PerformanceAttendance.Intent.DECLINED)
        self.assertEqual(attendance.decline_reason, '當天有課')

    def test_switching_back_to_confirmed_clears_reason(self):
        """改回確認參加要清掉原因，否則統計頁會顯示上一次的說法"""
        self.client.force_login(self.member)
        self.client.post(self.set_url, {'intent': 'declined', 'decline_reason': '當天有課'})
        self.client.post(self.set_url, {'intent': 'confirmed'})
        attendance = PerformanceAttendance.objects.get(event=self.event, member=self.member)
        self.assertEqual(attendance.intent, PerformanceAttendance.Intent.CONFIRMED)
        self.assertEqual(attendance.decline_reason, '')

    def test_intent_can_be_changed_before_performance(self):
        """演出前可以反覆改，不會產生第二筆紀錄（unique event+member）"""
        self.client.force_login(self.member)
        self.client.post(self.set_url, {'intent': 'confirmed'})
        self.client.post(self.set_url, {'intent': 'declined', 'decline_reason': '臨時有事'})
        self.assertEqual(
            PerformanceAttendance.objects.filter(event=self.event, member=self.member).count(), 1
        )
        self.assertEqual(self._intent_of(self.member), PerformanceAttendance.Intent.DECLINED)

    def test_cannot_set_intent_after_deadline(self):
        """過了截止（演出當天 23:59）就鎖住——與排練請假同一條界線（#13-7）。

        注意界線是「當天結束」而非「開始時刻」：演出已開始但當天還沒過完時仍可表態。
        """
        past_event = PerformanceEvent.objects.create(
            name='昨天的演出', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() - timedelta(days=1),
            performance_venue=self.venue,
        )
        self.client.force_login(self.member)
        self.client.post(
            reverse('events:performance_intent_set', args=[past_event.pk]),
            {'intent': 'confirmed'},
        )
        self.assertFalse(
            PerformanceAttendance.objects.filter(event=past_event, member=self.member).exists()
        )

    def test_invalid_intent_value_ignored(self):
        """送出不在三態內的值不建立紀錄"""
        self.client.force_login(self.member)
        self.client.post(self.set_url, {'intent': 'whatever'})
        self.assertFalse(
            PerformanceAttendance.objects.filter(event=self.event, member=self.member).exists()
        )

    def test_get_does_not_change_intent(self):
        """GET 不改狀態（避免被預抓連結誤觸）"""
        self.client.force_login(self.member)
        self.client.get(self.set_url, {'intent': 'confirmed'})
        self.assertFalse(
            PerformanceAttendance.objects.filter(event=self.event, member=self.member).exists()
        )

    # ── 事前意願與事後到場分離 ──────────────────────────────

    def test_intent_and_attended_are_independent(self):
        """「說要來」與「當天有沒有到」互不影響——說要來但沒到是最需要追蹤的情況"""
        self.client.force_login(self.member)
        self.client.post(self.set_url, {'intent': 'confirmed'})
        attendance = PerformanceAttendance.objects.get(event=self.event, member=self.member)
        self.assertEqual(attendance.intent, PerformanceAttendance.Intent.CONFIRMED)
        self.assertFalse(attendance.attended)   # 事後到場預設 False，不因表態而變

    # ── 統計頁 ──────────────────────────────────────────────

    def test_report_requires_officer(self):
        """統計頁為幹部限定"""
        self.client.force_login(self.member)
        r = self.client.get(self.report_url, follow=True)
        self.assertContains(r, '權限不足')

    def test_report_counts_three_states(self):
        """三態各自計數；沒表態的人算「待確認」"""
        self.client.force_login(self.member)
        self.client.post(self.set_url, {'intent': 'confirmed'})
        self.client.force_login(self.officer)
        r = self.client.get(self.report_url)
        self.assertEqual(r.context['totals']['confirmed'], 1)
        # officer 與 other 都沒表態
        self.assertEqual(r.context['totals']['pending'], 2)
        self.assertEqual(r.context['totals']['declined'], 0)

    def test_report_includes_members_without_any_record(self):
        """名單要從團員表反推——只掃 attendance 會把沒表態的人整批漏掉"""
        self.client.force_login(self.officer)
        r = self.client.get(self.report_url)
        self.assertContains(r, '沒表態的人')

    def test_report_groups_by_section(self):
        """依聲部分組，方便分部長認領自己聲部的待確認名單"""
        self.client.force_login(self.officer)
        r = self.client.get(self.report_url)
        self.assertContains(r, '第一部')

    def test_report_shows_decline_reason(self):
        """不參加的原因要顯示給幹部看，才知道要不要補人"""
        self.client.force_login(self.member)
        self.client.post(self.set_url, {'intent': 'declined', 'decline_reason': '當天有課'})
        self.client.force_login(self.officer)
        self.assertContains(self.client.get(self.report_url), '當天有課')

    def test_report_excludes_guests(self):
        """客座團員不列入意願統計（他們不是正式團員）"""
        User.objects.create_user(
            username='pi_guest', email='pi_guest@test.local', password='x',
            name='客座樂手', role=User.Role.GUEST,
        )
        self.client.force_login(self.officer)
        self.assertNotContains(self.client.get(self.report_url), '客座樂手')

    # ── 演出詳情頁 ──────────────────────────────────────────

    def test_event_detail_shows_intent_buttons(self):
        """演出詳情頁有表態入口"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertContains(r, '確認參加')
        self.assertContains(r, self.set_url)

    def test_event_detail_shows_current_intent(self):
        """表態後詳情頁顯示目前狀態"""
        self.client.force_login(self.member)
        self.client.post(self.set_url, {'intent': 'confirmed'})
        r = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertEqual(r.context['my_intent'], PerformanceAttendance.Intent.CONFIRMED)

    def test_event_detail_locks_after_performance(self):
        """演出開始後詳情頁不再顯示表態按鈕"""
        past_event = PerformanceEvent.objects.create(
            name='過去演出', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() - timedelta(days=1),
            performance_venue=self.venue,
        )
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:event_detail', args=[past_event.pk]))
        self.assertContains(r, '已超過表態截止時間')

    def test_my_leave_page_no_longer_lists_performance_leave(self):
        """我的請假頁只剩排練請假（演出請假已廢除）"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:my_attendance'))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, '演出請假')


class LeaveDeadlineTestCase(TestCase):
    """#13-7／#13-8：請假與表態截止改為「當天 23:59」，過期樣式明確"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='dl_member', email='dl_member@test.local',
            password='testpass123', name='截止測試團員', role=User.Role.MEMBER,
        )
        self.officer = User.objects.create_user(
            username='dl_officer', email='dl_officer@test.local',
            password='testpass123', name='截止測試幹部', role=User.Role.OFFICER,
        )
        self.venue = Venue.objects.create(name='截止測試場地', type='rehearsal')
        self.perf_venue = Venue.objects.create(name='截止測試演出場地', type='performance')
        self.event = PerformanceEvent.objects.create(
            name='截止測試音樂會', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.perf_venue,
        )

    def _rehearsal(self, when, sequence=1):
        return Rehearsal.objects.create(
            event=self.event, sequence=sequence, date=when, venue=self.venue
        )

    # ── 截止點的計算 ────────────────────────────────────────

    def test_deadline_is_end_of_rehearsal_day(self):
        """截止是排練「當天 23:59」，不是排練開始時刻"""
        import datetime as dt
        morning = timezone.make_aware(
            dt.datetime(2026, 8, 15, 9, 0), timezone.get_current_timezone()
        )
        deadline = timezone.localtime(self._rehearsal(morning).leave_deadline)
        self.assertEqual((deadline.year, deadline.month, deadline.day), (2026, 8, 15))
        self.assertEqual((deadline.hour, deadline.minute), (23, 59))

    def test_deadline_uses_local_date_not_utc(self):
        """用本地時區的日期算——台北清晨的排練在 UTC 是前一天，取錯會少一天"""
        import datetime as dt
        early = timezone.make_aware(
            dt.datetime(2026, 8, 15, 7, 0), timezone.get_current_timezone()
        )
        self.assertEqual(timezone.localtime(self._rehearsal(early).leave_deadline).day, 15)

    def test_still_open_after_rehearsal_started(self):
        """排練已開始但當天還沒過完 → 仍可請假（這正是 #13-7 要改的行為）"""
        started = timezone.now() - timedelta(hours=2)
        rehearsal = self._rehearsal(started)
        # 只在「今天」這個條件成立時才有意義（跨日執行測試時略過）
        if timezone.localtime(started).date() == timezone.localdate():
            self.assertTrue(rehearsal.leave_open)

    def test_closed_after_that_day(self):
        """隔天就關閉"""
        self.assertFalse(self._rehearsal(timezone.now() - timedelta(days=1)).leave_open)

    def test_future_rehearsal_open(self):
        self.assertTrue(self._rehearsal(timezone.now() + timedelta(days=3)).leave_open)

    # ── server 端阻擋 ───────────────────────────────────────

    def test_post_after_deadline_is_blocked(self):
        """過了截止直接 POST 也擋下，不只靠前端 disabled"""
        past = self._rehearsal(timezone.now() - timedelta(days=2))
        self.client.force_login(self.member)
        r = self.client.post(
            reverse('events:leave_request_create', args=[past.pk]),
            {'reason': '想繞過前端'}, follow=True,
        )
        self.assertFalse(LeaveRequest.objects.filter(rehearsal=past).exists())
        self.assertContains(r, '已超過請假截止時間')

    def test_post_on_rehearsal_day_still_allowed(self):
        """排練當天（即使已開始）仍收得下請假"""
        today = self._rehearsal(timezone.now() - timedelta(hours=1))
        if timezone.localtime(today.date).date() != timezone.localdate():
            self.skipTest('跨日執行，情境不成立')
        self.client.force_login(self.member)
        self.client.post(
            reverse('events:leave_request_create', args=[today.pk]), {'reason': '臨時有事'}
        )
        self.assertTrue(LeaveRequest.objects.filter(rehearsal=today, member=self.member).exists())

    # ── 演出表態沿用同一條規則 ──────────────────────────────

    def test_performance_intent_uses_same_rule(self):
        """演出表態與排練請假共用 day_end()，不會各自演化出不同界線"""
        past_event = PerformanceEvent.objects.create(
            name='昨天的演出', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() - timedelta(days=1),
            performance_venue=self.perf_venue,
        )
        self.assertFalse(past_event.intent_open)
        self.client.force_login(self.member)
        r = self.client.post(
            reverse('events:performance_intent_set', args=[past_event.pk]),
            {'intent': 'confirmed'}, follow=True,
        )
        self.assertFalse(
            PerformanceAttendance.objects.filter(event=past_event, member=self.member).exists()
        )
        self.assertContains(r, '已超過表態截止時間')

    # ── 過期後視為缺席（#13-7）──────────────────────────────

    def test_report_counts_missing_as_absent_after_deadline(self):
        """已過截止又沒紀錄 → 報表算缺席（過了就是過了，不留補請假路徑）"""
        self._rehearsal(timezone.now() - timedelta(days=3), sequence=1)
        self.client.force_login(self.officer)
        r = self.client.get(reverse('events:attendance_report', args=[self.event.pk]))
        stats = r.context['rehearsals'][0].stats
        self.assertEqual(stats['no_record'], 0)
        self.assertEqual(stats['absent'], len(r.context['member_rows']))

    def test_report_keeps_no_record_for_future_rehearsal(self):
        """未到截止的排練維持「無紀錄」——那代表還沒發生，標缺席會誤導"""
        self._rehearsal(timezone.now() + timedelta(days=5), sequence=2)
        self.client.force_login(self.officer)
        r = self.client.get(reverse('events:attendance_report', args=[self.event.pk]))
        future = [x for x in r.context['rehearsals'] if x.sequence == 2][0]
        self.assertEqual(future.stats['absent'], 0)
        self.assertGreater(future.stats['no_record'], 0)

    # ── #13-8 過期樣式 ─────────────────────────────────────

    def test_expired_button_is_visually_distinct(self):
        """過期按鈕要一眼看得出來：換色、換文字、禁止游標，不只是變淡"""
        past = self._rehearsal(timezone.now() - timedelta(days=2))
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_detail', args=[past.pk]))
        self.assertContains(r, '請假已截止')
        self.assertContains(r, 'cursor: not-allowed')
        self.assertNotContains(r, reverse('events:leave_request_create', args=[past.pk]))

    def test_open_rehearsal_shows_active_link(self):
        """未過期則是可點的連結，不出現截止樣式"""
        future = self._rehearsal(timezone.now() + timedelta(days=3))
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_detail', args=[future.pk]))
        self.assertContains(r, reverse('events:leave_request_create', args=[future.pk]))
        self.assertNotContains(r, '請假已截止')


class PracticeMenuTest(TestCase):
    """導覽列「團練」選單：團練日誌清單與簽到入口"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='pm_member', email='pm@test.local', password='testpass123',
            name='選單測試團員', role=User.Role.MEMBER,
        )
        self.venue = Venue.objects.create(name='選單測試場地', type='rehearsal')
        self.event = PerformanceEvent.objects.create(
            name='選單測試音樂會', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=60),
            performance_venue=self.venue,
        )
        self.past = Rehearsal.objects.create(
            event=self.event, sequence=1, date=timezone.now() - timedelta(days=7),
            venue=self.venue, summary_progress='練了第一樂章',
        )
        self.future = Rehearsal.objects.create(
            event=self.event, sequence=2, date=timezone.now() + timedelta(days=7),
            venue=self.venue,
        )

    def test_menu_visible_to_member_with_all_entries(self):
        """登入團員的導覽列有「團練」下拉，含簽到／我的出席／團練日誌／我的團費；
        樂譜庫存（藏譜）幹部限定，團員導覽列不出現"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('public:index'))
        for url_name in ('events:checkin_entry', 'events:my_attendance', 'events:rehearsal_journal',
                         'finance:my_fees'):
            self.assertContains(r, f'href="{reverse(url_name)}"')
        self.assertNotContains(r, f'href="{reverse("scores:score_list")}"')

    def test_journal_requires_login(self):
        """未登入看團練日誌導向登入頁"""
        r = self.client.get(reverse('events:rehearsal_journal'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_journal_lists_only_started_rehearsals(self):
        """團練日誌只列已開始的排練，未來的不出現；有摘要的標示「有摘要」"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_journal'))
        self.assertContains(r, reverse('events:rehearsal_detail', args=[self.past.pk]))
        self.assertNotContains(r, reverse('events:rehearsal_detail', args=[self.future.pk]))
        self.assertContains(r, '有摘要')

    def test_checkin_entry_redirects_to_open_qr(self):
        """有 QR 有效的排練時，簽到入口直接導向該簽到頁"""
        from .models import RehearsalQRToken
        token = RehearsalQRToken.objects.create(
            rehearsal=self.future, expires_at=timezone.now() + timedelta(hours=4),
        )
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:checkin_entry'))
        self.assertRedirects(
            r, reverse('events:qr_checkin', args=[token.token]), fetch_redirect_response=False,
        )

    def test_checkin_entry_without_open_qr_explains(self):
        """沒有開放簽到的排練時，導到「我的出席」並說明——想請假的人常先點簽到（2026-11 回饋）"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:checkin_entry'), follow=True)
        self.assertRedirects(r, reverse('events:my_attendance'))
        self.assertContains(r, '目前沒有開放簽到的排練')
        self.assertContains(r, reverse('events:leave_request_create', args=[self.future.pk]))

    def test_my_attendance_requires_login(self):
        """未登入看我的出席導向登入頁"""
        r = self.client.get(reverse('events:my_attendance'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_my_attendance_splits_upcoming_and_past(self):
        """今天以前的排練在「過去」，之後的在「近期」可請假"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:my_attendance'))
        self.assertEqual([row['rehearsal'] for row in r.context['rows']], [self.past])
        self.assertEqual(r.context['upcoming'], [self.future])

    def test_my_attendance_no_record_is_absent(self):
        """過去排練沒有出席紀錄＝缺席（請假已截止），不預先建列"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:my_attendance'))
        self.assertEqual(r.context['rows'][0]['status'], 'absent')
        self.assertEqual(r.context['absent'], 1)
        self.assertFalse(RehearsalAttendance.objects.filter(member=self.member).exists())

    def test_my_attendance_shows_own_status_only(self):
        """顯示自己的出席與簽到時間；別人的紀錄不影響自己"""
        other = User.objects.create_user(
            username='pm_other', email='pm_other@test.local', password='testpass123',
            name='其他團員', role=User.Role.MEMBER,
        )
        RehearsalAttendance.objects.create(
            rehearsal=self.past, member=other, status=RehearsalAttendance.Status.PRESENT,
            checked_in_at=timezone.now(),
        )
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:my_attendance'))
        self.assertEqual(r.context['present'], 0)

        RehearsalAttendance.objects.create(
            rehearsal=self.past, member=self.member, status=RehearsalAttendance.Status.PRESENT,
            checked_in_at=timezone.now(),
        )
        r = self.client.get(reverse('events:my_attendance'))
        self.assertEqual(r.context['present'], 1)
        self.assertEqual(r.context['absent'], 0)
        self.assertContains(r, '簽到')

    def test_past_leave_shows_reason_and_result(self):
        """過去的排練有請假時，附原因與審核結果"""
        LeaveRequest.objects.create(
            member=self.member, rehearsal=self.past, reason='期中考', status=LeaveRequest.Status.REJECTED)
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:my_attendance'))
        self.assertContains(r, '請假：期中考（拒絕')

    def test_rehearsal_detail_links_my_attendance(self):
        """排練詳情（未來與過去的場次）都有「我的出席」入口"""
        self.client.force_login(self.member)
        for r in (self.past, self.future):
            self.assertContains(self.client.get(reverse('events:rehearsal_detail', args=[r.pk])),
                                f'href="{reverse("events:my_attendance")}"')

    def test_old_urls_redirect(self):
        """舊網址（我的簽到記錄、我的請假）轉到我的出席"""
        self.client.force_login(self.member)
        for old in ('/events/checkin/mine/', '/events/leave/mine/'):
            self.assertRedirects(self.client.get(old), reverse('events:my_attendance'),
                                 status_code=302, fetch_redirect_response=False)


class LeaveCancelAndEntryTest(TestCase):
    """團員撤銷自己的請假、「我的出席」頁直接列近期排練可申請（2026-11 團員回饋）"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='lc_member', email='lc@test.local', password='testpass123',
            name='撤銷測試團員', role=User.Role.MEMBER,
        )
        self.other = User.objects.create_user(
            username='lc_other', email='lc_other@test.local', password='testpass123',
            name='其他團員', role=User.Role.MEMBER,
        )
        self.venue = Venue.objects.create(name='撤銷測試場地', type='rehearsal')
        self.event = PerformanceEvent.objects.create(
            name='撤銷測試音樂會', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30),
            performance_venue=self.venue,
        )
        self.future = Rehearsal.objects.create(
            event=self.event, sequence=2, date=timezone.now() + timedelta(days=7),
            venue=self.venue,
        )
        self.past = Rehearsal.objects.create(
            event=self.event, sequence=1, date=timezone.now() - timedelta(days=7),
            venue=self.venue,
        )
        self.mine_url = reverse('events:my_attendance')

    def _cancel(self, leave):
        return self.client.post(reverse('events:leave_cancel', args=[leave.pk]))

    def test_cancel_pending_leave(self):
        """待審核的申請可撤銷：申請列刪除，之後可以重新申請"""
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.future, reason='考試')
        self.client.force_login(self.member)
        r = self._cancel(leave)
        self.assertRedirects(r, self.mine_url, fetch_redirect_response=False)
        self.assertFalse(LeaveRequest.objects.filter(pk=leave.pk).exists())

    def test_cancel_approved_leave_removes_leave_attendance(self):
        """已核准的申請撤銷時，審核寫入的「請假」出席紀錄一併拿掉"""
        leave = LeaveRequest.objects.create(
            member=self.member, rehearsal=self.future, reason='考試',
            status=LeaveRequest.Status.APPROVED,
        )
        RehearsalAttendance.objects.create(
            rehearsal=self.future, member=self.member, status=RehearsalAttendance.Status.LEAVE,
        )
        self.client.force_login(self.member)
        self._cancel(leave)
        self.assertFalse(LeaveRequest.objects.filter(pk=leave.pk).exists())
        self.assertFalse(RehearsalAttendance.objects.filter(
            rehearsal=self.future, member=self.member).exists())

    def test_cancel_keeps_present_attendance(self):
        """已簽到（出席）的紀錄不因撤銷請假而被刪掉"""
        leave = LeaveRequest.objects.create(
            member=self.member, rehearsal=self.future, reason='考試',
            status=LeaveRequest.Status.APPROVED,
        )
        RehearsalAttendance.objects.create(
            rehearsal=self.future, member=self.member, status=RehearsalAttendance.Status.PRESENT,
        )
        self.client.force_login(self.member)
        self._cancel(leave)
        self.assertEqual(RehearsalAttendance.objects.get(
            rehearsal=self.future, member=self.member).status, RehearsalAttendance.Status.PRESENT)

    def test_cannot_cancel_rejected_leave(self):
        """被拒絕的申請不能撤銷"""
        leave = LeaveRequest.objects.create(
            member=self.member, rehearsal=self.future, reason='考試',
            status=LeaveRequest.Status.REJECTED,
        )
        self.client.force_login(self.member)
        self._cancel(leave)
        self.assertTrue(LeaveRequest.objects.filter(pk=leave.pk).exists())

    def test_cannot_cancel_after_deadline(self):
        """排練當天 23:59 過後不能撤銷（與申請截止同一條規則）"""
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.past, reason='考試')
        self.client.force_login(self.member)
        self._cancel(leave)
        self.assertTrue(LeaveRequest.objects.filter(pk=leave.pk).exists())

    def test_cannot_cancel_others_leave(self):
        """不能撤銷別人的申請（404）"""
        leave = LeaveRequest.objects.create(member=self.other, rehearsal=self.future, reason='考試')
        self.client.force_login(self.member)
        r = self._cancel(leave)
        self.assertEqual(r.status_code, 404)
        self.assertTrue(LeaveRequest.objects.filter(pk=leave.pk).exists())

    def test_get_does_not_cancel(self):
        """GET 不會撤銷，只導回請假頁"""
        leave = LeaveRequest.objects.create(member=self.member, rehearsal=self.future, reason='考試')
        self.client.force_login(self.member)
        self.client.get(reverse('events:leave_cancel', args=[leave.pk]))
        self.assertTrue(LeaveRequest.objects.filter(pk=leave.pk).exists())

    def test_cancel_button_only_for_cancellable(self):
        """撤銷按鈕只出現在還能撤銷的那筆（未過截止、非拒絕）"""
        ok = LeaveRequest.objects.create(member=self.member, rehearsal=self.future, reason='考試')
        old = LeaveRequest.objects.create(member=self.member, rehearsal=self.past, reason='舊的')
        self.client.force_login(self.member)
        r = self.client.get(self.mine_url)
        self.assertContains(r, reverse('events:leave_cancel', args=[ok.pk]))
        self.assertNotContains(r, reverse('events:leave_cancel', args=[old.pk]))

    def test_mine_lists_upcoming_rehearsals_with_apply_link(self):
        """「我的出席」列出近期排練並可直接申請；已過的排練不列申請連結"""
        self.client.force_login(self.member)
        r = self.client.get(self.mine_url)
        self.assertContains(r, reverse('events:leave_request_create', args=[self.future.pk]))
        self.assertNotContains(r, reverse('events:leave_request_create', args=[self.past.pk]))

    def test_mine_upcoming_shows_status_instead_of_link_when_applied(self):
        """已申請過的近期排練顯示狀態，不再出現申請連結"""
        LeaveRequest.objects.create(member=self.member, rehearsal=self.future, reason='考試')
        self.client.force_login(self.member)
        r = self.client.get(self.mine_url)
        self.assertNotContains(r, reverse('events:leave_request_create', args=[self.future.pk]))
        self.assertContains(r, '請假・待審核')

    def test_mine_upcoming_excludes_cancelled_event(self):
        """已取消演出的排練不列在近期排練"""
        self.event.status = PerformanceEvent.Status.CANCELLED
        self.event.save()
        self.client.force_login(self.member)
        r = self.client.get(self.mine_url)
        self.assertNotContains(r, reverse('events:leave_request_create', args=[self.future.pk]))


class EventListDownloadButtonTest(TestCase):
    """演出活動列表：每場「即將到來」的演出旁直接有「下載我的樂譜」，不必先點進詳情"""

    def test_upcoming_event_card_has_download_button(self):
        member = User.objects.create_user(
            username='el_member', email='el@test.local', password='testpass123',
            name='列表測試團員', role=User.Role.MEMBER,
        )
        venue = Venue.objects.create(name='列表測試場地', type='performance')
        event = PerformanceEvent.objects.create(
            name='列表測試音樂會', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=20),
            performance_venue=venue,
        )
        self.client.force_login(member)
        r = self.client.get(reverse('events:event_list'))
        self.assertContains(r, '下載我的樂譜')
        self.assertContains(r, reverse('scores:performance_parts', args=[event.pk]))


class RehearsalRollCallTest(TestCase):
    """單場排練點名表：依樂器列出出席／請假／請假待審核／缺席／未簽到，幹部首頁下方也顯示"""

    def setUp(self):
        from apps.accounts.models import InstrumentFamily

        self.flute = InstrumentFamily.objects.create(name='點名長笛', category='woodwind')
        self.horn = InstrumentFamily.objects.create(name='點名法國號', category='brass')
        self.officer = User.objects.create_user(
            username='rc_officer', email='rc_officer@test.local', password='x',
            name='點名幹部', role=User.Role.OFFICER, instrument=self.horn)
        self.member = User.objects.create_user(
            username='rc_member', email='rc_member@test.local', password='x',
            name='點名團員', role=User.Role.MEMBER, instrument=self.flute)
        venue = Venue.objects.create(name='點名場地', type=Venue.Type.REHEARSAL)
        self.event = PerformanceEvent.objects.create(
            name='點名演出', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30), performance_venue=venue)
        # 今天稍後的排練：請假尚未截止，首頁會挑這場
        self.rehearsal = Rehearsal.objects.create(
            event=self.event, sequence=1, venue=venue,
            date=timezone.now() + timedelta(minutes=30))
        self.past = Rehearsal.objects.create(
            event=self.event, sequence=2, venue=venue,
            date=timezone.now() - timedelta(days=3))

    def _member(self, username, instrument=None, **extra):
        return User.objects.create_user(
            username=username, email=f'{username}@test.local', password='x',
            name=username, role=User.Role.MEMBER, instrument=instrument, **extra)

    def _status(self, roll_call, user):
        from apps.events.roll_call import STATUSES

        for row in roll_call['rows']:
            for (code, _, _), members in zip(STATUSES, row['cells']):
                if any(m.pk == user.pk for m in members):
                    return code
        return None

    def test_each_status(self):
        """出席、已核准請假、待審核請假、未簽到各自歸類；待審核的請假也看得到"""
        from apps.events.roll_call import build_roll_call

        present = self._member('rc_present', self.flute)
        approved = self._member('rc_approved', self.flute)
        pending = self._member('rc_pending', self.horn)
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal, member=present,
            status=RehearsalAttendance.Status.PRESENT, checked_in_at=timezone.now())
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal, member=approved, status=RehearsalAttendance.Status.LEAVE)
        LeaveRequest.objects.create(member=pending, rehearsal=self.rehearsal, reason='加班')
        rc = build_roll_call(self.rehearsal)
        self.assertEqual(self._status(rc, present), 'present')
        self.assertEqual(self._status(rc, approved), 'leave')
        self.assertEqual(self._status(rc, pending), 'pending')
        self.assertEqual(self._status(rc, self.member), 'unconfirmed')

    def test_checked_in_beats_pending_leave(self):
        """人已簽到，就算還留著一筆待審請假也算出席"""
        from apps.events.roll_call import build_roll_call

        LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='可能晚到')
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal, member=self.member, status=RehearsalAttendance.Status.PRESENT)
        self.assertEqual(self._status(build_roll_call(self.rehearsal), self.member), 'present')

    def test_no_record_after_deadline_is_absent(self):
        """請假截止後仍沒有紀錄 → 缺席（與出席統計規則相同）"""
        from apps.events.roll_call import build_roll_call

        self.assertEqual(self._status(build_roll_call(self.past), self.member), 'absent')

    def test_rows_sorted_by_instrument_category(self):
        """依樂器分類排：木管 → 銅管 → … → 未設定樂器；排除管理員、槍手與已退團"""
        from apps.events.roll_call import build_roll_call

        no_inst = self._member('rc_noinst')
        guest = self._member('rc_guest', self.flute)
        guest.role = User.Role.GUEST
        guest.save()
        self._member('rc_left', self.flute, is_active=False)
        rc = build_roll_call(self.rehearsal)
        self.assertEqual([r['instrument'] for r in rc['rows']], ['點名長笛', '點名法國號', '未設定樂器'])
        self.assertEqual(self._status(rc, no_inst), 'unconfirmed')
        self.assertIsNone(self._status(rc, guest))
        self.assertEqual(rc['member_count'], 3)

    def test_roll_call_page_officer_only(self):
        """點名表頁只有幹部能看，一般團員被導回排練詳情"""
        url = reverse('events:rehearsal_roll_call', args=[self.rehearsal.pk])
        self.client.force_login(self.member)
        self.assertRedirects(r := self.client.get(url),
                             reverse('events:rehearsal_detail', args=[self.rehearsal.pk]),
                             fetch_redirect_response=False)
        self.client.force_login(self.officer)
        r = self.client.get(url)
        self.assertContains(r, '點名表')
        self.assertContains(r, '請假待審核')
        self.assertContains(r, '點名團員')

    def test_officer_home_shows_roll_call(self):
        """幹部首頁下方顯示這場排練的點名表；一般團員看不到"""
        LeaveRequest.objects.create(member=self.member, rehearsal=self.rehearsal, reason='出差')
        self.client.force_login(self.officer)
        r = self.client.get(reverse('public:index'))
        self.assertContains(r, '排練點名表')
        self.assertContains(r, reverse('events:rehearsal_roll_call', args=[self.rehearsal.pk]))
        self.client.force_login(self.member)
        r = self.client.get(reverse('public:index'))
        self.assertNotContains(r, '排練點名表')

    def test_checkin_button_hidden_after_checkin(self):
        """QR Code 還有效時：沒簽到顯示「我要簽到」，簽到後首頁與排練詳情改顯示「已簽到」"""
        from .models import RehearsalQRToken

        RehearsalQRToken.objects.create(
            rehearsal=self.rehearsal, expires_at=timezone.now() + timedelta(hours=4))
        self.client.force_login(self.member)
        detail = reverse('events:rehearsal_detail', args=[self.rehearsal.pk])
        for url in (reverse('public:index'), detail):
            r = self.client.get(url)
            self.assertContains(r, '我要簽到')
            self.assertNotContains(r, '已簽到')
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal, member=self.member,
            status=RehearsalAttendance.Status.PRESENT, checked_in_at=timezone.now())
        for url in (reverse('public:index'), detail):
            r = self.client.get(url)
            self.assertNotContains(r, '我要簽到')
            self.assertContains(r, '已簽到')

    def test_people_list_for_filter_and_sort(self):
        """名單檢視資料：每人一筆、帶樂器與狀態排序值；分類只列出有人的分類"""
        from apps.events.roll_call import build_roll_call

        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal, member=self.member, status=RehearsalAttendance.Status.PRESENT)
        rc = build_roll_call(self.rehearsal)
        people = {p['member'].pk: p for p in rc['people']}
        self.assertEqual(len(people), rc['member_count'])
        self.assertEqual(people[self.member.pk]['status'], 'present')
        self.assertEqual(people[self.member.pk]['inst_rank'], 0)        # 木管排第一列
        self.assertEqual(people[self.officer.pk]['status'], 'unconfirmed')
        self.assertEqual([c for c, _ in rc['categories']], ['woodwind', 'brass'])
        self.client.force_login(self.officer)
        r = self.client.get(reverse('events:rehearsal_roll_call', args=[self.rehearsal.pk]))
        self.assertContains(r, 'value="cat:woodwind"')
        self.assertContains(r, 'data-view="list"')

    def test_expected_lists_only_coming_members(self):
        """團員版「誰會來」：只列已簽到與還沒簽到的人；請假（含待審）與缺席只算人數"""
        from apps.events.roll_call import build_expected

        present = self._member('ex_present', self.flute)
        approved = self._member('ex_approved', self.flute)
        pending = self._member('ex_pending', self.horn)
        absent = self._member('ex_absent', self.horn)
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal, member=present, status=RehearsalAttendance.Status.PRESENT)
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal, member=approved, status=RehearsalAttendance.Status.LEAVE)
        LeaveRequest.objects.create(member=pending, rehearsal=self.rehearsal, reason='加班')
        RehearsalAttendance.objects.create(
            rehearsal=self.rehearsal, member=absent, status=RehearsalAttendance.Status.ABSENT)
        ex = build_expected(self.rehearsal)
        rows = {r['instrument']: r for r in ex['rows']}
        self.assertEqual({m.pk for m in rows['點名長笛']['members']}, {present.pk, self.member.pk})
        self.assertEqual(rows['點名長笛']['away'], 1)
        self.assertEqual([m.pk for m in rows['點名法國號']['members']], [self.officer.pk])
        self.assertEqual(rows['點名法國號']['away'], 2)
        self.assertEqual((ex['coming'], ex['away']), (3, 3))

    def test_member_home_and_detail_show_expected_without_leave_names(self):
        """團員首頁與排練詳情顯示「誰會來」：看得到會來的人，看不到請假者名字與原因"""
        leaver = self._member('ex_leaver_name', self.flute)
        LeaveRequest.objects.create(member=leaver, rehearsal=self.rehearsal, reason='秘密原因')
        self.client.force_login(self.member)
        detail = reverse('events:rehearsal_detail', args=[self.rehearsal.pk])
        for url in (reverse('public:index'), detail):
            r = self.client.get(url)
            self.assertContains(r, '誰會來')
            self.assertContains(r, '點名幹部')
            self.assertContains(r, '請假／缺席 1 人')
            self.assertNotContains(r, 'ex_leaver_name')
            self.assertNotContains(r, '秘密原因')

    def test_expected_hidden_for_officer_guest_and_past(self):
        """幹部看完整點名表不看這份；訪客看不到；已過的排練不顯示"""
        detail = reverse('events:rehearsal_detail', args=[self.rehearsal.pk])
        self.client.force_login(self.officer)
        self.assertNotIn('這場誰會來', self.client.get(detail).content.decode())
        guest = self._member('ex_guest')
        guest.role = User.Role.GUEST
        guest.save()
        self.client.force_login(guest)
        self.assertNotIn('這場誰會來', self.client.get(detail).content.decode())
        self.client.force_login(self.member)
        r = self.client.get(reverse('events:rehearsal_detail', args=[self.past.pk]))
        self.assertNotIn('這場誰會來', r.content.decode())

    def test_home_switch_to_other_rehearsal(self):
        """首頁點名表預設今天／下次那場，?rehearsal= 可切換回看其他週；下拉列出各場排練"""
        self.client.force_login(self.officer)
        home = reverse('public:index')
        r = self.client.get(home)
        self.assertEqual(r.context['roll_call_rehearsal'], self.rehearsal)
        self.assertContains(r, f'{home}?rehearsal={self.past.pk}#roll-call-card')
        r = self.client.get(f'{home}?rehearsal={self.past.pk}')
        self.assertEqual(r.context['roll_call_rehearsal'], self.past)
        self.assertEqual(self._status(r.context['roll_call'], self.member), 'absent')
        self.assertContains(r, reverse('events:rehearsal_roll_call', args=[self.past.pk]))

    def test_home_switch_ignores_bad_param_and_members(self):
        """參數不合法時用預設那場；團員帶參數也看不到點名表"""
        home = reverse('public:index')
        self.client.force_login(self.officer)
        self.assertEqual(self.client.get(f'{home}?rehearsal=abc').context['roll_call_rehearsal'], self.rehearsal)
        self.client.force_login(self.member)
        self.assertNotIn('roll_call', self.client.get(f'{home}?rehearsal={self.past.pk}').context)

    def test_roll_call_page_switch(self):
        """完整點名表頁也有排練切換下拉，連到其他場的點名表"""
        self.client.force_login(self.officer)
        r = self.client.get(reverse('events:rehearsal_roll_call', args=[self.rehearsal.pk]))
        self.assertContains(r, 'id="rehearsal-switch"')
        self.assertContains(r, reverse('events:rehearsal_roll_call', args=[self.past.pk]))


class RehearsalRollCallEditTest(TestCase):
    """補點名：幹部／管理員可直接設定已開始排練的出席／請假／缺席，團員不行，未開始的排練不行"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='rce_officer', email='rce_officer@test.local', password='x',
            name='補點名幹部', role=User.Role.OFFICER)
        self.admin = User.objects.create_user(
            username='rce_admin', email='rce_admin@test.local', password='x',
            name='補點名管理員', role=User.Role.ADMIN)
        self.member = User.objects.create_user(
            username='rce_member', email='rce_member@test.local', password='x',
            name='補點名團員', role=User.Role.MEMBER)
        self.other = User.objects.create_user(
            username='rce_other', email='rce_other@test.local', password='x',
            name='補點名團員二', role=User.Role.MEMBER)
        venue = Venue.objects.create(name='補點名場地', type=Venue.Type.REHEARSAL)
        event = PerformanceEvent.objects.create(
            name='補點名演出', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30), performance_venue=venue)
        self.past = Rehearsal.objects.create(
            event=event, sequence=1, venue=venue, date=timezone.now() - timedelta(days=7))
        self.future = Rehearsal.objects.create(
            event=event, sequence=2, venue=venue, date=timezone.now() + timedelta(days=7))
        self.url = reverse('events:rehearsal_roll_call_edit', args=[self.past.pk])

    def _status(self, member):
        record = RehearsalAttendance.objects.filter(rehearsal=self.past, member=member).first()
        return record.status if record else None

    def test_officer_sets_statuses_and_logs(self):
        """幹部送出後寫入出席紀錄，沒選的人不動，每筆異動記 log"""
        self.client.force_login(self.officer)
        with self.assertLogs('apps.events.views', level='INFO') as logs:
            r = self.client.post(self.url, {f'status_{self.member.pk}': 'present'})
        self.assertRedirects(r, reverse('events:rehearsal_roll_call', args=[self.past.pk]))
        self.assertEqual(self._status(self.member), 'present')
        self.assertIsNone(self._status(self.other))
        self.assertTrue(any('補點名幹部' in line and '補點名團員' in line for line in logs.output))

    def test_admin_can_edit(self):
        """管理員也能補點名"""
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.client.post(self.url, {f'status_{self.member.pk}': 'leave'})
        self.assertEqual(self._status(self.member), 'leave')

    def test_change_existing_clears_checkin_time(self):
        """出席改成缺席：更新原紀錄並清掉簽到時間"""
        RehearsalAttendance.objects.create(
            rehearsal=self.past, member=self.member,
            status=RehearsalAttendance.Status.PRESENT, checked_in_at=timezone.now())
        self.client.force_login(self.officer)
        self.client.post(self.url, {f'status_{self.member.pk}': 'absent'})
        record = RehearsalAttendance.objects.get(rehearsal=self.past, member=self.member)
        self.assertEqual(record.status, 'absent')
        self.assertIsNone(record.checked_in_at)

    def test_invalid_value_ignored(self):
        """不合法的值（如 pending）不寫入"""
        self.client.force_login(self.officer)
        self.client.post(self.url, {f'status_{self.member.pk}': 'pending'})
        self.assertIsNone(self._status(self.member))

    def test_member_forbidden(self):
        """一般團員不能補點名"""
        self.client.force_login(self.member)
        r = self.client.post(self.url, {f'status_{self.member.pk}': 'present'})
        self.assertRedirects(r, reverse('events:rehearsal_detail', args=[self.past.pk]))
        self.assertIsNone(self._status(self.member))

    def test_future_rehearsal_blocked(self):
        """還沒開始的排練不能補點名，點名表也不顯示按鈕"""
        self.client.force_login(self.officer)
        url = reverse('events:rehearsal_roll_call_edit', args=[self.future.pk])
        r = self.client.post(url, {f'status_{self.member.pk}': 'present'})
        self.assertRedirects(r, reverse('events:rehearsal_roll_call', args=[self.future.pk]))
        self.assertFalse(RehearsalAttendance.objects.filter(rehearsal=self.future).exists())
        page = self.client.get(reverse('events:rehearsal_roll_call', args=[self.future.pk]))
        self.assertNotContains(page, url)
        page = self.client.get(reverse('events:rehearsal_roll_call', args=[self.past.pk]))
        self.assertContains(page, self.url)

    def test_form_shows_members_with_current_status(self):
        """表單列出團員，既有紀錄預先選好"""
        RehearsalAttendance.objects.create(
            rehearsal=self.past, member=self.member, status=RehearsalAttendance.Status.LEAVE)
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, '補點名團員二')
        self.assertContains(r, f'id="s{self.member.pk}_leave" autocomplete="off"\n                     data-initial="1" checked')

    def test_bulk_controls_present_and_not_submitted(self):
        """勾選框、批次標記按鈕（標記為出席／請假／缺席）、待儲存標示、樂器下拉與姓名搜尋都在；勾選框沒有 name，不會被當成狀態送出"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, 'id="rc-pick-all"')
        self.assertContains(r, f'id="pick{self.member.pk}" data-member="{self.member.pk}"')
        for value in ('present', 'leave', 'absent'):
            self.assertContains(r, f'data-bulk="{value}"')
        self.assertNotContains(r, 'name="pick')
        # 樂器下拉（依樂器分組，附人數）與只找姓名的搜尋框；兩者都沒有 name，不會送出
        self.assertContains(r, '<option value="未設定樂器">未設定樂器（3）</option>')
        self.assertContains(r, 'placeholder="搜尋姓名"')
        # 批次按鈕是「標記」（只改畫面，按儲存才寫入）：待儲存標示與儲存鈕人數由前端更新
        self.assertContains(r, '>標記為出席</button>')
        self.assertContains(r, 'class="badge text-bg-warning rc-pending" hidden>待儲存</span>')
        self.assertContains(r, 'id="rc-save"')

    def test_event_schedule_shows_button_for_started_only(self):
        """演出活動頁的排練時間表：幹部在已開始的排練看得到「補點名」，未開始的沒有；團員看不到"""
        event_url = reverse('events:event_detail', args=[self.past.event.pk])
        future_url = reverse('events:rehearsal_roll_call_edit', args=[self.future.pk])
        self.client.force_login(self.officer)
        r = self.client.get(event_url)
        self.assertContains(r, self.url)
        self.assertNotContains(r, future_url)
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(event_url), self.url)


class ExtraPracticeTest(TestCase):
    """團練後加練調查：幹部設定（帶入上一場）、團員回覆要／不要、均攤費用、截止、還沒回覆只給幹部、首頁也能回覆"""

    def setUp(self):
        from .models import ExtraPractice
        self.ExtraPractice = ExtraPractice
        self.officer = User.objects.create_user(
            username='xp_officer', email='xp_officer@test.local', password='x',
            name='加練幹部', role=User.Role.OFFICER)
        self.member = User.objects.create_user(
            username='xp_member', email='xp_member@test.local', password='x',
            name='加練團員', role=User.Role.MEMBER)
        self.other = User.objects.create_user(
            username='xp_other', email='xp_other@test.local', password='x',
            name='加練團員二', role=User.Role.MEMBER)
        self.guest = User.objects.create_user(
            username='xp_guest', email='xp_guest@test.local', password='x',
            name='加練槍手', role=User.Role.GUEST)
        venue = Venue.objects.create(name='加練場地', type=Venue.Type.REHEARSAL)
        self.event = PerformanceEvent.objects.create(
            name='加練演出', type=PerformanceEvent.Type.CONCERT,
            performance_date=timezone.now() + timedelta(days=30), performance_venue=venue)
        self.venue = venue
        self.rehearsal = Rehearsal.objects.create(
            event=self.event, sequence=2, venue=venue, date=timezone.now() + timedelta(days=2))
        self.edit_url = reverse('events:extra_practice_edit', args=[self.rehearsal.pk])
        self.respond_url = reverse('events:extra_practice_respond', args=[self.rehearsal.pk])
        self.detail_url = reverse('events:rehearsal_detail', args=[self.rehearsal.pk])

    def _practice(self, **extra):
        data = dict(rehearsal=self.rehearsal, start_time=datetime(2000, 1, 1, 13, 30).time(),
                    end_time=datetime(2000, 1, 1, 16, 0).time(), room_fee=1000,
                    deadline=timezone.now() + timedelta(days=1))
        data.update(extra)
        return self.ExtraPractice.objects.create(**data)

    def test_officer_sets_practice(self):
        """幹部設定時段、費用、說明、截止"""
        self.client.force_login(self.officer)
        r = self.client.post(self.edit_url, {
            'start_time': '13:30', 'end_time': '16:00', 'room_fee': '1200',
            'note': '小教室 B', 'deadline': '2030-01-01T09:00'})
        self.assertRedirects(r, self.detail_url, fetch_redirect_response=False)
        p = self.ExtraPractice.objects.get(rehearsal=self.rehearsal)
        self.assertEqual((p.room_fee, p.note, p.created_by), (1200, '小教室 B', self.officer))

    def test_invalid_input_rejected(self):
        """結束早於開始、費用不是整數時不存"""
        self.client.force_login(self.officer)
        self.client.post(self.edit_url, {
            'start_time': '16:00', 'end_time': '13:30', 'room_fee': 'abc', 'deadline': '2030-01-01T09:00'})
        self.assertFalse(self.ExtraPractice.objects.exists())

    def test_new_form_prefills_last_practice(self):
        """新設定時帶入上一場的時段、費用與說明；截止預設排練開始"""
        earlier = Rehearsal.objects.create(
            event=self.event, sequence=1, venue=self.venue, date=timezone.now() - timedelta(days=5))
        self._practice(rehearsal=earlier, room_fee=900, note='上週的說明')
        self.client.force_login(self.officer)
        form = self.client.get(self.edit_url).context['form']
        self.assertEqual((form['start_time'], form['room_fee'], form['note']), ('13:30', 900, '上週的說明'))
        self.assertEqual(form['deadline'], timezone.localtime(self.rehearsal.date).strftime('%Y-%m-%dT%H:%M'))

    def test_member_cannot_set(self):
        """一般團員不能設定"""
        self.client.force_login(self.member)
        self.client.post(self.edit_url, {
            'start_time': '13:30', 'end_time': '16:00', 'room_fee': '0', 'deadline': '2030-01-01T09:00'})
        self.assertFalse(self.ExtraPractice.objects.exists())

    def test_respond_and_change(self):
        """團員回覆要＋備註，截止前可改成不要"""
        from .models import ExtraPracticeResponse
        p = self._practice()
        self.client.force_login(self.member)
        self.client.post(self.respond_url, {'joining': 'yes', 'note': '只能到三點'})
        resp = ExtraPracticeResponse.objects.get(practice=p, member=self.member)
        self.assertEqual((resp.joining, resp.note), (True, '只能到三點'))
        self.client.post(self.respond_url, {'joining': 'no'})
        resp.refresh_from_db()
        self.assertFalse(resp.joining)
        self.assertEqual(ExtraPracticeResponse.objects.count(), 1)

    def test_closed_and_guest_cannot_respond(self):
        """截止後不能回覆；槍手不在對象內"""
        from .models import ExtraPracticeResponse
        self._practice(deadline=timezone.now() - timedelta(minutes=1))
        self.client.force_login(self.member)
        self.client.post(self.respond_url, {'joining': 'yes'})
        self.assertFalse(ExtraPracticeResponse.objects.exists())
        self.ExtraPractice.objects.update(deadline=timezone.now() + timedelta(days=1))
        self.client.force_login(self.guest)
        self.client.post(self.respond_url, {'joining': 'yes'})
        self.assertFalse(ExtraPracticeResponse.objects.exists())

    def test_fee_split_and_visibility(self):
        """均攤無條件進位；團員看得到參加名單與每人費用，看不到還沒回覆名單（幹部才有）"""
        from .models import ExtraPracticeResponse
        p = self._practice(room_fee=1000)
        for m in (self.member, self.other, self.officer):
            ExtraPracticeResponse.objects.create(practice=p, member=m, joining=True)
        self.client.force_login(self.member)
        r = self.client.get(self.detail_url)
        self.assertEqual(r.context['extra']['fee_per_person'], 334)
        self.assertContains(r, '加練團員二')
        self.assertIsNone(r.context['extra']['no_reply'])
        self.assertNotContains(r, '還沒回覆')

    def test_officer_sees_no_reply_and_copy(self):
        """幹部看得到還沒回覆的名單（不含槍手）與「複製加練調查」"""
        self._practice()
        self.client.force_login(self.officer)
        r = self.client.get(self.detail_url)
        names = [m.name for m in r.context['extra']['no_reply']]
        self.assertIn('加練團員', names)
        self.assertNotIn('加練槍手', names)
        self.assertContains(r, '複製加練調查')
        self.assertContains(r, '場地費 1000 元，參加的人均攤')

    def test_home_shows_card_and_respond_returns_home(self):
        """首頁顯示加練卡片，從首頁回覆後回到首頁"""
        self._practice()
        self.client.force_login(self.member)
        home = reverse('public:index')
        self.assertContains(self.client.get(home), 'id="extra-practice"')
        r = self.client.post(self.respond_url, {'joining': 'yes', 'next': home})
        self.assertRedirects(r, home, fetch_redirect_response=False)

    def test_delete_practice(self):
        """幹部取消這場調查，回覆一併刪除"""
        from .models import ExtraPracticeResponse
        p = self._practice()
        ExtraPracticeResponse.objects.create(practice=p, member=self.member, joining=True)
        self.client.force_login(self.officer)
        self.client.post(self.edit_url, {'action': 'delete'})
        self.assertFalse(self.ExtraPractice.objects.exists())
        self.assertFalse(ExtraPracticeResponse.objects.exists())
