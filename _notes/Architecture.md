# FJCWO-Web 架構文件

> 最後更新：2026-10-22（藏譜改版：Score 改藏譜、新增 EventPartFolder、Setlist 可記未入藏曲目、PerformanceEvent 加樂譜資料夾欄位）；2026-10-04（文件整併審查：全 27 個 model 對照當前程式碼確認一致）
> 本文件記錄系統架構決策與設計規劃，供開發參考。

---

## 目錄

1. [技術決策紀錄](#一技術決策紀錄)
2. [系統清單](#二系統清單)
3. [資料庫設計（Model）](#三資料庫設計model)
4. [頁面與權限結構](#四頁面與權限結構)
5. [系統流程說明](#五系統流程說明)
6. [專案目錄結構](#六專案目錄結構)
7. [開發階段規劃](#七開發階段規劃)
8. [伺服器規劃](#八伺服器規劃)

---

## 一、技術決策紀錄

### 為什麼從 Hugo 改用 Django？

Hugo 是靜態網站生成器，無法做到真正的權限控制。
任何「隱藏」的內容只要按 F12 或直接進入網址就能看到，不適合存放財務資料或會員資訊。

本系統需要以下功能，已超出靜態網站範疇：
- 會員登入與角色區分（團員 / 幹部）
- 幹部限定頁面（財務、通訊錄）
- 多個需要狀態追蹤的借用系統
- AI 語音辨識與摘要

### 技術選型

| 項目 | 選擇 | 理由 |
|------|------|------|
| 後端框架 | Django 6.x | 內建 Auth、Admin 後台、穩定長期維護 |
| 資料庫 | PostgreSQL | 支援 django-tenants 的 Schema 隔離 |
| 前端 | Bootstrap 5 | 輕量、維護簡單、無需 JS 框架 |
| 多租戶 | django-tenants | 預留未來 SaaS 擴充空間 |
| 通知 | LINE Bot | 台灣普及率高，團員不需安裝額外 APP |
| 語音辨識 | OpenAI Whisper | 免費開源，可在自架伺服器執行 |
| AI 摘要 | Claude API | 按使用量計費，金額極低 |
| 部署 | Gunicorn（＋ WhiteNoise 供應 static）| 自架伺服器，見 DEPLOY-WINDOWS.md 與八、伺服器規劃 |

### 未來 SaaS 方向

若系統發展成熟，計畫開放給其他管樂團使用。
屆時以**子網域**區隔各樂團（如 `fjcwo.system.com`、`ntuso.system.com`），
資料透過 PostgreSQL Schema 完全隔離，互不干擾。

---

## 二、系統清單

| # | 系統名稱 | 開放對象 | 開發階段 |
|---|---------|---------|---------|
| 1 | 公開網站（關於、章程、活動）＋關於百韻內容管理 | 所有人 / 幹部 | Phase 2 ✅ |
| 2 | 會員登入 + 角色管理 | 所有人 | Phase 1 |
| 3 | 入團申請（申請 / 狀態查詢 / 幹部審核） | 所有人 / 幹部 | Phase 2 ✅ |
| 4 | 演出活動 + 排練管理 + QR 簽到 | 團員 / 幹部 | Phase 2 ✅ |
| 5 | 財務管理 | 幹部 | Phase 2 ✅ |
| 6 | 樂譜庫存管理（藏譜）＋演出樂譜資料夾 | 藏譜幹部限定；團員只看自己族群的演出分譜 | Phase 2 ✅ |
| 7 | 公用財產管理 + 借用（樂器為其中一類）| 團員 / 幹部 | Phase 2 ✅ |
| 8 | 場地主檔管理 | 幹部 | Phase 2 ✅ |
| 9 | 公告系統（列表 / 詳情 / 幹部管理 / 發布）| 所有人 / 團員 / 幹部 | Phase 2 ✅ |
| 10 | LINE Bot 群組通知（排練 / 演出 / 公告 / 演出分譜）| 幹部操作時自動推播 | Phase 2 ✅ |
| 11 | 會議紀錄 + AI 語音辨識摘要 | 幹部 | Phase 3 |
| 12 | 演出介紹手冊自動生成 | 幹部 | Phase 3 |

---

## 三、資料庫設計（Model）

### 樂器族群（InstrumentFamily）

樂器的上層分類，將同族群樂器（如各類豎笛）歸在一起，供上傳分譜的 UI 分組顯示。

| 欄位 | 說明 |
|------|------|
| name | 族群名稱（如：豎笛、薩克斯風）|
| category | 分類（木管 / 銅管 / 打擊 / 其他）|

### 樂器主檔（InstrumentType）

獨立主檔，供 User、Score、PartAssignment 選取，避免自由輸入造成不一致。

| 欄位 | 說明 |
|------|------|
| name | 樂器名稱（如：長笛、Bb 豎笛、小號）|
| family | 所屬族群（關聯 InstrumentFamily）|

### 聲部主檔（SectionType）

| 欄位 | 說明 |
|------|------|
| name | 聲部名稱（如：第一部、第二部、第三部）|

### 使用者（User）

自訂 User Model，**必須在建立專案初期完成**，之後難以更改。

| 欄位 | 說明 |
|------|------|
| username | 帳號 |
| password | 密碼 |
| name | 真實姓名 |
| email | Email（可空；槍手 `role=guest` 常無 email，存 NULL）|
| role | 角色：`member`（團員）/ `officer`（幹部）/ `admin`（管理員）/ `guest`（槍手，純名冊、不可登入）|
| instrument | 樂器族群（關聯 InstrumentFamily，團員層級識別用）**選填**|
| section | 聲部（關聯 SectionType）**選填**|
| grad_year | 畢業年份 **選填**|
| phone | 手機（幹部限定可查）|
| birth_date | 出生年月日 🔒 **敏感個資，DB 存密文**|
| address | 住址 🔒 **敏感個資，DB 存密文**|
| national_id | 身分證字號／居留證號 🔒 **敏感個資，DB 存密文**，用途為每年政府名單申報；接受身分證（1 字母+9 數字）與居留證（2 字母+8 數字）；列表／報表只顯示 `masked_national_id`（末四碼）|
| alumni_info | 入學年／科系（入團申請表單原文照存，不自動拆成 grad_year）|
| line_id | LINE ID（使用者自己填的帳號，**與下面的 line_user_id 是兩回事**）|
| from_band | 來自樂團（僅槍手 `role=guest` 適用）|
| line_user_id | LINE 帳號 ID（LINE Bot 取得的內部 id，用於推播；非使用者自填）|
| is_student | 是否為學生（預設否）；勾選後團費取期別的學生團費。與 role 分開，學生也可以是幹部（2026-11-01）|
| must_change_password | 是否需強制設定新密碼（幹部代建帳號的臨時密碼登入後會被要求）|
| google_sub | Google 帳號 ID（OIDC `sub`，可空、unique）；第一次用 Google 登入時以已驗證 email 比對後寫入，或本人在個人資料頁手動綁定；清空即解除（2026-11-10，見 DESIGN「Google 帳號登入」）|
| is_active | Django 內建欄位，借用來標記「是否在團」：`False` 代表已退團（軟刪除，保留所有歷史紀錄）|

> 🔒 三個敏感欄位在 **model 層一律可空**（既有帳號沒有這些資料，設 `null=False` 會讓 migrate
> 卡在既有資料上），**必填由表單層把關**；可見範圍為「幹部可見、預設遮蔽」。
> 完整決策見 DESIGN 附錄五 #13-1「敏感個資的三個決定」。
> 三者在資料庫裡都是 **Fernet 密文**（#13-1 決定二），加解密只發生在 DB 邊界；
> 金鑰來自環境變數 `DJANGO_FIELD_ENCRYPTION_KEY`，換掉會讓既有密文解不開。詳見 DESIGN §4.2。

### 組織章程（CharterContent）

單一可編輯文件，只有一筆資料，幹部透過前端表單更新章程內容。

| 欄位 | 說明 |
|------|------|
| content | 章程內容（保留換行）|
| updated_at | 最後更新時間（auto_now）|

### 關於百韻區塊（AboutSection）

幹部可新增多個文字區塊，依順序顯示在「關於百韻」公開頁面，支援草稿（隱藏）模式；區塊可選「人物介紹」排版介紹指揮等人（DESIGN §4.20）。

| 欄位 | 說明 |
|------|------|
| title | 區塊標題（如：樂團簡介、歷史沿革）|
| content | 正文（保留換行）|
| order | 顯示順序（數字越小越前面）|
| is_visible | 是否公開顯示（False 為草稿，不出現在公開頁面）|
| layout | 排版：`text` 一般文章／`profile` 人物介紹（照片＋姓名＋學經歷，介紹文放下方）|
| person_name | 人物姓名（`layout=profile` 時必填）|
| person_title | 稱謂（如「老師」，顯示在姓名旁）|
| photo | 人物照片（ImageField，存 `media/public/about/`，不需登入即可讀取）|
| credentials | 學經歷（一行一項）|

### 場地主檔（Venue）

獨立管理，建立活動時從清單選取，不需每次重新輸入。

| 欄位 | 說明 |
|------|------|
| name | 場地名稱 |
| type | 場地類別：演出 / 排練 |
| address | 地址 |
| capacity | 容納人數 |
| phone | 場地電話 |
| google_map_url | Google Maps 網址（方便團員導航）|
| contact_person | 場地方聯絡人姓名 |
| contact_phone | 場地方聯絡人電話 |
| transportation | 交通方式（捷運、公車等大眾運輸資訊）|
| motorcycle_parking | 機車可否停放（是 / 否 / 有限制）|
| car_parking | 汽車可否停放（是 / 否 / 有限制）|
| notes | 備註（其他注意事項）|

### 場地時段（VenueTimeSlot）

一個場地可有多個時段，各時段有獨立費用。排練或演出建立時從中選取。

| 欄位 | 說明 |
|------|------|
| venue | 所屬場地（關聯 Venue）|
| is_sun / is_mon / is_tue / is_wed / is_thu / is_fri / is_sat | 適用星期（各自為 Boolean，可多選）|
| start_time | 開始時間 |
| end_time | 結束時間 |
| fee | 該時段費用 |

### 演出活動（PerformanceEvent）

| 欄位 | 說明 |
|------|------|
| name | 活動名稱 |
| type | 類型：音樂會 / 比賽 / 錄音 / 聯演 |
| performance_date | 演出日期時間（出席意願表態截止＝當天 23:59，見 DESIGN §4.6）|
| performance_venue | 演出場地（關聯 Venue）|
| status | 籌備中 / 確認 / 已結束 / 已取消 |

### 排練（Rehearsal）

每場活動有多次排練，各自有獨立日期與場地。
＊ 標示為必填，其餘可空白（幹部太忙時允許未填）。

| 欄位 | 必填 | 說明 |
|------|------|------|
| event | ✓ | 所屬演出活動（關聯 PerformanceEvent）|
| sequence | ✓ | 排練次數（第幾次排練，可自動依日期順序計算）|
| date | ✓ | 排練日期時間（**請假截止＝當天 23:59**，由日期部分推算；見 DESIGN §4.6）|
| venue | ✓ | 排練場地（關聯 Venue）|
| time_slot | | 使用時段（關聯 VenueTimeSlot，選填）|
| summary_progress | | 今日進度（排了哪些曲目、哪些段落）|
| summary_improve | | 待改進事項 |
| summary_next | | 下次排練重點 |
| summary_notes | | 給團員的備註 |
| summary_by | | 填寫者（關聯 User）|

### 排練 QR Code Token（RehearsalQRToken）

每場排練產生一個專屬 Token，用於 QR Code 簽到，可控制有效期限與啟用狀態。

| 欄位 | 說明 |
|------|------|
| rehearsal | 哪場排練（關聯 Rehearsal）|
| token | 隨機 UUID |
| created_at | 建立時間 |
| expires_at | 到期時間 |
| is_active | 是否啟用（幹部可手動停用）|

### 排練出席紀錄（RehearsalAttendance）

追蹤每次排練的出席狀況，透過 QR Code 簽到。

| 欄位 | 說明 |
|------|------|
| rehearsal | 哪場排練（關聯 Rehearsal）|
| member | 哪位團員（關聯 User）|
| status | 出席 / 請假 / 缺席 |
| checked_in_at | QR Code 掃描時間（出席才有值）|

### 演出出席確認（PerformanceAttendance）

確認正式演出當天每位上場者是否就位，與排練出席性質不同，獨立記錄。

| 欄位 | 說明 |
|------|------|
| event | 哪場演出（關聯 PerformanceEvent）|
| member | 哪位團員（關聯 User）|
| intent | **事前**出席意願：待確認 / 確認參加 / 不參加（預設待確認；沒有紀錄也視為待確認）|
| intent_at | 表態時間 |
| decline_reason | 無法參加的原因（僅 intent=不參加 時有值）|
| attended | **事後**是否到場（演出當天登記；與 intent 獨立，才追得到「說要來但沒到」）|
| checked_in_at | 確認到場時間 |
| notes | 備註（如：臨時請假原因）|

### 演出活動的樂譜資料夾欄位（PerformanceEvent，2026-10 新增）

| 欄位 | 說明 |
|------|------|
| archive_folder_url | 典藏資料夾：帳號 1「根目錄/音樂會專用/<年月日音樂會名稱>」（選填，幹部限定）|
| conductor_folder_url | 總譜資料夾：帳號 2「…/<年月日音樂會名稱>/總譜」（A，選填，幹部限定）|

> `PerformanceEvent.tag` = 本地日期 YYYYMMDD＋名稱（例如 20270124輔韻之聲），用於藏譜演出標籤與 Drive 資料夾命名。

### 演出曲目（Setlist）

| 欄位 | 說明 |
|------|------|
| event | 所屬演出活動（關聯 PerformanceEvent）|
| score | 哪首曲子（關聯 Score 藏譜，PROTECT；特例未入藏時為空）|
| unarchived_title | 未入藏曲名（score 為空時必填）|
| unarchived_reason | 未入藏原因（score 為空時必填，例如借譜演出）|
| order | 演出順序 |

> score 與 unarchived_title 二擇一（`Setlist.clean()`）。藏譜上的演出標籤／次數由這張表算。

### 演出族群分譜資料夾（EventPartFolder）

演出分譜（C）放在帳號 2 的 `<年月日音樂會名稱>/<族群>/<樂器>`，系統記到族群這層。

| 欄位 | 說明 |
|------|------|
| event | 哪場演出（關聯 PerformanceEvent，CASCADE）|
| family | 樂器族群（關聯 InstrumentFamily，PROTECT）|
| drive_url | 族群資料夾連結（只收 Google；存檔前拿掉 /u/數字/）|

> unique_together：(event, family)。團員只看到自己族群（User.instrument）那一筆。

### 分譜分配（PartAssignment）

記錄每位成員在特定曲目中負責的樂器與聲部。
（一位團員可能在不同曲目擔任不同樂器或聲部，因此獨立記錄）

| 欄位 | 說明 |
|------|------|
| setlist | 哪場演出的哪首曲（關聯 Setlist）|
| member | 團員（關聯 User，必填；含 `role=guest` 的槍手）|
| instrument | 該曲目負責的樂器（關聯 InstrumentType）|
| section | 該曲目負責的聲部（關聯 SectionType）|

> 2026-10 藏譜改版移除 `score_part`（原本指向舊的分譜紀錄，改版後分譜不再逐份建檔）。

### 收支分類（FinanceCategory）

幹部／管理員在 Django 後台自行增減（2026-11 由寫死的選項改為資料表）。

| 欄位 | 說明 |
|------|------|
| code | 代碼（唯一、不會變；內建分類沿用舊值如 `venue`、`membership`，自訂分類自動產生）。紀錄以它指向分類 |
| name | 名稱（唯一，可改名，舊紀錄跟著顯示新名） |
| kind | 適用：僅收入 / 僅支出 / 收入與支出皆可（新增收支時依類型過濾） |
| sort_order | 排序（小的在前） |
| is_active | 啟用；停用＝新增時不再列出，舊紀錄不受影響 |
| is_system | 系統分類（「團費」）：確認繳費時系統自動寫入，不能改名、停用、刪除 |

預設 10 項：場地費、師資費、樂器購置費、樂器保養費、樂譜費、保險費、團費（僅收入）、贊助／捐款（僅收入）、幹部代墊／借款、其他。
已有紀錄使用的分類刪不掉（PROTECT），只能停用。

### 財務紀錄（FinanceRecord）

| 欄位 | 說明 |
|------|------|
| type | 收入 / 支出 |
| category | 收支分類（FK → FinanceCategory.code，PROTECT；資料庫欄名仍是 `category`） |
| amount | 金額 |
| date | 日期 |
| description | 說明 |
| attachment | 收據掃描檔 |
| related_event | 關聯演出活動（選填）|
| created_by | 登記者（關聯 User）|

### 藏譜（Score）

一首曲子（的一個版本）一筆。檔案在帳號 1 的 Google Drive「根目錄/藏譜/<樂曲名>」（總譜 A＋未切割譜 B），
系統只記連結（2026-10 改版，設計見 DESIGN §4.8）。

| 欄位 | 說明 |
|------|------|
| title | 曲名（必填）|
| composer | 作曲家 |
| arranger | 編曲者 |
| version_note | 版本說明（同曲名多版本時區分，例如縮編版）|
| copyright_status | 公版 / 有版權 / 已授權（選填）|
| source | 來源：購買 / 與他團交換 / 捐贈 |
| publisher | 出版商 |
| difficulty | 難度：初級 / 中級 / 高級（選填）|
| drive_url | 藏譜資料夾連結（**必填**；只收 https 的 drive.google.com／docs.google.com）|
| parts_url | 分譜資料夾連結（選填；演出後歸檔的切割分譜 C，有值＝已切割）|

> 已移除：score_type、instrument、custom_instrument_name、full_score、parent_score、physical_quantity。
> 同曲名不同版本各建一筆；顯示為「曲名（編曲者 編、版本說明）」。

### 譜的對外交換（ScoreExchange）

一筆紀錄代表一次完整的交換事件，可包含多首曲目，明細另存於 ScoreExchangeItem。

| 欄位 | 說明 |
|------|------|
| other_band | 對方樂團名稱 |
| contact_person | 對方聯絡人姓名 |
| contact_phone | 對方聯絡人電話 |
| exchange_date | 交換日期 |
| notes | 備註 |

### 交換明細（ScoreExchangeItem）

每筆代表這次交換中的一首曲目，區分給出或收入。

| 欄位 | 說明 |
|------|------|
| exchange | 所屬交換事件（關聯 ScoreExchange）|
| direction | 給出（我們給對方）/ 收入（對方給我們）|
| score | 哪首譜（關聯 Score）|

### 公用財產（BandProperty）

所有可借用的公用財產統一在此管理，樂器是其中一種類型。

| 欄位 | 說明 |
|------|------|
| name | 財產名稱 |
| category | 類別：樂器 / 譜架 / 音響設備 / 制服 / 其他 |
| purchase_date | 購入日期 |
| purchase_cost | 購入費用（金額，財務紀錄另存於 FinanceRecord）|
| condition | 良好 / 需保養 / 送修中 |
| storage_location | 保管位置 |
| contact_person | 負責管理的幹部（關聯 User）|
| notes | 備註 |

### 公用財產借用紀錄（AssetBorrow）

統一管理所有公用財產的借用，不限樂器。

| 欄位 | 說明 |
|------|------|
| asset | 哪件財產（關聯 BandProperty）|
| borrower | 借用者（關聯 User）|
| borrowed_at | 借出日期 |
| due_date | 預計歸還日期 |
| returned_at | 實際歸還日期（空白 = 尚未歸還）|
| notes | 備註 |

### 樂器保養紀錄（InstrumentMaintenance）

樂器專屬，記錄保養與維修歷程。（其他財產若有保養需求可用 notes 欄位記錄）

| 欄位 | 說明 |
|------|------|
| asset | 哪件樂器（關聯 BandProperty，限樂器類別）|
| date | 保養日期 |
| description | 保養內容 |
| cost | 費用（關聯 FinanceRecord）|
| performed_by | 負責人（關聯 User）|

### 團費期別（FeePeriod）

團費的期別主檔（附錄五 §9 S1）。幹部/管理員建立某一期，金額全團固定（學生可另訂學生團費）、繳費時段不定可調。
建立後每位在團團員對這期天然就是「應繳未繳」（報表以團員 × 期別 join 導出，不預建列）。

| 欄位 | 說明 |
|------|------|
| year | 年份 |
| term | 期：上期 / 下期 |
| amount | 該期一般團費（團員不可改）|
| student_amount | 學生團費（選填；留空＝學生也繳一般金額）。應繳金額一律經 `amount_for(member)` 取得（2026-11-01）|
| start_date / end_date | 繳費起訖日（選填，時段不定可調）|
| created_by | 建立者（關聯 User，SET_NULL）|

### 團費收繳紀錄（MembershipFee）

逐筆追蹤每位團員每期的繳費狀況，幹部可透過報表查看未繳名單。

| 欄位 | 說明 |
|------|------|
| member | 哪位團員（關聯 User）|
| period | 期別（關聯 FeePeriod，PROTECT）|
| amount | 金額（繳費當下自期別金額快照，之後改期別金額不竄改此筆）|
| status | 應繳未繳 / 待確認 / 已繳 / 作廢（無列亦視為應繳未繳）|
| payment_method | 繳費方式：現金 / 轉帳 |
| account_last5 | 匯款帳號末五碼（轉帳繳費時填，供財務對帳）|
| paid_at | 繳費日期（status=已繳時的實際收款日）|
| collected_by | 收款幹部（現金：團員申報時選的收款對象；轉帳為空）|
| finance_record | 對應收入紀錄（關聯 FinanceRecord，SET_NULL；確認繳費時自動產生、作廢/退回/硬刪時連動移除）|
| result_seen | 團員是否已在首頁看過確認/作廢結果（同 LeaveRequest 機制）|

> 團員自助申報（現金選收款幹部／轉帳填末五碼）→ 幹部確認（→已繳、自動入帳）/作廢，流程比照請假審核，詳見 DESIGN 附錄五 §9。
> 幹部代登記（`fee_edit`）同樣可選現金（收款幹部＝登記者）或轉帳（末五碼選填）。

### 轉帳收款設定（PaymentConfig）

單一列（pk=1）的收款設定，幹部設定樂團帳戶 QR Code 與結構化帳號欄位，供團員在申報頁選「轉帳」時掃碼或一鍵複製繳費。

| 欄位 | 說明 |
|------|------|
| qrcode | 收款 QR Code 圖檔（FileField，免 Pillow）|
| bank_code | 銀行代號（如 004）；幹部端有前綴 autocomplete、團員頁可一鍵複製 |
| bank_name | 銀行名稱（幹部端選代號自動帶入，可手改）|
| account_name | 戶名（供團員匯款前確認收款單位）|
| account_number | 帳號；`save()` 存檔去除 dash 與空白存純數字，團員頁可一鍵複製 |
| updated_at | 更新時間（auto_now）|

### 入團申請（Registration）

新校友填寫申請表，幹部審核後建立正式 User 帳號。

| 欄位 | 說明 |
|------|------|
| name | 姓名 |
| instrument | 樂器族群（關聯 **InstrumentFamily**，與 User.instrument 同一層）**選填**|
| section | 聲部（關聯 SectionType）**選填**|
| grad_year | 畢業年份（西元）**選填**——入團表單填的是民國入學年，改存 alumni_info，此欄留空 |
| phone | 手機 |
| email | Email |
| birth_date | 出生年月日 🔒 DB 存密文 |
| address | 住址 🔒 DB 存密文 |
| national_id | 身分證字號／居留證號 🔒 DB 存密文 |
| alumni_info | 入學年／科系（原文照存）|
| line_id | LINE ID（使用者自填）|
| status | 待審核 / 已核准 / 已拒絕 |
| reviewed_by | 審核幹部（關聯 User）|
| reviewed_at | 審核時間 |

> 欄位與 `User` 對齊，核准時整批帶進新帳號（`_create_member_with_temp_password()`）。
> 必填規則同上：model 可空、表單層把關。

### 請假申請（LeaveRequest）

團員事先提出請假，幹部審核，核准後出席紀錄自動標記為「請假」。

| 欄位 | 說明 |
|------|------|
| member | 申請者（關聯 User）|
| rehearsal | 哪場排練（關聯 Rehearsal）|
| reason | 請假原因 |
| status | 待審核 / 核准 / 拒絕 |
| created_at | 申請時間（自動填入）|
| reviewed_by | 審核幹部（關聯 User）|
| reviewed_at | 審核時間 |
| result_seen | 團員是否已在首頁看過審核結果（核准/拒絕時設 False，首頁顯示過一次後設回 True）|

### 團練後加練調查（ExtraPractice）

每場排練最多一筆（一對一）：幹部設定週日團練後加練的時段與場地費，團員回覆要不要參加，費用由參加的人均攤（系統不收費）。

| 欄位 | 說明 |
|------|------|
| rehearsal | 哪場排練（一對一，關聯 Rehearsal）|
| start_time / end_time | 加練時段 |
| room_fee | 場地總費用（元），參加的人均攤；0＝免費 |
| note | 說明（選填）|
| deadline | 回覆截止 |
| created_by | 設定者（關聯 User）|
| updated_at | 更新時間 |

### 加練回覆（ExtraPracticeResponse）

| 欄位 | 說明 |
|------|------|
| practice | 哪場加練調查（關聯 ExtraPractice）|
| member | 團員（關聯 User）；與 practice 組合唯一 |
| joining | 要參加 |
| note | 備註（選填）|
| updated_at | 回覆時間 |

### 客座團員（槍手）

2026-08-03 起，槍手不再是獨立的 `GuestMember` model，而是併入 `User`
（`role=guest`、`set_unusable_password` 不可登入、`from_band` 記來自樂團）。
跨場參與、轉正為正式團員的設計理由見 [DESIGN.md](DESIGN.md) 附錄五 §5；
管理入口為幹部限定的「客座團員」頁。

### 公告（Announcement）

| 欄位 | 說明 |
|------|------|
| title | 標題 |
| content | 內容（Quill 編輯器產生的 HTML，存檔與顯示都經白名單過濾；舊公告為純文字，見 DESIGN §4.10）|
| visibility | public / member_only / officer_only |
| event_date | 活動日期（選填）|
| created_by | 發布者（關聯 User）|
| published_at | 發布時間（草稿時為空）|

### 會議紀錄（MeetingRecord）

> ⚠️ **Phase 3，尚未實作**——以下為設計草案，`meetings` app 目前無此 model。實作時以此為藍本。

| 欄位 | 說明 |
|------|------|
| title | 會議名稱 |
| date | 會議日期 |
| attendees | 出席者（關聯多位 User）|
| audio_file | 原始錄音檔 |
| transcript | 完整逐字稿（Whisper 產生）|
| summary | AI 摘要與決議事項（Claude API 產生）|
| status | 草稿（待審）/ 已發布 |

---

## 四、頁面與權限結構

```
未登入（所有人）
├── 首頁
├── robots.txt（測試站整站禁收錄、正式站只擋內部路徑；見 DESIGN §4.1）
├── 關於百韻
├── 組織章程
├── 公告列表（公開類型）
├── 公告詳情（公開類型）
├── 入團申請
├── 入團申請狀態查詢（用 Email 查）
├── 登入（帳號密碼；同一帳號連續失敗 5 次鎖 15 分鐘，/admin/ 同樣適用；設定 GOOGLE_OAUTH_* 後多一顆「使用 Google 帳號登入」，只登入既有帳號、槍手不可）
└── 忘記密碼（輸入 Email 寄重設連結，24 小時內有效、一次性；同一 Email 一小時最多 3 封；不透露 Email 是否存在）

登入後（一般團員）
├── 個人資料編輯（含綁定／解除 Google 帳號，POST）
├── 公告列表（公開 + 團員限定）
├── 公告詳情
├── 演出活動列表 / 詳情
├── 導覽列「團練」下拉：簽到（導向目前 QR 有效的排練簽到頁；沒開簽到時導到「我的出席」）／我的出席（請假）／團練日誌／我的團費
├── 我的出席（2026-12-05 合併我的簽到記錄＋我的請假：近期排練可申請／撤銷請假；過去排練逐場出席／請假／缺席，附請假原因與審核結果，分頁；附統計。舊網址 /events/checkin/mine/、/events/leave/mine/ 轉過來。入口：導覽列「團練」、首頁請假卡片與審核結果通知、排練詳情、請假表單、沒開簽到時的簽到入口）
├── 團練日誌（已開始排練的清單，新到舊、分頁，連到各場排練摘要）
├── 排練詳情（含排練摘要；QR 有效時有「我要簽到」；有設定時顯示「團練後加練」卡片可回覆要／不要）
├── 團練後加練設定（幹部；時段、場地總費用、說明、截止，帶入上一場設定；可取消）
├── 請假申請（針對特定排練）
├── 演出出席意願表態（確認參加／不參加，於演出詳情頁；不需審核）
├── 我的團費（各期繳費狀態；應繳未繳可自助申報現金/轉帳掃碼、待確認可撤回）
├── 演出分譜下載（進入某場演出 →「下載<族群>分譜」，只連到自己族群的 Drive 資料夾；看不到總譜與其他族群）
└── 公用樂器借用申請 ※ 規劃中

幹部專區
├── 組織章程編輯（編輯章程全文）
├── 關於百韻內容管理（新增／編輯／刪除區塊、順序調整、草稿隱藏）
├── 財務管理（下拉：收支明細 CRUD、團費收繳、團費期別；收支刪除限管理員，重複的團費收入幹部可按「刪除重複」）
│   ├── 團費期別管理（FeePeriod CRUD：年份+期、固定團費與學生團費、繳費時段；刪除限管理員，已有繳費紀錄時擋下）
│   ├── 團費收繳狀況（依期別列每位團員繳費狀態；每列登記/編輯，金額由期別固定金額帶入；管理員可硬刪單筆）
│   ├── 團費確認（幹部確認團員申報的繳費→已繳並自動入帳、或作廢→登記錯；轉帳列顯示末五碼供對帳；近期紀錄管理員可硬刪）
│   └── 轉帳收款設定（幹部上傳樂團帳戶 QR Code 與帳號文字，供團員掃碼轉帳）
├── 演出活動管理（建立／編輯演出活動、新增／編輯排練、演出曲目分配）
│   └── 管理員限定：刪除演出活動（/events 列表頁與活動詳情頁皆可操作，含二次確認）
├── QR Code 簽到管理
├── 場地主檔管理（查詢／篩選、新增／編輯、含 VenueTimeSlot 多時段管理；列表標出各場地被幾場演出／排練使用；刪除限管理員，已被演出/排練引用時擋下）
├── 團員通訊錄（按樂器分組，電話幹部限定，可查詢／篩選在團或已退團；幹部可新增團員、編輯資料、退團／恢復、重設臨時密碼並重寄（一般幹部限團員，管理員另可重設幹部）、無關聯紀錄時可真正刪除；管理員可強制刪除已有關聯紀錄的帳號；查詢一律排除槍手）
├── 客座團員管理（槍手 CRUD ＋ 轉正為正式團員；`role=guest`、不可登入、不列入通訊錄）
├── 入團申請審核（查詢／篩選、核准／拒絕、重新開放審核、批次核准、批次匯入、新增／編輯申請紀錄；
│   核准時同步建立正式 User 帳號；刪除申請紀錄限管理員，含已核准者，但不會刪掉對應帳號）
├── 排練請假審核（近期審核紀錄可刪除，限管理員）
├── 演出出席意願統計（依聲部分組，含未表態的「待確認」名單）
├── 入團申請批次匯入（Google 表單 CSV → Registration；錯誤列逐筆報告、以 Email 冪等）
├── 入團申請批次核准（勾選多筆一次建帳號並寄臨時密碼信）
├── 樂譜庫存（藏譜，幹部限定；導覽列幹部區）：列表（搜尋、依演出／是否切割篩選、依演出次數排序、
│   演出標籤與次數、待辦卡片「已演出但尚未歸檔分譜」「未入藏的演出曲目」）、詳情、新增／編輯；刪除限管理員
├── 演出曲目管理：從藏譜加入、或加入未入藏特例曲目（曲名＋原因）、移除
├── 演出樂譜資料夾：檢視（總譜 A、典藏、所有族群 C）／設定連結（依類別分組、批次貼上）
├── 公用財產管理（Model + Admin）※ 尚無前端頁面
├── 公告管理（列表含草稿、新增、編輯、刪除、發布切換；推播開關打開時上方顯示 LINE 本月用量與各群組約還能推幾次）
├── 複製 LINE 訊息（幹部；公告、演出活動、排練詳情頁，附預覽）
├── 報表
│   ├── 當年度收支（按收款日年份彙總收入/支出/結餘與分類明細，支援列印；團費於確認繳費時自動計入）
│   ├── 出席統計（按演出活動、可切換活動，支援列印；2026-12-05 併入請假統計：各場另列請假待審數、每人列請假申請的核准／待審／拒絕次數；入口：導覽列「報表」與「審核」下拉（/events/attendance/ 轉最近一場）、請假審核頁、演出活動頁、點名表頁；舊網址 /events/leave/stats/ 轉過來）
│   ├── 排練點名表（單場排練依樂器列出出席／請假／請假待審核／缺席／未簽到，可依狀態與樂器篩選、切換名單檢視排序；幹部首頁下方也顯示當場，首頁與點名表頁都可用排練下拉切換回看其他週；團員首頁與排練詳情改看「誰會來」：只列會來的人，請假／缺席只給人數）
│   ├── 補點名（幹部／管理員；已開始的排練直接設定每人出席／請假／缺席，可勾選多人一次設定，異動記 log；入口在點名表與演出活動的排練時間表）
│   ├── 公用財產借用現況（逾期標記，支援列印）
│   ├── 團費收繳狀況（按期別篩選，可搜尋姓名、依樂器與繳費狀態篩選，支援列印）
│   └── 團員通訊錄名冊（按樂器族群分組，支援列印）
└── 會議紀錄管理（上傳錄音、審核 AI 摘要）※ Phase 3
```

> **「※ 規劃中」** 表示 Model 已建立、路由尚未實作前端頁面；
> **「※ 尚無前端頁面」** 表示目前操作入口為 Django Admin。

---

## 五、系統流程說明

### 演出通知流程

```
幹部建立演出活動 + 排練時間表
        ↓
設定演出曲目（從藏譜選取；特例可記未入藏曲目）
        ↓
譜務在 Drive 建好場次資料夾（總譜／各族群），幹部貼「樂譜資料夾」連結 → 團員從「我的分譜」下載自己族群
        ↓
系統根據「樂器 + 分部」自動產生分譜分配名單
        ↓
LINE Bot 發通知給每位團員（含分部資訊）
        ↓
團員回覆確認出席 or 請假
        ↓
幹部查看出席總覽，處理異動補位
        ↓
每次排練：幹部顯示 QR Code → 團員掃碼簽到
        ↓
音樂會結束，活動標記為已結束
        ↓
譜務把各曲分譜（C）歸檔回「藏譜/<樂曲名>/分譜」，藏譜填上分譜資料夾連結（樂譜庫存有待辦提醒）
```

### QR 簽到流程

```
幹部在排練前產生當天專屬 QR Code
        ↓
貼在排練室門口或用手機螢幕顯示
        ↓
團員用手機鏡頭掃描（不需安裝 APP）
        ↓
自動開啟網頁，點「簽到」完成
        ↓
幹部後台即時看到出席狀況
```

### 請假申請流程

```
團員進入排練詳情頁，或直接從演出活動詳情頁的排練列表 → 點「請假」
        ↓
leave_request_create（GET）：顯示申請表單
系統先查有無既有申請，有則在頁面提示
        ↓
團員填寫請假原因，送出 POST
（排練已結束 / 已有申請 / 原因為空 → 擋回並提示）
        ↓
建立 LeaveRequest（status=pending）
        ↓
幹部進入 leave_review_list：分「待審核」與「已審核」兩區
        ↓
幹部按「核准」或「拒絕」
  → 先確認申請狀態仍為 pending，否則擋回（防止重複操作）
        ↓
按「核准」
  → LeaveRequest.status = approved
  → 記錄 reviewed_by / reviewed_at
  → get_or_create RehearsalAttendance，設 status = leave
        ↓
按「拒絕」
  → LeaveRequest.status = rejected
  → 記錄 reviewed_by / reviewed_at
  → 出席紀錄不異動
```

### 會議記錄 AI 流程

```
幹部上傳會議錄音檔（MP3 / M4A）
        ↓
OpenAI Whisper 語音轉逐字稿
        ↓
Claude API 產生摘要與重點決議
        ↓
幹部人工審核後發布
```

---

## 六、專案目錄結構

```
FJCWO-Web/
├── config/                 # Django 設定檔
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
├── apps/
│   ├── accounts/           # 登入、會員、角色
│   ├── events/             # 演出活動、排練、出席、QR 簽到
│   ├── scores/             # 樂譜庫存、對外交換
│   ├── assets/             # 公用財產、借用、樂器保養
│   ├── finance/            # 財務管理
│   ├── notifications/      # LINE 通知：訊息文字（messages.py）、「複製 LINE 訊息」按鈕（templatetags/line_tags.py）、自動推播（預設關閉）、取群組 ID 的 webhook
│   ├── meetings/           # 會議紀錄、AI 摘要
│   ├── announcements/      # 公告
│   └── public/             # 公開頁面、場地主檔
│       └── management/commands/   # test_report、seed_demo、clear_demo、import_sheet、sync_fee_income
├── templates/              # HTML 模板
│   ├── base.html
│   ├── accounts/
│   ├── assets/
│   ├── events/
│   ├── finance/
│   ├── public/
│   ├── registration/
│   └── scores/
├── static/
│   ├── images/             # favicon、logo 等靜態圖檔
│   └── js/copy-text.js     # 複製按鈕（data-copy-target），base.html 載入
├── fixtures/               # 初始資料（loaddata 用）
│   ├── venues.json         # 場地 + 場地時段
│   ├── instruments.json    # 樂器族群（13）+ 樂器（28，含吉他族群與「其他（手填）」）
│   └── sections.json       # 聲部（第一部〜第四部、Solo）——團員／入團申請用；樂譜已不使用聲部
├── scripts/                # Windows 正式站維運（見 DEPLOY-WINDOWS.md）
│   ├── backup.py           # 加密備份（資料庫＋media）、異地鏡像、驗證、解密
│   ├── setup-remote.ps1    # 遠端維運一次性設定：SSH（只限 Tailscale）＋授權帳號只能重啟網站服務
│   ├── set-backup-dest.ps1 # 一次性：本地備份資料夾改路徑（兩個備份排程一起改，舊備份複製過去）
│   └── update.ps1          # 一鍵更新：備份 → pull → pip → migrate → collectstatic → 重啟服務
├── _notes/                 # 開發文件（不進 production）
│   ├── Architecture.md
│   ├── BACKLOG.md
│   ├── DEMO.md
│   ├── DEPLOY-WINDOWS.md
│   ├── DESIGN.md
│   ├── GUIDE.md
│   ├── OVERVIEW.md
│   ├── SERVERS.md
│   ├── SETUP.md
│   ├── TESTING.md
│   └── WORKFLOW.md
├── .env                    # 環境變數（不進 git）
├── .env.example            # 環境變數範本
├── requirements.txt
└── manage.py
```

---

## 七、開發階段規劃

### Phase 1 — 基礎建設
- [x] 建立 Django 專案 + PostgreSQL 連線
- [x] 建立自訂 User Model（含角色、樂器、分部欄位）
- [x] 登入 / 登出 / 權限控制機制
- [x] 把現有 Hugo 公開頁面搬進 Django templates

### Phase 2 — 核心功能
- [x] 場地主檔管理（Model + Admin + views + templates + VenueTimeSlot 多時段管理，刪除限管理員）
- [x] 演出活動 + 排練管理（Model + Admin + views + templates；含前端建立／編輯／標記取消，管理員可刪除）
- [x] QR Code 簽到系統（Model + Admin + views + templates）
- [x] 曲目分配（Model + Admin）
- [x] 財務管理（收支明細 CRUD、團費登記前端；amount 正數驗證）
- [x] 樂譜庫存管理（Model + Admin + views + templates）
- [x] 公用財產管理 + 借用系統（Model + Admin）
- [x] 團員通訊錄（按樂器分組，電話/Email 幹部限定）
- [x] 請假申請頁面（申請、我的紀錄、幹部審核）
- [x] 入團申請（申請 / 狀態查詢 / 幹部審核）
- [x] 報表功能（出席統計〔含請假〕 / 財產借用現況 / 團費收繳 / 團員通訊錄名冊，幹部限定）
- [x] 公告系統（列表 / 詳情 / 幹部管理 / 新增 / 編輯 / 刪除 / 發布，三層可見性控制）
- [x] LINE Bot 群組通知（push-only 群組推播；觸發：新增演出/排練/異動、公告發布）
- [x] 關於百韻內容管理（AboutSection Model + 前端新增/編輯/刪除，支援草稿）

### Phase 3 — 進階功能
- [ ] 會議紀錄 + Whisper 語音辨識
- [ ] Claude API 摘要生成
- [ ] 演出介紹手冊自動生成
- [ ] 手機版 UI 調整

### Phase 4 — SaaS 擴充（未來）
- [ ] 導入 django-tenants
- [ ] 子網域隔離各樂團資料
- [ ] 訂閱 / 付款流程

---

## 八、伺服器規劃

> **現況（2026-11-13）**：Render＋Neon 測試站已下架，正式站走自架（[DEPLOY-WINDOWS.md](DEPLOY-WINDOWS.md)）。
> 下表為自架規劃；決策脈絡見 DESIGN 附錄五 #10。

### 自架正式站（長期規劃）

| 項目 | 說明 |
|------|------|
| 硬體 | 汰換電腦 + 擴充 HDD |
| 網路 | 中華電信固定 IP（或改用 Cloudflare Tunnel／Tailscale，免固定 IP）|
| OS | Ubuntu Server 24.04 LTS |
| Web Server | Nginx + Gunicorn |
| 隔離 | Docker 將 NAS 與 Web Server 分開 |
| SSL | Let's Encrypt（免費）|

**必做安全設定：**
- 防火牆只開 Port 80、443、22
- SSH 改用金鑰登入，關閉密碼登入
- 定期備份資料

