$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Candidates = @((Join-Path $Root '.venv\Scripts\python.exe'), (Join-Path (Split-Path -Parent $Root) '.venv\Scripts\python.exe'))
$Python = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Python) { throw 'Project virtual environment not found.' }
Push-Location $Root
try {
    Write-Host 'Open http://127.0.0.1:8766 in your browser. Leave this terminal open.'
    & $Python -m greeter.field_desk
    if ($LASTEXITCODE -ne 0) { throw "Field Desk exited with code $LASTEXITCODE." }
} finally { Pop-Location }
