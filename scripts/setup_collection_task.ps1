param(
    [ValidatePattern('^\d{2}:\d{2}$')]
    [string]$DailyAt = "06:00",
    [switch]$RunNow,
    [switch]$Unregister
)

$ErrorActionPreference = "Stop"
$taskName = "PainelEconomicoMA-ColetaDiaria"

if ($Unregister) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Output "Tarefa removida (se estava instalada): $taskName"
    exit 0
}

$parsedTime = [timespan]::Zero
if (-not [timespan]::TryParse($DailyAt, [ref]$parsedTime) -or $parsedTime.TotalHours -ge 24) {
    throw "Horário inválido '$DailyAt'. Informe no formato HH:mm, por exemplo 06:00."
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$runnerPath = Join-Path $PSScriptRoot "run_collection.ps1"
$powershellPath = Join-Path $PSHOME "powershell.exe"
$arguments = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$runnerPath`""
$action = New-ScheduledTaskAction -Execute $powershellPath -Argument $arguments -WorkingDirectory $projectRoot
$trigger = New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.Add($parsedTime))
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries
$currentUser = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $currentUser -LogonType Interactive -RunLevel Limited

Register-ScheduledTask `
    -TaskName $taskName `
    -Description "Coleta diária das séries oficiais do Painel Econômico do Maranhão." `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Force | Out-Null

Write-Output "Tarefa '$taskName' instalada para todos os dias às $DailyAt."
Write-Output "Ela roda com o usuário atual quando conectado; logs: $(Join-Path $projectRoot 'logs')."
if ($RunNow) {
    Start-ScheduledTask -TaskName $taskName
    Write-Output "Coleta iniciada. Consulte o log diário e o histórico no painel."
}
