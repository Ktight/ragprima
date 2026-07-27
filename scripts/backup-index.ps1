[CmdletBinding()]
param(
    [string]$IndexDirectory = "",
    [string]$BackupRoot = "",
    [switch]$ServiceStopped
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $IndexDirectory) { $IndexDirectory = Join-Path $RepoRoot "data\index" }
if (-not $BackupRoot) { $BackupRoot = Join-Path $RepoRoot ".runtime\backups" }

$Source = [System.IO.Path]::GetFullPath($IndexDirectory)
$DestinationRoot = [System.IO.Path]::GetFullPath($BackupRoot)
if (-not $ServiceStopped) {
    throw "Stop all writers first, then rerun with -ServiceStopped."
}
foreach ($Path in @($Source, $DestinationRoot)) {
    if ([System.IO.Path]::GetPathRoot($Path) -ne "D:\") {
        throw "Backup operations are restricted to D: paths: $Path"
    }
}
if (-not (Test-Path -LiteralPath $Source -PathType Container)) {
    throw "Index directory does not exist: $Source"
}

$BackupId = Get-Date -Format "yyyyMMdd-HHmmssfff"
$Destination = Join-Path $DestinationRoot $BackupId
New-Item -ItemType Directory -Path $Destination -Force | Out-Null
$Files = Get-ChildItem -LiteralPath $Source -File |
    Where-Object { $_.Name -match "\.(db|db-wal|db-shm)$" }
if (-not $Files) { throw "No SQLite index files found in $Source" }

foreach ($File in $Files) {
    Copy-Item -LiteralPath $File.FullName -Destination $Destination
}
$Manifest = Get-ChildItem -LiteralPath $Destination -File | ForEach-Object {
    [ordered]@{
        name = $_.Name
        length = $_.Length
        sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
    }
}
[ordered]@{
    created_at = (Get-Date).ToUniversalTime().ToString("o")
    source = $Source
    files = @($Manifest)
} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $Destination "manifest.json") -Encoding utf8

Write-Host "Backup complete: $Destination"
