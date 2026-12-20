# FJCWO-Web 設計邏輯說明

> 本文件說明 Phase 1 & 2 的設計決策、資料庫結構與各系統的運作邏輯。
> 目標讀者：接手開發或複習程式碼的人（包含自己）。
> 最後更新：2026-10-22（藏譜改版：樂譜庫存改藏譜、幹部限定，分譜改掛演出族群資料夾、演出標籤，見 §4.8／§4.12／§4.19）；2026-09-09（#13-2／#13-9／#13-10 改名「入團申請」、請假頁分部長提示、保險費分類，#13 全部結案；#13-4 樂譜庫存只列總譜；#13-7／#13-8 請假截止改當天 23:59、過期樣式明確；#11 批次匯入完成，P0 全數結案；測試站接上 Gmail SMTP，#10 完成；#13-1 決定二定案並實作敏感個資欄位加密，#13-1 全部完成；新增 #16 金鑰管理強化待辦；#13-5／#13-6 演出出席意願三態完成、演出請假廢除；測試站已上線 Render＋Neon 並加 robots.txt／noindex；#10 選定路線 A；#4 確認申報需身分證字號；#13-3 公告三欄已完成；2026-09-19 首頁「下次排練」改成當天整天都留著、加路徑標示，見 §4.11；2026-09-19 場地管理列表補用途說明與使用次數，見 §4.3）

---

## 目錄

1. [整體架構概念](#一整體架構概念)
2. [權限系統](#二權限系統)
3. [資料庫設計與 Model 關聯](#三資料庫設計與-model-關聯)
4. [各系統運作邏輯](#四各系統運作邏輯)
   - [4.1 公開頁面（public）](#41-公開頁面public)
   - [4.2 帳號與會員（accounts）](#42-帳號與會員accounts)
   - [4.3 場地管理（band_public）](#43-場地管理band_public)
   - [4.4 演出活動與排練（events）](#44-演出活動與排練events)
   - [4.5 QR Code 簽到（events）](#45-qr-code-簽到events)
   - [4.6 請假申請（events）](#46-請假申請events)
   - [4.7 財務管理（finance）](#47-財務管理finance)
   - [4.8 樂譜庫存（scores）— 藏譜](#48-樂譜庫存scores-藏譜)
   - [4.9 公用財產與借用（assets）](#49-公用財產與借用assets)
   - [4.10 公告（announcements）](#410-公告announcements)
   - [4.11 首頁 Dashboard（public）](#411-首頁-dashboardpublic)
   - [4.12 演出曲目管理（events）](#412-演出曲目管理events)
   - [4.13 樂譜瀏覽與下載（scores）](#413-樂譜瀏覽與下載scores)
   - [4.14 報表：排練出席（events）](#414-報表排練出席events)
   - [4.15 報表：財產借用現況（assets）](#415-報表財產借用現況assets)
   - [4.16 報表：團費收繳狀況（finance）](#416-報表團費收繳狀況finance)
   - [4.17 報表：請假統計（events）——已併入 4.14 出席統計](#417-報表請假統計events已併入-414-出席統計)
   - [報表：團員通訊錄名冊（accounts）— 附於報表群，無節號（見內文說明）](#報表團員通訊錄名冊accounts)
   - [4.18 LINE 群組通知（notifications）](#418-line-群組通知notifications)
   - [4.19 演出分譜下載（scores）與樂譜資料夾設定（events）](#419-演出分譜下載scores與樂譜資料夾設定events)
   - [4.20 關於百韻內容管理（public）](#420-關於百韻內容管理public)
   - [4.21 組織章程管理（public）](#421-組織章程管理public)
   - [4.22 演出出席意願（events）](#422-演出出席意願events)
   - [4.24 團練後加練調查（events）](#424-團練後加練調查events)

**附錄**

- [附錄一：常見 Django 概念速查](#附錄一常見-django-概念速查)
- [附錄二：確認無問題的項目](#附錄二確認無問題的項目)
- [附錄三：設計選擇備忘](#附錄三設計選擇備忘)
- 附錄四、五（待評估項目、待開發構想）→ 已獨立為 [BACKLOG.md](BACKLOG.md)

---

## 一、整體架構概念

### Django 的 MTV 模式

Django 把程式分成三層，對應到網站的不同職責：

```
瀏覽器發出請求
      ↓
  urls.py          ← 決定這個 URL 要交給哪個 view 處理
      ↓
  views.py         ← 商業邏輯（從資料庫拿資料、判斷權限）
      ↓
  models.py        ← 資料庫的定義與操作
      ↓
  templates/*.html ← 把資料填進 HTML，回傳給瀏覽器
```

### App 的分工

```
apps/
├── accounts/      會員登入、User 資料、通訊錄
├── public/        不需登入就能看的頁面（首頁、章程）+ Venue / VenueTimeSlot
├── events/        演出活動、排練、QR 簽到、請假
├── finance/       財務紀錄、團費
├── scores/        樂譜庫存、對外交換
├── assets/        公用財產、借用、樂器保養
└── announcements/ 公告
```

> **為什麼 Venue 放在 `public` app？**
> 場地資料（場地名稱、地址、交通）本身不涉及任何登入，且 `events` app 在建立
> 排練時需要關聯場地。為了避免循環引用（events 引用 public、public 又引用 events），
> 場地主檔放在較底層的 `public` app，讓上層的 events 單向引用它。

---

## 二、權限系統

### 四種角色

`User.role` 欄位有四個值：

| 值 | 顯示 | 說明 |
|----|------|------|
| `member` | 團員 | 一般會員，可查詢活動、申請請假、借用財產 |
| `officer` | 幹部 | 可管理 QR Code、審核請假、查看通訊錄 |
| `admin` | 管理員 | 等同幹部，另有 Django Admin 的完整控制權（`save()` 自動給 `is_superuser`）|
| `guest` | 槍手 | 客座／外援團員，純名冊、**不可登入**（`set_unusable_password` ＋ 登入表單顯式拒絕），不列入通訊錄；`is_officer` 恆為 False。見 §4.2「客座團員」與 [BACKLOG.md](BACKLOG.md) §5 |

### `is_officer` 屬性

`User` model 有一個 property：

```python
@property
def is_officer(self):
    return self.is_superuser or self.role in (self.Role.OFFICER, self.Role.ADMIN)
```

這個設計讓 views 和 templates 不需要同時判斷 `officer` 和 `admin`，
只要寫 `user.is_officer` 就能涵蓋兩種有管理權的角色。

`self.is_superuser` 也納入，確保 Django superuser 帳號能正常使用所有幹部功能。

### `User.save()` 與 `is_staff` 自動設定

```python
def save(self, *args, **kwargs):
    if self.role == self.Role.ADMIN:    # admin 角色 → 取得 Django Admin 完整控制權
        self.is_staff = True
        self.is_superuser = True
    elif self.is_superuser:             # superuser 也要能進 /admin/
        self.is_staff = True
    super().save(*args, **kwargs)
```

`is_staff=True` 才能進入 `/admin/` 後台。`admin` 角色另外一併設 `is_superuser=True`
（取得所有 model 的完整權限）；superuser 帳號則補上 `is_staff`。都在 `save()` 時自動設定，避免手動忘記勾選。

### 在 views 裡如何擋權限

```python
@login_required          # 未登入 → 轉到登入頁
def qr_manage(request, pk):
    if not request.user.is_officer:   # 非幹部 → 顯示錯誤並導回列表
        messages.error(request, '權限不足。')
        return redirect('events:event_list')
    ...
```

`@login_required` 只確保「有登入」，更細的角色檢查要在 view 裡自己寫。

### 在 templates 裡如何顯示/隱藏

```html
{% if user.is_officer %}
  <a href="...">QR 簽到管理</a>
{% endif %}
```

**注意**：template 的 `{% if %}` 只是隱藏 HTML，真正的安全防線還是 view 裡的檢查。
光靠 template 隱藏是不夠的，因為使用者可以直接輸入 URL。

---

## 三、資料庫設計與 Model 關聯

### 關聯圖（簡化版）

```
InstrumentFamily ←─── User ───→ SectionType
       │
       └──→ InstrumentType
                                           │
                                           └──→ Registration（入團申請）

Venue ──→ VenueTimeSlot
  │
  ├── PerformanceEvent ──→ Setlist ──→ Score（藏譜；特例未入藏時為空）
  │         │                │
  │         │                └──→ PartAssignment ──→ User（含 role=guest 槍手）
  │         │
  │         ├──→ EventPartFolder ──→ InstrumentFamily（演出族群分譜資料夾）
  │         │
  │         ├──→ Rehearsal ──→ RehearsalQRToken
  │         │         │
  │         │         ├──→ RehearsalAttendance ──→ User
  │         │         ├──→ LeaveRequest ──→ User
  │         │         └──→ ExtraPractice（一對一，團練後加練調查）──→ ExtraPracticeResponse ──→ User
  │
  └── PerformanceAttendance ──→ User（intent 事前意願三態 ／ attended 事後到場）

FinanceRecord ──→ FinanceCategory（以 code 指向，PROTECT）
               ──→ PerformanceEvent（選填）
               ──→ User（登記者）

ScoreExchange ──→ ScoreExchangeItem ──→ Score

BandProperty ──→ AssetBorrow ──→ User
             └──→ InstrumentMaintenance ──→ User

Announcement ──→ User（發布者）
MembershipFee ──→ User（團員、收款幹部）
```

### 關鍵設計說明

#### ForeignKey 的刪除行為

Django ForeignKey 有幾種 `on_delete` 選項，本系統用到三種：

| 選項 | 說明 | 用在哪裡 |
|------|------|---------|
| `CASCADE` | 父資料刪掉，子資料一起刪 | 排練刪掉 → 出席紀錄、QR Token 一起刪 |
| `PROTECT` | 有子資料時不允許刪除父資料 | 場地有排練記錄時不能刪場地 |
| `SET_NULL` | 父資料刪掉，子資料的欄位設為 NULL | 幹部帳號刪掉，排練摘要的「填寫者」變空白 |

**為什麼 Venue 用 PROTECT？**
若幹部不小心刪了場地，歷史排練紀錄就會失去場地資訊。`PROTECT` 強迫使用者先處理掉關聯的排練，才能刪場地，防止誤刪。

#### `unique_together`

某些表設了組合唯一限制：

```python
# RehearsalAttendance：同一場排練，同一位團員只能有一筆紀錄
unique_together = [['rehearsal', 'member']]

# LeaveRequest：同一場排練，同一位團員只能申請一次請假
unique_together = [['member', 'rehearsal']]

# ExtraPracticeResponse：同一場加練調查，同一位團員只有一筆回覆（改回覆用 update_or_create）
unique_together = [['practice', 'member']]
```

這樣在 view 裡用 `get_or_create` 就不會重複建資料。

#### `settings.AUTH_USER_MODEL` 而非直接寫 `User`

```python
# 正確：用 settings.AUTH_USER_MODEL
created_by = models.ForeignKey(settings.AUTH_USER_MODEL, ...)

# 錯誤：直接 import User
from apps.accounts.models import User  # 不建議在 model 裡跨 app import
```

Django 官方建議用 `settings.AUTH_USER_MODEL`，因為 User model 可能被替換，
用設定檔的字串參考可以避免 app 之間的循環引用。

---

## 四、各系統運作邏輯

### 4.1 公開頁面（public）

**檔案**：`apps/public/views.py`、`templates/public/`

`about` view 查詢 `AboutSection`（只取 `is_visible=True`）後回傳模板。
`rules` view 查詢 `CharterContent.objects.first()` 取得章程內容，幹部可透過 `rules_edit` 更新。
`index`（首頁）對已登入者另外查詢個人化資料，詳見 [4.11 首頁 Dashboard](#411-首頁-dashboardpublic)。

---

#### robots.txt 與搜尋引擎收錄（2026-09-07）

`/robots.txt` 掛在**網站根目錄**（`config/urls.py`，不是 `apps/public/urls.py`）——爬蟲只認這個位置。

行為由 `settings.ROBOTS_NOINDEX`（環境變數 `DJANGO_ROBOTS_NOINDEX`）切換：

| 模式 | robots.txt | X-Robots-Tag header |
|------|-----------|---------------------|
| 測試站（`True`）| `Disallow: /` 整站禁止 | `noindex, nofollow` |
| 正式站（`False`，預設）| 只擋 `/admin/`、`/accounts/`、`/events/`、`/scores/`、`/assets/`、`/finance/` | 不加 |

**為什麼要兩個機制**：robots.txt 擋的是「爬取」，不是「收錄」——搜尋引擎若從別處取得網址，
仍可能把網址列進結果。`X-Robots-Tag` 才是明確的不收錄指令，兩者搭配才擋得乾淨。

**為什麼 header 用 middleware 而非在 template 加 meta**：header 涵蓋所有回應
（含 Django Admin、檔案下載、JSON），不必逐一改樣板，日後新增頁面也不會漏。

**為什麼做成開關而非寫死**：同一份程式碼會同時部署到測試站與正式站。寫死「全站禁止」
會讓正式站的公開頁（關於百韻、組織章程、公開公告）也搜尋不到，那對樂團是損失。

---

### 4.2 帳號與會員（accounts）

**檔案**：`apps/accounts/models.py`、`apps/accounts/views.py`

#### 三支公開 View 的分工

| View | 路由 | 說明 |
|------|------|------|
| `registration_apply` | `GET/POST /accounts/register/` | 填寫申請表單，送出後建立 `Registration`（status=pending）；Email 已有帳號或已有待審核申請時擋下（見下方「防止重複申請」）|
| `registration_status` | `GET/POST /accounts/register/status/` | 輸入 Email 查詢自己的申請狀態，**不需登入** |
| `registration_review` | `GET/POST /accounts/register/review/` | 幹部管理頁：查詢／篩選所有申請、核准／拒絕／重新開放審核；列表排序為待審核 → 已核准 → 已拒絕，同狀態內最新申請在前 |
| `registration_create` | `GET/POST /accounts/register/create/` | 幹部手動新增一筆申請紀錄（例如電話報到，補登進系統）|
| `registration_edit` | `GET/POST /accounts/register/<pk>/edit/` | 幹部編輯申請的基本資料，不含審核狀態 |
| `registration_delete` | `POST /accounts/register/<pk>/delete/` | **管理員**刪除申請紀錄（含已核准者）|

`registration_status` 設計為公開頁面，讓申請者不需帳號就能確認申請進度，
避免對方不斷來電詢問。查詢以 Email 為鍵，列出該 Email 所有申請紀錄（不分大小寫）。

#### 防止重複申請（registration_apply）

送出時依序檢查，比對 Email 一律**不分大小寫**（`email__iexact`）：

| 情況 | 結果 | 理由 |
|------|------|------|
| Email 已有 `User` 帳號（含申請已核准） | 擋下，提示「已有團員帳號，若沒收到帳號密碼信，請聯絡幹部重設密碼」 | 再送一份也建不了帳號（核准會因「已有帳號」失敗），只會在審核列表多一筆廢單。實際案例：團員沒收到帳密信，以為沒過又重送；該做的是幹部用「重設密碼」重寄 |
| Email 已有待審核申請 | 擋下，提示耐心等候 | 避免同一人塞多筆待審 |
| 只有被拒絕的申請、沒有帳號 | 允許重新申請 | 被拒後補件重送是正常流程 |

原本只擋「待審核」且區分大小寫，已核准的人或改個大小寫就能再送一份。

#### registration_review 從「審核清單」升級成「管理頁」

原本的頁面把待審核與已審核（最近 50 筆）分成兩個區塊顯示，只能核准/拒絕，看不到全部歷史、
也不能查詢或修正打錯的資料。現在改成單一表格，支援：

```python
registrations = Registration.objects.select_related('instrument', 'reviewed_by').order_by('-created_at')
if query:
    registrations = registrations.filter(Q(name__icontains=query) | Q(email__icontains=query))
if status_filter in Registration.Status.values:
    registrations = registrations.filter(status=status_filter)
```

依姓名/Email 關鍵字搜尋、依狀態篩選、分頁（30 筆一頁），寫法跟 `score_list` 的篩選列一致。

#### 為什麼「審核狀態」不能透過 registration_edit 修改

`registration_edit` 只讓幹部改姓名/樂器/畢業年份/電話/Email，刻意不開放直接修改 `status` 欄位。
原因是核准動作有副作用（建立 User 帳號、寄送臨時密碼信），如果編輯表單也能把狀態直接改成
`approved`，就會繞過 `_create_member_with_temp_password()`，變成「申請顯示已核准，但其實沒有
對應帳號」的不一致狀態。狀態變更永遠只能透過 `核准`／`拒絕`／`重新審核` 這三個有明確副作用定義
的 action 進行，編輯表單只負責修正基本資料。

#### 為什麼拒絕可以「重新開放審核」，核准不行

`reject` 之後可能是幹部誤按或校友補件，讓它能重新回到 `pending` 合理。
`approve` 之後已經建立正式 User 帳號、也寄出臨時密碼，讓它「復原」並不會真的刪掉那個帳號，
只會讓 `Registration.status` 跟實際帳號狀態脫節，所以 `reopen` action 只接受 `status=rejected`
的申請（`registration_review` view 用 `elif reg and action == 'reopen' and reg.status == Registration.Status.REJECTED`
擋下 `approved` 的情況）。

#### 刪除申請紀錄：限管理員，已核准的也可刪（2026-09-09 修訂）

**原本的設計**：`registration_delete` 權限為 `is_officer`，且對 `status=approved` 直接擋下——
理由是稽核軌跡，帳號建立後這筆 `Registration` 就是「這個帳號怎麼來的」的唯一紀錄。

**改成什麼**（幹部實際使用後回報）：

| | 原本 | 現在 |
|---|---|---|
| 誰能刪 | `is_officer` | `is_superuser` 或 `is_admin_role` |
| 已核准的 | 一律擋下 | 可刪 |

**兩項都有理由**：

- **權限收成管理員**：刪除在本系統一律是管理員的事——團員通訊錄、演出活動、場地、樂譜
  都是這條線，入團申請原本是全站唯一的例外，不一致本身就是個坑。
- **放寬已核准的**：稽核軌跡的價值在一個內部小系統裡，抵不過「測試資料與重複申請永遠清不掉」
  的代價。實務上幹部第一個撞到的就是 demo 期間留下的已核准紀錄刪不掉。

⚠️ **刪申請紀錄不等於刪帳號**。核准時建立的 `User` 是獨立的資料，不會被連帶刪除；
要停用團員得走團員管理的退團（`is_active=False`）。已核准紀錄的刪除確認對話框會明講這件事，
避免幹部誤以為按下去就把人踢出團了。

> `reopen` 仍然只接受 `status=rejected`（見上一節）——那是因為 `approved` 的「復原」
> 會讓 status 與實際帳號狀態脫節，跟能不能刪除是兩回事。

#### 核准申請 / 手動新增團員：共用的帳號建立邏輯

早期版本的 `registration_review` 核准動作只把 `Registration.status` 改成 `approved`，
沒有真的建立 User 帳號——等於幹部核准後還要自己去 Django Admin 重新謄一次資料，審核形同虛設。
現在核准申請（`registration_review`）與幹部手動新增團員（`member_create`）都呼叫同一個
共用函式 `_create_member_with_temp_password()`：

```python
def _create_member_with_temp_password(
    *, name, email, instrument=None, section=None, grad_year=None, phone='',
    birth_date=None, address='', national_id='', line_id='', alumni_info='',
):
    username = _unique_username(email.split('@')[0])  # 帳號沒收集，用 Email 帳號部分產生
    password = get_random_string(10)                    # 隨機臨時密碼
    user = User.objects.create_user(
        username=username, password=password,
        name=name, email=email, role=User.Role.MEMBER,
        instrument=instrument, section=section, grad_year=grad_year, phone=phone,
        birth_date=birth_date, address=address, national_id=national_id,
        line_id=line_id, alumni_info=alumni_info,  # 核准入團申請時敏感個資整批帶入（#13-1）
        must_change_password=True,   # 強制對方第一次登入後自行設定新密碼
    )
    email_sent = send_temp_password_email(user, username, password)
    return user, username, password, email_sent
```

`_unique_username()` 把 Email 帳號部分（`@` 前）過濾成合法字元，重複時依序加數字後綴，確保帳號唯一。
角色固定寫死 `User.Role.MEMBER`——這兩個入口都是「開一個團員帳號」，不該用來直接授予幹部/管理員權限，
那件事應該透過 Django Admin 由更高權限的人操作。

若 Email 已被其他帳號使用（例如同一人重複申請、或幹部已手動開過帳號），核准/新增會被擋下並顯示錯誤，
不會建立重複帳號或撞到 `User.email` 的 unique 限制而噴 500。

#### 為什麼密碼不能留空、也不能讓團員自選帳號

原本設計想讓「帳號＋密碼都由團員自己填」，但這會踩到兩個問題：

1. **Django 的 `username` 是必填 + unique**，帳號建立當下一定要有值，不可能真的留空等團員填。
2. **若密碼留空（unusable password）直接讓人進到「設定密碼」頁面，會有帳號劫持風險**：
   只要駭客知道或猜到某人的帳號，就能搶先幫他設一組新密碼，本人反而登不進自己的帳號。

因此帳號固定由系統產生（Email 前綴，不開放自訂），密碼則是「先給一組真正、隨機產生的臨時密碼
守住登入這一關，登入後強制換成團員自己選的密碼」——見下方「強制設定新密碼」。

#### 帳密如何送達本人：Email

`apps/accounts/utils.py` 的 `send_temp_password_email()` 呼叫 Django 的 `send_mail()`，
把帳號與臨時密碼寄給本人。信裡附上「登入網址：`SITE_URL` ＋ `LOGIN_URL`」（2026-11-12）：
網址會變動（例如 Tailscale 換成自有網域）、且本機／測試站／正式站各不同，所以放 `.env` 的 `SITE_URL`，
不寫死在程式或模板裡；換網址時與 `DJANGO_ALLOWED_HOSTS`、`DJANGO_CSRF_TRUSTED_ORIGINS` 一起改。
沒設就不附這一行——不從 request 推算，因為幹部可能從區網 IP 或本機操作，推出來的網址團員連不到。寄信失敗不擋帳號建立（帳號已經建立成功），只記 log，
呼叫端會依 `email_sent` 決定訊息文字：

```python
if email_sent:
    messages.success(request, f'...帳號密碼已寄送至 {email}。')
else:
    messages.warning(request, f'...但寄信失敗，請自行告知本人：帳號 {username}，臨時密碼 {password}。')
```

`EMAIL_BACKEND` 在 `config/settings.py` 依 `.env` 是否填了 `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD`
決定：本機開發沒填時自動改用 `console` backend（信件內容印在終端機），不需要真的申請 SMTP 帳號，
和 LINE Bot 缺少 Token 時 silent skip 是同一種「本機開發不需要真憑證」的設計慣例。

#### 強制設定新密碼（must_change_password）

`User.must_change_password` 為 `True` 時，`ForcePasswordChangeMiddleware`
（`apps/accounts/middleware.py`）會攔截該使用者的**所有請求**，導向 `change_password_view`：

```python
_EXEMPT_PATHS = ('/accounts/password/change/', '/accounts/logout/')
_EXEMPT_PREFIXES = ('/admin/', settings.STATIC_URL, settings.MEDIA_URL)
```

放行清單刻意排除設定密碼頁本身與登出，否則會形成無限重導向；也放行 `/admin/` 與
靜態/媒體檔路徑，避免本機 `runserver` 直接送靜態檔時，畫面上的圖片被攔成 302 而顯示不出來
（正式環境靜態檔由 Nginx 直接處理，不會經過這個 middleware）。

`change_password_view` 驗證兩次密碼一致、套用 Django 內建的 `validate_password()`
（沿用 `settings.AUTH_PASSWORD_VALIDATORS`，不重新發明強度規則），成功後：

```python
request.user.set_password(password1)
request.user.must_change_password = False
request.user.save()
update_session_auth_hash(request, request.user)  # 避免改密碼後被登出
```

`update_session_auth_hash()` 是必要的一步：Django 改密碼後預設會讓現有 session 失效，
不呼叫這個會讓使用者剛設完新密碼就被登出，變成要重新登入一次才能用。

#### Google 帳號登入（2026-11-10）

程式在 `apps/accounts/google_auth.py`，走 OpenID Connect 的 authorization code flow + PKCE。
`.env` 填了 `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` 才啟用；沒填時按鈕不顯示、
相關網址一律 404（同 LINE Bot、SMTP「本機開發不需要真憑證」的慣例）。

**核心規則：只登入、不註冊。** 帳號仍只能由幹部建立或核准入團申請產生，Google 帳號必須對應到
既有、啟用中、非槍手的 User，否則拒絕。辨識順序：

1. 先用 `User.google_sub` 找（已綁定者只認 sub，Gmail 或系統 email 日後改了都不影響）
2. 找不到 → 以 Google 回傳的 **已驗證**（`email_verified=True`）email 不分大小寫比對 `User.email`，
   恰好一筆就登入並寫入 `google_sub`（首次自動綁定）
3. 該筆已綁了**別的** sub → 拒絕，不自動改綁（避免 email 被挪用時帳號被接管）

**手動綁定**：系統 email 與 Gmail 不同（例如資料填學校信箱、平常用私人 Gmail）時，本人登入後在
個人資料頁按「綁定 Google 帳號」（POST），走同一套授權流程，回來後把 sub 綁到**目前登入者**，
不要求 email 相同；session 裡記著發起者 id，回來時登入者變了就拒絕。同一個 sub 已綁在別人身上也拒絕。
「解除綁定」清空 `google_sub`；幹部也可在 Django Admin 清空。

**槍手**（role=guest）比照 `BootstrapAuthenticationForm.confirm_login_allowed`，Google 登入一樣擋。
`must_change_password` 不受影響：用 Google 登入後仍會被 middleware 導去設定新密碼（臨時密碼仍有效，不能放著不改）。

**為什麼不用 django-allauth**：它會一併掛上自己的註冊、忘記密碼、email 驗證頁面，要逐一關閉才符合
「不開放註冊」；整個需求其實只有「導去 Google」與「用 code 換 token」兩步，標準庫 `urllib` 就夠，
不新增任何套件。id_token 是我們透過 TLS 直接向 Google token endpoint 取得，依 OIDC Core 3.1.3.7
可不驗簽章，只驗 `iss` / `aud` / `exp` / `nonce`；`state` 防 CSRF、PKCE 防 code 被攔截重放。

**重新導向 URI**：`request.build_absolute_uri()` 組出，正式站在 Tailscale Funnel 後面要靠
`SECURE_PROXY_SSL_HEADER`（`DJANGO_SECURE_SSL_REDIRECT=True` 時才設）才會是 https，
且必須與 Google Cloud Console 登記值逐字相同，設定步驟見 DEPLOY-WINDOWS「Google 帳號登入」。

#### member_create：幹部手動新增團員

路由：`/accounts/directory/create/`，幹部限定，入口在團員通訊錄頁面右上角「新增團員」按鈕。

校友報到申請流程假設對象是「本人上網填表」，但實務上有些團員是幹部直接口頭問完資料就手動建帳號
（例如指導老師、非透過網路報到的人），這種情境不會經過 `Registration` 這張表。
`member_create` 提供獨立的手動建帳號入口，表單收與入團申請相同的個人資料欄位
（共用 `_parse_profile_fields()`，見下方 #13-1；幹部端身分證字號可留空 `require_national_id=False`），
但不收帳號/密碼/角色——帳密由上述共用邏輯自動處理，角色固定為團員。

#### 為什麼要繼承 AbstractUser？

Django 內建的 User 只有 username / email / password，沒有「樂器」、「聲部」等欄位。
繼承 `AbstractUser` 可以在保留 Django 登入系統的前提下，自由新增欄位。

**重要**：自訂 User model 必須在**建立專案初期**設定好，之後改非常麻煩（會影響所有 migration）。

#### 登入流程

```
使用者 POST 帳號密碼
      ↓
BootstrapAuthenticationForm.is_valid()  ← Django 內建表單，加了 Bootstrap 樣式
      ↓
login(request, form.get_user())         ← Django 把使用者資訊存進 session
      ↓
redirect 到 ?next= 或首頁
```

**登入逾時**：`settings.py` 設 `SESSION_COOKIE_AGE = 8 小時` 加 `SESSION_SAVE_EVERY_REQUEST = True`，
是「閒置逾時」的滑動視窗，不是固定期限：有任何操作就重新計 8 小時，閒置超過 8 小時才登出。
Django 預設是登入後固定 14 天且不續期，系統內有身分證字號、住址等個資，所以縮短。

**登入失敗次數限制（2026-11-22）**：同一帳號連續登入失敗 5 次，鎖 15 分鐘（最後一次失敗後起算），
鎖定期間密碼正確也登不進去，登入頁顯示「登入失敗次數過多」。程式在 `apps/accounts/login_throttle.py`。

| 決策 | 理由 |
|------|------|
| 以**帳號**計、不以 IP 計 | 正式站經 Tailscale Funnel 轉進來，waitress 看到的 IP 一律是 127.0.0.1，以 IP 計會一人猜錯鎖全團 |
| 鎖定時間短（15 分鐘） | 以帳號計的代價是別人能故意打錯讓某人暫時登不進來；時間短、且 Google 登入不受鎖定影響，本人仍有路可進 |
| 帳號比對前先轉小寫、去空白 | 不能換個大小寫寫法繞過計數 |
| 用自訂 backend（`ThrottledModelBackend`）＋ `user_login_failed`／`user_logged_in` 訊號，不用第三方套件 | 網站登入頁與 `/admin/` 登入都走 `authenticate()`，一個接點全部涵蓋；需求單純，不必為此引入 django-axes 與它的資料表 |
| 登入頁表單在 `clean()` 先檢查鎖定 | 才能明確顯示「次數過多」，而不是誤導成「帳號或密碼錯誤」 |
| 計數存在 Django 預設的記憶體快取 | 正式站是單一 waitress 行程，所有執行緒共用；重啟網站會歸零，可以接受 |

部署注意：`AUTHENTICATION_BACKENDS` 換成新 backend 後，部署前已登入的人 session 記的是舊路徑，會被登出一次。
同次修正：登入頁模板原本沒印 `form.non_field_errors`，打錯密碼畫面完全沒有提示，已補上。

**CSRF 驗證失敗不再顯示「禁止 (403)」（2026-11-29）**：正式站有團員在登入時看到 Django 預設的
「禁止 (403) CSRF 驗證失敗」頁（log：`CSRF token from POST incorrect`），以為網站壞了。原因是送出的是**舊的登入頁**：
CSRF 碼在每次登入成功時會換掉，另一個分頁先登入了、按上一頁回到快取的登入頁、或平板切回放了很久的分頁，
表單裡的碼就對不上。

| 處理 | 說明 |
|------|------|
| 登入頁加 `never_cache` | 回應帶 `no-store`，瀏覽器不留快取，按上一頁會重新載入、拿到新的碼 |
| `CSRF_FAILURE_VIEW = accounts.views.csrf_failure` | 送出的是登入表單：已登入就直接放行到 `next`／首頁；沒登入就導回新的登入頁（保留 `next`）並提示「登入頁已過期，請再登入一次」。這兩種都不改資料，可以安全重導 |
| 其他表單 | 不替使用者重送（不知道該不該送），維持 403，顯示中文說明「頁面已過期，這次沒有送出」與回上一頁／首頁／重新登入 |

失敗原因仍由 Django 記在 log（`django.security.csrf`），追查時照舊可以看到。

#### 團員通訊錄的分組邏輯

```python
# 撈所有啟用中、非管理員的會員，依樂器族群分類排序
# User.instrument 指向 InstrumentFamily（族群層級），不是 InstrumentType
members = User.objects.filter(is_active=True).exclude(role=User.Role.ADMIN)
          .select_related('instrument', 'section')
          .order_by('instrument__category', 'instrument__name', 'name')

# 用 dict 分組（依 InstrumentFamily.category 的中文顯示值）
grouped = {}
for member in members:
    category = member.instrument.get_category_display() if member.instrument else '未分類'
    grouped.setdefault(category, []).append(member)
```

`User.instrument` 關聯到 `InstrumentFamily`（族群），而非 `InstrumentType`（具體樂器）。
因為團員的個人資料只需識別到族群層級（如「豎笛」），不需細分到 Bb/Eb 豎笛。
`get_category_display()` 是 Django 自動加在 `TextChoices` 欄位上的方法，
把資料庫存的英文 key（如 `woodwind`）轉成中文顯示值（如 `木管`）。

#### 通訊錄的查詢／篩選

依姓名或樂器族群名稱關鍵字搜尋（`Q(name__icontains=query) | Q(instrument__name__icontains=query)`），
寫法跟 `score_list` 一致。狀態篩選（在團／已退團／全部）只給幹部用：

```python
status_filter = request.GET.get('status', '') if request.user.is_officer else ''
```

一般團員即使自己在網址帶 `?status=inactive`，view 也會強制忽略，只看得到在團名單——
誰已經退團屬於幹部內部管理事項，不對一般團員公開。

#### 退團＝軟刪除，不是真的刪除

`member_deactivate` 只是把 `User.is_active` 設成 `False`，`member_reactivate` 設回 `True`，
兩者都不動資料庫裡的任何其他紀錄。原因跟演出活動用「已取消」狀態而不直接刪除是同一個道理：
`User` 被排練出席、請假、演出出席、財產借用、財務紀錄、公告等多張表用外鍵參照，
其中不少是 `CASCADE`——真的刪除團員會連帶砍光他所有歷史紀錄。

#### member_reset_password：重設臨時密碼並重寄

團員沒收到帳密信、或忘記密碼時，幹部在通訊錄按鑰匙鈕（`POST /accounts/directory/<pk>/reset-password/`）：
產生新的隨機臨時密碼、`must_change_password=True`（沿用「臨時密碼＋強制改密碼」機制），並重寄信。

- **新密碼不論寄信成敗都顯示在畫面上**。`send_mail` 只代表 SMTP 收下信，進垃圾信匣、Email 打錯都偵測不到，
  所以幹部要能直接用 LINE 等管道轉告。訊息只出現一次，需要時再重設一次即可。
- 密碼雜湊改變，對方既有的登入 session 立即失效。
- 權限：一般幹部只能重設團員；管理員／superuser 另可重設幹部；**管理員與 superuser 帳號不能由此重設**
  （否則幹部可藉重設接管最高權限帳號）。不能重設自己（請用變更密碼）、槍手（無登入能力）、已退團者。

#### 忘記密碼：團員自行寄重設連結（2026-11-29）

**檔案**：`apps/accounts/password_reset.py`；路由 `/accounts/password/reset/`（登入頁「忘記密碼？」）。
沿用 Django 內建的密碼重設流程，只換掉表單、信件與頁面：輸入 Email → 寄出重設連結 → 點連結自行設定新密碼。
與上面幹部的 `member_reset_password` 並存：沒登記 Email、Email 不能用的人仍由幹部重設。

- **寄連結，不是寄新密碼**：任何人都能在這頁輸入別人的 Email；寄連結的話密碼要本人點了才會變，
  別人無法藉此把某位團員的密碼改掉。連結綁目前的密碼雜湊與上次登入時間，**用過一次即失效**；
  有效時間 `PASSWORD_RESET_TIMEOUT` = 24 小時（Django 預設 3 天）。
- **不透露 Email 是否存在**：查不到帳號、寄信失敗、超過次數，畫面都一樣導到「如果有對應帳號，已寄出」。
- 對象：Email 不分大小寫比對、在團、有可用密碼（Django 內建規則），**另排除槍手**。
- **次數限制**：同一 Email 一小時最多寄 3 封，超過就靜默不寄（防止有人一直按、灌爆對方信箱）；計數放 Django cache，同登入鎖定。
- 信裡附**帳號名稱**（帳號是系統用 Email 前綴產生的，忘記密碼的人多半也記不得帳號）；網址優先用 `SITE_URL`，沒設才用這次請求的網域。
- 設定新密碼成功時：清掉 `must_change_password`（自己設的就是正式密碼）、**解除登入鎖定**（被鎖住的人可以走這條路馬上進來）；
  不自動登入，導到「密碼已更新」頁再自行登入。

#### member_delete：只有「乾淨」帳號才允許真的刪除

「退團」不能滿足所有情境——如果幹部新增團員時打錯字，馬上發現，這種帳號還沒有任何關聯資料，
應該可以直接刪乾淨，不需要留著一筆「退團」的髒資料。`_user_has_related_records()` 用 Django 的
`Collector`（`Model.delete()` 內部用的同一套機制）模擬一次刪除，檢查這個帳號會不會牽連任何其他資料：

```python
collector = Collector(using='default')
try:
    collector.collect([user])
except ProtectedError:
    return True          # PROTECT 關聯（如 Announcement.created_by）：擋下
for model, instances in collector.data.items():
    if model is not User and len(instances) > 0:
        return True       # 一般 CASCADE 收集到的關聯物件
for qs in collector.fast_deletes:
    if qs.model is not User and qs.exists():
        return True       # 見下方「fast_deletes 的坑」
for (field, value), querysets in collector.field_updates.items():
    for qs in querysets:
        if qs.exists():
            return True    # SET_NULL 關聯（如 Rehearsal.summary_by）
return False
```

有牽連就擋下真正刪除，只能改用退團；完全沒有牽連（`collector` 除了 `User` 自己以外什麼都沒收集到）
才允許 `member.delete()`。用 `Collector` 而非手動列出每張表的好處是，以後新增別的 app 參照 `User`
時，這裡不需要跟著改。

#### 管理員可以強制刪除，跳過關聯紀錄檢查

一般幹部受 `_user_has_related_records()` 限制，但管理員（`role=admin` 或 `is_superuser`）可以直接
跳過這層檢查，方便清掉開發／測試過程中不小心產生、卻已經牽連測試資料的帳號：

```python
can_force_delete = request.user.is_superuser or request.user.is_admin_role
...
elif not can_force_delete and _user_has_related_records(member):
    ...擋下...
else:
    member.delete()   # 管理員：CASCADE/SET_NULL 一律放行
```

即使是管理員，`PROTECT` 關聯（例如這個帳號發布過公告）仍是資料庫層級的硬限制，`member.delete()`
一樣會拋出 `ProtectedError`——這不是權限問題，是資料完整性問題，管理員也必須先處理該筆關聯資料
（例如到 Django Admin 改公告的發布者或刪除該公告）才能刪除帳號。這裡用 `try/except ProtectedError`
包起來顯示友善錯誤訊息，而不是讓它變成 500。

#### fast_deletes 的坑：CASCADE 反向關聯不一定出現在 collector.data

開發時原本以為「CASCADE 關聯會出現在 `collector.data`，SET_NULL 出現在 `collector.field_updates`」，
測試也因此一度誤判：明明帳號已經有 `RehearsalAttendance` 出席紀錄，`_user_has_related_records()`
卻回傳 `False`，讓真正刪除通過了。

原因是 Django 對某些「簡單、無需再觸發其他 signal」的 CASCADE 反向關聯，會走內部的**快速刪除路徑**
（直接發一條 SQL `DELETE ... WHERE`，不需要把每個 instance 都載入成 Python 物件），
這類物件只會出現在 `collector.fast_deletes`（一批尚未評估的 QuerySet），完全不會進入 `collector.data`。
`RehearsalAttendance` 剛好符合這個條件，所以第一版程式碼完全漏掉了它，是靠測試
（`MemberDeleteTest.test_member_with_related_records_cannot_be_deleted`）才抓出來的。

另外 `collector.field_updates` 的 key 其實是 `(field, value)` 這個 tuple，不是 model；
value 是尚未評估的 QuerySet 列表。第一版程式碼誤把 `len(field_updates[key])`（list 長度，
只要這個 FK 欄位存在就恆為 1）當成「筆數」，導致任何帳號都被誤判成「有牽連」——
必須改成呼叫 `qs.exists()` 才是正確判斷 QuerySet 裡有沒有真正的資料列。

---

#### 必填欄位與敏感個資（#13-1，2026-09-07 實作）

**必填七項**：姓名、Email、出生年月日、住址、手機、LINE ID、身分證字號。
**選填三項**：樂器、聲部、畢業年份。

```python
# apps/accounts/views.py
_REQUIRED_PROFILE_FIELDS = (('name', '姓名'), ('email', 'Email'), ('address', '住址'),
                            ('phone', '手機'), ('line_id', 'LINE ID'), ('national_id', '身分證字號'))

def _parse_profile_fields(post):   # 回傳 (data, errors)
    ...
```

**必填只在表單層、model 一律可空**——既有團員這些欄位是空的，model 設 `null=False`
會讓 `migrate` 直接卡在既有資料上（#13-1 決定三）。既有帳號也**不做 middleware 強制補填**，
登入照常使用，避免上線初期把人擋在門外。

**四個入口共用同一份規則**：校友自行申請、幹部補登申請、幹部編輯申請、幹部建團員帳號。
views 端共用 `_parse_profile_fields()`、template 端共用 `accounts/_profile_fields.html`，
兩者一對一對應。各寫一份必然隨時間走鐘，這是刻意集中。

**身分證字號／居留證號**（2026-09-07 放寬）：
- 接受兩種格式：**身分證**（1 英文字母 + 9 數字）與**居留證統一證號**（2 英文字母 + 8 數字）。
  團裡有港澳團員，在台長住者持居留證號，只收身分證會把他們擋在申請頁外。
- **兩者皆無者**（例如短期來幫忙的境外人士）：**公開申請頁維持必填、幹部端允許留空**——
  公開頁擋的是隨手亂填，幹部端擋的是本來就不存在的東西，兩者需求不同。
  view 端以 `_parse_profile_fields(..., require_national_id=False)` 切換。
  > 申報實務上，沒有證號的人本來就報不了，那是行政問題不是系統問題；
  > 幹部已知悉並決定屆時不申報這些人。
- 驗證只檢查格式、**不驗檢查碼**——目的是擋打錯，不是做身分驗證。
- 一律轉大寫再存，避免同一號碼因大小寫被當成兩筆。
- `masked_national_id` property 只留末四碼，列表／報表用它。
  **做成 property 而非讓各 template 自己遮**，是為了讓「不顯示完整值」只有一份實作，
  日後新增頁面不會漏——這是資安邊界，不是顯示細節。

**入學年／科系（`alumni_info`）**：入團申請表單的「輔大入學年 / 就讀科系」**原文照存**，
不自動拆成 `grad_year`。那一格塞了兩種資訊，實際填法有六七種變體（只填數字、填「非校友」、
填兩個學位都有），自動解析必然產生錯資料，**而錯資料比沒資料難處理**。
`grad_year`（西元畢業年份）維持原語意、匯入時留空，日後幹部要用再人工填。
> 刻意不把 `grad_year` 改成「入學年（民國）」——既有團員存的是西元畢業年份，
> 改語意會讓新舊資料混在同一欄，那是最難救的一種爛帳。

**`Registration.instrument` 指向樂器族群而非具體樂器**（2026-09-07 改）：
入團申請表單填的是「豎笛」「薩克斯風」「打擊樂器」這類粗分類，對不到 `InstrumentType`
的 Bb 豎笛／中音薩克斯風等細項；`InstrumentFamily`（族群）這層剛好一對一對得上，
九個實際填答值全部有對應（只有「打擊樂器→打擊樂」差一字，匯入時對照即可）。

另兩個好處：與 `User.instrument` 同一層，核准建帳號時不必再 `.family` 轉換；
且**樂器細項仍用 `InstrumentType` 保留**（Bb 豎笛與低音豎笛是不同樂器）。2026-10 藏譜改版後，演出分譜也改記到族群層（§4.19），與 `User.instrument` 同層。

> **Migration 注意**：改 FK 指向時，欄位裡存的還是舊的 `InstrumentType` id，
> 不清掉會被當成 `InstrumentFamily` id 重新解讀，變成「指向不相干樂器」的安靜錯資料。
> `0008` 因此在 `AlterField` **之前**先跑 `RunPython` 把 `instrument` 清空。

##### 敏感個資的欄位加密（實作，2026-09-08）

`apps/accounts/fields.py` 提供 `EncryptedTextField` 與 `EncryptedDateField`，
`national_id`／`address`／`birth_date` 三個欄位改用它們。**加解密只發生在 DB 邊界**，
view、template、form 用起來與一般欄位無異。

| 決策 | 為什麼 |
|------|--------|
| 用 **Fernet 對稱加密**，不是雜湊 | 這些值要能還原——申報要列完整號碼、團員要看得到自己的、幹部詳情頁要展開。雜湊不可逆，做不到 |
| 金鑰由**任意字串經 SHA-256 推導** | 環境變數填什麼都行，不必產生格式正確的 Fernet key；少一種「金鑰格式錯誤導致整站起不來」的失敗模式，Render 的 `generateValue` 也能直接用 |
| 空值**不加密**，維持空字串 | 沒有東西要保護；也讓「沒填」在 DB 裡仍看得出來，不會每列都像有資料 |
| 解不開的值**回傳空字串、不拋例外** | 換過金鑰或手動改過 DB 時，整個團員列表不該因一筆壞資料就 500 |
| `birth_date` 在 Python 端仍是 `date` | 型別轉換藏在欄位裡，呼叫端不必知道底層是密文字串 |
| DB 端不限長度、改用 `form_max_length` | 密文比原文長且長度不定，`max_length` 只能在表單層把關 |

**金鑰**：環境變數 `DJANGO_FIELD_ENCRYPTION_KEY`。沒設會退回 repo 內的開發預設值——
本機與測試跑得動，但**那把是公開的、等於沒加密**，所以 `build.sh` 在部署時直接擋下沒設金鑰的情況，
讓它在建置階段就失敗，而不是安靜地把真實個資明文存進去。

> ⚠️ **換金鑰等同資料遺失**：既有密文將解不開（顯示為空）。真要換必須先用舊金鑰解密、
> 再用新金鑰加密，不能直接改環境變數。

**Migration `accounts/0009`** 在欄位型別換成 text 之後，用**原生 SQL** 把既有明文就地加密——
此時欄位已是加密欄位，透過 ORM 讀取會嘗試解密明文而失敗（得到空字串），寫回去就把資料洗掉了。
反向（解密回明文）也有提供，讓這個 migration 可以回退；解不開的值留原樣不清空，
寧可留下看不懂的密文讓人察覺有異。

**LINE ID vs line_user_id**：`line_id` 是使用者自己填的 LINE 帳號（用於加群組），
`line_user_id` 是 LINE Bot 取得的內部 id（用於推播）。**兩者不可混用**，故為兩個欄位。

**核准時整批帶進帳號**：`_create_member_with_temp_password()` 新增
`birth_date`／`address`／`national_id`／`line_id`／`alumni_info` 參數，`registration_review` 核准時一併傳入。
樂器改選填後，原本的 `reg.instrument.family` 會在沒填樂器時炸掉，已加 None 守衛。

**本人永遠看得到自己的**：`ProfileForm` 含這些欄位，團員可自行補填；限制的是別人看不看得到。

---

### 4.3 場地管理（band_public）

**檔案**：`apps/public/models.py`（Venue、VenueTimeSlot）、`apps/public/views.py`

#### 前端管理頁面：venue_list / venue_create / venue_edit / venue_delete

原本場地只能透過 Django Admin 操作，補上前端頁面後：

| View | 對象 | 功能 |
|------|------|------|
| `venue_list` | 幹部 | 依名稱/地址搜尋、依類別（演出/排練）篩選、列出每個場地被幾場演出／排練用到 |
| `venue_create` | 幹部 | 新增場地主體資料，成功後導向 `venue_edit` 才能新增時段 |
| `venue_edit` | 幹部 | 編輯場地主體資料 + 管理該場地的所有時段 |
| `venue_timeslot_delete` | 幹部 | 刪除單一時段 |
| `venue_delete` | **管理員限定**（`admin` 角色或 `superuser`）| 刪除場地，被演出/排練引用時（`PROTECT`）擋下 |

`venue_create` 只建立場地主體、不處理時段，是因為 `VenueTimeSlot` 需要先有 `venue_id` 才能建立，
兩者天生就是「先建父層、再建子層」的順序，用兩個步驟比在同一個表單塞進動態數量的時段列更單純。

時段的新增/刪除各自是獨立的 action（`add_timeslot` 這個 POST 參數判斷是不是新增時段的表單），
跟 `setlist_manage`、`registration_review` 的核准/拒絕是同樣的「同一頁面多個小 action」寫法。

#### 為什麼列表要寫用途說明與使用次數

2026-09-19 幹部試用回饋：「場地管理的功能我沒有 get 到」。這頁本身沒有錯——它是
**主檔維護頁**，問題出在主檔頁天生看不出「什麼時候該來這裡」：點進去只有一張場地清單
與新增表單，跟「排一場演出」這件事之間的關聯沒有任何地方寫出來。

補了三件事，都是說明性質、不改既有邏輯：

1. **標題下方寫明用途與時機**——先在這裡建好場地，新增演出／排練時才選得到；
   並點明這裡維護的是「場地長什麼樣子」，**不是預約系統**（哪天用哪個場地是在活動裡指定）。
2. **列表加「使用中」欄**，標出被幾場演出／幾場排練用到。這是把主檔跟實際用途連起來最直接的
   方式，也順帶解釋了為什麼有些場地刪不掉（被引用時 `PROTECT` 擋下，見下一節）。
3. **空狀態分兩種**：一筆都還沒建 → 給「新增第一個場地」的引導；搜尋不到 → 維持原本的
   「沒有符合條件」。兩者要傳達的訊息完全不同，共用一句話等於什麼都沒說。

使用次數用兩個 `annotate` 算，`distinct=True` **不能省**：兩個 annotate 各自 JOIN 一張表，
不去重的話 1 場演出 × 2 場排練會互相相乘、兩邊都變成 2（`VenueManageTest` 有測試擋這件事）。

#### 為什麼刪除場地限管理員

跟 `member_delete`、`event_delete` 是同樣的考量：場地被 `PerformanceEvent`／`Rehearsal` 用 `PROTECT`
參照，一般幹部不小心刪掉場地會讓歷史排練/演出紀錄失去場地資訊。這裡不像 `member_delete` 需要
`Collector` 判斷「有沒有關聯紀錄才放行真刪除」——`PROTECT` 本身就是資料庫層級的硬限制，
管理員也無法繞過，`venue_delete` 只是把 `ProtectedError` 包成友善訊息，而不是讓它變 500。

#### 為什麼要有 VenueTimeSlot？

同一個場地在不同星期、不同時段的費用可能不同。
例如「世韻藝術」可能有三個時段：
- 週六 09:00–12:00，費用 3000
- 週六 13:00–17:00，費用 4000
- 週日 09:00–12:00，費用 2500

把時段拆出來，建立排練時只要選「哪個時段」，費用就自動帶入，不用每次重新輸入。

#### 星期的設計

```python
# 七個 Boolean 欄位，各自代表一天
is_sun = models.BooleanField('週日', default=False)
is_mon = models.BooleanField('週一', default=False)
...
```

這樣一個時段可以同時適用多天（例如週六＆週日都有同樣時段），
比存一個字串（"週六,週日"）更容易過濾查詢。

---

### 4.4 演出活動與排練（events）

**檔案**：`apps/events/models.py`、`apps/events/views.py`

#### 演出活動 vs 排練 的關係

```
PerformanceEvent（一場演出，例如「2026 年春季音樂會」）
    │
    ├── Rehearsal（第 1 次排練）
    ├── Rehearsal（第 2 次排練）
    └── Rehearsal（第 N 次排練）
```

一場演出有多次排練，用 ForeignKey 關聯。排練有 `sequence` 欄位記錄「第幾次」，
並設了 `unique_together = [['event', 'sequence']]`，確保同一場演出不會有兩個「第 3 次排練」。

#### 演出活動的狀態流程

```
planning（籌備中）→ confirmed（確認）→ finished（已結束）
                                    ↘ cancelled（已取消）
```

`cancelled` 用於誤建或取消的活動，避免直接刪除造成 cascade 刪除所有排練與紀錄。
幹部可在編輯頁切換為「已取消」，管理員（`admin` 角色或 `superuser`）可進一步刪除。

刪除按鈕原本只放在活動詳情頁（彈出 modal 二次確認），後來補上 `/events` 列表頁本身也能操作——
「即將到來」「過去活動」「已取消」三個分類的每一列都直接附上刪除按鈕，不需要先點進詳情頁。
列表頁一次可能列出多筆活動，用 modal 逐筆彈窗較笨重，改用跟其他列表頁（通訊錄、場地管理、
校友報到）一致的 `onclick="return confirm(...)"` 簡單對話框，警語文字沿用原本 modal 的內容
（提醒會連帶刪除排練、出席紀錄、曲目單）。詳情頁的刪除按鈕改用同一套 `confirm()` 寫法（拿掉原本
的 modal），跟列表頁風格一致；兩處都保留，因為使用情境不同——列表頁適合一次瀏覽多筆活動時快速清理，
詳情頁適合正在檢視某場活動、確認資訊後順手刪除。`event_delete` view 本身沒有變，只是多了一個入口。

`event_list` view 將活動分成三區，已取消僅管理員可見：

```python
can_view_cancelled = request.user.is_superuser or request.user.is_admin_role
upcoming  = base.exclude(status__in=['finished', 'cancelled']).order_by('performance_date')
past      = base.filter(status='finished').order_by('-performance_date')
cancelled = base.filter(status='cancelled') if can_view_cancelled else None
```

跟 `event_delete` 的權限判斷（`is_superuser or is_admin_role`）保持一致——曾經有一版只檢查
`is_superuser`，因為 `role=admin` 帳號在 `User.save()` 時會自動設定 `is_superuser=True`，
實務上行為沒有差異，但寫法上跟其他「管理員限定」功能不對稱，已經統一。

#### `select_related` 是什麼？

```python
rehearsals = event.rehearsals.select_related('venue').order_by('sequence')
```

若不用 `select_related`，每次在 template 裡存取 `rehearsal.venue.name`，
Django 就會多發一次 SQL 查詢。有 10 筆排練就多 10 次查詢（N+1 問題）。
`select_related` 告訴 Django 用 JOIN 一次把關聯資料一起撈回來，效能更好。

---

### 4.5 QR Code 簽到（events）

**檔案**：`apps/events/views.py`（`qr_manage`、`qr_generate`、`qr_toggle`、`qr_checkin`、`checkin_entry`、`my_attendance`、`rehearsal_journal`）

#### 整體流程

```
幹部進入排練詳情頁 → 點「QR 簽到管理」
      ↓
qr_manage（GET）：顯示管理頁
      ↓（若尚未產生）
qr_generate（POST）：建立 RehearsalQRToken，生成 UUID token
      ↓
qr_manage 顯示 QR Code 圖片（編碼的是 /events/checkin/<token>/ 的完整網址）
      ↓
團員用手機掃描 QR Code
      ↓
（沒登入 → 登入頁，登入後依 next 回到簽到頁）
      ↓
qr_checkin（GET）：token 有效就直接建立或更新 RehearsalAttendance（status=present），顯示「簽到成功」
      ↓
幹部在 qr_manage 頁即時看到出席名單
```

**打開即簽到（2026-12-06）**：原本簽到頁還要再按「確認簽到」（POST 到 `qr_checkin_confirm`），
使用者回饋掃完、登入完還要按一次，QR Code 等於只是連結。改成 `qr_checkin` 打開就簽到：
- 按鈕本來也擋不了「把網址傳出去讓人在家點」，防線是 QR 有效時間與幹部的停用開關，兩者不變。
- 已簽到再開只顯示「已完成簽到」，**不改簽到時間**；QR 停用／過期只顯示原因，不寫入。
- 原本是請假（或缺席）的人掃碼後改為出席（人都來了）。
- 舊網址 `/events/checkin/<token>/confirm/` 以 `RedirectView` 轉回簽到頁。
- GET 有副作用是刻意的取捨：簽到頁需要登入，LINE 等連結預覽的爬蟲沒有登入狀態，不會誤觸。

**團員的簽到入口**：除了掃 QR，團員也可以不掃碼——該場排練有「有效」的 QR token（啟用且未過期）時，
首頁「下次排練」卡片與 `rehearsal_detail` 會多一顆「我要簽到」按鈕，直接連到 `qr_checkin`。
沒有 token 或已停用／過期時不顯示（2026-09-19 回饋：「找不到簽到按鈕或 QR code」）。

#### 導覽列「團練」選單與團練日誌

團員每週會用到的入口收進導覽列「團練」下拉：簽到、我的出席（請假）、團練日誌、我的團費
（2026-12-05 起「我的簽到記錄」與「我的請假」合併成「我的出席」，見下方）
（原本是各自平鋪的導覽項；「演出活動」維持頂層）。「樂譜庫存」原本也在這裡，2026-10-22 藏譜改為幹部限定後移到幹部導覽區（§4.8）。

- `checkin_entry`（`/events/checkin/`）：找 QR 有效（啟用且未過期）的排練，有就導向 `qr_checkin`，
  沒有就導到「我的出席」並提示「目前沒有開放簽到的排練」，同時說明可在頁上的近期排練直接請假
  （2026-11 團員回饋：想請假的人直覺會點「簽到」；原本導回首頁）。以 QR 有效性判斷，不重用首頁的 `_dashboard_rehearsal`
  （那是「今天哪一場」，這裡要的是「幹部現在開了簽到的是哪一場」）。
- `my_attendance`（`/events/attendance/mine/`，2026-12-05 合併原 `my_checkins` 與 `my_leave_requests`）：
  兩頁都在回答「我那天算什麼」，請假在兩邊各出現一次，團員容易搞混，合成一頁：
  - **近期排練**：今天（本地 00:00）以後、排除已取消／已結束的演出，最多 10 場；更後面但已請假的也列出（申請不會「消失」）。
    可申請請假、看申請狀態與原因、撤銷（待審核／已核准，POST）；今天已簽到的標「已簽到」。
  - **過去的排練**：今天以前，新到舊、每頁 20 筆，每場出席／請假／缺席；有請假申請的附原因與審核結果（含被拒絕）。
    沒有 `RehearsalAttendance` 列＝**缺席**（請假已截止，與出席統計、點名表同一規則 #13-7），查詢時才補、不預先建空列。
  - 頂端是全部過去場次的出席／請假／缺席統計。
  - 舊網址 `/events/checkin/mine/`、`/events/leave/mine/` 以 `RedirectView` 轉到這頁（書籤、舊連結）。
  - 入口不比合併前少：導覽列「團練 › 我的出席（請假）」、首頁請假卡片與審核結果通知、請假表單、沒開簽到時的簽到入口，另加排練詳情頁的「我的出席」。
- `rehearsal_journal`（`/events/rehearsal/journal/`）：`date <= now` 的排練，新到舊、每頁 20 筆，
  標示「有摘要／尚無摘要」，連到 `rehearsal_detail`。原本要讀排練摘要得逐層點演出活動 › 活動 › 排練。

#### QR Code 圖片如何產生？

```python
import qrcode, io, base64

def _make_qr_data_url(url):
    img = qrcode.make(url)           # 產生 QR Code 圖片物件
    buf = io.BytesIO()               # 建立記憶體緩衝區（不寫入硬碟）
    img.save(buf, format='PNG')      # 把圖片存進緩衝區
    data = base64.b64encode(buf.getvalue()).decode()  # 轉成 base64 字串
    return f'data:image/png;base64,{data}'  # 回傳可直接放在 <img src> 的 Data URL
```

用 Data URL 的好處是不需要在 server 上儲存圖片檔，也不需要額外的路由，
圖片直接嵌在 HTML 裡回傳。缺點是圖片較大的話 HTML 會變很長，但 QR Code 圖片小，沒問題。

#### Token 有效性判斷

```python
def is_valid(self):
    return self.is_active and timezone.now() <= self.expires_at
```

兩個條件都要滿足才是有效的 token：
1. `is_active`：幹部沒有手動停用
2. 時間還沒過期

`timezone.now()` 而非 `datetime.now()`：前者是 timezone-aware（有時區資訊），後者是 naive（沒有時區）。PostgreSQL 存時間時需要 timezone-aware 才能正確比較。

#### 重新產生 token 時為什麼要換 UUID？

```python
qr_token.token = uuid.uuid4()  # 換一個新的隨機 UUID
qr_token.expires_at = expires_at
qr_token.is_active = True
qr_token.save()
```

舊的 QR Code 印出來或截圖的話，換了 UUID 就讓舊 QR Code 失效，
強迫大家使用新的。如果不換 UUID，重新產生只是延長了有效時間，舊 QR Code 仍可使用。

#### 簽到的冪等性（Idempotent）

```python
attendance, _ = RehearsalAttendance.objects.get_or_create(
    rehearsal=qr_token.rehearsal,
    member=request.user,
)
```

`get_or_create` 的意思是：有就拿，沒有就建立。
這樣團員不小心掃兩次也不會建出兩筆紀錄，只會更新第一筆的狀態。
這種「不管執行幾次結果都一樣」的設計稱為「冪等性」。

---

### 4.6 請假申請（events）

**檔案**：`apps/events/views.py`（`leave_request_create`、`my_attendance`、`leave_cancel`、`leave_review_list`）

#### 各 View 的職責

| View | 對象 | 功能 |
|------|------|------|
| `leave_request_create` | 所有團員 | 填寫請假原因，送出申請 |
| `my_attendance` | 所有團員 | 「我的出席」：上方近期排練（可直接申請、看狀態、撤銷），下方過去排練的出席狀態與請假結果（2026-12-05 起取代「我的請假」）|
| `leave_cancel` | 申請者本人 | 撤銷自己待審核／已核准的申請（POST） |
| `leave_review_list` | 幹部 | 審核待審的申請（核准 / 拒絕） |

#### 「我的請假」直接列近期排練（2026-11 團員回饋）

團員反映請假很直覺會去點「簽到」或「我的請假」，但入口藏在「演出活動 › 活動 › 排練」裡，一開始找不到。
`my_leave_requests` 上方新增「近期排練」：今天（本地時區 00:00）之後的排練、排除已取消／已結束的演出、最多 10 場，
每場顯示「申請請假」連結，已申請過的改顯示狀態。用「今天 00:00 起」而非 `date >= now`，
是為了跟 `leave_open` 的「當天 23:59 截止」一致——排練已開始但當天還能請。
「簽到」沒開放時也改導到這頁（見 §4.5 導覽列「團練」選單）。

#### leave_cancel：團員撤銷請假（2026-11 團員回饋）

撤銷按鈕放在「我的請假」請假紀錄表的狀態欄旁，只在可撤的那筆出現。規則：

- 只能撤**自己**的（查詢帶 `member=request.user`，別人的回 404），限 POST。
- 待審核、已核准可撤；**被拒絕的不能撤**——沒有效果可撤。
- 截止與申請同一條 `rehearsal.leave_open`（排練當天 23:59，#13-7）。過了就不能撤，避免事後把已記的請假洗掉。
- **直接刪除申請列，不新增「已撤銷」狀態**：撤銷後等於沒請過，`unique_together(member, rehearsal)` 也才不會擋住重新申請；
  不需要 migration。代價是幹部看不到「曾經請過又撤銷」，目前沒有這個需求。
- 已核准的申請在審核時會把出席紀錄寫成 `LEAVE`，撤銷時把那筆 `LEAVE` 刪掉、回到「無紀錄」；
  已簽到（`PRESENT`）的不動（比照核准時不覆寫 PRESENT 的規則）。

#### 防止重複申請

```python
existing = LeaveRequest.objects.filter(member=request.user, rehearsal=rehearsal).first()
...
elif existing:
    messages.error(request, '您已提交過此次排練的請假申請。')
```

進頁面時先查資料庫有沒有已存在的申請，如果有，POST 時直接擋掉。
Model 層的 `unique_together` 是最後一道防線，但 view 層先擋才能給使用者友善的錯誤訊息。

#### 請假入口：event_detail 直接提供捷徑

原本申請請假必須「演出活動列表 → 活動詳情 → 排練詳情 → 申請請假」共三層，
只有「下次排練」有首頁 Dashboard 的捷徑（見 §4.11），其餘排練仍要逐層點選。

`event_detail` 的排練列表每一列現在直接附上「請假」連結，省去進 `rehearsal_detail` 這一層：

```python
# event_detail view 額外傳入 now，供 template 判斷排練是否已結束
'now': timezone.now(),
```

按鈕邏輯與 `rehearsal_detail.html` 完全一致（`rehearsal.date > now` 才可點擊，
已結束顯示停用狀態），未做角色區分——幹部本身也是團員，一樣可能需要請假。

#### `created_at` 欄位

```python
created_at = models.DateTimeField('申請時間', auto_now_add=True)
```

記錄申請送出的時間，方便幹部在審核頁面看到申請時序，也作為稽核軌跡。

#### 審核後的狀態流程

```
pending（待審核）
    ├── approved（核准）← 幹部按「核准」
    └── rejected（拒絕）← 幹部按「拒絕」
```

核准後，`reviewed_by` 和 `reviewed_at` 會一起記錄，留下稽核軌跡；同時把 `result_seen` 設回
`False`，讓首頁 Dashboard 知道「這是團員還沒看過的新結果」（見 §4.11「為什麼待審核清單看不到
核准/拒絕結果」）。

`leave_review_list` 在處理核准/拒絕動作前，會先確認申請狀態仍為 `pending`，
防止幹部透過瀏覽器上一頁重複送出，誤將已審核的申請再次翻轉。

#### leave_delete：刪除請假紀錄限管理員

跟 `member_delete`／`event_delete`／`venue_delete`／`score_delete` 同一套「管理員限定」權限模式。
`LeaveRequest` 沒有被任何其他表格參照，不像場地/樂譜/團員那樣有 `PROTECT`/`CASCADE` 需要處理，
`leave.delete()` 可以直接刪，不需要額外的關聯檢查或 try/except。入口在「請假審核」頁的
「近期審核紀錄」表格每一列，方便清掉測試/誤建的請假紀錄。

---


#### 請假截止：排練當天 23:59（#13-7，2026-09-09 實作）

**規則**：截止點是排練**當天的 23:59:59**，不是排練開始時刻。過了就無法申請，
**不提供任何補請假路徑**（2026-08-12 定案：方向 c 團員事後補請、方向 d 幹部代登記皆不做）。

```python
# apps/events/models.py
def day_end(moment):
    local = timezone.localtime(moment)
    return timezone.make_aware(
        dt.datetime.combine(local.date(), dt.time.max), timezone.get_current_timezone()
    )

class Rehearsal:
    @property
    def leave_deadline(self): return day_end(self.date)
    @property
    def leave_open(self): return timezone.now() <= self.leave_deadline
```

**為什麼由日期部分推算**：`Rehearsal` 只有單一 `date`、沒有結束時間欄位。
這是刻意的推導，不是欄位缺漏——加一個 `end_time` 只為了算截止並不划算。

**必須用本地時區的日期**：資料庫存 UTC，直接取 `.date()` 會在台灣時間的清晨或深夜算錯一天
——台北 8/15 07:00 的排練，UTC 是 8/14 23:00，用 UTC 日期會變成「8/14 截止」，
等於排練當天早上就已經不能請假。測試 `test_deadline_uses_local_date_not_utc` 守住這件事。

**演出表態共用同一條規則**：`PerformanceEvent.intent_deadline` 也呼叫 `day_end()`
（#13-6 當時留的 `TODO(#13-7)` 就此收掉）。兩者共用同一個函式，
不會各自演化出不同的界線——同一場活動的排練與演出若有兩套截止邏輯，團員一定會搞混。

**server 端擋，不只靠前端**：view 層檢查 `leave_open`，避免有人直接 POST 到 URL 繞過
被 disabled 的按鈕。

#### 過了截止就算缺席（顯示層，非批次寫入）

出席報表對「已過截止 ＋ 沒有任何紀錄」的組合顯示為**缺席**；未到截止的維持「無紀錄」
——那代表「還沒發生」，標成缺席會誤導。

```python
def status_of(rehearsal, member):
    status = attendance_map.get((rehearsal.pk, member.pk))
    if status:
        return status
    return RehearsalAttendance.Status.ABSENT if not rehearsal.leave_open else None
```

**刻意用顯示層判斷而非批次寫入資料**：不必養一個排程去掃過期排練，
而且哪天規則調整（例如改回允許補請假），舊資料不會已經被寫死成缺席。

#### 過期按鈕的樣式（#13-8）

幹部回饋「現況過期的請假連結雖已 disabled，但視覺上看不出來」。
**只調透明度不夠**——所以顏色（警告黃 → 灰）、圖示（日曆 → 禁止符號）、
文字（「請假」→「請假已截止」）、游標（`cursor: not-allowed`）一起換。

> Bootstrap 的 `disabled` 會設 `pointer-events: none`，游標樣式因此吃不到，
> 要在外層包一個 `<span>` 才顯示得出禁止游標。

#### 分部長提示（#13-9）

請假送出去只是進了幹部的審核佇列，**分部練習的人力調度沒有人被通知到**。
所以請假流程加一行靜態提示，提醒團員自己去講一聲。

出現在**兩個時機**，不是一個：

| 時機 | 形式 | 為什麼需要 |
|------|------|-----------|
| 填表時 | 表單上的 `alert-warning` | 送出前就知道還有事要做 |
| 送出後 | `messages.success` 帶一句 | 表單那則會隨跳頁消失，而通知分部長是送出**之後**才做的事 |

文字刻意寫成不指名的「自己的分部長」——**系統目前不知道誰是分部長**（見附錄五 #14）。
提示同時說明「系統只會送到幹部審核，不會自動通知分部長」，讓團員知道這不是客套話。
等 #14 做完，這行可以升級成指名顯示、甚至自動 LINE 通知。

### 4.7 財務管理（finance）

**檔案**：`apps/finance/models.py`

幹部前端可管理收支明細（`FinanceRecord` CRUD，刪除限管理員）與團費（期別＋繳納），
詳見附錄五 §7、§9；金額一律驗正數（`MinValueValidator(1)` ＋ view 層 >0 檢查）。

#### 五個 Model 的分工

| Model | 用途 |
|-------|------|
| `FinanceCategory` | 收支分類主檔，幹部／管理員在後台自行增減（見下方〈收支分類為什麼是資料表〉）|
| `FinanceRecord` | 所有收入/支出明細，可關聯到某場演出；分類指向 `FinanceCategory` |
| `FeePeriod` | 團費期別主檔（年份+上/下期、全團固定金額、繳費時段），幹部/管理員 CRUD |
| `MembershipFee` | 每位團員對某期（FK→FeePeriod）的繳納狀態，金額自期別快照 |
| `PaymentConfig` | 轉帳收款設定（單例，QRCode＋銀行代號/名稱/戶名/帳號），供團員掃碼或複製轉帳 |

**為什麼團費要拆成期別主檔 + 繳納狀態？（附錄五 §9 S1）**
原本 `MembershipFee.period` 是自由文字、金額每列各自填，缺單一來源。改成 `FeePeriod` 主檔後：
金額由期別統一決定（團員/幹部登記時不重填、快照當下金額避免日後改期別竄改歷史）；建立一期後
每位在團團員天然就是「應繳未繳」（報表以團員 × 期別 join 導出，不預建列）。

`MembershipFee.status`（應繳未繳/待確認/已繳/作廢）取代原本「有無 `paid_at`」的兩態判斷，
`is_paid` 改看 `status==paid`；「待確認」為 S2 團員自助申報預留，S1 只用到 應繳未繳/已繳/作廢。

**為什麼團費與收支明細分開？**
團費有「期別 + 每人繳沒繳」的追蹤需求，和一般收支性質不同，故各自一個 model。但兩者已於 §9 S3 串接：
**確認繳費時自動產生一筆對應的 FinanceRecord 收入**（分類=團費、日期=收款日、金額快照，經
`MembershipFee.finance_record` 連結），作廢/退回/硬刪時連動移除。因此「財務總收入」與「當年度收支」
（`annual_report`，按收款日年份彙總）天然涵蓋團費——**不需、也不可再手動於收支明細登記團費收入**（2026-12 起收支明細不列「團費」分類，見下方「團費收入防重複」）。

**收支分類為什麼是資料表？（2026-11）**
原本分類寫死在程式裡（`TextChoices`），樂團有贊助、校友捐款、幹部先墊錢進團帳這類收入，
要新增分類就得改程式、發版。改成 `FinanceCategory` 後由幹部在後台自己增減：

- **紀錄指向代碼而不是名稱**：`FinanceRecord.category` 是 FK 到 `FinanceCategory.code`（`db_column='category'`），
  資料庫裡存的值與舊版相同（`venue`、`membership`…），所以既有紀錄免搬遷，改名也不影響舊紀錄。
- **不刪、只停用**：已有紀錄用的分類 PROTECT 刪不掉；不想再用就取消「啟用」，新增時不再列出，
  編輯舊紀錄時仍會保留它原本的（已停用）分類。
- **適用範圍 `kind`**：僅收入／僅支出／皆可。新增收支時前端依類型過濾，伺服器端也會擋
  （例：「贊助／捐款」選成支出會被拒）。
- **「團費」是系統分類**：`_sync_fee_income` 經 `FinanceCategory.membership()` 取用（缺了會自動補建），
  後台不能改名、停用、刪除。
- **幹部代墊／借款**：墊進團帳或借給樂團記一筆收入、歸還時記一筆支出（分類同為「幹部代墊／借款」），
  兩邊都記得到；系統不追蹤「誰還沒拿回」，要看尚欠多少得自己對這個分類的收入與支出，那需要另外的欠款模型，目前不做。
- **試算表匯入**：`import_sheet` 的支出項目**依分類名稱對照**（啟用中、可記支出的分類），預算項目已全部建成分類（遷移 0015：團練室、指揮費用、架站與伺服器費、宣傳、音樂會錄音錄影、工作人員、創團行政費、大型樂器；場地費、樂譜費沿用內建）。預算多了新項目，幹部在後台建同名分類即可，不用改程式；只有名稱不一致的才寫進別名表（樂譜→樂譜費、開發網站→架站與伺服器費）。對不上歸「其他」並列入報告。0015 同時把先前匯入、停在「其他」「場地費」「師資費」的紀錄（描述為「項目：說明」格式者）歸回新分類。

**幹部代登記也能記轉帳與末五碼（2026-11-20）**
原本 `fee_edit` 沒有繳費方式欄位，幹部代登記一律當現金、收款幹部記成自己，團員直接轉帳給樂團時末五碼無處可填，對帳只能靠記憶。
現在比照團員自助申報加上「現金／轉帳」：

- 現金：收款幹部＝登記者本人，不留末五碼。
- 轉帳：不記收款幹部（沒有幹部經手），記末五碼；**末五碼選填**——幹部手上不一定有對方的轉出帳號，不該因此登記不了；有填就必須是 5 位數字。
- 改回未繳時繳費方式回到現金、末五碼清空（與清除繳費日、收款幹部一致）。
- 團費收繳報表的「收款幹部」欄，轉帳列改顯示「轉帳（末五碼 xxxxx）」。

團費期別/繳納/確認/自動入帳的完整設計、view、nav、刪除層級，詳見附錄五 §9。

#### 學生團費（2026-11-01）

學生的團費比一般團員低（2026 下期：一般 4,500、學生 1,000）。

| 決策 | 理由 |
|------|------|
| `User.is_student`（布林）而非新增 role | 學生也可能是幹部；「權限身分」和「收費級距」是兩件事，混在 role 裡會讓學生幹部無法表示 |
| `FeePeriod.student_amount` 選填，留空＝學生也繳一般金額 | 不是每期都有學生價；不必為了沒有學生價的期別硬填一個數字 |
| 應繳金額一律經 `FeePeriod.amount_for(member)` | 金額快照散在三個地方：幹部登記（`fee_edit`）、團員申報（`fee_report_create`）、幹部確認（`fee_review_list` 的 confirm 會**重新快照**）。任何一處直接取 `period.amount`，學生的金額就會在那一步被蓋回一般金額，所以集中成一個方法 |
| 幹部登記（`fee_edit`）可直接選「一般團費／學生團費」（2026-11-20） | 實際回饋：入團申請核准建的帳號一律不是學生、幹部也不一定記得先去團員資料勾，結果登記頁只能存 4,500、選不到 1,000。改成二選一的 `tier` 欄位，**預設**仍依學生註記（已有紀錄時依當初記的金額），幹部可直接改；期別沒設學生團費時學生選項停用、後端也擋。選學生**不會**順便改團員的學生註記（註記仍在團員編輯頁管）。團員自行申報與幹部確認仍走 `amount_for(member)` |
| 學生標記由幹部在團員編輯頁勾選，團員不能自己改 | 金額由此而來，屬於幹部判斷 |
| 快照不回溯 | 期別或學生身分事後修改，已建立的 `MembershipFee.amount` 不變（與原本「快照避免竄改歷史」一致）；要修正請幹部重新登記該筆 |

顯示面：期別列表多一欄「學生團費」；團費收繳狀況表頭列出學生團費、學生名字旁標「學生」；
「我的團費」與申報頁顯示該團員實際應繳的金額；審核頁顯示該筆快照金額並標「學生」。

#### 團費收入補登與後台同步（2026-11-20）

回饋：「團費已繳，收支明細卻沒有這筆收入」。網站上的三條路（幹部登記已繳、確認申報、`import_sheet`）都會呼叫 `_sync_fee_income`，
唯一會漏的是在 **Django Admin 直接改團費狀態**——後台存檔不經過 view。

- `MembershipFeeAdmin` 補上 `save_model`（存檔後 `_sync_fee_income`）、`delete_model`／`delete_queryset`（連同自動產生的收入一起刪），
  並把 `finance_record` 欄位從後台表單拿掉，避免手動接錯
- 已經漏掉的用 `manage.py sync_fee_income` 補：預設只列出「已繳但沒有收入」與「收入金額 ≠ 團費金額」的團費，
  加 `--apply --operator <幹部帳號>` 才寫入；收入建立者記為該筆收款幹部，沒有（轉帳）時記為 `--operator`。可重複執行，不會補第二筆

#### 團費收入防重複（2026-12）

回饋：收支明細裡曹世懿、林家慷的「2026 下期團費」4,500 各出現兩筆（12/05、12/06 各一筆，12/12 又各多一筆一樣的）。
原因：`_sync_fee_income` 只看團費自己的 `finance_record` 連結，沒有連結就新建一筆收入，不管收支明細裡是否已有同一人同一期的團費收入。
會落到這個情況的有：

- **幹部在收支明細手動記團費**（舊版選單有「團費」可選，文件寫了「不可手動記」但程式沒擋），之後再登記已繳／確認申報／匯入／補登 → 自動再建一筆
- **重複送出或兩人同時存檔**：後到的請求手上的團費是舊狀態（連結為空），整筆 `save()` 把連結蓋掉後又新建一筆

修正：

- `_sync_fee_income` 在交易內 `select_for_update` 鎖住團費，**以資料庫的 `finance_record_id` 為準**；沒有連結時先用
  `find_unlinked_fee_income` 找「同一人同一期（說明文字 `fee_income_description` 相同）、團費分類、沒接到任何團費」的收入，
  有就接上沿用，沒有才新建
- 收支明細新增表單**不列「團費」**，伺服器端也擋（`_apply_finance_form`）；既有的團費收入仍可編輯、保留原分類，但其他紀錄不能改成團費
- `sync_fee_income` 每次執行都列出「同一人同一期多出來的團費收入」：說明文字指向某筆已繳團費、但團費已連到另一筆收入的，標為「可刪」並附收支明細 id 與要保留的那筆。
  **只列出、不刪除**；兩個不同帳號的已繳團費說明一樣（同名帳號）時也會提醒
- **收支明細清單標出重複、幹部可刪**：`duplicate_fee_incomes()` 找出多出來的那幾筆（說明指向某筆已繳團費、自己沒接到團費，
  而那筆團費已連到另一筆收入），清單上方顯示「發現 N 筆重複的團費收入」、該列標黃並附「刪除重複」按鈕
  （`finance_delete_duplicate`，`POST /finance/records/<pk>/delete-duplicate/`）。一般收支的刪除仍限管理員；
  這個按鈕**幹部即可用**，因為伺服器端會重新判斷，只刪得掉被認定為重複的那筆（團費連著的那筆、一般收支、
  團費還沒登記已繳的手動收入都刪不掉）。指令與清單共用同一個判斷，兩邊結果一致

---

### 4.8 樂譜庫存（scores）— 藏譜

**檔案**：`apps/scores/models.py`（`Score`）、`apps/scores/views.py`（`score_list`／`score_detail`／`score_create`／`score_edit`／`score_delete`）

**幹部限定**（整個樂譜庫存，含列表、詳情、新增、編輯；刪除再限管理員）。團員下載分譜一律走演出的「我的分譜」（§4.19）。

#### 改版（2026-10-22）：從「總譜／分譜」改成「藏譜＋演出族群資料夾」

舊設計把樂譜分成總譜與分譜，分譜掛在總譜下（`Score.full_score`），再加改版鏈（`parent_score`）、
實體數量、樂器等欄位。和譜務討論後發現它對不上實際流程：

| 代號 | 內容 | 放哪裡 |
|------|------|--------|
| A | 指揮看的總譜 | 藏譜、音樂會都有 |
| B | 未切割的譜 | 只在藏譜 |
| C | 依樂器切割好的分譜 | 音樂會（演出後再歸檔回藏譜） |

Google Drive 有兩個帳號：
- **帳號 1**：`根目錄/藏譜/<樂曲名>`（A＋B，演出後加 `分譜/` 放 C）、`根目錄/音樂會專用/<年月日音樂會名稱>/…`（典藏）
- **帳號 2**：只放當前音樂會，結構同帳號 1 的音樂會路徑：`<年月日音樂會名稱>/總譜/`（A）、`<年月日音樂會名稱>/<族群>/<樂器>/`（C）

C 在 Drive 上是「場次 → 族群 → 樂器」放，一個族群資料夾裡混著整場所有曲子，**不屬於個別曲子**。
所以系統不再逐份記分譜，只記「資料夾連結」：

```
藏譜 Score（一首曲子的一個版本一筆）
  drive_url（必填）  帳號1 藏譜/<樂曲名>（A＋B）
  parts_url（選填）  藏譜/<樂曲名>/分譜（C，演出後歸檔）
        ▲
        │ Setlist（曲目單）← 藏譜與演出的唯一關聯；演出標籤與次數也從這裡算
        │
演出 PerformanceEvent
  archive_folder_url     帳號1 音樂會專用/<年月日音樂會名稱>（幹部）
  conductor_folder_url   帳號2 …/總譜（A，幹部）
  EventPartFolder × 族群 帳號2 …/<族群>（C，團員看自己族群）
```

舊資料不搬移：migration `scores 0005` 把樂譜、分譜、曲目單、分譜分配、樂譜交換紀錄全部清掉
（owner 決定；當時正式站未啟用，只有測試站資料），`0006` 才改欄位——刪列與 ALTER TABLE 分兩支，
理由同 0003／0004（Postgres 同一交易內有待處理外鍵檢查時不能 ALTER TABLE）。
`PartAssignment.score_part`（指向舊分譜）一併移除。

#### 欄位

| 欄位 | 必填 | 說明 |
|------|:---:|------|
| 曲名 `title` | ✅ | |
| 作曲 `composer`／編曲 `arranger` | | |
| 版本說明 `version_note` | | 同曲名多版本時區分（縮編版、2020 新版…）|
| 版權 `copyright_status` | | 改版前必填，改為選填 |
| 來源／出版商／難度 | | |
| 藏譜資料夾 `drive_url` | ✅ | 改版前選填，改為必填 |
| 分譜資料夾 `parts_url` | | 有值 = 「已切割」（`Score.is_cut`）|

移除：譜種、樂器、手填樂器名、所屬總譜、改版自、實體紙本數量。
兩個連結都只收 https 的 Google 網域（`validate_drive_url`），存檔前拿掉 `/u/數字/`（`normalize_drive_url`，`save()` 安全網）。

#### 同一首曲子的不同版本

每個版本各建一筆藏譜（Drive 也各一個資料夾），以編曲者＋版本說明區分，顯示為「天空之城（真島俊夫 編、縮編版）」。
不做版本鏈：版本之間是並列關係，演出標籤掛在實際演出的那個版本上。
新增／編輯時若「曲名＋編曲＋版本說明」完全相同已有一筆，跳警告但不擋（`_warn_if_duplicate`）。

#### 演出標籤與次數

標籤字串 = `PerformanceEvent.tag` = 本地日期 `YYYYMMDD` ＋ 活動名稱，例如 `20270124輔韻之聲`，
與 Drive 場次資料夾命名規則相同（資料夾設定頁會提示）。不另建 Tag 資料表——「這首在這場演過」就是 Setlist。

| | 規則 |
|---|---|
| 顯示哪些標籤 | 所有**未取消**場次；已演出實心、即將演出空心，點了進活動頁 |
| 演出次數 | 只算「演出時間已過且未取消」的場次，同一場重複列（安可）只算一次（`Count(..., distinct=True)`）|
| 依次數排序 | 列表 `?sort=count` |

日期取本地時區：資料庫存 UTC，台灣清晨的演出直接取 `.date()` 會差一天。
之後要做演出統計表，資料已足夠（Setlist × 未取消場次），不需補欄位。

#### 列表（score_list）

- 篩選：關鍵字（曲名／作曲／編曲／版本說明）、演出場次、已切割／未切割；排序：曲名或演出次數
- 待辦卡片「已演出但尚未歸檔分譜」：演過、但 `parts_url` 空白的藏譜，提醒譜務把 C 從音樂會資料夾整理回 `藏譜/<樂曲名>/分譜` 再填連結
  （不做自動搬檔：要寫入 Drive、還要拆開混在一起的族群資料夾，複雜度與出錯代價都高）
- 待辦卡片「未入藏的演出曲目」：Setlist 裡 `score` 為空的特例曲目（§4.12）
- 標籤用 `Prefetch(..., to_attr='active_setlists')` 一次撈，次數用 annotate，避免 N+1

#### 詳情（score_detail）

已切割時最顯眼的按鈕是「切割好的分譜（C）」，藏譜資料夾排後面；未切割只顯示藏譜資料夾並提示歸檔位置。
下方是演出紀錄（標籤＋次數）。舊的分譜清單整個拿掉（藏譜不再有分譜紀錄）。

#### 對外交換的主從結構

`ScoreExchange`（一次交換事件）→ `ScoreExchangeItem`（每筆給出／收入的藏譜，PROTECT）。目前只有 Admin 介面。

#### score_delete：刪除限管理員

跟演出活動／場地／團員通訊錄一致。藏譜被 Setlist 或 ScoreExchangeItem 引用（PROTECT）時擋下並提示。

---

### 4.9 公用財產與借用（assets）

**檔案**：`apps/assets/models.py`

#### 設計理念：樂器只是財產的一種

過去管樂團常常只有「樂器借用登記本」，但其他公用物品（譜架、音響設備、制服）也需要管理。
系統把所有物品統一放在 `BandProperty`，用 `category` 區分類別：

```python
class Category(models.TextChoices):
    INSTRUMENT = 'instrument', '樂器'
    STAND = 'stand', '譜架'
    AUDIO = 'audio', '音響設備'
    UNIFORM = 'uniform', '制服'
    OTHER = 'other', '其他'
```

#### 如何判斷是否已歸還？

```python
@property
def is_returned(self):
    return self.returned_at is not None
```

`returned_at` 為空 = 尚未歸還；有日期 = 已歸還。
不另外設 boolean 欄位，因為日期本身就是最好的狀態指標，也記錄了「何時」歸還。

#### 樂器保養為何獨立成表？

`InstrumentMaintenance` 只對 `BandProperty` 裡 `category=instrument` 的資料有意義，
但 Django 不原生支援「conditional foreign key」，所以用獨立表 + 應用層確保只關聯樂器。
其他財產的保養可暫時用 `BandProperty.notes` 欄位記錄文字。

---

### 4.10 公告（announcements）

**檔案**：`apps/announcements/models.py`、`views.py`、`urls.py`、`richtext.py`

#### 三層可見範圍

```python
class Visibility(models.TextChoices):
    PUBLIC = 'public', '公開'             # 所有人（包含未登入）
    MEMBER_ONLY = 'member_only', '團員限定'  # 需登入
    OFFICER_ONLY = 'officer_only', '幹部限定' # 需幹部角色
```

各身份可見的公告類型：

| 身份 | 公開 | 團員限定 | 幹部限定 | 草稿 |
|------|:---:|:---:|:---:|:---:|
| 未登入 | ✅ | ✗ | ✗ | ✗ |
| 團員 | ✅ | ✅ | ✗ | ✗ |
| 幹部 | ✅ | ✅ | ✅ | 管理頁可見 |

草稿對所有人的詳情頁都回 404，幹部只能在管理頁看到草稿清單。

#### 草稿 vs 已發布

`published_at` 為空 = 草稿，尚未對外顯示。
有時間戳 = 已發布，且這個時間戳就是「發布時間」，不需要另一個 boolean 欄位。

```python
@property
def is_published(self):
    return self.published_at is not None
```

#### 可見性過濾邏輯（`_visible_visibilities` / `_visible_announcements`）

可見性只寫一次，放在 `_visible_visibilities()`；它回傳的順序同時就是列表頁三區
「由上而下」的排列順序，所以「誰看得到」與「怎麼排版」不會各寫一套：

```python
def _visible_visibilities(user):
    """可見的 visibility，依 幹部限定 → 團員限定 → 公開 由上而下排列。"""
    if not user.is_authenticated:
        return (Visibility.PUBLIC,)
    if user.is_officer:
        return (Visibility.OFFICER_ONLY, Visibility.MEMBER_ONLY, Visibility.PUBLIC)
    return (Visibility.MEMBER_ONLY, Visibility.PUBLIC)


def _visible_announcements(user):
    qs = Announcement.objects.filter(published_at__isnull=False).select_related('created_by')
    return qs.filter(visibility__in=_visible_visibilities(user))
```

列表頁與詳情頁共用 `_visible_announcements()`，詳情頁直接對這個 QuerySet 做
`get_object_or_404`，無需再重複寫可見性判斷。

#### 列表頁三區版面（#13-3，2026-08-29）

列表頁由上而下分 **幹部限定 → 團員限定 → 公開** 三區，每區一個標題徽章。
看得到幾區完全跟著 `_visible_visibilities()` 走——幹部三區、團員下兩區、未登入只有公開區。

QuerySet 只查一次、在 Python 端分組（公告量小，`select_related('created_by')` 已避免 N+1），
不是每區各發一次查詢。**某一區沒有公告時仍然顯示標題與「這一區目前沒有公告。」**，
讓版面結構固定，不會因為某層剛好空著就少一塊、讓人誤以為沒有這一層。

#### 導覽列入口必須在登入判斷之外（2026-08-29 修正的 bug）

公開公告本來就允許未登入者瀏覽，`_visible_announcements()` 對未登入者也一直回傳正確結果，
但 `templates/base.html` 曾把公告連結包在 `{% if user.is_authenticated %}` 裡，
未登入者的導覽列上根本沒有入口，只能手打網址才進得去（demo 當天被幹部發現）。
公告連結現在放在登入判斷之外，與「關於百韻」「組織章程」同一層；
`AnnouncementListTest` 有一條測試守住這件事，避免日後整理導覽列時又被搬回 if 裡。

#### 內容格式化文字（2026-11-20）

公告內容可以設定字級（小／正常／大／特大）、粗體、斜體、底線、刪除線、文字顏色、底色、
編號清單與項目符號（可縮排）、對齊、連結。編輯頁用 **Quill 2.0.3**（BSD-3 授權），
檔案自帶在 `static/vendor/quill-2.0.3/`，**不走 CDN、版本鎖死**，
所以就算 Quill 日後改授權或 CDN 撤檔都不受影響。不提供字型選擇：中文字型各裝置不一定有，選了也常顯示成預設字體。

- **資料**：`content` 仍是 `TextField`，存 Quill 產生的 HTML（`quill.root.innerHTML`，
  清單是 `<ol><li data-list="bullet">`、字級對齊縮排是 `ql-*` class、顏色是 inline style），不需要 migration。
- **安全**：幹部寫、所有人看，等於幹部帳號一旦被盜就能對全團植入腳本，所以 HTML **存檔時與顯示時各過濾一次**
  （`richtext.sanitize_html()`，用 `nh3`）：只留 `p br strong em u s span ol ul li a`；
  class／style 可掛在 `span strong em u s a` 上（格式疊加時 Quill 會直接寫成 `<u class="ql-size-large" style="color: …">`）；
  class 只放行工具列做得出來的 `ql-size-*`、`ql-align-*`、`ql-indent-*`、`ql-ui`；
  style 只放行 `color`／`background-color` 且值只能是 `#hex` 或 `rgb()`；連結只放行 http／https／mailto。
  顯示時再過濾，是為了連 Django Admin 直接改進資料庫的內容也擋得住。
- **舊公告相容**：不以 `<` 開頭的內容視為舊純文字，顯示時跳脫後一行一個 `<p>`、空行為 `<p><br></p>`（比照 Quill 的寫法），
  在編輯頁打開時也以同樣的 HTML 帶進編輯器。瀏覽器沒跑 JS 時送出的純文字同樣原樣保存。
- **空白判斷**：Quill 空白時送 `<p><br></p>`，所以「請填寫內容」改以去掉標籤後的純文字判斷（`richtext.plain_text()`）。
- **顯示**：詳情頁載入 `quill.snow.css`，內容包在 `.ql-snow > .ql-editor` 裡，清單符號、字級、對齊靠 Quill 自己的樣式呈現。
- LINE 推播只送標題，不受影響。

#### URL 結構

| URL | View | 存取限制 |
|-----|------|---------|
| `/announcements/` | `announcement_list` | 公開 |
| `/announcements/<pk>/` | `announcement_detail` | 依可見性 |
| `/announcements/manage/` | `announcement_manage` | 幹部 |
| `/announcements/create/` | `announcement_create` | 幹部 |
| `/announcements/<pk>/edit/` | `announcement_edit` | 幹部 |
| `/announcements/<pk>/delete/` | `announcement_delete` | 幹部（POST only）|
| `/announcements/<pk>/publish/` | `announcement_publish` | 幹部（POST only）|

---

### 4.11 首頁 Dashboard（public）

> **2026-10 版面調整**：首頁把「下次排練」「我的請假（待審核）」與新增的「下載音樂會譜」三張卡片包進一個
> 「演出活動」區塊（都是為了準備演出）。「下載音樂會譜」列近期演出，每場一顆「下載我的樂譜」連到
> `scores:performance_parts`（只列自己樂器族群的分譜）。同時「演出活動」列表每場即將到來的演出旁也直接放
> 「下載我的樂譜」，不必先點進詳情頁——入口放在使用者本來就在看的地方，比加提醒文字有效。

> **2026-11-29**：①「下次排練」卡片在 QR Code 有效時，**已簽到的人改顯示「已簽到 HH:MM」**，不再出現「我要簽到」
> （原本只判斷 QR 是否有效，簽完按鈕還在；排練詳情頁同樣修正，判斷共用 `events.views.my_checkin`）。
> ②**幹部**首頁最下方加上這場（今天或下次，與卡片同一場）排練的即時點名表，見 §4.14「單場排練點名表」。
> **2026-11-30**：**團員**首頁最下方改放同一場的「誰會來」（提早到的人排椅子用），見 §4.14「團員版：這場誰會來」。

**檔案**：`apps/public/views.py`（`index`）

首頁對**未登入者**顯示靜態內容；對**已登入者**額外查詢資料，組成個人化 Dashboard：

```python
# 下次排練：當天的排練整天都留著，隔天才換下一場（見下方「為什麼不是 date > now」）
rehearsal, started = _dashboard_rehearsal(timezone.now())
context['next_rehearsal'] = rehearsal
context['next_rehearsal_started'] = started

# 下載音樂會譜：未結束、未取消的演出（最近 3 場），各連到 performance_parts（依樂器族群篩選）
context['download_events'] = list(PerformanceEvent.objects.exclude(status__in=[FINISHED, CANCELLED]).order_by('performance_date')[:3])

# 我的待審請假（提醒團員有哪些申請尚未被幹部處理）
context['pending_leaves'] = (
    LeaveRequest.objects
    .filter(member=request.user, status=LeaveRequest.Status.PENDING)
    .select_related('rehearsal__event')
    .order_by('rehearsal__date')
)

# 我的請假審核結果（核准/拒絕後尚未在首頁看過的通知，見下方說明）
reviewed_leaves = list(
    LeaveRequest.objects
    .filter(member=request.user, result_seen=False)
    .exclude(status=LeaveRequest.Status.PENDING)
    .select_related('rehearsal__event')
    .order_by('-reviewed_at')
)
context['reviewed_leaves'] = reviewed_leaves
if reviewed_leaves:
    LeaveRequest.objects.filter(pk__in=[leave.pk for leave in reviewed_leaves]).update(result_seen=True)

# 幹部：待我處理的事項（入團申請、排練請假、團費確認；集中成一塊，#12）
if request.user.is_officer:
    context['pending_registrations_count'] = Registration.objects.filter(status=Registration.Status.PENDING).count()
    context['pending_leaves_count'] = LeaveRequest.objects.filter(status=LeaveRequest.Status.PENDING).count()
    context['pending_fees_count'] = MembershipFee.objects.filter(status=MembershipFee.Status.REPORTED).count()
```

**設計考量：**
- 各查詢彼此獨立，無 N+1 問題（`select_related` 處理關聯）
- 三個 `pending_*_count` 只給幹部，一般團員不需要看這些數字
- import 放在 `if request.user.is_authenticated` 內部，避免未登入時引發不必要的查詢

#### 幹部「待我處理的事項」與團員「我的請假」刻意分開（#12）

首頁有兩塊外觀相似、視角卻完全不同的請假資訊，用不同標題與資料來源分開，避免幹部漏審：

| 區塊 | 看得到的人 | 資料來源 | 意義 |
|------|-----------|---------|------|
| 「我的請假（待審核）」卡片 | 所有登入者 | `pending_leaves`（`filter(member=request.user)`）| **我自己送出、還沒被審**的假單 |
| 「待我處理的事項」清單 | 僅幹部 | `pending_leaves_count`（全團 `status=pending`）＋入團申請＋團費確認 | **等著我去審／確認**的事項 |

原本只有「我的請假」卡片，幹部登入看到「沒有待審核的請假」會誤讀成「沒有假要我審」，
實際上可能有好幾筆躺在審核頁——漏了不會有任何跡象。現在幹部待審排練請假併進「待我處理的事項」
（與入團申請、團費確認同一塊），**日後再加審核類型只需在這塊加一行**，不必每次改首頁結構。

#### 為什麼「下次排練」不是 `date > now`

原本的查詢是 `filter(date__gt=timezone.now())`，只抓「開始時刻還沒到」的排練。
問題是排練 19:00 開始，**19:01 之後首頁顯示的就是下一場了**——而團員最需要簽到、
看排練日誌的時間點正好在那之後。2026-09-19 幹部試用回饋「我想要排練的時候簽到，
但沒有找到簽到按鈕或 QR code」，追下去發現原因不只是簽到入口，
還有這張卡片在排練當下就換掉了。

改法在 `_dashboard_rehearsal(now)`：

| 情況 | 顯示哪一場 | `next_rehearsal_started` |
|------|-----------|:---:|
| 今天已經有排練開始了 | 今天**最近開始**的那場 | `True` |
| 今天還沒有排練開始 | 最近一場未來的排練 | `False` |
| 兩者皆無 | 不顯示卡片 | `False` |

邊界取「當天 23:59」而不是排練的結束時間，是因為 `Rehearsal` 沒有結束時間欄位，
而請假截止 `day_end`（#13-7）已經是同一套「當天」推導——**不另立第二種時間慣例**。
`Rehearsal.time_slot` 雖然可以間接拿到 `VenueTimeSlot.end_time`，但它是選填的，
用了會變成「有綁時段的排練晚上九點消失、沒綁的留到半夜」，兩種行為更難解釋。

實作上「當天 23:59 還沒過」等價於「`date >= 本地今天 00:00`」，所以不需要在 Python
端逐筆過濾，兩個查詢就夠：先找今天已開始的（`date` 介於今天 00:00 與 now，取最晚的），
沒有才找未來最近的一場。

卡片本身也跟著調整（`templates/public/index.html`）：已開始時標題改成「今天的排練」
並加上「進行中」徽章；另外固定顯示一行**路徑標示**「演出活動 › 活動名 › 第 N 次排練」，
讓人知道這張卡片的內容平常自己要從哪裡點進去——同一輪回饋反映導覽找不到東西，
與其只補捷徑，不如順便教會使用者原本的動線。

#### 為什麼「待審核」清單看不到核准/拒絕結果，要另外查一次

`pending_leaves` 只查 `status=pending`，核准或拒絕後這筆申請直接從清單消失，
團員完全看不到任何結果通知，只能自己想到要去「我的請假」查——這是實測時發現的落差
（見附錄五第 6 項），不是刻意設計。

`reviewed_leaves` 用 `result_seen` 這個欄位解決「團員有沒有看過這個結果」的問題：

```python
result_seen = models.BooleanField('團員已讀審核結果', default=True, ...)
```

- `leave_review_list` 核准/拒絕時把 `result_seen` 設回 `False`，代表「有新結果團員還沒看過」
- 首頁 `index` view 查出所有 `result_seen=False` 的已審核申請，顯示成通知，**同一次 request
  裡就把它們標記回 `result_seen=True`**——不需要團員多點一下「已讀」，看到首頁就算已讀
- 欄位預設值刻意設成 `True`（不是 `False`）：這樣加欄位的 migration 套用時，既有的歷史核准/
  拒絕紀錄不會被當成「新結果」瞬間全部跳出來洗版，只有欄位加入後才審核的申請才會走這套通知流程

沒有用「時間視窗」（例如「審核時間在最近 3 天內」）判斷是否顯示，是因為時間視窗會有兩種問題：
團員太久沒登入就會錯過通知（超出視窗就消失了），或是團員每天都登入就會重複看到同一筆好幾天
（視窗內反覆出現）。已讀旗標可以精準地「看過一次就不再顯示」，不受登入頻率影響。

---

### 4.12 演出曲目管理（events）

**檔案**：`apps/events/views.py`（`setlist_manage`）、路由：`/events/<pk>/setlist/`

**幹部限定**，管理某場演出的曲目順序清單（Setlist）。

| action | 說明 |
|--------|------|
| `add` | 從藏譜選一首、填演出順序。順序號不可重複、同一首藏譜不可重複加入 |
| `add_unarchived` | 特例：不入藏的曲目（例如向他團借譜、演完歸還），只填曲名＋原因，`score` 留空 |
| `remove` | 刪除指定的 `Setlist` item |

`Setlist.clean()`：藏譜與「未入藏曲名」二擇一，未入藏必須填原因。`display_title` 統一給畫面用。

#### 為什麼特例不直接規定「一律先建藏譜」？

藏譜資料夾連結是必填，借來的譜通常沒有藏譜資料夾可貼；硬要建就會出現假連結。
讓曲目單可以記不入藏的曲目，節目單仍完整，樂譜庫存頁再列成待辦讓幹部追蹤。
這類曲目不出現在藏譜的演出標籤與次數裡；之後若要入藏，先建藏譜，再移除這筆、改從藏譜加入。

自動填入下一個演出順序（`next_order`），方便幹部快速新增。

---

### 4.13 樂譜瀏覽與下載（scores）

已併入 §4.8（藏譜，幹部限定）與 §4.19（演出分譜，團員依族群）。
2026-10-22 之前團員可瀏覽樂譜庫存（曾限縮為「只看已排進演出的曲目」），藏譜改版後整個樂譜庫存改為幹部限定：
藏譜資料夾裡有未切割的完整譜（B），不給團員；導覽列的「樂譜庫存」也從「團練」下拉移到幹部區。

---

### 4.14 報表：排練出席（events）

**檔案**：`apps/events/views.py`（`attendance_report`）、路由：`/events/<pk>/attendance/`

**幹部限定**，以演出活動為單位，顯示所有排練的出席狀況。頁面名稱「出席統計」。

> **2026-12-05 併入原「請假統計」（4.17）**：兩頁都算請假，幹部要對照兩頁才拼得出全貌。合併後：
> 上方下拉可切換演出活動；各場排練多一欄「請假待審」（狀態格只看出席紀錄，核准的請假才算「請假」，
> 待審的另外從 `LeaveRequest` 數）；每人多一欄「請假申請 核准／待審／拒絕」次數。
> 舊網址 `/events/leave/stats/?event=` 轉到該活動的出席統計，沒指定或不合法時轉最近一場。
> **入口不能比合併前少**（2026-12-05 使用者要求）：除了原本的演出活動頁、點名表頁，另加導覽列「報表」「審核」下拉與請假審核頁，
> 都連到固定入口 `/events/attendance/`（`attendance_report_latest`：有 `?event=` 就轉該場，否則最近一場）。
> 原請假統計「個人只列有申請的人、依次數排序」不保留：出席統計本來就列全部團員，依樂器排序。

#### 資料建構策略

```python
# 一次查詢建立 lookup table，避免 N+1
attendance_map = {
    (a.rehearsal_id, a.member_id): a.status
    for a in RehearsalAttendance.objects.filter(rehearsal_id__in=[r.pk for r in rehearsals])
}
```

用 `(rehearsal_id, member_id)` 為 key 的 dict，查詢複雜度 O(1)。
不論有幾場排練、幾位團員，只需一次 DB 查詢。

#### 兩層輸出

| 輸出 | 說明 |
|------|------|
| 各場排練統計（上半部）| 每場排練的出席 / 請假 / 缺席 / 無紀錄人數 |
| 個人橫列（下半部）| 每位團員各場排練的狀態 + 出席率（綠/黃/紅色標示）|

#### 無紀錄 vs 缺席

`absent`（缺席）是幹部手動標記的狀態；無紀錄（`None`）是完全沒有 `RehearsalAttendance` 的情況。
兩者語意不同，分開計算與顯示，讓幹部知道哪些人「確認缺席」、哪些人「根本沒任何紀錄」。

#### 單場排練點名表（2026-11-29）

**檔案**：`apps/events/roll_call.py`（`build_roll_call`）、`views.rehearsal_roll_call`、
`templates/events/_roll_call_table.html`；路由 `/events/rehearsal/<pk>/roll-call/`，**幹部限定**。

出席統計的狀態格只看 `RehearsalAttendance`，**待審核的請假不標在人身上**（核准時才寫成「請假」；2026-12-05 起另計次數），幹部想知道
「這場現在誰說了不來」得另外翻請假審核頁。點名表針對單場排練、依樂器列出每人的**即時**狀態，
多看 `LeaveRequest` 把待審核的也列出來：

| 狀態 | 條件（由上往下，先符合者為準）|
|------|------|
| 出席 | 出席紀錄為 `present`（附簽到時間）；已簽到就算留著待審請假也算出席 |
| 請假 | 出席紀錄為 `leave`（請假已核准）|
| 請假待審核 | 有 `pending` 的 LeaveRequest |
| 缺席 | 出席紀錄為 `absent`，或請假截止已過仍無紀錄（與上方出席報表同一規則，#13-7）|
| 未簽到 | 截止前、沒有紀錄也沒請假 |

被拒絕的請假不另成一類，依規則落在缺席／未簽到。表格一列一種樂器族群（木管 → 銅管 → 打擊 → 其他 → 未設定樂器，
同分類依名稱），一欄一種狀態、格內列姓名；團員範圍與出席報表相同（在團、排除管理員與槍手）。
入口：排練詳情頁「點名表」（幹部）、幹部首頁最下方（見 §4.11）。
**切換回看其他週（2026-12-06）**：首頁點名表與完整點名表頁都有排練下拉（`roll_call.rehearsal_choices`，全部排練新到舊），
選了就換頁。首頁用 `?rehearsal=<pk>#roll-call-card`（預設今天或下次那場，沒有下一場時預設最近一場；參數不合法用預設、只對幹部生效），
完整點名表頁直接換到那場的點名表網址；「完整點名表」連結跟著選的那場走。已開始的排練，點名表頁右上有「補點名」（見下方）。

**篩選與排序（瀏覽器端，不重新載入）**：上方各狀態人數是開關，可隱藏／顯示該狀態（勾掉後只剩空白格的樂器列一起藏起來）；
「樂器」下拉可選分類（木管、銅管…）或單一樂器；「依樂器／名單」切換檢視，名單每人一列、點「樂器／姓名／狀態／簽到時間」標題排序。
設定存在瀏覽器 `localStorage`（`fjcwo.rollCall`，首頁與點名表頁共用），只是個人方便：讀不到就用預設值，伺服器不記。

#### 補點名（2026-12-04）

**檔案**：`events.views.rehearsal_roll_call_edit`、`templates/events/rehearsal_roll_call_edit.html`；
路由 `/events/rehearsal/<pk>/roll-call/edit/`，**幹部與管理員**（`is_officer`，含 ADMIN 與 superuser）。

系統上線前的出席紀錄，當時團員還沒審核、匯入時被略過；現場也可能有人忘了簽到。補點名讓幹部直接設定每人的狀態：

- **只限已開始的排練**（`date <= now`，與團練日誌同一條件）；未開始的排練擋下並提示走請假申請，點名表頁也不顯示「補點名」按鈕。
- **入口**：點名表頁右上；演出活動頁「排練時間表」每列（2026-12-05：原本要點進排練 › 點名表才看得到，太深）。
- 每人只能選 RehearsalAttendance 的三種狀態「出席／請假／缺席」；「請假待審核」「未簽到」是推算出來的，不能選。
  不合法的值直接略過。
- **沒選的人不動**，不會刪掉既有紀錄；值與原本相同也不寫。截止後無紀錄本來就算缺席，所以補登通常只要選出席與請假的人。
- 改成請假或缺席時清掉 `checked_in_at`，避免點名表出現「缺席但有簽到時間」；改成出席不補簽到時間（看得出是補登的）。
- 待審核的請假申請不受影響：之後核准仍會照原規則把紀錄設為請假（已是出席則保留）。
- **稽核**：每筆異動寫一行 log（`apps.events.views` INFO，正式機在 `logs\web.log`）：誰、改了誰、哪場、由什麼改成什麼。
  不另開資料表，量少、事後查 log 即可。
- 權限開給幹部而非只限管理員（2026-12-04 討論）：當天在場、記得誰有來的是幹部；改錯可隨時改回，風險低，且有 log 可查。

頁面每人一列（依樂器順序、同樂器依姓名），顯示目前點名表狀態與三個選項；上方「樂器」下拉（依點名表樂器順序、附人數）與姓名搜尋，兩個條件同時套用。
**批次設定（2026-12-05）**：頂端工具列（捲動時固定）有樂器下拉、姓名搜尋、「全選」、已選人數與「標記為出席／請假／缺席」；
流程是全選 → 取消勾選不要的人 → 按「標記為…」→ 按儲存（全選只選目前看得到的人，可先選樂器）。
**「標記」不是存檔（2026-12-06）**：按鈕原叫「設為…」，容易被當成按下就生效。改名「標記為…」，
選的不是原本狀態的列以黃底＋「待儲存」標示（改回原狀態就取消），儲存鈕顯示「儲存（N 人）」、沒有修改時不能按
（載入時由 JS 判斷；沒跑 JS 時維持可按，不會存不了）。設完自動取消勾選；
只改畫面上的選項，仍要按儲存才寫入。每列的三個狀態按鈕分開排（不用 btn-group：相連時邊框互相蓋住，看不清選了哪個）。
勾選框沒有 `name`，不會被送出。
有未儲存的修改時顯示「已改 N 人」並在離開頁面前提醒。儲存後回點名表並顯示更新人數。

#### 團員版：這場誰會來（2026-11-30）

**檔案**：`roll_call.build_expected`、`events.views.expected_for`、`templates/events/_expected_attendance.html`。

提早到的團員要排椅子，需要知道今天每個樂器會來幾個人、是誰。直接沿用點名表的狀態判斷，但只分兩類：

| 類別 | 包含的點名表狀態 | 團員看到什麼 |
|------|------|------|
| 會來 | 出席、未簽到 | 依樂器列**姓名**與人數；已簽到的打勾 |
| 不會來 | 請假、請假待審核、缺席 | **只有人數**（各樂器「另 N 人請假／缺席」與總數），不列姓名、不帶原因 |

誰請假、為什麼請假仍只有幹部看得到（完整點名表限幹部不變）。顯示位置：團員首頁最下方（與「下次排練」卡片同一場）、排練詳情頁下方（只在請假截止前，也就是排練當天結束前；已過的排練不顯示）。幹部看完整點名表、不顯示這份；訪客（GUEST）不是團員，也不顯示。

---

### 4.15 報表：財產借用現況（assets）

**檔案**：`apps/assets/views.py`（`borrow_status_report`）、路由：`/assets/borrows/`

**幹部限定**，顯示所有 `returned_at IS NULL` 的借用紀錄，並標記逾期項目。

```python
today = timezone.localdate()
active_borrows = AssetBorrow.objects.filter(returned_at__isnull=True)

rows = []
for borrow in active_borrows:
    overdue = borrow.due_date is not None and borrow.due_date < today
    rows.append({'borrow': borrow, 'overdue': overdue})
```

**為什麼用 `timezone.localdate()` 而非 `timezone.now().date()`？**
`localdate()` 會依設定的 `TIME_ZONE` 轉換成本地日期，確保台灣時區的「今天」判斷正確。

逾期列在 template 用 `class="table-danger"` 高亮，同時顯示逾期徽章，讓幹部一眼識別。

---

### 4.16 報表：團費收繳狀況（finance）

**檔案**：`apps/finance/views.py`（`membership_fee_report`）、路由：`/finance/membership/`

**幹部限定**，按期別（`FeePeriod` 主檔）顯示所有團員的繳費狀態。
期別自 §9 S1 起改為 FK 主檔、不再是自由文字；狀態改由 `MembershipFee.status` 推導（完整團費重構見 [BACKLOG.md](BACKLOG.md) 附錄五 §9）。

**篩選（2026-11-30，瀏覽器端、不重新載入）**：團員一多就不好找人，所以表格上方加「姓名搜尋」（打字即篩）、「樂器」下拉（只列這期名冊裡有人的樂器，無樂器歸「未設定樂器」放最後），摘要數字（已繳費／待確認／未繳費／無紀錄）兼作開關、點一下隱藏／顯示該狀態；三者同時成立才顯示，另有「清除篩選」。狀態與樂器記在 `sessionStorage`（`fjcwo.feeFilter`），去「登記／編輯」再回來時保留、關分頁即重置；搜尋字不記。列印只印目前看得到的列。姓名、樂器欄不換行，手機上表格改為左右滑動。

#### 四種顯示狀態（由 `MembershipFee.status` 推導）

| 顯示 | 條件 | 說明 |
|------|------|------|
| `paid`（已繳）| `status == PAID` | 已繳費，幹部確認過 |
| `reported`（待確認）| `status == REPORTED` | 團員已自助申報，待幹部確認 |
| `unpaid`（未繳）| `status == UNPAID` | 建了紀錄但尚未繳 |
| `no_record`（無紀錄）| 無此人該期的 `MembershipFee`，**或該列已作廢（VOID）** | 尚未建立紀錄／作廢一律視為應繳未繳 |

名冊從「全體活躍非 admin 團員」出發、**排除槍手（`role=guest`）**，再與該期 `fee_map` 比對：

```python
members = (User.objects.filter(is_active=True)
           .exclude(role__in=[User.Role.ADMIN, User.Role.GUEST]) ...)
S = MembershipFee.Status
fee_map = {f.member_id: f for f in MembershipFee.objects.filter(period=selected_period)}
for member in members:
    fee = fee_map.get(member.pk)
    if fee is None or fee.status == S.VOID:  status = 'no_record'   # 無列或作廢＝應繳未繳
    elif fee.status == S.PAID:               status = 'paid'
    elif fee.status == S.REPORTED:           status = 'reported'
    else:                                    status = 'unpaid'
```

#### 預設期別

```python
periods = FeePeriod.objects.all()   # 主檔 Meta 排序：由新到舊
selected_period = periods.filter(pk=request.GET.get('period', '')).first() or periods.first()
```

期別是 `FeePeriod` 主檔（年份＋上/下期），由 pk 選取、預設最新一期，不再靠自由文字字串排序。

---

### 4.17 報表：請假統計（events）——已併入 4.14 出席統計

> **2026-12-05 起不再是獨立頁面**，內容併入 4.14 出席統計；`leave_stats` 只剩轉址。以下為合併前的設計，留作紀錄。

**檔案**：`apps/events/views.py`（`leave_stats`）、路由：`/events/leave/stats/`

**幹部限定**，以演出活動為單位，提供請假申請的兩層統計。

```python
from collections import defaultdict

S = LeaveRequest.Status
rehearsal_counts = defaultdict(lambda: {S.PENDING: 0, S.APPROVED: 0, S.REJECTED: 0})
member_leave_map = defaultdict(list)

for leave in leaves:
    rehearsal_counts[leave.rehearsal_id][leave.status] += 1
    member_leave_map[leave.member_id].append(leave)
```

用兩個 `defaultdict` 單次迴圈同時完成排練層與個人層的統計，不需要額外查詢。

#### 兩層輸出

| 輸出 | 說明 |
|------|------|
| 排練層（上半部）| 每場排練的待審 / 核准 / 拒絕請假數 |
| 個人層（下半部）| 按總請假次數遞減排序，顯示各狀態細分 |

個人層只顯示「有請假紀錄的團員」，零請假的人不出現，避免表格過長。

---

### 報表：團員通訊錄名冊（accounts）

**檔案**：`apps/accounts/views.py`（`member_directory_report`）、路由：`/accounts/directory/report/`

**幹部限定**（含電話／Email），比照上述四張報表：套用 `@media print` 樣式、附報表日期與列印按鈕。
資料與分組跟通訊錄頁一致（依樂器族群分類：木管 → 銅管 → 打擊 → 其他 → 未分類），
沿用通訊錄的 `status` 參數（在團／已退團／全部），預設只印在團名單。入口在通訊錄頁的「列印名冊」
按鈕，會把當前 `status` 篩選一併帶入報表。

> 沒有給它一個 4.x 節號，是因為報表群（4.14〜4.17）與其後 4.18〜4.21 的節號已排定，
> 為一張衍生報表重排全部編號不划算；歸類上它屬於「報表」群組。

---

### 4.18 LINE 群組通知（notifications）

**檔案**：`apps/notifications/utils.py`（推播工具函式）、`messages.py`（訊息文字，推播與複製共用）、
`templatetags/line_tags.py`（「複製 LINE 訊息」按鈕）、`views.py`（webhook，只用來取得群組 ID）

> **2026-12-05 起自動推播預設關閉，改用「複製 LINE 訊息」。**
> LINE 依**收件人數**計則數：推一次到 58 人的團員群扣 58 則，台灣免費方案每月 200 則，只夠推 3 次；
> 9 人的幹部群約 22 次。人自己在群組發訊息不扣額度，所以改由幹部在公告、演出活動、排練頁按
> 「複製 LINE 訊息」貼到群組。推播程式保留，`.env` 設 `LINE_PUSH_ENABLED=True` 即恢復。
>
> **單一開關、單一檢查點**：`settings.LINE_PUSH_ENABLED` 只在 `push_line_message()` 最前面檢查一次，
> 呼叫端（公告、排練、演出）不用知道開關存在；`line_usage()` 同樣在開關關閉時回 None，公告管理頁就不顯示用量。

**設計方向**：Push-only，Bot 加入 LINE 群組後統一推播，不需要個人帳號綁定。
2026-11-30 起**分兩群**：Bot 同時在團員群與幹部群，依內容送到其中一群（`push_line_message(text, audience=MEMBERS|OFFICERS)`，預設團員群）。

#### 環境設定

```
LINE_PUSH_ENABLED=False         # 自動推播總開關，預設關閉（見上方說明）
LINE_CHANNEL_ACCESS_TOKEN=...   # Messaging API channel token
LINE_GROUP_ID_MEMBERS=...       # 團員群；沒設時沿用舊的 LINE_GROUP_ID
LINE_GROUP_ID_OFFICERS=...      # 幹部群；沒設就不推幹部限定內容（不退回團員群，避免外流）
LINE_CHANNEL_SECRET=...         # webhook 驗簽章用；不設＝webhook 回 404
```

#### 核心工具函式

```python
def push_line_message(text: str) -> None:
    """推播純文字訊息到 LINE 群組，失敗時 silent fail（記 log，不中斷主流程）"""
```

呼叫 LINE Push API（`https://api.line.me/v2/bot/message/push`），失敗不拋例外，避免通知失敗影響主要操作。

#### 觸發點與訊息內容

| 觸發事件 | 呼叫位置 | 訊息內容 |
|---------|---------|---------|
| 幹部新增排練 | `rehearsal_create` view | 排練時間、場地、所屬演出 |
| 幹部新增演出活動 | `event_create` view | 演出名稱、類型、預定日期 |
| 排練資訊異動 | `rehearsal_edit` view | 異動後的時間與場地 |
| 幹部發布公告 | `announcement_publish` view | 公告標題；officer_only → **幹部群**，public／member_only → 團員群（幹部也在團員群，不重複送）|
| 演出曲目確定（手動觸發）| 幹部操作 | 通知團員登入網站下載分譜 |

其餘觸發點都送團員群。

#### 訊息文字與「複製 LINE 訊息」（2026-12-05）

`messages.py` 的 `announcement_message`／`event_message`／`rehearsal_message` 產生訊息文字，
自動推播與頁面上的複製按鈕共用，內容一致。每則最後附「詳情：網址」（優先用 `.env` 的 `SITE_URL`）。

- **公告內容轉純文字**（`announcements.richtext.line_text`）：LINE 只有純文字，粗體、顏色、字級會消失，
  但段落、空行、清單、縮排要留住，否則貼到群組擠成一坨。一段一行、`<p><br></p>` 變空行；
  `ql-indent-N` 行首補 N 個**全形空白**（LINE 會吃掉行首半形空白）；項目清單「•」、編號清單「1.」，
  各縮排層級各自編號；連結文字後附網址；連續多個空行縮成一個；超過 4,500 字截斷並註明看網站。舊的純文字公告原樣保留。
- **按鈕**：`{% load line_tags %}{% copy_line_button 物件 %}`，依物件種類選訊息產生器，view 不用改。
  只給幹部看（公告詳情、演出活動詳情、排練詳情）。旁邊的「預覽訊息」就是複製來源，看到什麼貼上就是什麼。
  **版面（2026-12-06 回饋，兩輪）**：每處兩顆按鈕「複製…訊息」＋「預覽」。
  - 按鈕寫明複製的內容：公告「複製公告訊息」、演出活動「複製演出訊息」、排練「複製排練通知」。
  - 複製鈕懸停（Bootstrap tooltip）說明內容與用途，例如「這次排練的日期、地點通知，已排成 LINE 訊息格式，按下後直接貼到群組」。
  - 「預覽」打開共用小視窗（`notifications/_copy_line_modal.html`，base.html 只對幹部載入一次），顯示貼到 LINE 後的樣子，
    視窗裡也有「複製」。用小視窗而非在列表裡展開：公告列表很多則，展開會把版面往下推。
  - 位置：公告列表每則右下（整列仍可點進公告，按鈕疊在 stretched-link 上方）、公告內頁編輯鈕旁、
    演出活動「演出資訊」框底部、排練詳情日期場地下方。
  - 複製的備援做法（execCommand）把暫時的 textarea 放在按鈕所在的 modal 裡：Bootstrap modal 會把焦點拉回視窗內，
    放在 body 會讓選取失效、複製到空字串卻顯示「已複製」。
  複製用 `static/js/copy-text.js`（Clipboard API，失敗退回 `execCommand('copy')`）。

#### 取得群組 ID：webhook（2026-11-30）

LINE 沒有介面可直接查群組 ID。`/notifications/line/webhook/` 收 LINE 的事件，驗 `X-Line-Signature`
（base64(HMAC-SHA256(channel secret, body))）後，把**群組來源**事件的 `groupId` 寫進 log；
不回覆、不存資料庫、不記訊息內容與個人 ID。CSRF 豁免（LINE 不會帶 token），由簽章確認來源。
沒設 `LINE_CHANNEL_SECRET` 回 404（功能關閉）、簽章不符 403、LINE 後台 Verify 的空事件回 200。操作步驟見 SETUP.md B-1。

**本月用量（2026-12-05）**：`utils.line_usage()` 查 LINE 的 `message/quota`、`quota/consumption` 與各群組
`members/count`，顯示在幹部的公告管理頁：已用／上限、剩餘則數、各群組人數與「約還能推幾次」（剩餘 ÷ 人數）。
**LINE 依收件人數計則數**：推一次到 45 人的群組算 45 則；台灣免費方案（輕用量）每月 200 則、每月 1 日重置。
公告與排練新增／修改的推播都算在內。結果快取 10 分鐘；沒設 token 或查詢失敗回 None，頁面就不顯示這塊。

#### 設計選擇：silent fail

通知失敗不應中斷主要操作（新增排練成功比通知更重要）。
推播失敗時記錄 log，讓幹部知道通知未送出，但 view 照常 redirect。

---

### 4.19 演出分譜下載（scores）與樂譜資料夾設定（events）

**檔案**：`apps/scores/views.py`（`performance_parts`，路由 `/scores/performance/<pk>/parts/`）、
`apps/events/views.py`（`score_folders_manage`，路由 `/events/<pk>/score-folders/`）

入口：演出活動詳情頁「演出曲目」卡片的「我的分譜」（幹部顯示「樂譜資料夾」）、演出活動列表、首頁「下載音樂會譜」卡片。

#### 誰看得到什麼

| | 典藏（帳號 1）| 總譜 A（帳號 2）| 自己族群 C | 其他族群 C |
|---|:---:|:---:|:---:|:---:|
| 團員 | ✗ | ✗ | ✓ | ✗ |
| 幹部 | ✓ | ✓ | ✓ | ✓ |

團員頁面只有一顆「下載<族群>分譜」按鈕，連到帳號 2 的 `<年月日音樂會名稱>/<族群>` 資料夾；
Drive 下載資料夾時會連同底下各樂器子資料夾打包成 zip，這就是「一鍵下載」。
（2026-10 曾做過「一次開多個分頁」的過渡版，改版後由族群資料夾取代。）
族群直接對應 `User.instrument`（族群層級），所以系統記到族群這層即可，不需要記到樂器。

#### ⚠️ 系統只控制「顯示哪個連結」，擋檔案靠 Drive 分享設定

- 各族群資料夾分別設「知道連結的人可檢視」
- 「總譜」資料夾只分享給幹部的 Google 帳號
- 場次資料夾本身**不要**開連結分享，否則底下所有子資料夾（含總譜）都會被看到

已知取捨：族群連結是「知道連結就能看」，團員轉給其他族群的人系統擋不住。C 本來就要發給團員，可接受；
若要連這個都擋，得每個族群資料夾只分享給該族群團員的帳號，維護成本太高。

#### 資料夾設定頁（score_folders_manage，幹部）

一頁填完：總譜、典藏、13 個族群（依類別分組）。族群全部選填，再次送出以送出內容為準（清空 = 移除）；
任一格不是 Google 連結就整批不存並帶回已填值。支援批次貼上「族群名稱 連結」（前端依名稱配對，取最長命中），
也可以貼「總譜 連結」。頁面上提示 Drive 場次資料夾命名（`event.tag`）與上面的分享設定。

#### 之後：Google Drive API 自動帶入（未做，待討論）

只貼場次資料夾，系統讀出「總譜」與各族群子資料夾自動配對。需要 Google 服務帳號、把兩個帳號的根目錄分享給它、
金鑰放環境變數；與「掃描藏譜資料夾自動建藏譜」是同一套基礎，一起評估。見 BACKLOG。

---

### 4.20 關於百韻內容管理（public）

**檔案**：`apps/public/models.py`（`AboutSection`）、`apps/public/views.py`

#### 設計方式：多區塊（方案 B）

「關於百韻」頁面由多個獨立的 `AboutSection` 區塊組成，每個區塊有標題、內文、顯示順序與公開狀態。
幹部可新增、編輯、刪除各區塊，不需要動 HTML。

選擇多區塊而非單一 Model 的理由：彈性高，未來可分區介紹樂團歷史、指導老師、各組組介等，
不需要改 Model 或 Migration，只要新增區塊即可。

#### 草稿機制

`is_visible=False` 的區塊不會出現在公開頁面，但在管理頁仍可見（標示「隱藏」）。
適合先準備好內容再決定是否公開。

#### 公開頁面查詢

```python
sections = AboutSection.objects.filter(is_visible=True)
# ordering = ['order', 'id']，同順序時依建立先後排列
```

#### 刪除設計

刪除區塊無 cascade 風險（無 FK 關聯），附 `confirm()` 對話框確認即可，不需要 modal。
刪除時一併刪掉區塊的照片檔（見下）。

#### 人物介紹排版（`layout=profile`，2026-11-19）

用來介紹指揮、駐團老師：照片在左、姓名＋稱謂＋學經歷清單在右，`content` 作為下方的介紹文
（比照演出手冊的「指揮介紹」頁）。手機寬度改為上下排列。

- **不另開 Model**：人物介紹同樣要排順序、要草稿，只是排版不同，所以在 `AboutSection` 加
  `layout`（`text`／`profile`）與 `person_name`、`person_title`、`photo`、`credentials`（一行一項）四個選填欄位；
  `layout=profile` 時姓名必填。一般文章區塊完全不受影響。
- **照片公開可讀**：關於頁不需登入，但 `/media/` 預設要登入（收據屬內部資料，見 `config/urls.py`）。
  照片因此存在 `media/public/about/`，`/media/public/` 這條路不需登入；`document_root` 鎖在
  `MEDIA_ROOT/public`，`/media/public/../finance/…` 會被 `safe_join` 擋下，不能拿來繞過登入讀收據。
- **只收圖片**：照片在公開路徑上，上傳時以 `forms.ImageField` 驗證（Pillow 打得開才收）。
- **不留孤兒檔**：換照片刪舊檔、勾「移除照片」刪檔、刪區塊刪檔；刪檔延到驗證通過後才做，表單有錯不會先把舊照片刪掉。

---

### 4.21 組織章程管理（public）

**檔案**：`apps/public/models.py`（`CharterContent`）、`apps/public/views.py`

#### 設計方式：單一可編輯文件

組織章程是一份正式文件，不是可任意增刪排序的多區塊內容，因此採用單一 row 設計，與 `AboutSection` 的多區塊方式不同。

| 比較點 | 關於百韻（AboutSection）| 組織章程（CharterContent）|
|--------|----------------------|------------------------|
| 筆數 | 多筆（每區塊一筆）| 固定一筆（pk=1）|
| 管理介面 | 新增 / 編輯 / 刪除 / 排序 | 只有「編輯全文」|
| 草稿機制 | `is_visible` 欄位 | 無（章程無草稿需求）|

#### 單一 row 的實作方式

```python
# view 取章程：沒有資料時回傳 None，template 顯示佔位文字
charter = CharterContent.objects.first()

# 幹部儲存：pk=1 保證只有一筆，get_or_create 避免重複建立
charter, _ = CharterContent.objects.get_or_create(pk=1)
charter.content = new_content
charter.save()
```

`updated_at = auto_now=True`，每次儲存自動更新，公開頁面顯示「最後更新：XX 年 X 月 X 日」。

---

### 4.22 演出出席意願（events）

**檔案**：`apps/events/views.py`（`performance_intent_set`、`performance_intent_report`、
`event_detail`）、`apps/events/models.py`（`PerformanceAttendance`）

> **沿革**：本節原為「演出請假」（附錄五 §2，2026-08-04 實作）。2026-09-07 依 #13-6 改為
> **出席意願三態**，`PerformanceLeaveRequest` 整個 model 連同審核頁、首頁通知一併移除。
> 原因是幹部回饋「演出應視為該活動的最後一場排練」，不該另開一套審核流程。

#### 三態：待確認 / 確認參加 / 不參加

| 團員做了什麼 | `intent` |
|-------------|----------|
| 按「確認參加」 | `confirmed` |
| 送出「不參加」＋原因 | `declined` |
| **兩者都沒做** | `pending`（待確認）← 由幹部主動聯繫 |

**不需審核**：團員自己按，幹部在統計頁看結果。演出既然當成一次特別團練，就不另開流程。

#### 為什麼是「三態 intent ＋ 布林 attended」，不是別的組合

| 曾經的做法 | 為什麼不行 |
|-----------|-----------|
| 兩個布林 `confirmed` + `on_leave`（舊實作）| 四種組合裡「confirmed=True 且 on_leave=True」是矛盾的，而且**沒有任何程式碼阻止它發生** |
| 用單一欄位同時表示「事前意願」與「事後到場」| 會失去**「說要來但沒到」**這個最需要追蹤的情況 |
| **三態 intent ＋ 獨立的 attended（採用）**| 矛盾狀態直接不可表示；事前、事後各自獨立 |

原本的 `confirmed`（事後到場）一併**改名為 `attended`**——留著 `confirmed` 會和
`intent='confirmed'`（事前確認參加）望文生義撞在一起，這種同名不同義最容易讀錯。

#### 沒有紀錄 = 待確認（統計頁的關鍵）

團員不表態就不會有 `PerformanceAttendance` 列。所以統計頁**從團員名單反推、不是掃 attendance 表**：

```python
members = User.objects.filter(is_active=True).exclude(role__in=[ADMIN, GUEST])
attendances = {a.member_id: a for a in PerformanceAttendance.objects.filter(event=event)}
# 沒有對應紀錄的人 → PENDING
```

只掃 attendance 表會把「都沒表態的人」整批漏掉，而那正是幹部要追的對象（#13-5）。
lookup table 也順便避免逐位團員各查一次的 N+1。

統計頁**依聲部分組**，方便日後分部長（#14）認領自己聲部的待確認名單。

#### 表態期限

截止點是**演出當天的 23:59**（`PerformanceEvent.intent_deadline = day_end(performance_date)`，
由 `intent_open` 判斷）。view 層檢查 `intent_open`、不只靠前端 disabled——避免直接 POST 繞過。

> 與排練請假（#13-7）**共用同一個 `models.day_end()`**（見 §4.6），兩者截止邏輯天然同步、
> 不會各自演化出不同界線。#13-6 當時留的 `TODO(#13-7)` 已於 2026-09-09 收掉。

#### Migration 的兩個資料保護

`events/0009` 是手寫調整過的，自動產生的版本會丟資料：

1. **`confirmed` → `attended` 用 `RenameField`**，不是「刪一個加一個」——後者會清空既有到場紀錄。
2. **`on_leave=True` → `intent='declined'` 的資料搬遷**排在 `RemoveField` 之前。
   那些人的「我不參加」是真實表態過的資訊，不該隨欄位一起消失。
   反向不提供：三態塌回布林必然遺失「待確認」與「不參加」的區別。

---

### 4.23 團練紀錄試算表匯入（public，2026-10-31）

**檔案**：`apps/public/management/commands/import_sheet.py`

**背景**：免費資料庫的資料會不見、系統還不能正式上線，團練又要開始，所以先用一份 Google 試算表
（「團練紀錄」：團員名冊、排練日程、請假紀錄、出席紀錄、團費期別、團費收繳、團費總覽）暫代，
欄位一開始就照本系統的 Model 設計。上線時用這支指令整批搬進來，試算表就此退場。
它是**一次性的搬遷工具**，不是同步機制：#15（系統 → 試算表的匯出）仍是另一件事，
「Sheets 當資料庫不可行」的結論（附錄五 #10）也沒有改變。

```
python manage.py import_sheet 團練紀錄.xlsx --operator <幹部帳號>            # 試跑
python manage.py import_sheet 團練紀錄.xlsx --operator <幹部帳號> --commit   # 寫入
```

| 分頁 | 寫入 | 對照依據 |
|------|------|---------|
| 團員名冊 | 沒帳號的人 → `Registration`（待審核） | Email（不分大小寫），其次姓名 |
| 場地 | `Venue`（系統沒有才建立） | 場地名稱 |
| 演出活動 | `PerformanceEvent`（系統沒有才建立；演出場地以名稱對到場地） | 演出名稱 |
| 排練日程 | `Rehearsal`（演出活動、場地以名稱對到上面兩個分頁或系統既有資料） | 排練日期（一天一場）|
| 出席紀錄 | `RehearsalAttendance` | 團員 × 排練日期 |
| 請假紀錄 | `LeaveRequest` | 團員 × 排練日期 |
| 團費期別 | `FeePeriod` | 年份 × 期 |
| 團費收繳 | `MembershipFee`（狀態空白的列＝尚未繳費，不匯入） | 團員 × 期別（「2026 下期」）|
| 支出紀錄 | `FinanceRecord`（支出；預算項目對到系統分類，描述寫成「項目：說明」）。「經手人先墊付」打勾的另記一筆「幹部代墊／借款」收入，「已歸墊」的再記一筆「歸還幹部代墊」支出（日期取選填的「歸墊日期」欄，沒有就用支出日期） | 日期 × 金額 × 描述（數量對齊）|
| 幹部借款 | `FinanceRecord`：借入＝「幹部代墊／借款」收入，還款＝同分類支出 | 日期 × 金額 × 描述（數量對齊）|

**設計決策**

| 決策 | 理由 |
|------|------|
| 讀 `.xlsx`，不直接呼叫 Google Sheets API | 一個檔案包含所有分頁；不必申請服務帳號、不必把憑證放上伺服器 |
| 名冊不直接建 `User`，只建 `Registration` | 守住 §4.2「Registration 是帳號來源的唯一紀錄」；重用 #11 的 `_import_registration_rows`（Email 冪等、樂器別名對照），核准時照常寄臨時密碼信 |
| 還沒帳號的人，其他分頁的資料**略過並列入報告** | 核准入團申請後**再跑一次**就會補進來（冪等），不需要暫存「無主」的紀錄 |
| 預設試跑，`--commit` 才寫入 | 整批在 transaction 裡跑完再 rollback，報告與真跑完全相同 |
| 已存在的紀錄一律不覆蓋 | 上線後以系統為準；不一致時（例如系統已是請假、試算表寫缺席）列進報告由人判斷 |
| 演出活動、場地由試算表的「場地」「演出活動」分頁建立（2026-11-08）；系統已有的以名稱對到、不覆蓋 | 原本要先在系統手動建，等於同一份資料打兩次；兩個分頁把必填欄位（場地類別、演出類型、日期、演出場地）都收齊了，不必猜。fixtures 內建的場地（如「世韻藝術有限公司」）用同樣名稱就會對到，不會重複建立；同名但類別或演出日期不同時列入報告、不覆蓋。排練日程的場地／所屬演出仍找不到時才報錯 |
| 幹部借款當作「幹部代墊／借款」收入，還款當同分類支出，不當一般收入 | 借款是樂團實際持有的現金，但不是團費或營收；記成獨立分類，系統結餘才會等於試算表「收支」的「樂團實際持有的現金」，也能從這個分類加總出尚欠多少。分頁右側的自動統計欄（也有一欄叫「幹部」）只讀到標題列第一個空白欄為止，不會被當成資料 |
| 出席先匯、請假後匯，核准的請假把出席改為請假（已出席不動） | 比照請假審核頁的同步規則（§4.6）|
| 已繳的團費呼叫 `_sync_fee_income` | 與幹部在系統按「已繳」一樣產生收支明細收入，年度收支報表才對得起來；登記者記為 `--operator` |
| 團費金額優先序：實收 → 試算表的應繳金額 → `FeePeriod.amount_for(member)` | 試算表有學生團費（名冊勾「學生」→ 取團費期別的「學生團費」）。匯入時名冊的「學生」會標到已有帳號的 `User.is_student`（只加不減），團費期別的「學生團費」帶入 `FeePeriod.student_amount`；系統的學生團費設計見 §4.7 |
| 同人同期有作廢＋有效兩列時，有效的先處理 | 系統一人一期只有一筆（`unique_together`）|
| 團費收繳收到錢才記一列，不預填名單；狀態空白的列＝尚未繳費、不匯入 | 誰還沒繳由「團費總覽」依團員名冊導出（已繳／待確認／未繳），新增一期只要在團費期別加一列；系統的「應繳未繳」同樣由團員 × 期別導出、不建紀錄（§4.7）|
| 支出以「日期 × 金額 × 描述」**數量對齊**：試算表 N 筆、系統已有 M 筆就補 N−M 筆 | 支出沒有唯一鍵；同一天付兩筆一樣的場地費是真實情況，「有就略過」會漏帳，數量對齊則重跑也不重複 |
| 幹部先墊付：支出照記，另記一筆同日同額的「幹部代墊／借款」收入；已歸墊再記一筆「歸還幹部代墊」支出 | 先墊付的錢沒有從團帳出去，只記支出會讓系統結餘比樂團實際持有的現金少；補一筆收入後兩者才一致，歸墊那天才真的減少現金。代墊／歸還這兩種紀錄也走數量對齊，重跑不重複 |
| 名冊狀態「離團」且沒有帳號的人不建入團申請 | 離團者不該再被當成待審核的新團員；他在其他分頁的紀錄因找不到帳號而略過，並列入報告 |
| 試算表的「陪同財務」「備註」（例如自願多繳）不匯入 | 系統沒有對應欄位；多繳的金額已經由「實收金額」帶入，原因說明留在試算表裡 |
| 預算項目對到系統收支分類（團練室與場地費→場地費、指揮費用→師資費、樂譜→樂譜費、其餘→其他），對不上歸其他並報告 | 系統分類較粗，描述保留原項目；錢確實花了，對不上也不擋 |
| 未勾選的勾選框（FALSE）視同空白 | 「收據」欄是勾選框，空白列也帶 FALSE，不排除會把幾百列空白當成資料（實際匯出時發現）|
| 出席紀錄只對照「有點名」的日期欄 | 整季日期會先排好；還沒點名、系統也還沒建的排練不該報錯 |
| 欄位標題對不上就整份拒絕 | 範本被改過時寧可停下來，也不猜欄位位置 |
| 試算表不放敏感個資（身分證、住址、生日） | 這些欄位在系統是加密存放（§4.2 #13-1），不該在試算表裡流傳；上線後由團員自行補填 |

---

### 4.24 團練後加練調查（events）

**檔案**：`apps/events/models.py`（`ExtraPractice`、`ExtraPracticeResponse`）、`apps/events/extra_practice.py`（統計）、
`views.extra_practice_edit`／`extra_practice_respond`、`templates/events/_extra_practice.html`（卡片）、`extra_practice_form.html`。
路由：`/events/rehearsal/<pk>/extra-practice/`（設定，幹部）、`…/extra-practice/respond/`（回覆，POST）。

**背景（2026-12-06）**：世韻除了大型團練教室還有小型練習空間，老師想知道週日團練完、下午有多少人要留下來加練。

| 決定 | 內容 |
|------|------|
| 頻率 | 每週都問；掛在每場排練上（`ExtraPractice` 與 `Rehearsal` 一對一），幹部按「設定團練後加練」才出現 |
| 幹部設定 | 時段（老師選好）、場地總費用、說明（選填）、回覆截止；**新設定時帶入上一場的時段、費用與說明**，截止預設排練開始時間；可取消（回覆一併刪除）|
| 團員回覆 | 只有「要／不要」＋一句備註，截止前可改；不分聲部、不設人數上限 |
| 費用 | 參加的人均攤：`ceil(場地總費用 ÷ 參加人數)`，隨回覆即時更新；**系統不收費、不記帳**，由加練的人自行處理 |
| 誰看得到什麼 | 團員看得到參加名單（含備註）、不參加人數與每人約多少；「還沒回覆」名單只給幹部，方便提醒 |
| 對象 | 與點名表相同：在團、排除管理員與槍手 |

**顯示位置**：排練詳情頁（按鈕列下方）、首頁「演出活動」區塊下方（首頁那場排練有設定時）；回覆後回到原頁（`next`，以
`url_has_allowed_host_and_scheme` 檢查）。幹部可「複製加練調查」貼到 LINE 群組（時段、場地費、截止與回覆網址，見 §4.18）。

**同時修正**：`notifications.utils.fmt_dt` 原本直接格式化 UTC 時間，複製的排練通知、演出訊息時間會差 8 小時；改為先轉本地時區。

---

## 附錄一：常見 Django 概念速查

| 概念 | 說明 |
|------|------|
| `@login_required` | 裝飾器，未登入自動導到登入頁 |
| `get_object_or_404` | 查不到資料時回傳 404，避免自己寫 try/except |
| `messages` | 跨 request 的一次性提示訊息（成功/錯誤），存在 session |
| `select_related` | JOIN 查詢，解決 ForeignKey 的 N+1 問題 |
| `get_or_create` | 有就拿，沒有就建立，回傳 (instance, created) |
| `TextChoices` | 列舉型別，資料庫存英文 key，顯示用中文 label |
| `auto_now_add=True` | 建立時自動填入當前時間，之後不能修改 |
| `null=True, blank=True` | null 是資料庫層允許 NULL；blank 是表單驗證層允許空白 |

---

## 附錄二：確認無問題的項目

審計過程中懷疑但確認正確的項目，避免日後重複誤判。

| 疑似問題 | 確認結果 |
|---------|---------|
| `member_directory` instrument=None 會 500 | 已有 `if member.instrument else '未分類'` 守衛（`views.py:53`） |
| `rehearsal.date` 與 `timezone.now()` 型別不符 | `date` 是 `DateTimeField`，timezone-aware 比較正確 |
| `finance/views.py` 空期別時 `periods[0]` IndexError | `if not selected_period and periods:` 空 queryset 為 falsy，已守衛 |
| `setlist_manage` order 傳字串給 IntegerField | Django ORM 自動轉型，正常運作 |
| QR 簽到任何人都可以簽 | 刻意設計：持有 token URL 才能進入，不需角色限制 |

---

## 附錄三：設計選擇備忘

記錄不直覺但有意為之的設計，避免日後被誤當成 bug 修掉。

- **`leave_stats` 只顯示有申請記錄的團員**：沒有申請過的人不出現，避免空資料行造成誤讀。
- **出席報表包含 OFFICER role**：`attendance_report` 排除 `role=ADMIN`，幹部（OFFICER）仍在列，符合業務需求。
- **`borrow_status_report` 逾期判斷為 `due_date < today`**：到期當天不算逾期，符合一般直覺。
- **LINE 群組通知 silent fail**：推播失敗不中斷主流程，記 log 即可，新增排練成功比通知更重要。
- **演出分譜下載不強制指定聲部**：指揮可能在排練中調度聲部，由團員自行選擇，系統只篩選正確樂器。
- **新建團員帳號一律用臨時密碼、不留空**：曾考慮讓密碼留空（unusable password）讓團員自己設定，
  但那樣任何知道帳號的人都能不驗證密碼直接搶先設定新密碼，等於帳號劫持。
  臨時密碼隨機產生、寄信給本人，寄信失敗才退回畫面顯示（見 §4.2），且只出現一次，不寫入 log。
- **團員退團用 `is_active=False`（軟刪除），不是真的刪除**：`User` 被出席/請假/借用/財務/公告等多張表
  CASCADE 參照，真刪除會連帶砍光歷史紀錄。只有完全沒有關聯紀錄的帳號（如剛新增打錯）才允許真刪除，
  用 Django `Collector` 判斷，注意 `collector.fast_deletes` 這個坑（見 §4.2「fast_deletes 的坑」）。
- **`PerformanceAttendance` 用「三態 `intent` ＋ 布林 `attended`」，不是單一欄位也不是兩個布林**：
  `intent` 是事前意願（待確認／確認參加／不參加）、`attended` 是演出當天事後到場，兩者刻意分開——
  共用一個欄位會失去「說要來但沒到」這個最需要追蹤的情況。
  也刻意不沿用舊的兩個布林（`confirmed` + `on_leave`），那組合會產生「兩個都 True」的矛盾狀態
  且無程式碼阻止；三態單一欄位讓矛盾直接不可表示（見 §4.22）。
- **自訂 `LOGGING`，不沿用 Django 預設**：預設的 console handler 帶 `require_debug_true`，
  `django.request`（500 的 traceback）實際上只走 `mail_admins`——也就是 `DEBUG=False` 的測試站
  噴 500 時，Render 的 Logs 什麼都看不到，線上出錯無從查起。改成一律寫 stderr（PaaS 慣例：
  不寫 log 檔，容器重啟就沒了，交給平台收）。等級由 `DJANGO_LOG_LEVEL` 控制，預設 `INFO`，
  但 `django.request` 固定 `ERROR` 且不受它影響。
- **演出「沒有出席紀錄」等於「待確認」，不預先建列**：硬建一筆反而分不出「按過」與「沒按過」，
  而「沒按過的人」正是幹部要追的對象。統計因此從團員名單反推、不掃 attendance 表（見 §4.22）。

---

## 附錄四：待評估項目（未修正）

> 📦 已移至 [BACKLOG.md](BACKLOG.md)（編號不變）。程式碼／文件裡「DESIGN 附錄四」的指引，到 BACKLOG.md 找同編號即可。

## 附錄五：待開發功能構想（未設計，待討論）

> 📦 已移至 [BACKLOG.md](BACKLOG.md)（編號不變，含優先權表與 #1~#16）。程式碼／文件裡「DESIGN 附錄五 #N／§N」的指引，到 BACKLOG.md 找同編號即可。
