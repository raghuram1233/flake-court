# One command to (re)record the Flake Court demo video.
#
#   powershell -ExecutionPolicy Bypass -File demo\make-demo.ps1                 # offline fix (default)
#   $env:DEMO_MODE = "ollama"; powershell -ExecutionPolicy Bypass -File demo\make-demo.ps1
#
# Env vars:
#   DEMO_MODE    offline | ollama   (ollama: server starts with --ollama, waits up to 8 min for the fix, the wait is cut out)
#   OLLAMA_MODEL model for --ollama (default: the server's default, qwen2.5-coder:7b)
#   TOOLS_DIR    folder with node_modules for playwright + ffmpeg-static
#                (npm i playwright ffmpeg-static; npx playwright install chromium)
#   DEMO_PORT    port for the app (default 8010)
#   DEMO_VOICE   Windows TTS voice (default: Microsoft Zira Desktop)
#   DEMO_RATE    TTS rate -10..10 (default 0)
param([switch]$Rehearse)
$ErrorActionPreference = "Stop"
$demo = $PSScriptRoot
$repo = Split-Path $demo -Parent
$mode = if ($env:DEMO_MODE) { $env:DEMO_MODE } else { "offline" }
if ($mode -notin @("offline", "ollama")) { throw "DEMO_MODE must be offline or ollama" }
$tools = if ($env:TOOLS_DIR) { $env:TOOLS_DIR } else { Join-Path $env:TEMP "claude\s\531273310219\scratchpad\rec" }
$port = if ($env:DEMO_PORT) { $env:DEMO_PORT } else { "8010" }
$work = Join-Path $tools "work-$mode"
$out = if ($mode -eq "offline") { Join-Path $demo "flake-court-demo.mp4" } else { Join-Path $demo "flake-court-demo-ollama.mp4" }
if (-not (Test-Path (Join-Path $tools "node_modules\playwright"))) { throw "playwright not found in $tools\node_modules (set TOOLS_DIR)" }
New-Item -ItemType Directory -Force $work | Out-Null

# 1. narration clips
$rate = if ($env:DEMO_RATE) { [int]$env:DEMO_RATE } else { 0 }
$ttsArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $demo "tts.ps1"), "-Mode", $mode, "-OutDir", (Join-Path $work "tts"), "-Rate", $rate)
if ($env:DEMO_VOICE) { $ttsArgs += @("-Voice", $env:DEMO_VOICE) }
& powershell @ttsArgs
if ($LASTEXITCODE) { throw "TTS failed" }

# 2. start the app
$serverArgs = @("backend/local_server.py", "--port", $port)
if ($mode -eq "offline") { $serverArgs += "--offline" } else { $serverArgs += "--ollama"; if ($env:OLLAMA_MODEL) { $serverArgs += $env:OLLAMA_MODEL } }
$server = Start-Process python -ArgumentList $serverArgs -WorkingDirectory $repo -PassThru -WindowStyle Hidden `
  -RedirectStandardOutput (Join-Path $work "server.out.txt") -RedirectStandardError (Join-Path $work "server.err.txt")
try {
  $up = $false
  for ($i = 0; $i -lt 60 -and -not $up; $i++) {
    Start-Sleep -Milliseconds 500
    try { Invoke-RestMethod "http://127.0.0.1:$port/projects" -TimeoutSec 5 | Out-Null; $up = $true } catch {}
  }
  if (-not $up) { throw "server did not start on port $port (see $work\server.err.txt)" }

  # 3. record, 4. cut + mix
  $env:NODE_PATH = Join-Path $tools "node_modules"
  $env:WORK = $work
  $env:BASE_URL = "http://127.0.0.1:$port"
  $env:DEMO_MODE = $mode
  $env:OUT = $out
  if ($Rehearse) { node (Join-Path $demo "record.cjs") --rehearse; if ($LASTEXITCODE) { throw "rehearsal failed" }; return }
  node (Join-Path $demo "record.cjs")
  if ($LASTEXITCODE) { throw "recording failed (see $work\error.png)" }
  node (Join-Path $demo "build.cjs")
  if ($LASTEXITCODE) { throw "build failed" }
} finally {
  Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
}
