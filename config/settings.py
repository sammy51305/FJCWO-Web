from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'django-insecure-)fcwve=n7xb1cg26twc!(#wlz2xv0z#)4bl6hh91%61mzdigp6')

DEBUG = os.environ.get('DJANGO_DEBUG', 'True') == 'True'

ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost 127.0.0.1').split()

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # 本地 apps
    'apps.accounts',
    'apps.events',
    'apps.scores',
    'apps.assets',
    'apps.finance',
    'apps.notifications',
    'apps.meetings',
    'apps.announcements',
    'apps.public',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # WhiteNoise 讓 Django 自己供應 static 檔案（PaaS 上沒有 Nginx 可用）。
    # 位置固定在 SecurityMiddleware 之後、其餘全部之前，這是官方要求的順序。
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'apps.accounts.middleware.ForcePasswordChangeMiddleware',
    'apps.public.middleware.NoIndexMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# 資料庫有兩種設定來源，本機與雲端各走一邊：
#   - 本機開發：沿用 DB_NAME / DB_USER / ... 五個變數（見 .env.example）
#   - 雲端部署：託管 Postgres（Neon、Render 等）給的是一條 DATABASE_URL 連線字串，
#     設了它就整包蓋過上面五個變數。conn_max_age 讓連線重用，免得每個 request 都重連；
#     ssl_require 是託管資料庫的硬性要求。
if os.environ.get('DATABASE_URL'):
    import dj_database_url

    DATABASES = {
        'default': dj_database_url.parse(
            os.environ['DATABASE_URL'], conn_max_age=600, ssl_require=True
        )
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('DB_NAME', 'fjcwo'),
            'USER': os.environ.get('DB_USER', 'fjcwo_user'),
            'PASSWORD': os.environ.get('DB_PASSWORD', ''),
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '5432'),
        }
    }

AUTH_USER_MODEL = 'accounts.User'

# 取代預設的 ModelBackend：同一帳號連續登入失敗 5 次鎖 15 分鐘，網站登入頁與 /admin/ 都適用
# （見 apps/accounts/login_throttle.py）。換掉後，部署前已登入者的 session 記的是舊 backend 路徑，
# 會被登出一次、重新登入即可。
AUTHENTICATION_BACKENDS = ['apps.accounts.login_throttle.ThrottledModelBackend']

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'zh-hant'
TIME_ZONE = 'Asia/Taipei'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']

# WhiteNoise 的壓縮儲存：collectstatic 時一併產生 .gz/.br。
# 刻意不用帶 manifest 的版本——manifest 會在檔名加雜湊，少一個檔案就整頁 500，
# 對測試站來說風險大於快取效益。
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}

# CSRF 驗證失敗時不顯示 Django 的「禁止 (403)」頁，改由這支 view 處理（登入頁過期就導回重新登入）
CSRF_FAILURE_VIEW = 'apps.accounts.views.csrf_failure'

# 雲端部署時必填：POST 表單的來源網域白名單（含 scheme，如 https://example.com）。
# 沒填會讓所有表單送出被擋成 CSRF 403。
CSRF_TRUSTED_ORIGINS = [
    o for o in os.environ.get('DJANGO_CSRF_TRUSTED_ORIGINS', '').split() if o
]

# ── 正式／測試站的安全設定 ────────────────────────────────────────────
# 全部以環境變數開關、預設關閉：本機開發與測試不受影響（測試時 Django 會把 DEBUG
# 設為 False，若改用 `if not DEBUG` 判斷，SSL 轉址會讓整套測試被 301 打掛）。
# 部署時在平台上把這兩個設為 True。
if os.environ.get('DJANGO_SECURE_SSL_REDIRECT', 'False') == 'True':
    SECURE_SSL_REDIRECT = True
    # PaaS 在反向代理層終結 TLS，Django 自己看到的是 http，
    # 靠這個 header 才知道使用者其實走的是 https，否則會無限轉址。
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# 登入閒置逾時：閒置超過 8 小時自動登出，期間內有任何操作就重新計時。
# Django 預設是「登入後固定 14 天」且不會延長；系統內有身分證字號、住址等個資，
# 長效登入風險偏高。SAVE_EVERY_REQUEST 讓每次請求都把期限往後推（滑動視窗），
# 代價是每個請求多一次 session 寫入，團內規模可忽略。
SESSION_COOKIE_AGE = 60 * 60 * 8
SESSION_SAVE_EVERY_REQUEST = True

if os.environ.get('DJANGO_SECURE_COOKIES', 'False') == 'True':
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# 敏感個資（身分證字號／住址／出生年月日）的欄位加密金鑰（#13-1 決定二）。
# 內容可以是任意字串，程式會用 SHA-256 推導出真正的 Fernet key（見 apps/accounts/fields.py）。
#
# 沒設就退回開發用預設值，本機與測試跑得動——**但那把公開在 repo 裡，等於沒加密**。
# 任何存放真實個資的環境都必須設，`build.sh` 部署時會擋下沒設的情況。
# 換金鑰會讓既有密文解不開（顯示為空），要換必須先解密再重新加密。
FIELD_ENCRYPTION_SECRET = os.environ.get(
    'DJANGO_FIELD_ENCRYPTION_KEY', 'insecure-dev-key-do-not-use-in-production'
)

# 測試站設 True：robots.txt 改為整站禁止，並在每個回應加上 X-Robots-Tag: noindex。
# 正式站維持 False，讓公開頁（關於百韻、組織章程、公開公告）搜尋得到。
ROBOTS_NOINDEX = os.environ.get('DJANGO_ROBOTS_NOINDEX', 'False') == 'True'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = '/accounts/login/'
LOGIN_REDIRECT_URL = '/'
# 忘記密碼信裡的重設連結有效時間（Django 預設 3 天）。連結是一次性的，這裡再縮短到 24 小時
PASSWORD_RESET_TIMEOUT = 24 * 60 * 60
LOGOUT_REDIRECT_URL = '/'

# 網站對外網址（例如 https://fjcwo.tail064d2b.ts.net），寄給團員的信會附上登入連結。
# 網址會變動、且各環境不同（本機／測試站／正式站），所以放 .env 而不寫死在程式裡；
# 換網址時跟 DJANGO_ALLOWED_HOSTS、DJANGO_CSRF_TRUSTED_ORIGINS 一起改。沒設就不附網址。
SITE_URL = os.environ.get('SITE_URL', '').strip().rstrip('/')

# LINE Bot 自動推播的總開關（2026-12-05 起預設關閉）。
# LINE 依收件人數計費：推一次到 58 人的團員群就扣 58 則，免費方案每月只有 200 則，
# 所以改由幹部用各頁的「複製 LINE 訊息」自己貼到群組（人發的訊息不扣額度）。
# 程式保留，要恢復時在 .env 設 LINE_PUSH_ENABLED=True 即可；檢查只在 push_line_message 一處。
LINE_PUSH_ENABLED = os.environ.get('LINE_PUSH_ENABLED', 'False') == 'True'

# Google 帳號登入（apps/accounts/google_auth.py）。兩個都填才啟用，否則登入頁不顯示按鈕。
# 只能登入既有團員帳號（以已驗證 email 比對），不會自動建帳號。
# Google Cloud Console 的「已授權的重新導向 URI」要登記 <網站網址>/accounts/login/google/callback/
GOOGLE_OAUTH_CLIENT_ID = os.environ.get('GOOGLE_OAUTH_CLIENT_ID', '')
GOOGLE_OAUTH_CLIENT_SECRET = os.environ.get('GOOGLE_OAUTH_CLIENT_SECRET', '')

EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'True') == 'True'
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'noreply@fjcwo.local')

# 沒有設定 SMTP 帳密時（本機開發預設如此），改用 console backend，
# 寄信內容直接印在終端機，不會因為缺少憑證而噴錯或卡住。
if EMAIL_HOST_USER and EMAIL_HOST_PASSWORD:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
else:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# ── Logging ──────────────────────────────────────────────────────────────────
# Django 的預設設定裡，`django.request`（也就是 500 的 traceback）只交給
# `mail_admins` handler，console handler 帶著 `require_debug_true` 過濾器——
# 意思是 `DEBUG=False` 的測試站／正式站噴 500 時，**Render 的 Logs 什麼都看不到**，
# 只剩 gunicorn 自己的訊息，等於線上出錯完全無從查起。
#
# 這裡全部改寫到 stderr：PaaS 上不寫 log 檔（容器重啟就沒了、免費方案也沒有磁碟），
# stdout/stderr 由平台收走就是慣例做法。本機開發跑 runserver 時一樣看得到。
LOG_LEVEL = os.environ.get('DJANGO_LOG_LEVEL', 'INFO').upper()

LOGGING = {
    'version': 1,
    # 不要關掉既有 logger：Django 內部與各 app 的 logger 都還要能用
    'disable_existing_loggers': False,
    'formatters': {
        'standard': {
            'format': '[{asctime}] {levelname} {name}: {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',  # 預設就是 stderr
            'formatter': 'standard',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': LOG_LEVEL,
    },
    'loggers': {
        # 未捕捉的例外：不論 DEBUG 與否都要印出 traceback，這是加這段的主要目的
        'django.request': {
            'handlers': ['console'],
            'level': 'ERROR',
            'propagate': False,
        },
        # 本專案自己的 logger（如 apps.notifications 的 LINE 推播成功／略過／失敗）
        'apps': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
    },
}
