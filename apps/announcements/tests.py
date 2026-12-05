from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from .models import Announcement


class AnnouncementListTest(TestCase):
    """公告列表頁的可見性控制"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='ann_member', email='ann_member@test.local',
            password='testpass123', name='測試團員', role=User.Role.MEMBER,
        )
        self.officer = User.objects.create_user(
            username='ann_officer', email='ann_officer@test.local',
            password='testpass123', name='測試幹部', role=User.Role.OFFICER,
        )
        now = timezone.now()
        self.pub_public = Announcement.objects.create(
            title='公開公告', content='內容', visibility=Announcement.Visibility.PUBLIC,
            created_by=self.officer, published_at=now,
        )
        self.pub_member = Announcement.objects.create(
            title='團員公告', content='內容', visibility=Announcement.Visibility.MEMBER_ONLY,
            created_by=self.officer, published_at=now,
        )
        self.pub_officer = Announcement.objects.create(
            title='幹部公告', content='內容', visibility=Announcement.Visibility.OFFICER_ONLY,
            created_by=self.officer, published_at=now,
        )
        self.draft = Announcement.objects.create(
            title='草稿公告', content='內容', visibility=Announcement.Visibility.PUBLIC,
            created_by=self.officer,
        )
        self.url = reverse('announcements:announcement_list')

    def test_unauthenticated_sees_only_public(self):
        """未登入只看到公開公告"""
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '公開公告')
        self.assertNotContains(r, '團員公告')
        self.assertNotContains(r, '幹部公告')

    def test_unauthenticated_cannot_see_draft(self):
        """未登入看不到草稿"""
        r = self.client.get(self.url)
        self.assertNotContains(r, '草稿公告')

    def test_member_sees_public_and_member(self):
        """一般團員看到公開 + 團員限定"""
        self.client.force_login(self.member)
        r = self.client.get(self.url)
        self.assertContains(r, '公開公告')
        self.assertContains(r, '團員公告')
        self.assertNotContains(r, '幹部公告')

    def test_member_cannot_see_draft(self):
        """一般團員看不到草稿"""
        self.client.force_login(self.member)
        r = self.client.get(self.url)
        self.assertNotContains(r, '草稿公告')

    def test_officer_sees_all_published(self):
        """幹部看到全部已發布公告（含幹部限定）"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, '公開公告')
        self.assertContains(r, '團員公告')
        self.assertContains(r, '幹部公告')

    def test_officer_cannot_see_draft_in_list(self):
        """幹部在列表頁看不到草稿（草稿只在管理頁）"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertNotContains(r, '草稿公告')

    def test_officer_sections_ordered_top_to_bottom(self):
        """幹部列表由上而下依序為 幹部限定 → 團員限定 → 公開"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        body = r.content.decode()
        self.assertLess(body.index('幹部限定'), body.index('團員限定'))
        self.assertLess(body.index('團員限定'), body.index('公開'))

    def test_member_has_no_officer_section(self):
        """一般團員只有團員限定與公開兩區，沒有幹部限定區"""
        self.client.force_login(self.member)
        r = self.client.get(self.url)
        self.assertNotContains(r, '幹部限定')
        body = r.content.decode()
        self.assertLess(body.index('團員限定'), body.index('公開'))

    def test_unauthenticated_has_only_public_section(self):
        """未登入只有公開區，另外兩區的標題都不出現"""
        r = self.client.get(self.url)
        self.assertContains(r, '公開')
        self.assertNotContains(r, '幹部限定')
        self.assertNotContains(r, '團員限定')

    def test_empty_section_still_shown(self):
        """某一區沒有公告時仍顯示區塊標題與空白提示，版面不會少一塊"""
        self.pub_member.delete()
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, '團員限定')
        self.assertContains(r, '這一區目前沒有公告。')

    def test_nav_shows_announcement_link_when_logged_out(self):
        """未登入時導覽列仍有公告入口（公開公告不能只靠手打網址才找得到）"""
        r = self.client.get(reverse('public:index'))
        self.assertContains(r, self.url)


class AnnouncementDetailTest(TestCase):
    """公告詳情頁的存取控制"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='det_member', email='det_member@test.local',
            password='testpass123', name='測試團員', role=User.Role.MEMBER,
        )
        self.officer = User.objects.create_user(
            username='det_officer', email='det_officer@test.local',
            password='testpass123', name='測試幹部', role=User.Role.OFFICER,
        )
        now = timezone.now()
        self.public_ann = Announcement.objects.create(
            title='公開詳情', content='詳細內容', visibility=Announcement.Visibility.PUBLIC,
            created_by=self.officer, published_at=now,
        )
        self.officer_ann = Announcement.objects.create(
            title='幹部詳情', content='幹部內容', visibility=Announcement.Visibility.OFFICER_ONLY,
            created_by=self.officer, published_at=now,
        )
        self.draft_ann = Announcement.objects.create(
            title='草稿詳情', content='草稿內容', visibility=Announcement.Visibility.PUBLIC,
            created_by=self.officer,
        )

    def test_unauthenticated_can_view_public(self):
        """未登入可查看公開公告詳情"""
        r = self.client.get(reverse('announcements:announcement_detail', args=[self.public_ann.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '詳細內容')

    def test_member_cannot_view_officer_only(self):
        """一般團員無法查看幹部限定公告詳情（404）"""
        self.client.force_login(self.member)
        r = self.client.get(reverse('announcements:announcement_detail', args=[self.officer_ann.pk]))
        self.assertEqual(r.status_code, 404)

    def test_officer_can_view_officer_only(self):
        """幹部可查看幹部限定公告詳情"""
        self.client.force_login(self.officer)
        r = self.client.get(reverse('announcements:announcement_detail', args=[self.officer_ann.pk]))
        self.assertEqual(r.status_code, 200)

    def test_draft_returns_404(self):
        """草稿對任何人都回 404"""
        self.client.force_login(self.officer)
        r = self.client.get(reverse('announcements:announcement_detail', args=[self.draft_ann.pk]))
        self.assertEqual(r.status_code, 404)


class AnnouncementManageTest(TestCase):
    """幹部公告管理頁"""

    def setUp(self):
        self.member = User.objects.create_user(
            username='mgr_member', email='mgr_member@test.local',
            password='testpass123', name='測試團員', role=User.Role.MEMBER,
        )
        self.officer = User.objects.create_user(
            username='mgr_officer', email='mgr_officer@test.local',
            password='testpass123', name='測試幹部', role=User.Role.OFFICER,
        )
        self.draft = Announcement.objects.create(
            title='草稿測試', content='內容', visibility=Announcement.Visibility.PUBLIC,
            created_by=self.officer,
        )
        self.url = reverse('announcements:announcement_manage')

    def test_unauthenticated_redirects(self):
        """未登入導向登入頁"""
        r = self.client.get(self.url)
        self.assertRedirects(r, f'/accounts/login/?next={self.url}', fetch_redirect_response=False)

    def test_member_redirects(self):
        """一般團員無權限，導向公告列表"""
        self.client.force_login(self.member)
        r = self.client.get(self.url)
        self.assertRedirects(r, reverse('announcements:announcement_list'), fetch_redirect_response=False)

    def test_officer_can_access(self):
        """幹部可進入管理頁"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)

    def test_manage_shows_draft(self):
        """管理頁顯示草稿"""
        self.client.force_login(self.officer)
        r = self.client.get(self.url)
        self.assertContains(r, '草稿測試')


class AnnouncementCreateTest(TestCase):
    """新增公告"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='cre_officer', email='cre_officer@test.local',
            password='testpass123', name='測試幹部', role=User.Role.OFFICER,
        )
        self.url = reverse('announcements:announcement_create')

    def test_officer_can_create(self):
        """幹部可新增公告，預設為草稿"""
        self.client.force_login(self.officer)
        r = self.client.post(self.url, {
            'title': '新公告標題',
            'content': '公告內容',
            'visibility': Announcement.Visibility.MEMBER_ONLY,
        })
        self.assertRedirects(r, reverse('announcements:announcement_manage'), fetch_redirect_response=False)
        ann = Announcement.objects.get(title='新公告標題')
        self.assertIsNone(ann.published_at)
        self.assertEqual(ann.created_by, self.officer)

    def test_empty_title_is_rejected(self):
        """空標題應被擋回"""
        self.client.force_login(self.officer)
        r = self.client.post(self.url, {
            'title': '',
            'content': '內容',
            'visibility': Announcement.Visibility.PUBLIC,
        })
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Announcement.objects.exists())

    def test_empty_content_is_rejected(self):
        """空內容應被擋回"""
        self.client.force_login(self.officer)
        r = self.client.post(self.url, {
            'title': '標題',
            'content': '',
            'visibility': Announcement.Visibility.PUBLIC,
        })
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Announcement.objects.exists())


class AnnouncementEditTest(TestCase):
    """編輯公告"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='edt_officer', email='edt_officer@test.local',
            password='testpass123', name='測試幹部', role=User.Role.OFFICER,
        )
        self.ann = Announcement.objects.create(
            title='原標題', content='原內容', visibility=Announcement.Visibility.PUBLIC,
            created_by=self.officer,
        )
        self.url = reverse('announcements:announcement_edit', args=[self.ann.pk])

    def test_officer_can_edit(self):
        """幹部可編輯公告"""
        self.client.force_login(self.officer)
        self.client.post(self.url, {
            'title': '新標題',
            'content': '新內容',
            'visibility': Announcement.Visibility.MEMBER_ONLY,
        })
        self.ann.refresh_from_db()
        self.assertEqual(self.ann.title, '新標題')
        self.assertEqual(self.ann.visibility, Announcement.Visibility.MEMBER_ONLY)

    def test_invalid_edit_does_not_save(self):
        """空標題的編輯不儲存"""
        self.client.force_login(self.officer)
        self.client.post(self.url, {
            'title': '',
            'content': '新內容',
            'visibility': Announcement.Visibility.PUBLIC,
        })
        self.ann.refresh_from_db()
        self.assertEqual(self.ann.title, '原標題')


class AnnouncementPublishTest(TestCase):
    """發布 / 取消發布"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='pub_officer', email='pub_officer@test.local',
            password='testpass123', name='測試幹部', role=User.Role.OFFICER,
        )
        self.draft = Announcement.objects.create(
            title='草稿', content='內容', visibility=Announcement.Visibility.PUBLIC,
            created_by=self.officer,
        )
        self.published = Announcement.objects.create(
            title='已發布', content='內容', visibility=Announcement.Visibility.PUBLIC,
            created_by=self.officer, published_at=timezone.now(),
        )

    def test_publish_draft_sets_published_at(self):
        """發布草稿後 published_at 有值"""
        self.client.force_login(self.officer)
        self.client.post(reverse('announcements:announcement_publish', args=[self.draft.pk]))
        self.draft.refresh_from_db()
        self.assertIsNotNone(self.draft.published_at)

    def test_unpublish_clears_published_at(self):
        """取消發布後 published_at 為 None"""
        self.client.force_login(self.officer)
        self.client.post(reverse('announcements:announcement_publish', args=[self.published.pk]))
        self.published.refresh_from_db()
        self.assertIsNone(self.published.published_at)


class AnnouncementDeleteTest(TestCase):
    """刪除公告"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='del_officer', email='del_officer@test.local',
            password='testpass123', name='測試幹部', role=User.Role.OFFICER,
        )
        self.ann = Announcement.objects.create(
            title='待刪公告', content='內容', visibility=Announcement.Visibility.PUBLIC,
            created_by=self.officer,
        )

    def test_officer_can_delete(self):
        """幹部可刪除公告"""
        self.client.force_login(self.officer)
        self.client.post(reverse('announcements:announcement_delete', args=[self.ann.pk]))
        self.assertFalse(Announcement.objects.filter(pk=self.ann.pk).exists())

    def test_get_request_does_not_delete(self):
        """GET 請求不刪除"""
        self.client.force_login(self.officer)
        self.client.get(reverse('announcements:announcement_delete', args=[self.ann.pk]))
        self.assertTrue(Announcement.objects.filter(pk=self.ann.pk).exists())


class AnnouncementRichTextTest(TestCase):
    """公告格式化文字（Quill 編輯器）：存檔與顯示都經白名單過濾、舊純文字照常顯示"""

    def setUp(self):
        self.officer = User.objects.create_user(
            username='rt_officer', email='rt_officer@test.local',
            password='testpass123', name='測試幹部', role=User.Role.OFFICER,
        )
        self.create_url = reverse('announcements:announcement_create')

    def _create(self, content):
        self.client.force_login(self.officer)
        self.client.post(self.create_url, {
            'title': '格式測試', 'content': content,
            'visibility': Announcement.Visibility.PUBLIC,
        })
        return Announcement.objects.filter(title='格式測試').first()

    def _publish(self, content):
        return Announcement.objects.create(
            title='顯示測試', content=content, visibility=Announcement.Visibility.PUBLIC,
            created_by=self.officer, published_at=timezone.now(),
        )

    def test_toolbar_formats_are_kept(self):
        """字級、粗體、底線、刪除線、顏色、底色、清單、對齊、縮排、連結都保留"""
        html = (
            '<p class="ql-align-center"><span class="ql-size-large">大</span>'
            '<strong>粗</strong><em>斜</em><u>底線</u><s>刪</s>'
            '<span style="color: rgb(230, 0, 0); background-color: #ffff00;">色</span></p>'
            '<ol><li data-list="bullet" class="ql-indent-1"><span class="ql-ui" contenteditable="false">'
            '</span>項目</li></ol>'
            '<p><a href="https://example.com">連結</a></p>'
        )
        ann = self._create(html)
        for kept in ['class="ql-align-center"', 'class="ql-size-large"', '<strong>粗</strong>',
                     '<em>斜</em>', '<u>底線</u>', '<s>刪</s>', 'color: rgb(230, 0, 0)',
                     'background-color: #ffff00', 'data-list="bullet"', 'ql-indent-1',
                     'href="https://example.com"']:
            self.assertIn(kept, ann.content)

    def test_size_and_color_on_inline_tags_are_kept(self):
        """格式疊加時 Quill 把字級與顏色直接寫在 <u>／<strong> 上，也要保留"""
        ann = self._create(
            '<p><u class="ql-size-large" style="color: rgb(230, 0, 0);">底線大紅</u>'
            '<strong class="ql-size-huge" style="background-color: #ffff00;">粗</strong></p>'
        )
        self.assertIn('<u class="ql-size-large" style="color: rgb(230, 0, 0)">', ann.content)
        self.assertIn('<strong class="ql-size-huge" style="background-color: #ffff00">', ann.content)

    def test_dangerous_html_is_stripped_on_save(self):
        """<script>、事件屬性、javascript: 連結、不在白名單的 class／樣式都被拿掉"""
        ann = self._create(
            '<p onclick="alert(1)" class="evil ql-align-right">安全文字'
            '<script>alert(1)</script><img src=x onerror=alert(1)>'
            '<a href="javascript:alert(1)">壞連結</a>'
            '<span style="position: fixed; color: #000; background: url(x)">x</span></p>'
        )
        self.assertIn('安全文字', ann.content)
        self.assertIn('ql-align-right', ann.content)
        for bad in ['<script', 'onclick', 'onerror', '<img', 'javascript:', 'evil',
                    'position', 'url(']:
            self.assertNotIn(bad, ann.content)

    def test_empty_editor_is_rejected(self):
        """Quill 空白時送出 <p><br></p>，應視為沒填內容"""
        self.assertIsNone(self._create('<p><br></p>'))

    def test_plain_text_submission_kept_as_is(self):
        """沒跑 JS 時送出的純文字原樣保存，不被跳脫成 &lt;"""
        ann = self._create('第一行 a<b\n第二行')
        self.assertEqual(ann.content, '第一行 a<b\n第二行')

    def test_detail_renders_formatting(self):
        """詳情頁輸出格式化 HTML 並載入 Quill 樣式"""
        ann = self._publish('<p><u>底線文字</u></p>')
        r = self.client.get(reverse('announcements:announcement_detail', args=[ann.pk]))
        self.assertContains(r, '<u>底線文字</u>', html=False)
        self.assertContains(r, 'vendor/quill-2.0.3/quill.snow.css')

    def test_detail_sanitizes_stored_html(self):
        """顯示時再過濾一次：從後台直接寫進資料庫的惡意 HTML 也不會輸出"""
        ann = self._publish('<p>正文<script>alert(1)</script><img src=x onerror=alert(1)></p>')
        r = self.client.get(reverse('announcements:announcement_detail', args=[ann.pk]))
        self.assertContains(r, '正文')
        self.assertNotContains(r, 'alert(1)')

    def test_legacy_plain_text_is_escaped_with_line_breaks(self):
        """舊純文字公告：跳脫特殊字元，一行一段、空行保留"""
        ann = self._publish('第一行 <b>不是粗體</b>\n\n第三行')
        r = self.client.get(reverse('announcements:announcement_detail', args=[ann.pk]))
        self.assertContains(r, '<p>第一行 &lt;b&gt;不是粗體&lt;/b&gt;</p><p><br></p><p>第三行</p>', html=False)

    def test_edit_form_loads_editor_with_existing_content(self):
        """編輯頁載入 Quill，並把既有內容（舊純文字轉段落）放進編輯器"""
        ann = self._publish('舊內容')
        self.client.force_login(self.officer)
        r = self.client.get(reverse('announcements:announcement_edit', args=[ann.pk]))
        self.assertContains(r, 'vendor/quill-2.0.3/quill.js')
        self.assertContains(r, '&lt;p&gt;舊內容&lt;/p&gt;')  # 放在 textarea 裡，所以是跳脫後的樣子


class LineTextTest(TestCase):
    """公告內容轉 LINE 純文字：段落、空行、清單、縮排、連結保留，格式（粗體、顏色）拿掉"""

    def _text(self, html):
        from apps.announcements.richtext import line_text

        return line_text(html)

    def test_paragraphs_and_blank_lines(self):
        """一段一行，Quill 的空行 <p><br></p> 保留成空行，粗體等格式拿掉"""
        html = '<p><strong>週六</strong>排練</p><p><br></p><p>13:00 集合</p>'
        self.assertEqual(self._text(html), '週六排練\n\n13:00 集合')

    def test_lists_with_indent(self):
        """編號／項目清單、縮排層級用全形空白；回到上層時編號接續、下層重新算"""
        html = (
            '<ol>'
            '<li data-list="ordered"><span class="ql-ui" contenteditable="false"></span>集合</li>'
            '<li data-list="bullet" class="ql-indent-1"><span class="ql-ui"></span>帶譜架</li>'
            '<li data-list="ordered"><span class="ql-ui"></span>排練</li>'
            '<li data-list="ordered" class="ql-indent-1"><span class="ql-ui"></span>暖身</li>'
            '</ol>'
        )
        self.assertEqual(self._text(html), '1. 集合\n　• 帶譜架\n2. 排練\n　1. 暖身')

    def test_indented_paragraph_and_link(self):
        """段落縮排、連結文字後附網址（文字就是網址時不重複）"""
        html = ('<p class="ql-indent-2">縮排</p>'
                '<p>地點<a href="https://maps.example/x">輔大</a></p>'
                '<p><a href="https://fjcwo.example">https://fjcwo.example</a></p>')
        self.assertEqual(self._text(html),
                         '　　縮排\n地點輔大（https://maps.example/x）\nhttps://fjcwo.example')

    def test_entities_and_extra_blank_lines(self):
        """&nbsp; 轉空白、HTML 跳脫字元還原、連續多個空行縮成一個"""
        html = '<p>A&nbsp;&amp;&nbsp;B</p><p><br></p><p><br></p><p><br></p><p>C &lt; D</p>'
        self.assertEqual(self._text(html), 'A & B\n\nC < D')

    def test_legacy_plain_text(self):
        """舊公告（純文字）原樣保留換行"""
        self.assertEqual(self._text('第一行\r\n\r\n第二行\n'), '第一行\n\n第二行')
