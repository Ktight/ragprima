[CmdletBinding()]
param(
    [string]$RepositoryRoot = ""
)

$ErrorActionPreference = "Stop"
if (-not $RepositoryRoot) {
    $RepositoryRoot = Split-Path -Parent $PSScriptRoot
}

$ResolvedRepository = [System.IO.Path]::GetFullPath($RepositoryRoot)
$RepositoryDrive = [System.IO.Path]::GetPathRoot($ResolvedRepository)
if ($RepositoryDrive -ne "D:\") {
    throw "Project writes are restricted to D:. Repository resolved to: $ResolvedRepository"
}

$WritableRelativePaths = @(
    ".cache",
    ".runtime",
    "data\index",
    "gateway\target"
)
$CheckedPaths = @($ResolvedRepository)
foreach ($RelativePath in $WritableRelativePaths) {
    $Candidate = [System.IO.Path]::GetFullPath((Join-Path $ResolvedRepository $RelativePath))
    if ([System.IO.Path]::GetPathRoot($Candidate) -ne "D:\") {
        throw "Writable project path escapes D:: $Candidate"
    }
    $CheckedPaths += $Candidate

    if (-not (Test-Path -LiteralPath $Candidate)) {
        continue
    }

    $RootItem = Get-Item -LiteralPath $Candidate -Force
    if (($RootItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "Writable project root must not be a junction or symbolic link: $Candidate"
    }
}

$RequiredRouting = @{
    "scripts\bootstrap.ps1" = @(
        'TEMP',
        'TMP',
        'UV_CACHE_DIR',
        'UV_PYTHON_INSTALL_DIR',
        'UV_PROJECT_ENVIRONMENT',
        'PIP_CACHE_DIR',
        'HF_HOME',
        'TORCH_HOME'
    )
    "scripts\verify.ps1" = @(
        'TEMP',
        'TMP',
        'UV_CACHE_DIR',
        'PIP_CACHE_DIR',
        'HF_HOME',
        'TORCH_HOME',
        'java.io.tmpdir',
        'maven.repo.local',
        '--basetemp',
        'cache_dir'
    )
}
foreach ($Entry in $RequiredRouting.GetEnumerator()) {
    $FilePath = Join-Path $ResolvedRepository $Entry.Key
    if (-not (Test-Path -LiteralPath $FilePath -PathType Leaf)) {
        throw "Required storage-routing script is missing: $FilePath"
    }
    $Content = Get-Content -LiteralPath $FilePath -Raw
    foreach ($Marker in $Entry.Value) {
        if (-not $Content.Contains($Marker)) {
            throw "Storage-routing marker '$Marker' is missing from $($Entry.Key)."
        }
    }
}

Write-Host "Disk boundary passed: project-generated writable paths are confined to D:."
foreach ($Path in $CheckedPaths) {
    Write-Host "  $Path"
}
