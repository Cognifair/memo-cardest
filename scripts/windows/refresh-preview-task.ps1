param(
    [switch]$Install,
    [switch]$Decline,
    [switch]$Status,
    [switch]$Notify,
    [ValidatePattern('^(?:[01][0-9]|2[0-3]):[0-5][0-9]$')]
    [string]$At = '04:00',
    [string]$NodePath
)

$ErrorActionPreference = 'Stop'
$taskName = 'MemoCardestPreviewRefresh'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$cache = if ($env:MARKJI_PREVIEW_CACHE) { $env:MARKJI_PREVIEW_CACHE } else { Join-Path $env:LOCALAPPDATA 'MemoCardest\markji-preview' }
function Get-PreviewState {
    $found = @(Get-ScheduledTask -TaskPath '\' -ErrorAction Stop | Where-Object TaskName -eq $taskName)
    if (!$found.Count) { return 'missing' }
    $task = $found[0]
    $argsText = $task.Actions[0].Arguments
    if ($task.Actions.Count -ne 1 -or $task.Actions[0].Execute -ne (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe') -or
        $argsText -notmatch '-File "([^"]+)" -NodePath "([^"]+)"$') { return 'conflict' }
    $target = $Matches[1]
    $node = $Matches[2]
    $known = @($PSCommandPath) + @('.agents','.codex','.workbuddy' | ForEach-Object {
        Join-Path $env:USERPROFILE "$_\skills\memo-cardest\scripts\windows\refresh-preview-task.ps1"
    })
    if ($known -notcontains $target -or !(Test-Path -LiteralPath $target -PathType Leaf) -or
        !(Test-Path -LiteralPath $node -PathType Leaf) -or !$task.Settings.Enabled -or
        $task.Triggers[0].DaysInterval -ne 1) { return 'conflict' }
    return 'installed'
}
if ($Status) { Get-PreviewState; return }
if ($Decline) {
    New-Item -ItemType Directory -Path $cache -Force | Out-Null
    [IO.File]::WriteAllText((Join-Path $cache 'schedule.json'),'{"decision":"declined"}')
    return
}
if ($Notify) {
    $null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime]
    $null = [Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType=WindowsRuntime]
    $xml = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType=WindowsRuntime]::new()
    $xml.LoadXml('<toast><visual><binding template="ToastGeneric"><text>墨卡大师｜官网渲染组件更新失败</text><text/></binding></visual></toast>')
    $xml.GetElementsByTagName('text').Item(1).InnerText = $env:MC4_REFRESH_MESSAGE
    $appId = (Get-StartApps | Where-Object Name -eq 'Windows PowerShell' | Select-Object -First 1).AppID
    if (!$appId) { throw 'Windows PowerShell notification identity unavailable' }
    $sender = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId)
    if ($null -ne $sender.Setting -and $sender.Setting -ne 'Enabled') { throw "Notifications blocked: $($sender.Setting)" }
    $sender.Show([Windows.UI.Notifications.ToastNotification]::new($xml))
    return
}
if (-not $NodePath) {
    $NodePath = (Get-Command node.exe -CommandType Application | Select-Object -First 1).Source
}
if (-not (Test-Path -LiteralPath $NodePath -PathType Leaf)) { throw 'Node executable missing' }
$renderer = Join-Path (Split-Path -Parent $PSScriptRoot) 'markji-preview\markji-preview.cjs'
if (-not (Test-Path -LiteralPath $renderer -PathType Leaf)) { throw 'Preview renderer missing' }

if ($Install) {
    $state = Get-PreviewState
    if ($state -eq 'installed') { return 'installed' }
    if ($state -ne 'missing') { throw 'Existing preview task conflicts with the installer' }
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe') `
        -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" -NodePath `"$NodePath`""
    $trigger = New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.Add([timespan]::Parse($At)))
    $principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([timespan]::FromMinutes(5))
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal `
        -Settings $settings -Description 'Refresh only the verified local Markji web card-renderer snapshot' | Out-Null
    if ((Get-PreviewState) -ne 'installed') { throw 'Could not verify installed preview task' }
    return 'installed'
}

$logDir = Join-Path $env:LOCALAPPDATA 'MemoCardest'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$log = Join-Path $logDir 'preview-refresh.log'
$env:MARKJI_PREVIEW_CACHE = $cache
"started_at=$((Get-Date).ToString('o'))" | Set-Content -LiteralPath $log -Encoding UTF8
$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
& $NodePath $renderer --refresh-cache 2>&1 | ForEach-Object {
    $_.ToString() | Add-Content -LiteralPath $log -Encoding UTF8
}
$status = if ($null -eq $LASTEXITCODE) { 1 } else { $LASTEXITCODE }
"finished_at=$((Get-Date).ToString('o')) exit=$status" | Add-Content -LiteralPath $log -Encoding UTF8
exit $status
