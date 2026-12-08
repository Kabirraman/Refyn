param([switch]$ShowToken)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    . (Join-Path $PSScriptRoot 'scripts/environment.ps1')
    if ($ShowToken) {
        Read-RefynToken
        return
    }

    foreach ($command in 'git', 'node', 'npm.cmd') {
        if (!(Get-Command $command -ErrorAction SilentlyContinue)) { throw "Install $command and restart VS Code." }
    }
    $nodeVersion = (& node --version)
    if ($LASTEXITCODE -or $nodeVersion -notmatch '^v([0-9]+\.[0-9]+\.[0-9]+)' -or [version]$Matches[1] -lt [version]'20.9') {
        throw 'Install Node.js 20.9 or newer. Node.js 24 is recommended.'
    }

    $python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    if (!(Test-Path $python)) {
        if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv .venv }
        else { & python -m venv .venv }
        if ($LASTEXITCODE) { throw 'Could not create .venv. Install Python 3.12 or newer.' }
    }
    & $python -c 'import sys; sys.exit(sys.version_info < (3,12))'
    if ($LASTEXITCODE) { throw 'The .venv interpreter must be Python 3.12 or newer.' }
    & $python -m pip install --disable-pip-version-check -r backend/requirements.txt
    if ($LASTEXITCODE) { throw 'Backend dependency installation failed.' }
    & $python -m pip check
    if ($LASTEXITCODE) { throw 'Backend dependency check failed.' }
    if (!(Test-Path frontend/node_modules) -or !(Test-Path frontend/node_modules/.package-lock.json)) {
        & npm.cmd --prefix frontend ci
        if ($LASTEXITCODE) { throw 'Frontend dependency installation failed.' }
    } else {
        & npm.cmd --prefix frontend ls --depth=0 --silent
        if ($LASTEXITCODE) {
            & npm.cmd --prefix frontend ci
            if ($LASTEXITCODE) { throw 'Frontend dependency repair failed.' }
        }
    }

    & (Join-Path $PSScriptRoot 'scripts/setup-scanners.ps1')

    $needsEnv = !(Test-Path .env)
    $config = if ($needsEnv) {
        (Get-Content .env.example -Raw) -replace '(?m)^DATABASE_URL=[^\r\n]*', 'DATABASE_URL=sqlite:///./refyn-dev.sqlite3' -replace '(?m)^REFYN_APPROVED_REPOS=[^\r\n]*', 'REFYN_APPROVED_REPOS=pypa/sampleproject'
    } else { Get-Content .env -Raw -Encoding UTF8 }

    if (!$env:REFYN_TOKEN_OWNERS -and $config -notmatch '(?m)^\s*REFYN_TOKEN_OWNERS\s*=[ \t]*(?!.*REPLACE_WITH_SHA256_DIGEST)[^\r\n\s]') {
        if (Test-Path .refyn-local-token) {
            $token = Read-RefynToken
        } else {
            $random = [Security.Cryptography.RandomNumberGenerator]::Create()
            try {
                $bytes = New-Object byte[] 32
                $random.GetBytes($bytes)
            } finally { $random.Dispose() }
            $token = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
            Initialize-RefynWindowsSecurity
            $token | ConvertTo-SecureString -AsPlainText -Force | ConvertFrom-SecureString | Set-Content -Encoding ascii .refyn-local-token
        }
        $sha = [Security.Cryptography.SHA256]::Create()
        try {
            $digest = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::ASCII.GetBytes($token))).Replace('-', '').ToLowerInvariant()
        } finally { $sha.Dispose() }
        $entry = 'REFYN_TOKEN_OWNERS={"' + $digest + '":"local-operator"}'
        if ($config -match '(?m)^\s*REFYN_TOKEN_OWNERS\s*=') {
            $config = $config -replace '(?m)^\s*REFYN_TOKEN_OWNERS\s*=[^\r\n]*', $entry
        } else { $config += "`r`n$entry`r`n" }
        $needsEnv = $true
        Write-Host 'Local operator configured. Run token.bat to copy its access token.'
    }
    if ($needsEnv) { [IO.File]::WriteAllText((Join-Path $PSScriptRoot '.env'), $config) }
    Import-RefynEnvironment
    & $python -m scripts.local_check migrate
    if ($LASTEXITCODE) { throw 'Database migration failed.' }
    Write-Host 'Refyn setup complete. Run start.bat to launch all services.'
} finally {
    Pop-Location
}
