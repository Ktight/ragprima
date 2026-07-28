[CmdletBinding()]
param(
    [string]$PythonVersion = "3.11"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
& (Join-Path $PSScriptRoot "assert-disk-boundary.ps1") -RepositoryRoot $RepoRoot
$CacheRoot = Join-Path $RepoRoot ".cache"
$RuntimeRoot = Join-Path $RepoRoot ".runtime"
$TempRoot = Join-Path $RuntimeRoot "tmp"
$VenvPath = Join-Path $RuntimeRoot "venv"
$PythonPath = Join-Path $VenvPath "Scripts\python.exe"

@($CacheRoot, $RuntimeRoot, $TempRoot) | ForEach-Object {
    New-Item -ItemType Directory -Force -Path $_ | Out-Null
}

# Every writable cache/runtime location is explicitly kept inside the D-drive repository.
$env:TEMP = $TempRoot
$env:TMP = $TempRoot
$env:UV_CACHE_DIR = Join-Path $CacheRoot "uv"
$env:UV_PYTHON_INSTALL_DIR = Join-Path $RuntimeRoot "python"
$env:UV_PROJECT_ENVIRONMENT = $VenvPath
$env:PIP_CACHE_DIR = Join-Path $CacheRoot "pip"
$env:HF_HOME = Join-Path $CacheRoot "huggingface"
$env:TRANSFORMERS_CACHE = Join-Path $CacheRoot "huggingface\transformers"
$env:TORCH_HOME = Join-Path $CacheRoot "torch"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONUTF8 = "1"

$Uv = Get-Command uv -ErrorAction Stop
Write-Host "Repository: $RepoRoot"
Write-Host "Cache root: $CacheRoot"
Write-Host "Runtime root: $RuntimeRoot"

& $Uv.Source sync --project $RepoRoot --python $PythonVersion --python-preference only-managed `
    --extra parse --extra serve --extra dev --extra llm --extra cluster
if ($LASTEXITCODE -ne 0) {
    throw "Failed to create the locked Python environment."
}

Write-Host "Bootstrap complete: $PythonPath"
