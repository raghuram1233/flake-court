# Flake Court: set up and start everything with one command (Windows PowerShell 5.1 or 7).
#
#   .\start.ps1                      # AI fix with a local open-source model (Ollama), no cloud account
#   .\start.ps1 -Model qwen2.5-coder:14b
#   .\start.ps1 -Offline             # no AI: built-in demo fix for festive-shop only
#
# If PowerShell refuses to run scripts:  powershell -ExecutionPolicy Bypass -File .\start.ps1
param(
    [string]$Model = "qwen2.5-coder:7b",
    [switch]$Offline,
    [switch]$NoBrowser,
    [int]$Port = 8000
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Step($text) { Write-Host "`n==> $text" -ForegroundColor Cyan }
function Need($ok, $message) { if (-not $ok) { Write-Host "`n$message" -ForegroundColor Red; exit 1 } }

Step "Checking Python and Node"
$python = Get-Command python -ErrorAction SilentlyContinue
Need $python "Python 3.11 or newer is needed: https://www.python.org/downloads/ (tick 'Add python.exe to PATH')."
$pyVersion = & python -c "import sys; print('%d.%d' % sys.version_info[:2])"
Need ([version]$pyVersion -ge [version]"3.11") "Python $pyVersion found; 3.11 or newer is needed."
Need (Get-Command npm -ErrorAction SilentlyContinue) "Node.js 20 or newer is needed: https://nodejs.org/"
Write-Host "Python $pyVersion, Node $(node --version)"

Step "Installing Python packages"
& python -m pip install --quiet --disable-pip-version-check -r backend/requirements.txt "strands-agents[ollama]"
Need ($LASTEXITCODE -eq 0) "pip install failed (see above)."

if (-not (Test-Path "frontend/dist/index.html")) {
    Step "Building the website (first run only)"
    Push-Location frontend
    try {
        & npm ci --no-audit --no-fund
        Need ($LASTEXITCODE -eq 0) "npm ci failed (see above)."
        & npm run build
        Need ($LASTEXITCODE -eq 0) "npm run build failed (see above)."
    } finally { Pop-Location }
}

$serverArgs = @("backend/local_server.py", "--port", $Port)
if ($Offline) {
    $serverArgs += "--offline"
} else {
    Step "Checking Ollama and the model $Model"
    $ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
    if (-not $ollama) { $ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe" }
    Need (Test-Path $ollama) "Ollama is needed for the AI fix: https://ollama.com/download (or run .\start.ps1 -Offline)."
    $up = $false
    try { Invoke-RestMethod "http://127.0.0.1:11434/api/version" -TimeoutSec 3 | Out-Null; $up = $true } catch {}
    if (-not $up) {
        Start-Process $ollama -ArgumentList "serve" -WindowStyle Hidden
        for ($i = 0; $i -lt 30 -and -not $up; $i++) {
            Start-Sleep -Milliseconds 500
            try { Invoke-RestMethod "http://127.0.0.1:11434/api/version" -TimeoutSec 3 | Out-Null; $up = $true } catch {}
        }
        Need $up "Ollama did not start. Open the Ollama app, then run this script again."
    }
    $have = (& $ollama list) -match ("^" + [regex]::Escape($Model) + "\s")
    if (-not $have) {
        Write-Host "Downloading $Model (a few GB, first run only)..."
        & $ollama pull $Model
        Need ($LASTEXITCODE -eq 0) "Could not download $Model."
    }
    $serverArgs += @("--ollama", $Model)
}

Step "Starting Flake Court at http://localhost:$Port  (Ctrl+C to stop)"
if (-not $NoBrowser) { Start-Job { Start-Sleep 2; Start-Process "http://localhost:$using:Port" } | Out-Null }
& python @serverArgs
