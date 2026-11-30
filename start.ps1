<#
.SYNOPSIS
    Start repo-explainer locally.
.DESCRIPTION
    Dev mode (default): FastAPI with --reload on :8000 plus the Vite dev server (proxying /api to :8000).
    -Production: builds the frontend and serves API + SPA from a single uvicorn on 127.0.0.1:8000.
.EXAMPLE
    ./start.ps1
    ./start.ps1 -Production
#>
[CmdletBinding()]
param(
    [switch]$Production
)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Frontend = Join-Path $Root 'frontend'
$Venv = Join-Path $Backend '.venv'
$Python = Join-Path $Venv 'Scripts\python.exe'

function Invoke-Checked {
    param([string]$FilePath, [string[]]$Arguments)
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) { throw "'$FilePath $($Arguments -join ' ')' failed with exit code $LASTEXITCODE" }
}

# --- backend virtualenv ------------------------------------------------------
if (-not (Test-Path $Python)) {
    Write-Host '==> Creating backend\.venv and installing requirements' -ForegroundColor Cyan
    $py = if (Get-Command py -ErrorAction SilentlyContinue) { 'py' } else { 'python' }
    Invoke-Checked $py @('-m', 'venv', $Venv)
    Invoke-Checked $Python @('-m', 'pip', 'install', '--upgrade', 'pip')
    Invoke-Checked $Python @('-m', 'pip', 'install', '-r', (Join-Path $Backend 'requirements.txt'))
}

# --- frontend dependencies ---------------------------------------------------
if (-not (Test-Path (Join-Path $Frontend 'node_modules'))) {
    Write-Host '==> Installing frontend dependencies (npm ci)' -ForegroundColor Cyan
    Invoke-Checked 'npm' @('--prefix', $Frontend, 'ci')
}

if ($Production) {
    # Always rebuild so the unified server never serves stale frontend assets.
    Write-Host '==> Building frontend' -ForegroundColor Cyan
    Invoke-Checked 'npm' @('--prefix', $Frontend, 'run', 'build')
    Write-Host '==> Serving API + SPA on http://127.0.0.1:8000' -ForegroundColor Green
    Push-Location $Backend
    try {
        & $Python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
    }
    finally {
        Pop-Location
    }
    return
}

# --- dev mode: backend in the background, Vite in the foreground -------------
Write-Host '==> Starting backend on http://127.0.0.1:8000 (reload)' -ForegroundColor Cyan
$backendProc = Start-Process -FilePath $Python `
    -ArgumentList '-m', 'uvicorn', 'app.main:app', '--reload', '--port', '8000' `
    -WorkingDirectory $Backend -NoNewWindow -PassThru

try {
    Write-Host '==> Starting frontend (Vite) - press Ctrl+C to stop both' -ForegroundColor Green
    & npm --prefix $Frontend run dev
}
finally {
    if ($backendProc -and -not $backendProc.HasExited) {
        Write-Host '==> Stopping backend' -ForegroundColor Cyan
        # /T kills the uvicorn reloader's child worker process too.
        & taskkill /PID $backendProc.Id /T /F *> $null
    }
}
