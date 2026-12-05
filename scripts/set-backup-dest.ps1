# 改本地備份資料夾（一次性設定，要用「系統管理員 PowerShell」執行；可重複執行）
#
#     powershell -ExecutionPolicy Bypass -File C:\FJCWO-Web\scripts\set-backup-dest.ps1
#
# 2026-12-04：外接硬碟（D:）拔掉不用，本地備份改放 C:\FJCWO-Backup，異地仍是 Google Drive（G:）。
# 做的事：
#   1. 建立新資料夾；舊資料夾還在的話把 .fjbk 與 backup.log 複製過來（不刪舊的）
#   2. 把兩個排程的指令參數裡的舊路徑換成新路徑：
#        FJCWO-Backup-Daily   （SYSTEM，每日 backup --dest ...）
#        FJCWO-Backup-Offsite （登入使用者，offsite --src ...）
#      只改「動作」，執行身分、觸發時間都不動。
# update.ps1 的預設備份路徑已同步改成 C:\FJCWO-Backup（見 DEPLOY-WINDOWS.md 第 9 節）。

param(
    [string]$Dest = 'C:\FJCWO-Backup',
    [string]$Old = 'D:\FJCWO-Backup',
    [string[]]$Tasks = @('FJCWO-Backup-Daily', 'FJCWO-Backup-Offsite')
)

$ErrorActionPreference = 'Stop'

$me = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not ([Security.Principal.WindowsPrincipal]$me).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw '請用「系統管理員 PowerShell」執行（改 SYSTEM 排程需要管理員權限）。'
}

# 1. 新資料夾＋搬既有備份
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
if (Test-Path $Old) {
    $files = Get-ChildItem $Old -File | Where-Object { $_.Extension -eq '.fjbk' -or $_.Name -eq 'backup.log' }
    foreach ($f in $files) {
        $target = Join-Path $Dest $f.Name
        if (-not (Test-Path $target)) { Copy-Item $f.FullName $target }
    }
    Write-Host "已從 $Old 複製 $($files.Count) 個檔到 $Dest（舊資料夾保留）。"
} else {
    Write-Host "$Old 不存在，略過複製舊備份。"
}

# 2. 改排程的路徑
foreach ($name in $Tasks) {
    $task = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if (-not $task) { Write-Warning "找不到排程 $name，略過。"; continue }
    $changed = $false
    $actions = foreach ($a in $task.Actions) {
        $argText = $a.Arguments
        if ($argText -and $argText.Contains($Old)) {
            $argText = $argText.Replace($Old, $Dest)
            $changed = $true
        }
        if ($a.WorkingDirectory) {
            New-ScheduledTaskAction -Execute $a.Execute -Argument $argText -WorkingDirectory $a.WorkingDirectory
        } else {
            New-ScheduledTaskAction -Execute $a.Execute -Argument $argText
        }
    }
    if ($changed) {
        Set-ScheduledTask -TaskName $name -TaskPath $task.TaskPath -Action $actions | Out-Null
        Write-Host "已更新排程 $name。"
    } else {
        Write-Host "排程 $name 已經不含 $Old，不用改。"
    }
    (Get-ScheduledTask -TaskName $name).Actions | ForEach-Object { Write-Host "  $($_.Execute) $($_.Arguments)" }
}

Write-Host "`n完成。可手動試跑：Start-ScheduledTask -TaskName FJCWO-Backup-Daily，再看 $Dest\backup.log。"
