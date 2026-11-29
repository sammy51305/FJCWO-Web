# FJCWO 正式站：遠端維運一次性設定（Windows 主機用，見 _notes/DEPLOY-WINDOWS.md 第 13 節）
#
# 在主機前用「系統管理員 PowerShell」執行一次即可，重複執行不會出錯：
#     powershell -ExecutionPolicy Bypass -File C:\FJCWO-Web\scripts\setup-remote.ps1
#
# 做兩件事（可用參數只做其中一件）：
#   1. SSH：安裝並啟動 Windows 內建 OpenSSH 伺服器，預設 shell 改 PowerShell，
#      防火牆只放行 Tailscale 網段（100.64.0.0/10），區網與外網都連不到 port 22。
#      管理員帳號登入 SSH 本身就有管理員權限，可以直接跑 update.ps1。
#   2. 服務重啟權限：只授權指定帳號（預設：目前帳號）啟動／停止 FJCWO-Web 這一個服務，
#      讓這個帳號「不用系統管理員」也能跑 update.ps1（包含 Claude 代為上線）。
#      其他服務與系統設定一律不變。
#
# 參數：
#   -SkipSsh            不做 SSH 設定
#   -SkipServiceGrant   不授權服務重啟
#   -PublicKey '...'    把一把 SSH 公鑰（ssh-ed25519 AAAA... 那一整行）加進管理員金鑰檔
#   -User 帳號名稱       要授權重啟服務的帳號（預設：執行這支腳本的帳號）
#   -Revoke             撤銷第 2 項的授權（SSH 設定不受影響）

param(
    [string]$Service = 'FJCWO-Web',
    [string]$User = $env:USERNAME,
    [string]$PublicKey = '',
    [switch]$SkipSsh,
    [switch]$SkipServiceGrant,
    [switch]$Revoke
)

$ErrorActionPreference = 'Stop'

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw '請用「以系統管理員身分執行」的 PowerShell 跑這支腳本。' }

# ---------- 1. SSH ----------
if (-not $SkipSsh -and -not $Revoke) {
    Write-Host "`n=== SSH 伺服器 ===" -ForegroundColor Cyan

    $cap = Get-WindowsCapability -Online -Name 'OpenSSH.Server*' | Select-Object -First 1
    if ($cap.State -ne 'Installed') {
        Write-Host '安裝 OpenSSH 伺服器（需要網路，約一兩分鐘）…'
        Add-WindowsCapability -Online -Name $cap.Name | Out-Null
    } else { Write-Host 'OpenSSH 伺服器已安裝。' }

    Set-Service sshd -StartupType Automatic
    Start-Service sshd

    # SSH 進來預設是 cmd，改成 PowerShell，指令才能跟文件寫的一樣
    New-Item -Path 'HKLM:\SOFTWARE\OpenSSH' -Force | Out-Null
    New-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name DefaultShell -PropertyType String -Force `
        -Value "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" | Out-Null

    # 防火牆：只放行 Tailscale 網段。安裝時內建的規則是對所有來源開放，一律改掉
    $rule = Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue
    if (-not $rule) {
        $rule = New-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -DisplayName 'OpenSSH Server (sshd)' `
            -Direction Inbound -Protocol TCP -LocalPort 22 -Action Allow
    }
    $rule | Set-NetFirewallRule -Enabled True -Profile Any -RemoteAddress '100.64.0.0/10'
    Write-Host '防火牆：port 22 只接受 Tailscale（100.64.0.0/10）連入。'

    # 管理員帳號的公鑰放在 administrators_authorized_keys（不是 ~/.ssh/authorized_keys），
    # 且這個檔只能讓 Administrators 與 SYSTEM 存取，否則 sshd 會忽略它
    $keyFile = "$env:ProgramData\ssh\administrators_authorized_keys"
    if ($PublicKey) {
        if (-not (Test-Path $keyFile)) { New-Item -ItemType File -Path $keyFile -Force | Out-Null }
        $existing = Get-Content $keyFile -ErrorAction SilentlyContinue
        if ($existing -contains $PublicKey.Trim()) { Write-Host '這把公鑰已經在金鑰檔裡。' }
        else { Add-Content -Path $keyFile -Value $PublicKey.Trim() -Encoding ascii; Write-Host '已加入公鑰。' }
    }
    if (Test-Path $keyFile) {
        icacls.exe $keyFile /inheritance:r /grant 'Administrators:F' /grant 'SYSTEM:F' | Out-Null
    }

    $ip = (tailscale ip -4 2>$null | Select-Object -First 1)
    Write-Host "SSH 已就緒。手機或筆電（要先登入同一個 Tailscale）連：ssh $env:USERNAME@$ip" -ForegroundColor Green
    if (-not $PublicKey -and -not (Test-Path $keyFile)) {
        Write-Host '提醒：還沒有設定公鑰，只能用 Windows 密碼登入；帳號沒設密碼的話 SSH 會拒絕登入。' -ForegroundColor Yellow
    }
}

# ---------- 2. 服務重啟權限 ----------
if (-not $SkipServiceGrant) {
    Write-Host "`n=== 服務重啟權限（$Service）===" -ForegroundColor Cyan
    $sid = (New-Object Security.Principal.NTAccount($User)).Translate([Security.Principal.SecurityIdentifier]).Value
    $sddl = (sc.exe sdshow $Service | Where-Object { $_ -match '\S' }) -join ''
    if ($LASTEXITCODE -ne 0 -or -not $sddl.StartsWith('D:')) { throw "讀不到服務 $Service 的權限設定：$sddl" }

    $acePattern = '\(A;;[A-Z]+;;;' + [regex]::Escape($sid) + '\)'
    $cleaned = [regex]::Replace($sddl, $acePattern, '')

    if ($Revoke) {
        $new = $cleaned
    } else {
        # CC 查設定、LC 查狀態、SW 列相依服務、RP 啟動、WP 停止、LO 詢問、CR 自訂控制、RC 讀權限
        # 不給 DC（改設定）、SD（刪除）、WD／WO（改權限、改擁有者）
        $ace = "(A;;CCLCSWRPWPLOCRRC;;;$sid)"
        $sIndex = $cleaned.IndexOf('S:')
        if ($sIndex -ge 0) { $new = $cleaned.Insert($sIndex, $ace) } else { $new = $cleaned + $ace }
    }

    if ($new -eq $sddl) { Write-Host '權限已經是要的狀態，不用改。' }
    else {
        sc.exe sdset $Service $new | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "sc.exe sdset 失敗（exit $LASTEXITCODE）" }
    }
    if ($Revoke) { Write-Host "已撤銷 $User 重啟 $Service 的權限。" -ForegroundColor Green }
    else { Write-Host "$User 現在不用系統管理員也能重啟 $Service（只限這個服務）。" -ForegroundColor Green }
}
