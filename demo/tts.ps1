# Generate one WAV per scene with Windows built-in TTS (System.Speech).
# Usage: powershell -File tts.ps1 -Mode offline|ollama -OutDir <dir> [-Voice "Microsoft Zira Desktop"] [-Rate 0]
param(
  [string]$Mode = "offline",
  [Parameter(Mandatory = $true)][string]$OutDir,
  [string]$Voice = "",
  [int]$Rate = 0
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
New-Item -ItemType Directory -Force $OutDir | Out-Null
$json = Get-Content -Raw -Encoding UTF8 (Join-Path $PSScriptRoot "narration.json") | ConvertFrom-Json
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$names = $synth.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }
if (-not $Voice) {
  foreach ($v in @("Microsoft Zira Desktop", "Microsoft David Desktop", "Microsoft Hazel Desktop")) {
    if ($names -contains $v) { $Voice = $v; break }
  }
}
if ($Voice) { $synth.SelectVoice($Voice) }
$synth.Rate = $Rate
$out = @()
foreach ($s in $json.scenes) {
  $entry = $s
  if ($s.PSObject.Properties.Name -contains $Mode) { $entry = $s.$Mode }
  $text = $entry.text
  $say = if ($entry.PSObject.Properties.Name -contains "say") { $entry.say } else { $entry.text }
  $wav = Join-Path $OutDir ("{0}.wav" -f $s.id)
  $synth.SetOutputToWaveFile($wav)
  $synth.Speak($say)
  $synth.SetOutputToNull()
  $bytes = (Get-Item $wav).Length
  # 16-bit mono PCM at the default 22050 Hz: read the real format from the header
  $fs = [System.IO.File]::OpenRead($wav); $br = New-Object System.IO.BinaryReader($fs)
  $fs.Seek(28, 'Begin') | Out-Null; $byteRate = $br.ReadInt32(); $br.Close()
  $ms = [int](($bytes - 44) * 1000 / $byteRate)
  $out += [pscustomobject]@{ id = $s.id; text = $text; wav = $wav; ms = $ms }
}
$synth.Dispose()
$out | ConvertTo-Json -Depth 3 | Out-File -Encoding utf8 (Join-Path $OutDir "clips.json")
Write-Output ("voice: {0}" -f $Voice)
$out | ForEach-Object { "{0,-10} {1,6} ms" -f $_.id, $_.ms }
