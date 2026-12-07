param(
    [ValidateSet('Api', 'Worker', 'Frontend', 'Migrate', 'Purge')]
    [string]$Service = 'Api'
)
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'scripts/dev.ps1') $Service
exit $LASTEXITCODE
