[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupDirectory,
    [string]$IndexDirectory = "",
    [switch]$ServiceStopped,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $IndexDirectory) { $IndexDirectory = Join-Path $RepoRoot "data\index" }
$Source = [System.IO.Path]::GetFullPath($BackupDirectory)
$Destination = [System.IO.Path]::GetFullPath($IndexDirectory)
foreach ($Path in @($Source, $Destination)) {
    if ([System.IO.Path]::GetPathRoot($Path) -ne "D:\") {
        throw "Restore operations are restricted to D: paths: $Path"
    }
}
if (-not $ServiceStopped -or -not $Force) {
    throw "Restore overwrites live index files. Stop all services and pass -ServiceStopped -Force."
}
$ManifestPath = Join-Path $Source "manifest.json"
if (-not (Test-Path -LiteralPath $ManifestPath -PathType Leaf)) {
    throw "Backup manifest not found: $ManifestPath"
}
$Manifest = Get-Content -LiteralPath $ManifestPath -Raw -Encoding utf8 | ConvertFrom-Json
foreach ($File in $Manifest.files) {
    if ([System.IO.Path]::GetFileName([string]$File.name) -ne [string]$File.name) {
        throw "Manifest contains an unsafe file name: $($File.name)"
    }
    $Candidate = Join-Path $Source $File.name
    if (-not (Test-Path -LiteralPath $Candidate -PathType Leaf)) {
        throw "Backup file is missing: $Candidate"
    }
    $Actual = (Get-FileHash -LiteralPath $Candidate -Algorithm SHA256).Hash
    if ($Actual -ne $File.sha256) {
        throw "Checksum mismatch: $($File.name)"
    }
}

$SafetyCopy = Join-Path $RepoRoot (".runtime\pre-restore\" + (Get-Date -Format "yyyyMMdd-HHmmssfff"))
New-Item -ItemType Directory -Path $SafetyCopy -Force | Out-Null
New-Item -ItemType Directory -Path $Destination -Force | Out-Null
Get-ChildItem -LiteralPath $Destination -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match "\.(db|db-wal|db-shm)$" } |
    Copy-Item -Destination $SafetyCopy
foreach ($File in $Manifest.files) {
    Copy-Item -LiteralPath (Join-Path $Source $File.name) -Destination $Destination -Force
}

Write-Host "Restore complete: $Destination"
Write-Host "Previous files were preserved at: $SafetyCopy"
