param(
    [switch]$Install,
    [ValidatePattern('^(?:[01][0-9]|2[0-3]):[0-5][0-9]$')]
    [string]$At = '04:00',
    [string]$NodePath
)

$ErrorActionPreference = 'Stop'
$taskName = 'MemoCardestPreviewRefresh'
if (-not $NodePath) {
    $NodePath = (Get-Command node.exe -CommandType Application | Select-Object -First 1).Source
}
if (-not (Test-Path -LiteralPath $NodePath -PathType Leaf)) { throw 'Node executable missing' }
$renderer = Join-Path (Split-Path -Parent $PSScriptRoot) 'markji-preview\markji-preview.cjs'
if (-not (Test-Path -LiteralPath $renderer -PathType Leaf)) { throw 'Preview renderer missing' }

if ($Install) {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe') `
        -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" -NodePath `"$NodePath`""
    $trigger = New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.Add([timespan]::Parse($At)))
    $principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([timespan]::FromMinutes(5))
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal `
        -Settings $settings -Description 'Refresh only the verified local Markji web card-renderer snapshot' -Force
    return
}

$logDir = Join-Path $env:LOCALAPPDATA 'MemoCardest'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$log = Join-Path $logDir 'preview-refresh.log'
$env:MARKJI_PREVIEW_CACHE = Join-Path $logDir 'markji-preview'
"started_at=$((Get-Date).ToString('o'))" | Set-Content -LiteralPath $log -Encoding UTF8
$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
& $NodePath $renderer --refresh-cache 2>&1 | ForEach-Object {
    $_.ToString() | Add-Content -LiteralPath $log -Encoding UTF8
}
$status = if ($null -eq $LASTEXITCODE) { 1 } else { $LASTEXITCODE }
"finished_at=$((Get-Date).ToString('o')) exit=$status" | Add-Content -LiteralPath $log -Encoding UTF8
exit $status
