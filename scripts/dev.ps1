param(
    [ValidateSet("Migrate", "Api", "Worker", "Frontend", "Purge")]
    [string]$Service = "Api"
)
$ErrorActionPreference = "Stop"
Push-Location (Join-Path $PSScriptRoot "..")
try {
    . (Join-Path $PSScriptRoot 'environment.ps1')
    Import-RefynEnvironment
    if ($Service -ne "Frontend" -and !(Test-Path .venv/Scripts/python.exe)) {
        throw "Run .\setup.ps1 to create the local Python virtual environment."
    }
    if ($Service -eq "Api" -and !$env:REFYN_TOKEN_OWNERS) {
        throw "Run .\setup.ps1 to configure a local operator or set REFYN_TOKEN_OWNERS."
    }
    switch ($Service) {
        "Migrate" { & .venv/Scripts/python -m alembic upgrade head }
        "Api" { & .venv/Scripts/python -m uvicorn backend.refyn.api:create_app --factory --host 127.0.0.1 --port $env:REFYN_LOCAL_API_PORT }
        "Worker" { & .venv/Scripts/python -m backend.refyn.worker }
        "Purge" { & .venv/Scripts/python -m backend.refyn.worker --purge-deleted }
        "Frontend" { npm.cmd --prefix frontend run dev -- --hostname 127.0.0.1 --port $env:REFYN_LOCAL_WEB_PORT }
    }
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
