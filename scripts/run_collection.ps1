$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$logDirectory = Join-Path $projectRoot "logs"
$logPath = Join-Path $logDirectory ("collection-{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
Add-Content -Path $logPath -Encoding utf8 -Value "`r`n=== Coleta iniciada: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz') ==="

Push-Location $projectRoot
try {
    $venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"
    if (Test-Path $venvPython) {
        & $venvPython -m src.collect 2>&1 | Out-File -FilePath $logPath -Append -Encoding utf8
    } else {
        $pythonLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
        if ($pythonLauncher) {
            & $pythonLauncher.Source -3 -m src.collect 2>&1 | Out-File -FilePath $logPath -Append -Encoding utf8
        } else {
            $python = Get-Command python.exe -ErrorAction Stop
            & $python.Source -m src.collect 2>&1 | Out-File -FilePath $logPath -Append -Encoding utf8
        }
    }

    $exitCode = $LASTEXITCODE
    Add-Content -Path $logPath -Encoding utf8 -Value "=== Coleta finalizada: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz') (código $exitCode) ==="
    exit $exitCode
} finally {
    Pop-Location
}
