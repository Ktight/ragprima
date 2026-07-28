[CmdletBinding()]
param(
    [switch]$SkipJava,
    [switch]$SkipEval
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
& (Join-Path $PSScriptRoot "assert-disk-boundary.ps1") -RepositoryRoot $RepoRoot
$CacheRoot = Join-Path $RepoRoot ".cache"
$RuntimeRoot = Join-Path $RepoRoot ".runtime"
$RunId = "{0}-{1}" -f (Get-Date -Format "yyyyMMddHHmmssfff"), $PID
$RunRoot = Join-Path $RuntimeRoot "runs\$RunId"
$TempRoot = Join-Path $RunRoot "tmp"
$PythonPath = Join-Path $RuntimeRoot "venv\Scripts\python.exe"

@($CacheRoot, $RuntimeRoot, $RunRoot, $TempRoot) | ForEach-Object {
    New-Item -ItemType Directory -Force -Path $_ | Out-Null
}

$env:TEMP = $TempRoot
$env:TMP = $TempRoot
$env:UV_CACHE_DIR = Join-Path $CacheRoot "uv"
$env:UV_PYTHON_INSTALL_DIR = Join-Path $RuntimeRoot "python"
$env:UV_PROJECT_ENVIRONMENT = Join-Path $RuntimeRoot "venv"
$env:PIP_CACHE_DIR = Join-Path $CacheRoot "pip"
$env:HF_HOME = Join-Path $CacheRoot "huggingface"
$env:TRANSFORMERS_CACHE = Join-Path $CacheRoot "huggingface\transformers"
$env:TORCH_HOME = Join-Path $CacheRoot "torch"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONUTF8 = "1"
$env:MAVEN_OPTS = "-Xms32m -Xmx256m -XX:+UseSerialGC -XX:MaxMetaspaceSize=160m -XX:CompressedClassSpaceSize=32m -XX:ReservedCodeCacheSize=32m -XX:TieredStopAtLevel=1 -Djava.io.tmpdir=$TempRoot"

if (-not (Test-Path $PythonPath)) {
    throw "Project environment is missing. Run scripts/bootstrap.ps1 first."
}

Push-Location $RepoRoot
try {
    & $PythonPath -m ruff check src tests
    if ($LASTEXITCODE -ne 0) { throw "ruff failed." }

    $PytestTemp = Join-Path $RunRoot "pytest-temp"
    $PytestCache = Join-Path $RunRoot "pytest-cache"
    & $PythonPath -m pytest -q --basetemp $PytestTemp -o "cache_dir=$PytestCache"
    if ($LASTEXITCODE -ne 0) { throw "pytest failed." }

    if (-not $SkipEval) {
        & $PythonPath -m rag.eval
        if ($LASTEXITCODE -ne 0) { throw "RAG evaluation failed." }

        & $PythonPath -m rag.agent.eval
        if ($LASTEXITCODE -ne 0) { throw "Agent evaluation failed." }
    }

    if (-not $SkipJava) {
        $MavenRepo = Join-Path $CacheRoot "m2"
        & mvn -f (Join-Path $RepoRoot "gateway\pom.xml") `
            -s (Join-Path $RepoRoot "gateway\settings.xml") `
            "-Dmaven.repo.local=$MavenRepo" verify
        if ($LASTEXITCODE -ne 0) { throw "Maven verification failed." }
    }
}
finally {
    Pop-Location
}

Write-Host "All requested verification gates passed."
