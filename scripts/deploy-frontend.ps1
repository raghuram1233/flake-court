# Build the React site against the deployed API and host it on AWS Amplify.
# Run from the repo root after `sam deploy`:  .\scripts\deploy-frontend.ps1
param(
    [string]$StackName = "flake-court",
    [string]$Region = "ap-southeast-2",
    [string]$AppName = "flake-court"
)
$ErrorActionPreference = "Stop"
$aws = (Get-Command aws -ErrorAction SilentlyContinue).Source
if (-not $aws) { $aws = "$env:LOCALAPPDATA\Programs\Amazon\AWSCLIV2\aws.exe" }
$root = Split-Path -Parent $PSScriptRoot

$apiUrl = & $aws cloudformation describe-stacks --stack-name $StackName --region $Region `
    --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text
if (-not $apiUrl) { throw "No ApiUrl output on stack $StackName" }
Write-Host "API: $apiUrl"

Push-Location "$root\frontend"
try {
    "VITE_API_URL=$apiUrl" | Out-File -Encoding ascii .env.production
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "frontend build failed" }
} finally { Pop-Location }

$zip = Join-Path $env:TEMP "flake-court-site.zip"
if (Test-Path $zip) { Remove-Item $zip }
# Not Compress-Archive: on Windows PowerShell 5 it writes "assets\x.js" paths that Amplify can't serve.
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$dist = (Resolve-Path "$root\frontend\dist").Path
$archive = [System.IO.Compression.ZipFile]::Open($zip, "Create")
try {
    Get-ChildItem $dist -Recurse -File | ForEach-Object {
        $name = $_.FullName.Substring($dist.Length + 1).Replace("\", "/")
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $_.FullName, $name) | Out-Null
    }
} finally { $archive.Dispose() }

$appId = & $aws amplify list-apps --region $Region --query "apps[?name=='$AppName'].appId | [0]" --output text
if (-not $appId -or $appId -eq "None") {
    $appId = & $aws amplify create-app --name $AppName --region $Region --query "app.appId" --output text
}
$branches = & $aws amplify list-branches --app-id $appId --region $Region --query "branches[].branchName" --output text
for ($i = 0; ($branches -notmatch "\bmain\b") -and $i -lt 5; $i++) {
    # a just-created app can take a moment before it accepts branches
    & $aws amplify create-branch --app-id $appId --branch-name main --region $Region 2>$null | Out-Null
    Start-Sleep 3
    $branches = & $aws amplify list-branches --app-id $appId --region $Region --query "branches[].branchName" --output text
}

$dep = & $aws amplify create-deployment --app-id $appId --branch-name main --region $Region --output json | ConvertFrom-Json
Invoke-WebRequest -Uri $dep.zipUploadUrl -Method Put -InFile $zip -ContentType "application/zip" -UseBasicParsing | Out-Null
& $aws amplify start-deployment --app-id $appId --branch-name main --job-id $dep.jobId --region $Region | Out-Null

for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep 5
    $status = & $aws amplify get-job --app-id $appId --branch-name main --job-id $dep.jobId --region $Region --query "job.summary.status" --output text
    if ($status -in "SUCCEED", "FAILED", "CANCELLED") { break }
}
Write-Host "Amplify deployment: $status"
Write-Host "Site: https://main.$appId.amplifyapp.com"
