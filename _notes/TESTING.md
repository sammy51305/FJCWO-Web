# 測試說明

本文件說明如何執行測試、目前的測試覆蓋範圍，以及新增測試的慣例。

> 最後更新：2026-12-20（共 808 個測試；收支明細標出重複的團費收入、幹部可「刪除重複」`FeeIncomeDuplicateTest`）；2026-12-20（共 802 個測試；團費收入防重複、收支明細不能手動記團費、`sync_fee_income` 列出重複收入 `FeeIncomeDuplicateTest`）；2026-12-06（共 791 個測試；團練後加練調查 `ExtraPracticeTest`，訊息時間改為台灣時間 `FmtDtLocalTimeTest`）；2026-12-06（共 780 個測試；點名表可用排練下拉切換回看其他週 `RehearsalRollCallTest`）；2026-12-06（共 777 個測試；公告列表加複製按鈕、懸停說明與預覽小視窗 `CopyLineMessageTest`）；2026-12-06（共 774 個測試；複製 LINE 按鈕寫明內容、演出活動按鈕移進演出資訊框 `CopyLineMessageTest`）；2026-12-06（共 773 個測試；QR 簽到改為打開即簽到 `QRCodeTest`）；2026-12-05（共 770 個測試；補點名可勾選多人一次設定 `RehearsalRollCallEditTest`）；2026-12-05（共 769 個測試；我的簽到記錄＋我的請假合併為「我的出席」`PracticeMenuTest`、`LeaveCancelAndEntryTest`，請假統計併入出席統計 `LeaveStatsTest`）；2026-12-05（共 766 個測試；演出活動排練時間表加「補點名」按鈕 `RehearsalRollCallEditTest`）；2026-12-05（共 765 個測試；LINE 自動推播改預設關閉、各頁「複製 LINE 訊息」`LinePushSwitchTest`、`CopyLineMessageTest`，公告轉 LINE 純文字 `LineTextTest`；LINE 分群推播：幹部限定公告送幹部群 `LineGroupRoutingTest`、`AnnouncementLineRoutingTest`，取群組 ID 的 webhook `LineWebhookTest`，公告管理頁顯示 LINE 本月用量 `LineUsageTest`）；2026-12-04（共 739 個測試；異地備份來源不見時不誤刪雲端 `OffsiteBackupSafetyTest`）；2026-12-04（共 736 個測試；幹部／管理員補點名 `RehearsalRollCallEditTest`）；2026-11-30（共 729 個測試；團費收繳狀況可搜尋姓名、依樂器與狀態篩選 `MembershipFeeReportTest`）；2026-11-30（共 727 個測試；團員首頁與排練詳情顯示「這場誰會來」`RehearsalRollCallTest`）；2026-11-29（共 724 個測試；CSRF 驗證失敗改為友善處理、登入頁不快取 `CsrfFailureTest`；登入頁「忘記密碼」寄重設連結 `ForgotPasswordTest`；單場排練點名表、簽到後不再顯示「我要簽到」`RehearsalRollCallTest`）；2026-11-22（登入失敗 5 次鎖 15 分鐘 `LoginThrottleTest`、登入頁顯示錯誤訊息）；2026-11-20（共 695 個測試；幹部代登記團費可選現金／轉帳、記末五碼 `FeeEditTest`）；2026-11-20（共 689 個測試；入團申請擋下已有帳號的 Email、比對不分大小寫 `RegistrationTest`）；2026-11-20（共 686 個測試；團費登記可選一般／學生團費 `FeeEditTierTest`、後台改團費同步收入與補登指令 `FeeIncomeBackfillTest`）；2026-11-20（共 675 個測試；公告內容改用 Quill 格式化文字、HTML 白名單過濾 `AnnouncementRichTextTest`）；2026-11-19（共 666 個測試；關於百韻「人物介紹」排版與公開照片路徑 `AboutProfileSectionTest`）；2026-11-18（收支分類補上試算表預算項目、匯入改依分類名稱對照；幹部重設團員臨時密碼 `MemberResetPasswordTest`）；2026-11-16（登入閒置 8 小時逾時 `SessionTimeoutTest`）；2026-11-13（入團申請審核列表改依狀態排序（待審核→已核准→已拒絕）；新增「我的簽到記錄」頁 `PracticeMenuTest`；收款 QR Code 換圖刪舊檔、/media/ 需登入 `PaymentConfigTest`）；2026-11-12（團員撤銷請假、我的請假頁直接列近期排練 `LeaveCancelAndEntryTest`；帳號密碼信附登入網址 `TempPasswordEmailTest`）；2026-11-10（新增 Google 帳號登入與綁定 `GoogleLoginTest`、`<td>` 不可加 d-flex 的模板檢查）；2026-11-08（收支分類改為資料表，試算表匯入補場地、演出、幹部借款、先墊付）

---

## 目錄

1. [執行測試](#執行測試)
2. [測試資料庫](#測試資料庫)
3. [目前測試總覽](#目前測試總覽)
4. [測試策略說明](#測試策略說明)
5. [新增測試的慣例](#新增測試的慣例)
6. [尚未覆蓋的功能](#尚未覆蓋的功能)

---

## 執行測試

### 執行全部測試

```bash
python manage.py test
```

### 執行特定 app 的測試

```bash
python manage.py test apps.events
python manage.py test apps.accounts
python manage.py test apps.scores
python manage.py test apps.assets
python manage.py test apps.finance
```

### 執行特定 Test class

```bash
python manage.py test apps.events.tests.QRCodeTest
```

### 執行單一 test method

```bash
python manage.py test apps.events.tests.QRCodeTest.test_qr_generate_creates_token
```

### 顯示詳細輸出

```bash
python manage.py test --verbosity=2
```

### 自動產生測試結果報告

```bash
python manage.py test_report
```

結果輸出至 `_notes/TEST_RESULTS.md`，包含每個測試的通過狀態與執行時間。

---

## 測試資料庫

Django 測試框架會自動建立一個獨立的測試資料庫（名稱為 `test_fjcwo`），
測試結束後自動刪除。**不會影響開發用的 `fjcwo` 資料庫。**

`fjcwo_user` 需要 `CREATEDB` 權限，詳見 [SETUP.md](SETUP.md) 步驟三。

### 測試被中斷後，下次卡在「要不要刪除測試資料庫」

若上一次測試被中途強制中斷（關掉終端、背景工作被 kill、session teardown），`test_fjcwo`
可能沒被清乾淨而殘留。下次跑測試時 Django 會停下來互動詢問：

```
Type 'yes' if you would like to try deleting the test database 'test_fjcwo', or 'no' to cancel:
```

在無法互動的環境（背景執行、CI）這會直接 `EOFError` 中止，測試根本沒跑到。
加上 `--noinput` 讓它自動刪掉殘留的舊測試庫再重建即可：

```bash
python manage.py test --noinput
```

---

## 目前測試總覽

共 **808 個測試**，分布在 8 個 app。

> 2026-12-20 收支明細「刪除重複」：在 **PostgreSQL 16** 跑 finance 134 個全數通過。
> 2026-12-20 團費收入防重複：在 **PostgreSQL 16** 跑全站 802 個，799 個通過；`AboutProfileSectionTest` 3 個在雲端暫時環境出現 `connection already closed`，修改前的程式碼一樣會出現，與本次無關。

> 2026-12-04 補點名：以 **SQLite 暫時設定**跑全站 736 個全數通過；尚待在 PostgreSQL 上跑一次全站確認。

> 2026-11-29 排練點名表、忘記密碼、CSRF 友善處理三者合併後：以 **SQLite 暫時設定**跑全站 724 個全數通過；尚待在 PostgreSQL 上跑一次全站確認。

> 2026-11-22 登入失敗次數限制：以 **SQLite 暫時設定**跑全站 702 個全數通過；尚待在 PostgreSQL 上跑一次全站確認。
> 2026-11-20 幹部代登記團費記末五碼：以 **SQLite 暫時設定**跑全站 695 個全數通過；尚待在 PostgreSQL 上跑一次全站確認。
> 2026-11-20 入團申請重複檢查：以 **SQLite 暫時設定**跑全站 689 個全數通過；尚待在 PostgreSQL 上跑一次全站確認。
> 2026-11-20 團費級距與收入補登：以 **SQLite 暫時設定**跑全站 686 個全數通過；尚待在 PostgreSQL 上跑一次全站確認。
> 2026-11-20 公告格式化文字：以 **SQLite 暫時設定**跑全站 674 個全數通過（skip 1），之後補的 `test_size_and_color_on_inline_tags_are_kept` 與 announcements、public 共 135 個再跑一次通過；尚待在 PostgreSQL 上跑一次全站確認。
> 2026-11-19 關於百韻人物介紹：以 **SQLite 暫時設定**跑全站 666 個全數通過（本機 PostgreSQL 帳號無建庫權限）；尚待在 PostgreSQL 上跑一次全站確認。
> 最近一次全站測試：2026-11-08 執行 `python manage.py test`（收支分類改為資料表、試算表匯入補場地／演出／幹部借款／先墊付），**595/595 全數通過、無 regression**（System check 亦無問題）。
> 2026-11-10 Google 登入：在**無 PostgreSQL 帳密的機器上改用 SQLite 暫時設定**跑全站 614 個（不含最後補的槍手案例）全數通過、`GoogleLoginTest` 20/20 通過；尚待在 PostgreSQL 上跑一次全站確認。

### `apps/accounts/tests.py`（227 個）

| Class | 測試內容 |
|-------|---------|
| `LoginThrottleTest` | 登入失敗次數限制：失敗 4 次仍可登入、5 次後鎖住（密碼對也不行、顯示「次數過多」）、登入成功歸零、帳號大小寫／空白視為同一帳號、只鎖被猜的帳號、到期自動解鎖、`/admin/` 登入同樣受限 |
| `LoginLogoutTest` | 登入頁存取、正確/錯誤帳密（錯誤時顯示訊息）、session 建立與清除、登出導向 |
| `SessionTimeoutTest` | 閒置逾時：session 期限 8 小時且每次請求續期、登入後 cookie 效期、有操作會把快到期的 session 推回 8 小時後、過期後被導向登入頁 |
| `GoogleLoginTest` | Google 帳號登入（token 交換以 mock 取代，不連 Google）：未設 client id 時按鈕隱藏且網址 404、導向 Google 帶 state／nonce／PKCE／正確 redirect_uri、首次以已驗證 email（不分大小寫）比對並綁定 sub、已綁定只認 sub、next 導回與外站過濾；**拒絕**：查無團員且不建帳號、email 未驗證、團員已綁別的 Google 帳號（不改綁）、停用帳號、槍手、state 不符（不去換 token）、無 session、nonce 不符、使用者在 Google 取消；個人資料頁手動綁定 email 不同的 Google 帳號後可登入、不可搶綁他人已綁帳號、綁定需登入且限 POST、解除綁定；id_token 的 iss／aud／exp／sub 驗證 |
| `TempPasswordEmailTest` | 帳號密碼信：有設 `SITE_URL` 時附上「登入網址：`SITE_URL`＋`/accounts/login/`」、帳號與臨時密碼照常附上；`SITE_URL` 留空時不附網址那一行 |
| `ProfileTest` | 個人資料頁存取控制、顯示姓名、POST 更新儲存 |
| `MemberDirectoryTest` | 通訊錄存取控制、電話/email 可見性（member vs officer）、admin 不顯示、依姓名搜尋、預設隱藏已退團、status=inactive 篩選、一般團員無法使用狀態篩選 |
| `MemberEditTest` | 存取控制（未登入/他人/幹部）、GET 預先帶入既有資料、POST 更新成功、幹部可升級為幹部角色、一般幹部不可授予管理員角色（僅管理員本身可以）、404 |
| `ForgotPasswordTest` | 忘記密碼：登入頁有連結且不需登入、Email 不分大小寫比對、信裡有 `SITE_URL` 開頭的連結與帳號且寄信時密碼還沒改、查無 Email 畫面一樣但不寄、槍手與已退團不寄、同一 Email 一小時最多 3 封、點連結設定新密碼（清掉強制改密碼、解除登入鎖定、可用新密碼登入、連結用過即失效）、亂改的連結顯示失效、寄信失敗不會 500 |
| `CsrfFailureTest` | CSRF 驗證失敗：登入頁帶 `no-store` 不被快取、舊登入頁送出導回新登入頁（保留 `next`）並提示且沒有登入、已登入時舊登入頁送出直接放行、外站 `next` 不跟著跳、其他表單維持 403 顯示中文說明且資料沒被改、帶正確 CSRF 碼的正常登入不受影響 |
| `MemberResetPasswordTest` | 幹部重設臨時密碼：舊密碼失效＋強制改密碼＋寄信、畫面顯示的密碼即新密碼（寄信成功／失敗／無 Email 都顯示）、對方既有 session 失效、新密碼可登入並被導去改密碼、GET 不重設、一般團員／未登入無權；**拒絕**：自己、槍手、已退團、一般幹部重設幹部或管理員、管理員重設管理員或 superuser；管理員可重設幹部；通訊錄僅幹部看得到按鈕 |
| `MemberStatusTest` | 幹部可退團／恢復、退團不刪除資料、不能將自己標記退團、一般團員無法操作他人狀態 |
| `RegistrationImportTest` | #11 批次匯入：存取控制、匯入建立待審紀錄（不建帳號不寄信）、樂器別名對照、對不上的樂器留空並報告、多種日期格式、**缺 Email／缺姓名／檔內重複／已有帳號／已有申請一律列出原因**、重複匯入冪等、缺必要欄位整份拒絕、空白列略過；批次核准建帳號寄信、敏感欄位帶入、一筆失敗不影響其他筆、未勾選有提示、限幹部 |
| `FieldEncryptionTest` | 敏感個資欄位加密（#13-1 決定二）：ORM 讀出明文、**DB 實際存的是 Fernet 密文**、空值不加密、生日仍是 date 物件、申請單同樣加密、解不開的壞資料回傳空字串不炸掉、遮蔽仍正常、通訊錄不外洩明文 |
| `SensitiveProfileFieldsTest` | #13-1 必填欄位大改：七個必填各自空白都擋下、樂器／聲部／畢業年份選填可留空、Registration 存得下聲部、身分證字號格式驗證與轉大寫、遮蔽只留末四碼（未填時為空字串）、居留證號可收、幹部端證號可留空、入學年科系原文照存、通訊錄與名冊報表不外洩身分證字號與住址、核准時四個敏感欄位整批帶進帳號、沒填樂器也能核准、既有帳號欄位空著仍可正常使用 |
| `MemberDeleteTest` | 無關聯紀錄的帳號可真正刪除、有關聯紀錄（如出席）的帳號擋下並保留、不能刪除自己、一般團員無法刪除他人、管理員／superuser 可強制刪除有關聯紀錄的帳號、PROTECT 關聯（如發過公告）即使管理員也無法繞過 |
| `UserRoleTest` | `is_officer` 各角色行為（member/officer/admin/superuser）、`is_staff` 與 `is_superuser` 自動設定 |
| `RegistrationTest` | 顯示名稱為「入團申請」（#13-2）、申請（公開存取、重複申請防止：待審核／已有帳號皆擋、Email 不分大小寫、被拒絕者可重新申請，送出建立紀錄）、狀態查詢（用 email 查）、幹部審核（核准/拒絕）、核准同步建立 User 帳號（含 must_change_password）、寄送臨時密碼信件、Email 重複時擋下不建立重複帳號 |
| `RegistrationManageTest` | 依姓名/Email 搜尋、依狀態篩選、列表排序（待審核→已核准→已拒絕）、拒絕可重新開放審核（核准不行）、新增申請紀錄（幹部限定）、編輯基本資料（不影響審核狀態）、刪除申請紀錄（限管理員：幹部與團員都不可、按鈕也不顯示；已核准者可刪；刪紀錄不會刪掉核准時建立的帳號）|
| `StudentFlagTest` | 團員「學生」標記：預設否、幹部編輯時勾選／取消勾選（並預先帶入表單）、學生與角色互不影響（幹部也可以是學生）、新增團員時勾選 |
| `MemberCreateTest` | 存取控制（未登入/一般團員/幹部）、POST 新增團員成功（角色固定 member）、帳號依 Email 自動產生、Email 重複不建立記錄、寄送臨時密碼信件 |
| `ForcePasswordChangeTest` | `must_change_password` 使用者任何頁面都被導向設定密碼頁、一般使用者不受影響、設定密碼頁本身不被攔截、成功設定後清除 flag 並可用新密碼登入、密碼不一致/太弱被擋、臨時密碼登入後仍被導向設定密碼頁（含錯誤密碼登入失敗的驗證）|
| `MemberDirectoryReportTest` | 通訊錄列印報表：存取控制（未登入/一般團員無權限含電話Email→導回通訊錄/幹部可看）、顯示姓名電話Email、依樂器族群分組、列印按鈕、status 篩選（預設在團排除退團、inactive、all）|
| `GuestManageTest` | 客座團員（槍手）管理：存取控制、CRUD（新增設 role=guest／不可登入／空 email 存 NULL、姓名必填、email 重複擋、編輯、刪除）、轉正（改 member／補 email／開通登入／強制改密碼、缺 email 擋）、資安（guest 即使有密碼也被登入表單擋、通訊錄排除 guest、guest 列表顯示）|

### `apps/events/tests.py`（216 個）

| Class | 測試內容 |
|-------|---------|
| `LeaveRequestTestCase` | 請假申請的存取控制、分部長提示出現在表單與送出後訊息（#13-9）、空白/空白原因被擋、正常送出、重複申請防止、我的出席顯示自己的請假原因與狀態、沒申請時顯示申請連結、幹部審核（核准/拒絕）、核准後同步出席紀錄、核准不覆寫已簽到的 PRESENT 紀錄、核准/拒絕後 result_seen 設為 False、刪除請假紀錄限管理員 |
| `LeaveDeadlineTestCase` | #13-7／#13-8 請假截止：截止為排練當天 23:59（非開始時刻）、**用本地時區日期避免 UTC 少算一天**、排練已開始但當天仍可請假、隔天關閉、server 端擋直接 POST、演出表態共用同一條規則、過截止且無紀錄在報表算缺席、未到截止維持無紀錄、過期按鈕換色換文字與禁止游標 |
| `PerformanceIntentTestCase` | 演出出席意願三態（#13-6）：存取控制、確認參加、不參加需填原因、改回確認要清掉原因、可反覆改且不產生第二筆、演出開始後鎖住、無效值與 GET 不改狀態、intent 與 attended 互不影響、統計頁限幹部、三態計數、**沒有紀錄的人要出現在待確認名單**、依聲部分組、顯示不參加原因、排除客座團員、詳情頁表態入口與目前狀態、我的請假頁不再有演出請假 |
| `EventViewsTest` | 演出活動列表/詳情、排練詳情、摘要/備註顯示、申請請假按鈕（未來啟用/過去停用）、活動詳情頁請假捷徑連結（未來顯示/過去不顯示）|
| `QRCodeTest` | QR 管理頁存取控制、產生 token、重新產生換 UUID、小時數邊界、停用/啟用 toggle、打開簽到頁即簽到（2026-12-06 起無確認按鈕）、沒登入導到登入頁且 next 帶回簽到頁、已簽到再開不改簽到時間、QR 停用時不簽到、請假者掃碼改為出席、舊確認網址轉回簽到頁、團員簽到入口（排練詳情頁／首頁在 QR 有效時顯示「我要簽到」，無 QR 或已停用時不顯示）|
| `RehearsalRollCallTest` | 單場排練點名表：出席／已核准請假／待審核請假／未簽到各自歸類、已簽到優先於待審請假、截止後無紀錄算缺席、依樂器分類排序且未設定樂器排最後、排除槍手與已退團、點名表頁限幹部、幹部首頁下方顯示而團員看不到；QR 有效時簽到後首頁與排練詳情改顯示「已簽到」不再出現「我要簽到」；名單檢視資料每人一筆並帶樂器／狀態排序值、分類篩選只列有人的分類（篩選與排序本身是前端 JS，見下方未覆蓋表）；團員版「誰會來」只列已簽到與未簽到的人、請假（含待審）與缺席只算人數，團員首頁與排練詳情顯示但不含請假者姓名與原因，幹部、訪客與已過的排練不顯示；首頁點名表預設今天／下次那場、?rehearsal= 切換回看其他週（參數不合法用預設、團員帶參數也看不到）、完整點名表頁也有排練切換下拉 |
| `RehearsalRollCallEditTest` | 補點名：幹部送出後寫入出席紀錄、沒選的人不動、每筆異動記 log；管理員也能補；出席改缺席時更新原紀錄並清掉簽到時間；不合法的值（如 pending）不寫入；一般團員被擋；未開始的排練不能補、點名表不顯示按鈕（已開始的才顯示）；表單列出團員並預選既有狀態；勾選框、批次標記按鈕（標記為出席／請假／缺席）、待儲存標示、樂器下拉（附人數）與姓名搜尋都在、勾選框不會被送出；演出活動頁排練時間表對幹部在已開始的排練顯示「補點名」、未開始的不顯示、團員看不到 |
| `ExtraPracticeTest` | 團練後加練調查：幹部設定時段／費用／說明／截止、結束早於開始或費用非整數不存、新設定帶入上一場且截止預設排練開始、團員不能設定；團員回覆要＋備註且截止前可改（只有一筆）、截止後與槍手不能回覆；均攤無條件進位、團員看得到參加名單但看不到還沒回覆；幹部看得到還沒回覆（不含槍手）與「複製加練調查」；首頁顯示卡片且回覆後回首頁；取消調查時回覆一併刪除 |
| `PracticeMenuTest` | 導覽列「團練」下拉含四個入口（簽到／我的出席／團練日誌／我的團費；樂譜庫存在幹部區、團員看不到）、團練日誌需登入、只列已開始排練並標示有無摘要；**我的出席**（2026-12-05 合併我的簽到記錄＋我的請假）需登入、今天以前在「過去」與以後在「近期」分開、過去無紀錄＝缺席且不預先建列、只算自己的出席、過去的請假附原因與審核結果、排練詳情（未來與過去場次）都有「我的出席」入口、舊網址轉到我的出席；簽到入口有 QR 時導向簽到頁／沒有時導到「我的出席」並說明可直接請假 |
| `LeaveCancelAndEntryTest` | 團員撤銷請假（2026-11 回饋）：待審核可撤銷且申請列刪除、已核准撤銷時一併拿掉「請假」出席紀錄、已簽到（出席）不被刪、被拒絕不可撤、過截止不可撤、不能撤別人的（404）、GET 不撤銷、撤銷按鈕只出現在可撤的那筆；「我的出席」列近期排練與申請連結、已申請顯示狀態不再給連結、已過與已取消演出的排練不列 |
| `EventListDownloadButtonTest` | 演出活動列表每場即將到來的演出旁有「下載我的樂譜」並連到該場分譜下載頁 |
| `SetlistManageTest` | 曲目管理存取控制、從藏譜新增成功、不存在的藏譜 404、重複順序被擋、未入藏特例（曲名＋原因）可加入、未入藏缺原因被擋、未入藏曲目顯示「未入藏」標記、移除曲目 |
| `SetlistModelTest` | `Setlist.clean()`：藏譜與未入藏曲名二擇一、未入藏需原因；`PerformanceEvent.tag` 為本地日期＋名稱（20270124輔韻之聲）|
| `ScoreFoldersManageTest` | 演出樂譜資料夾設定：團員被擋、幹部頁面每族群一格依類別分組並提示資料夾命名、儲存總譜／典藏／族群連結（拿掉 /u/1/）、清空移除族群資料夾、非 Google 連結整批不存並帶回已填值 |
| `AttendanceReportTest` | 出席統計（原排練出席報表）：存取控制（未登入/一般團員/幹部）、404、出席/請假分類計數、**「無紀錄」只保留給未過截止的排練（已過截止無紀錄＝缺席，#13-7）**、個人出席率計算 |
| `LeaveStatsTest` | 出席統計裡的請假申請數（原「請假統計」2026-12-05 併入）：舊網址帶 ?event= 轉到該活動、固定入口與舊網址沒指定或不合法轉最近一場；入口（導覽列報表與審核、請假審核頁、演出活動頁，團員導覽列沒有）；團員看不到；各場排練列請假待審數（核准才算進請假）；每人列核准／待審／拒絕次數；上方可切換演出活動 |
| `LeaveRequestPastRehearsalTest` | 直接 POST 到已結束排練的請假 URL 應被 server-side 阻擋 |
| `EventManageTest` | 存取控制（未登入/團員/幹部）、新增演出活動成功、空名稱被擋、已取消活動不出現在列表（role=admin 仍看得到）、編輯活動更新資料庫、不存在 pk 回 404 |
| `EventDeleteTest` | 團員/幹部無法刪除、GET 不刪除、管理員 POST 刪除並導回列表、刪除 cascade 排練、刪除按鈕在列表頁與詳情頁皆出現（管理員可見/幹部不可見）|
| `RehearsalManageTest` | 存取控制（未登入/團員/幹部）、新增排練成功、重複 sequence 被擋、空日期被擋、編輯排練更新 sequence |

### `apps/scores/tests.py`（49 個）

2026-10-22 藏譜改版後重寫（舊的總譜／分譜、分譜管理頁測試隨功能移除）。

| Class | 測試內容 |
|-------|---------|
| `ScoreModelTest` | 只要曲名＋藏譜資料夾即合法（版權等選填）、藏譜資料夾必填、兩個連結只收 https 的 Google 網域、`is_cut` 依分譜資料夾、`__str__` 含編曲者與版本說明 |
| `NormalizeDriveUrlTest` | 連結整理：拿掉 `/u/數字/`（資料夾、文件、多位數帳號編號）、保留查詢參數、不誤刪檔案 id 裡的 u、去頭尾空白、非 Google 網址原樣留給驗證擋、`save()` 安全網（藏譜與分譜資料夾都整理）|
| `ScoreAccessTest` | 樂譜庫存整個限幹部：未登入導向登入、團員（列表／新增／詳情／編輯）導回首頁並提示權限不足、團員 POST 新增無效、幹部可進、導覽列連結只出現在幹部畫面 |
| `ScoreListViewTest` | 關鍵字搜尋（曲名／作曲／編曲）、已切割／未切割篩選、依演出篩選、演出標籤與次數、次數排除取消與未來場次且同場重複只算一次（未來場次仍顯示空心標籤）、依次數排序、「已演出但尚未歸檔分譜」待辦（只排未來演出的不列）、「未入藏的演出曲目」待辦、刪除按鈕限管理員 |
| `ScoreDetailViewTest` | 已切割顯示分譜與藏譜資料夾連結（新分頁、`noopener noreferrer`）、未切割顯示藏譜資料夾與歸檔提示、演出標籤／次數／連回活動、404 |
| `ScoreCreateEditViewTest` | 只填曲名＋藏譜資料夾即可新增（版權可空）、缺藏譜資料夾被擋、非 Google 連結被擋（兩個欄位）、存成拿掉 /u/1/ 的連結、表單已無改版自／實體數量／譜種／樂器／所屬總譜、同曲名＋編曲＋版本跳警告但仍建立、不同版本不警告、編輯預先帶入與更新、無效編輯不存 |
| `ScoreDeleteViewTest` | 幹部無法刪除、管理員可刪除並導回列表、被 Setlist 或 ScoreExchangeItem 引用（PROTECT）時擋下 |
| `PerformancePartsViewTest` | 演出分譜下載：未登入導向登入、無效演出 404、團員只看到自己族群資料夾（看不到其他族群、總譜、典藏）、未設族群顯示提示、族群尚無資料夾顯示提示、幹部看到總譜／典藏／所有族群與設定連結 |

### `apps/assets/tests.py`（9 個）

| Class | 測試內容 |
|-------|---------|
| `BorrowStatusReportTest` | 存取控制、空狀態訊息、借出中財產顯示、已還財產不顯示、逾期標記（overdue flag）、未到期不標記、overdue_count 正確計算 |

### `apps/finance/tests.py`（134 個）

| Class | 測試內容 |
|-------|---------|
| `MembershipFeeReportTest` | 存取控制、無期別時提示新增期別、預設最新期別、GET（期別 pk）切換、已繳/待確認/未繳/作廢(視為無紀錄)/無紀錄分類計數、rows 涵蓋活躍非 admin 團員、槍手排除；有期別時顯示姓名搜尋、樂器下拉（只列有人的樂器、未設定樂器放最後）與狀態開關，每列帶篩選用資料，無期別時不顯示篩選列（篩選本身是前端 JS，見下方未覆蓋表） |
| `StudentFeeTest` | 學生團費：`amount_for` 學生取學生團費、非學生取一般金額、期別沒訂學生團費時學生繳一般金額；期別表單學生團費選填（留空存 None、0 被擋）；幹部登記、團員申報、幹部確認三處金額快照都取 1,000（收支明細收入同步）；「我的團費」與申報頁顯示學生應繳金額；繳納狀況表頭列學生團費並標示學生 |
| `FeeEditTierTest` | 登記／編輯團費選一般或學生團費：沒註記學生也能選 1,000（收入同步）、有註記學生也能選 4,500、改選級距收入金額跟著更新不重複、期別沒設學生團費選學生被擋、預設級距依學生註記或既有紀錄金額 |
| `FeeIncomeBackfillTest` | 團費收入漏帳：後台存成已繳產生收入／改回未繳移除、後台單筆或批次刪除連帶刪收入；`sync_fee_income` 預設只列出不寫入、`--apply` 補登（金額、日期＝繳費日、團費分類、建立者）且重跑不重複、修正金額不一致、未繳／待確認不補、`--apply` 缺 `--operator` 或非幹部被拒 |
| `FeeIncomeDuplicateTest` | 團費收入防重複（2026-12 回饋）：同一筆團費重複登記／改繳費日只更新原收入；重複送出（舊狀態、整筆 save 蓋掉連結）不建第二筆；收支明細已有同一人同一期、沒接到團費的收入 → 登記已繳或確認申報時接上沿用；別期的不誤接；收支明細新增不能選團費（選單不列、硬送被擋），既有團費收入仍可編輯、其他紀錄不能改成團費；`sync_fee_income` 列出可刪的重複收入 id 且不刪除、沒重複時明說、同名帳號提醒；收支明細清單標出重複（提示列、刪除重複按鈕只出現在多出來那筆）、幹部按「刪除重複」只刪多出來那筆且團費連結不變、團費連著的那筆／一般收支／團費還沒已繳的手動收入刪不掉、GET 不刪、一般團員不能用 |
| `FeePeriodTest` | 團費期別主檔 CRUD：存取控制（團員無權限/幹部可看）、新增、同年份+期別重複被擋、金額 0 被擋、編輯、刪除限管理員（幹部擋下/管理員可刪）、已有繳費紀錄時 PROTECT 擋下 |
| `FeeReportTest` | 團員自助申報（S2 現金 / S4 轉帳）：我的團費列期別/可申報、現金申報建 reported（記收款幹部、金額快照）、缺收款幹部被擋、轉帳申報記末五碼(無收款幹部)、末五碼非 5 位數字被擋、已申報/已繳不可重複、作廢後可重新申報、撤回自己的待確認、不可撤回已繳/他人 |
| `PaymentConfigTest` | 轉帳收款設定（S4）：存取控制（團員無權限/幹部可看）、儲存結構化欄位（代號/名稱/戶名/帳號）到單例設定、帳號存檔自動去除 dash 與空白、上傳 QR Code 圖檔保存、換圖刪舊檔、/media/ 需登入才能讀 |
| `FeeReviewTest` | 幹部確認/作廢（S2）：存取控制、確認→已繳(記 paid_at、result_seen=False、金額再快照)、作廢→void、已處理不可重複、管理員可硬刪/一般幹部不可刪 |
| `FeeIncomeTest` | 確認繳費自動入帳（S3）：確認→產生團費收入(金額/日期=收款日、連結 finance_record)、作廢待確認不產生收入、幹部代登記已繳也入帳、已繳改未繳連動移除收入、管理員硬刪連動刪收入 |
| `AnnualReportTest` | 當年度收支（S3）：存取控制、預設最新年度、當年收入/支出/結餘彙總（跨年不計入）、確認繳費的團費收入計入當年度 |
| `FinanceCategoryTest` | 收支分類資料表（2026-11）：遷移建好預設分類（原 10 個＋試算表預算項目 8 個，不含售票收入）、0015 遷移把舊匯入紀錄歸回新分類（描述格式不符的手動紀錄、收入不動）且沿用幹部已建的同名分類、贊助僅收入／幹部代墊皆可、自訂分類自動配代碼且立刻能用、僅收入分類選成支出被擋、未知分類被擋、停用分類不列出且新增被擋、舊紀錄編輯保留已停用分類、已被使用的分類刪不掉、改名舊紀錄跟著顯示、團費為系統分類（後台不能刪、欄位唯讀、缺了自動補建）、年度報表依分類名稱彙總 |
| `FinanceRecordCRUDTest` | 收支明細：保險費分類存在／出現在表單／可實際建立（#13-10）、存取控制（未登入/團員/幹部）、新增（登記者自動帶入）、amount 0/負數/缺說明被擋、編輯、刪除限管理員（幹部擋下、管理員可刪）、列表收入/支出/結餘摘要 |
| `FeeEditTest` | 團費登記（幹部代登記）：一般團員無權限、登記已繳（status=paid、設 paid_at 與收款幹部）、未繳（status=unpaid、兩者為空）、金額一律自期別快照（不受表單影響）、同 member+period 再登記更新不重複、缺團員/期別被擋；繳費方式：預設現金（收款幹部＝登記者、不留末五碼）、轉帳記末五碼且不記收款幹部（報表顯示末五碼）、末五碼選填、有填須 5 位數字、編輯時帶出既有轉帳資料、改回未繳清除轉帳資訊 |

### `apps/announcements/tests.py`（42 個）

| Class | 測試內容 |
|-------|---------|
| `AnnouncementListTest` | 未登入只見公開、團員見公開+團員限定、幹部見全部已發布、所有人看不到草稿、三區由上而下排序（幹部限定→團員限定→公開）、團員無幹部限定區、未登入只有公開區、空的區塊仍顯示標題與提示、未登入導覽列有公告入口 |
| `AnnouncementDetailTest` | 未登入可看公開詳情、團員看幹部限定回 404、幹部可看幹部限定、草稿對所有人回 404 |
| `AnnouncementManageTest` | 存取控制（未登入/團員/幹部）、管理頁顯示草稿 |
| `AnnouncementCreateTest` | 幹部新增成功（預設草稿）、空標題/空內容被擋 |
| `AnnouncementEditTest` | 幹部可編輯、無效輸入不儲存 |
| `AnnouncementPublishTest` | 發布草稿設定 published_at、取消發布清除 published_at |
| `AnnouncementDeleteTest` | 幹部可刪除、GET 請求不刪除 |
| `AnnouncementRichTextTest` | 公告格式化文字（Quill）：工具列格式（字級、粗斜底線刪除線、顏色底色、清單縮排、對齊、連結）存檔保留，格式疊加時寫在 `<u>`／`<strong>` 上的字級與顏色也保留；`<script>`／事件屬性／`javascript:`／白名單外 class 與樣式被拿掉；空白編輯器 `<p><br></p>` 視為沒填；沒跑 JS 的純文字原樣保存；詳情頁輸出格式並載入 Quill 樣式、顯示時再過濾一次；舊純文字跳脫後一行一段；編輯頁載入編輯器並帶入既有內容 |
| `LineTextTest` | 公告內容轉 LINE 純文字：一段一行、空行保留、粗體拿掉；編號／項目清單與縮排層級（全形空白，各層各自編號）；段落縮排、連結附網址；&nbsp; 與跳脫字元還原、多個空行縮成一個；舊純文字公告原樣保留 |

### `apps/notifications/tests.py`（30 個）

| Class | 測試內容 |
|-------|---------|
| `PushLineMessageTest` | credentials 齊全時發出 API 請求、TOKEN 缺少時略過、GROUP_ID 缺少時略過、API 失敗時 silent fail |
| `LineGroupRoutingTest` | 分群：只有舊 `LINE_GROUP_ID` 時團員群沿用它、幹部群為空（不退回團員群）；新設定優先；推播送到指定對象的群組、預設團員群；幹部群沒設時幹部推播跳過 |
| `AnnouncementLineRoutingTest` | 發布公告：幹部限定送幹部群、團員限定與公開送團員群 |
| `LineWebhookTest` | webhook：簽章正確時把群組 ID 寫進 log、個人 ID 不記；簽章不符 403；Verify 空事件 200；沒設 secret 回 404；只收 POST |
| `LineUsageTest` | LINE 本月用量：剩餘則數與各群組「約還能推幾次」（剩餘 ÷ 人數）、未設定的群組、10 分鐘快取；沒 token 不查、查詢失敗回 None；公告管理頁顯示用量 |
| `LinePushSwitchTest` | 自動推播總開關：預設關閉；關閉時有 token 也不推、不查用量（推播類測試以 `override_settings(LINE_PUSH_ENABLED=True)` 打開）|
| `CopyLineMessageTest` | 「複製…訊息」＋「預覽」：幹部在公告列表（每則）、公告、演出活動、排練詳情頁看得到按鈕（複製公告訊息／演出訊息／排練通知），懸停說明寫明內容與 LINE 格式，預覽小視窗只對幹部載入；演出活動的按鈕在「演出資訊」框裡（標題、轉純文字的內容、詳情網址），團員看不到；有 SITE_URL 時網址用它；開關打開時推播文字與複製的一致 |
| `FmtDtLocalTimeTest` | 訊息裡的時間轉成台灣時間（UTC 01:00 → 09:00），修正複製的排練通知差 8 小時 |

### `apps/public/tests.py`（101 個）

| Class | 測試內容 |
|-------|---------|
| `IndexDashboardLeaveResultTest` | 首頁顯示未讀的核准/拒絕請假結果、待審核不顯示為結果、看過一次後 result_seen 變 True、已讀結果不再顯示、不會看到其他團員的結果 |
| `IndexOfficerPendingReviewTest` | 首頁幹部「待我處理的事項」（#12）：有待審排練請假時顯示並連到審核頁、團員看不到也無 count、無待審時不顯示、「我的請假」只含自己而待審筆數為全團 |
| `IndexNextRehearsalTest` | 首頁「下次排練」卡片挑哪一場：排練開始時刻一過**仍留在卡片上**（不跳成下一場）、今天沒有已開始的排練時顯示未來最近一場、同一天多場取最近開始的、昨天的排練不再顯示、完全沒排練時不炸掉；卡片渲染出路徑標示與「今天的排練／進行中」 |
| `IndexPerformanceBlockTest` | 首頁「演出活動」區塊含下次排練／我的請假／下載音樂會譜三張卡片；下載卡片列近期演出並連到分譜下載頁、略過已結束與已取消、最多 3 場 |
| `PublicPagesTest` | 首頁、關於百韻、章程三頁面的 200 回應與不需登入；章程有內容時顯示、無內容時顯示佔位文字 |
| `AboutProfileSectionTest` | 關於百韻「人物介紹」排版：新增時存下姓名／學經歷／照片（放 `media/public/about/`）、公開頁顯示姓名與每行一項的學經歷與照片、人物介紹沒填姓名不存、非圖片檔不收、一般文章不需姓名也不出現人物排版、換照片與「移除照片」會刪舊檔、刪區塊刪照片；`/media/public/` 未登入可讀，其他 `/media/` 仍需登入且不能用 `public/../` 繞過 |
| `CharterEditTest` | 存取控制（未登入/一般團員/幹部）、POST 儲存章程並 redirect、二次更新不新增資料 |
| `VenueManageTest` | 存取控制（未登入/一般團員/幹部）、依名稱搜尋、依類別篩選、新增/編輯場地、新增/刪除時段、刪除限管理員、被演出活動引用（PROTECT）時即使管理員也無法刪除；頁面寫出用途說明、列出被幾場演出／排練使用（`distinct=True` 防 JOIN 相乘）、未使用標「尚未使用」、一筆都沒有與搜尋不到給不同提示 |
| `RobotsTxtTest` | robots.txt：掛在網站根目錄回純文字、未登入可讀、noindex 模式整站禁止、正常模式只擋內部路徑（公開頁不受影響）、noindex 模式每個回應帶 X-Robots-Tag、正常模式不帶 |
| `LoggingConfigTest` | `LOGGING` 設定：console handler 沒有 `require_debug_true` 過濾器（那正是 Django 預設值會讓線上站看不到錯誤的原因）、`DEBUG=False` 時未捕捉的例外連 traceback一起寫進 stderr |
| `TemplateCommentSyntaxTest` | 全掃 `templates/`，禁止多行 `{# #}`——Django 的 `{# #}` 只支援單行，中間有換行就不是註解、會整段印在頁面上（一般 view 測試抓不到：頁面照樣 200、元素也都在）|
| `TemplateTableCellFlexTest` | 全掃 `templates/`，禁止 `<td>` 直接加 `d-flex`——儲存格變成 flex 容器就不再是 table-cell，不會撐滿列高、垂直置中，框線對不齊、按鈕被擠成兩行（2026-11-10 排練時間表操作欄跑版，同時修掉團費期別、團費收繳狀況兩處）；要包一層 `<div class="d-flex">` |
| `ImportSheetCommandTest` | 團練紀錄試算表匯入（`import_sheet`）：支出項目依分類名稱對照（幹部新建的同名分類自動對上、「樂譜」別名樂譜費、停用分類歸其他並報告）、試跑不寫入、名冊只替沒帳號者建待審入團申請（Email 不分大小寫、不直接建帳號、缺 Email 列入報告）、排練預設時間與自動接續次數、「場地」「演出活動」分頁自動建立系統沒有的場地與演出（同名已存在不覆蓋、類別或日期不一致只報告、類別／類型／狀態不認得或演出場地不存在時報告不建立）、演出活動或場地找不到時報告不建立、出席矩陣寫入且核准請假同步出席為請假、尚未點名的日期欄不報錯、還沒帳號的人略過並提示、已繳團費產生收支明細收入、狀態空白的團費列不匯入、學生團費沒填實收時取試算表的應繳金額（不被期別金額蓋掉）、支出紀錄轉為收支明細支出（分類對照、描述保留項目、相同支出各建一筆、未勾選勾選框的空白列略過）、幹部先墊付另記「幹部代墊／借款」收入且已歸墊再記歸還支出（可選的「歸墊日期」欄、重跑不重複、未知項目「創團行政費」認得）、幹部借款（借入記收入、還款記支出、右側統計欄不混進資料、沒日期的列報告、重跑不重複）、離團且沒帳號者不建入團申請、名冊勾「學生」標到已有帳號、團費期別「學生團費」帶入期別、重跑不產生重複、`--operator` 必須是幹部、欄位標題被改過整份拒絕 |
| `DemoCommandTest` | demo 資料指令（`seed_demo` / `clear_demo`）：建立展示資料、重複執行不產生重複資料、`clear_demo` 完整清除且刪除順序能通過各處 PROTECT、只刪 demo 資料不動主檔與非 demo 帳號、`--dry-run` 不改動資料庫 |
| `OffsiteBackupSafetyTest` | `scripts/backup.py offsite`：本地備份資料夾不存在或為空時一份雲端都不刪、回傳失敗並寄信；正常時複製新檔、雲端只刪本地沒有且超過 30 天的舊檔（較新的保留）|

---

## 測試策略說明

### 我們測什麼

- **存取控制**：未登入導向登入頁、非幹部被擋並導回適當頁面
- **功能邏輯**：建立/更新/查詢資料庫紀錄的行為是否符合預期
- **UI 文字**：頁面有沒有出現應有的文字（或不該出現的文字）
- **Model 驗證**：`clean()` 在錯誤輸入時是否拋出 `ValidationError`
- **Context 資料**：view 傳給 template 的資料結構是否正確（統計數字、排序等）

### 我們不測什麼

- **Django 框架本身**（路由解析、ORM 查詢語法等）
- **靜態資源載入**（CSS / JS）
- **管理後台**（Django Admin 由框架負責，不另寫測試）
- **Phase 3 未實作的功能**（`meetings`）
- **難以自動化的整合層**（`notifications` 的 Admin 觸發：utils 層已測，整合層見下方「尚未覆蓋」）

---

## 新增測試的慣例

### 檔案位置

每個 app 的測試都在同一支 `tests.py` 裡：

```
apps/
├── accounts/tests.py
├── events/tests.py
├── scores/tests.py
├── assets/tests.py
├── finance/tests.py
└── public/tests.py
```

### 命名

```python
class FeatureNameTest(TestCase):
    """功能的中文說明"""

    def test_具體行為描述(self):
        """這個測試在驗證什麼（一句話）"""
```

- Class 名稱：`功能名稱 + Test` 或 `功能名稱 + TestCase`
- Method 名稱：`test_` 開頭，描述**具體的行為**，而非「test_case_1」
- docstring：說明這個測試在驗證什麼

### 結構

每個測試 class 用 `setUp` 建立共用資料，避免每個 test method 重複建資料：

```python
class MyTest(TestCase):

    def setUp(self):
        # 建立測試用的 user、venue、event 等
        self.member = User.objects.create_user(...)
        self.url = reverse('events:some_view')

    def test_something(self):
        self.client.force_login(self.member)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
```

### 常用斷言

```python
self.assertEqual(r.status_code, 200)           # 狀態碼
self.assertRedirects(r, url)                    # 導向（預設也驗證目標頁 200）
self.assertRedirects(r, url, fetch_redirect_response=False)  # 只驗導向，不跟進
self.assertContains(r, '某段文字')               # 頁面含此文字
self.assertNotContains(r, '某段文字')            # 頁面不含此文字
self.assertTrue(QuerySet.exists())              # 資料存在
self.assertFalse(QuerySet.exists())             # 資料不存在
self.assertEqual(QuerySet.count(), N)           # 資料筆數
self.assertRaises(ValidationError, fn)          # 拋出例外
obj.refresh_from_db(); self.assertEqual(...)    # 驗證資料庫更新後的值
r.context['key']                                # 直接驗證 view 傳給 template 的 context
```

### 驗證 context 資料的寫法

報表類 view 的核心邏輯通常是計算 context 裡的統計數字，直接驗證比 `assertContains` 更精準：

```python
def test_present_count_correct(self):
    RehearsalAttendance.objects.create(rehearsal=self.rehearsal, member=self.member,
                                       status='present')
    self.client.force_login(self.officer)
    r = self.client.get(self.url)
    rehearsals = r.context['rehearsals']
    self.assertEqual(rehearsals[0].stats['present'], 1)
```

### 驗證 Model clean() 的寫法

```python
def test_invalid_state_raises(self):
    score = Score(title='test', score_type=Score.ScoreType.FULL, instrument=some_inst)
    with self.assertRaises(ValidationError):
        score.clean()
```

注意：`clean()` 不會在 `Score.objects.create()` 時自動觸發，
只有透過 Django Form 或手動呼叫 `full_clean()` 才會執行。
直接呼叫 `clean()` 是最直接的單元測試方式。

---

## 尚未覆蓋的功能

下列功能目前**沒有測試**，開發時需要人工測試：

| App | 功能 | 說明 |
|-----|------|------|
| `public` | `about_manage` | 關於百韻管理列表頁（新增／編輯／刪除已由 `AboutProfileSectionTest` 覆蓋）|
| `notifications` | 「複製…訊息」實際寫入剪貼簿、懸停說明、預覽小視窗（前端 JS） | Django 測試碰不到瀏覽器 JS；2026-12-06 在 SQLite 預覽環境驗證：公告列表懸停出現說明、按「預覽」開小視窗顯示 LINE 格式、視窗裡按複製後讀系統剪貼簿內容正確（修正前備援複製在小視窗裡會複製到空字串）；2026-12-05 在 SQLite 預覽環境按下按鈕後讀系統剪貼簿，內容與預覽一致（空行、編號、全形縮排都保留），手機寬度無橫向捲動 |
| `events` | 補點名頁的樂器下拉與姓名搜尋、待儲存標示與儲存人數、離開提醒、勾選多人批次標記（前端 JS） | Django 測試碰不到瀏覽器 JS；2026-12-05 預覽環境驗證批次：全選 11 人設為出席、搜尋「豎笛」後全選只選到 3 人並設為請假、儲存後點名表顯示出席 8／請假 3；工具列移到頂端後再驗：全選→取消勾選一人（全選框顯示半選）→設為缺席只套用到 10 人、捲動時工具列固定在頂端；樂器下拉選豎笛只剩 3 人、再搜尋姓名「陳」兩條件同時套用；2026-12-06 驗證標記：載入時儲存鈕不能按、全選標記為出席只有 3 位原為請假者變黃底＋待儲存、儲存鈕顯示「儲存（3 人）」、把其中一人改回原狀態黃底消失並變「儲存（2 人）」；2026-12-04 在 SQLite 預覽環境以瀏覽器手動驗證：點名表出現「補點名」、選一人出席顯示「已改 1 人」、儲存後回點名表顯示「已更新 1 人的點名。」且該人變出席 |
| `events` | 排練點名表的狀態／樂器篩選、名單檢視排序（前端 JS） | Django 測試碰不到瀏覽器 JS；2026-11-29 在 SQLite 預覽環境以瀏覽器手動驗證：勾掉出席與未簽到只剩有請假／缺席的樂器列、篩選銅管、依狀態排序、重新整理後設定保留、手機寬度無橫向捲動 |
| `finance` | 團費收繳狀況的姓名搜尋、樂器與狀態篩選（前端 JS） | Django 測試碰不到瀏覽器 JS；2026-11-30 在 SQLite 預覽環境以瀏覽器手動驗證：搜尋「長笛」只剩長笛兩人、關掉已繳費、再選豎笛只剩豎笛未繳／待確認／無紀錄、查無結果顯示提示、重新整理後設定保留、清除篩選恢復全部、手機寬度無橫向捲動 |
| `events` | 演出樂譜資料夾設定頁「批次貼上」的名稱→族群自動配對（前端 JS） | Django 測試碰不到瀏覽器 JS；2026-10-22 以 node 對 13 個族群名稱＋「總譜」手動驗證過配對（含「上低音號」不被「低音號」搶走）；後端不信任前端、只驗收最後送出的欄位 |
| `scores` | 樂譜庫存／演出樂譜資料夾在真實瀏覽器的版面 | 無瀏覽器自動化測試；雲端環境連不到 CDN、Bootstrap 沒載入，只能看結構 |
| `accounts` | Google 登入與 Google 的實際往返（`_exchange_code` 打 token endpoint） | 測試一律 mock 掉；需在正式站設好 OAuth 用戶端後人工登入一次驗證（步驟見 DEPLOY-WINDOWS 10-b 第 5 點）|
| `announcements` | Quill 編輯器在真實瀏覽器的操作（工具列、貼上 Word、送出寫回 textarea） | 前端 JS，Django 測試碰不到；後端不信任前端，存檔與顯示都再過濾一次（`AnnouncementRichTextTest`）|
| `meetings` | 所有功能 | Phase 3，尚未實作 |
| `notifications` | Admin 觸發通知的整合測試 | 需要 mock Admin save_model，目前僅覆蓋 utils 層 |
