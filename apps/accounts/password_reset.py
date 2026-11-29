"""
忘記密碼：團員在登入頁輸入 Email，系統寄出「重設密碼連結」，點連結後自行設定新密碼。

沿用 Django 內建的密碼重設流程（PasswordResetView 等），只換掉表單與信件內容。為什麼是寄連結、
不是像幹部「重設臨時密碼」那樣直接寄一組新密碼：
    - 任何人都能在這頁輸入別人的 Email。寄連結的話，**密碼要等本人點了連結才會變**，
      別人無法藉此把某位團員的密碼改掉、害他登不進去。
    - 連結的 token 綁著目前的密碼雜湊與上次登入時間，改過一次密碼就失效（一次性），
      過了 PASSWORD_RESET_TIMEOUT 也失效。

其他規則：
    - 不管 Email 有沒有對應帳號，畫面都顯示同一句「如果有對應帳號，已寄出」，
      避免被拿來試探哪些 Email 是團員（Django 內建行為，這裡維持）。
    - 槍手（role=guest）不能登入，不寄。
    - 同一個 Email 一小時最多寄 MAX_REQUESTS_PER_HOUR 封，超過就靜默不寄（畫面一樣），
      避免有人一直按、把對方信箱灌爆。計數放 Django cache，與登入鎖定（login_throttle）同一套。
    - 設定新密碼成功時：清掉 must_change_password（自己設的就是正式密碼），
      並解除登入鎖定（被鎖住的人可以用這條路馬上進來）。
    - 信裡同時附上帳號名稱：帳號是系統用 Email 前綴產生的，忘記密碼的人多半也記不得帳號。
"""
import hashlib
import logging

from django import forms
from django.conf import settings
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.core.cache import cache
from django.urls import reverse_lazy

from . import login_throttle
from .models import User

logger = logging.getLogger(__name__)

MAX_REQUESTS_PER_HOUR = 3


def _rate_key(email):
    normalized = (email or '').strip().lower()
    return 'pw-reset:' + hashlib.sha256(normalized.encode()).hexdigest()


def allow_request(email):
    """這個 Email 這一小時內還能不能再寄。能的話順便記一次。"""
    key = _rate_key(email)
    count = cache.get(key, 0)
    if count >= MAX_REQUESTS_PER_HOUR:
        return False
    cache.set(key, count + 1, 60 * 60)
    return True


class MemberPasswordResetForm(PasswordResetForm):
    email = forms.EmailField(
        label='Email', max_length=254,
        widget=forms.EmailInput(attrs={'class': 'form-control', 'autocomplete': 'email', 'autofocus': True}),
    )

    def get_users(self, email):
        # 內建規則（Email 不分大小寫、在團、有可用密碼）之外，再排除不能登入的槍手
        return (u for u in super().get_users(email) if u.role != User.Role.GUEST)

    def save(self, *args, **kwargs):
        if not allow_request(self.cleaned_data['email']):
            logger.info('忘記密碼：同一 Email 一小時內請求過多，這次不寄')
            return
        # 信裡的網址優先用 .env 的 SITE_URL（正式站經 Tailscale 轉進來，request 看到的主機不一定對外可用），
        # 沒設才照 Django 預設用這次請求的網域
        if settings.SITE_URL:
            kwargs['extra_email_context'] = {
                **(kwargs.get('extra_email_context') or {}), 'site_url': settings.SITE_URL,
            }
        # 寄信失敗時 Django 內建的 send_mail 會自己攔下並記 log（django.contrib.auth），
        # 畫面照常導到「已寄出」，不會 500、也不會透露這個 Email 有帳號（ForgotPasswordTest 有測）
        super().save(*args, **kwargs)


class MemberSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def save(self, commit=True):
        user = super().save(commit=False)
        user.must_change_password = False
        if commit:
            user.save()
        login_throttle.reset(user.get_username())
        return user


class ForgotPasswordView(auth_views.PasswordResetView):
    form_class = MemberPasswordResetForm
    template_name = 'accounts/password_reset_form.html'
    email_template_name = 'accounts/password_reset_email.txt'
    subject_template_name = 'accounts/password_reset_subject.txt'
    success_url = reverse_lazy('accounts:password_reset_sent')


class ForgotPasswordSentView(auth_views.PasswordResetDoneView):
    template_name = 'accounts/password_reset_sent.html'


class ResetPasswordConfirmView(auth_views.PasswordResetConfirmView):
    form_class = MemberSetPasswordForm
    template_name = 'accounts/password_reset_confirm.html'
    success_url = reverse_lazy('accounts:password_reset_complete')


class ResetPasswordCompleteView(auth_views.PasswordResetCompleteView):
    template_name = 'accounts/password_reset_complete.html'
