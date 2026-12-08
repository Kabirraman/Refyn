param([ValidateSet('Start','Stop','Restart','Status','Token')][string]$Action = 'Start')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
. (Join-Path $PSScriptRoot 'environment.ps1')
Import-RefynEnvironment
if ($Action -eq 'Token') {
    $token = Read-RefynToken
    try {
        Set-Clipboard -Value $token -ErrorAction Stop
        Write-Host 'Access token copied to the clipboard.'
    } catch {
        Write-Warning 'Clipboard unavailable. Copy the token from this private terminal.'
        Write-Output $token
    }
    exit 0
}

$stateDir = if ($env:REFYN_LAUNCHER_STATE_DIR) { [IO.Path]::GetFullPath($env:REFYN_LAUNCHER_STATE_DIR) } else { Join-Path $root '.refyn-local' }
[IO.Directory]::CreateDirectory($stateDir) | Out-Null
$state = Join-Path $stateDir 'processes.json'
$python = Join-Path $root '.venv/Scripts/python.exe'
$api = "http://127.0.0.1:$env:REFYN_LOCAL_API_PORT"
$web = "http://127.0.0.1:$env:REFYN_LOCAL_WEB_PORT"
$browser = "http://localhost:$env:REFYN_LOCAL_WEB_PORT"

function Read-Tracked {
    if (Test-Path -LiteralPath $state) {
        $items = Get-Content -LiteralPath $state -Raw | ConvertFrom-Json
        foreach ($item in $items) { if ($item.pid -and $item.started) { $item } }
    }
}
function Find-TrackedProcess($record) {
    $process = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
    if ($process -and ("ticks-" + $process.StartTime.ToUniversalTime().Ticks) -eq $record.started) { $process }
}
function Write-Tracked($records) {
    $pending = "$state.tmp"
    [IO.File]::WriteAllText($pending, (ConvertTo-Json -InputObject @($records) -Compress))
    Move-Item -LiteralPath $pending -Destination $state -Force
}
function Stop-Refyn {
    foreach ($record in Read-Tracked) {
        if (Find-TrackedProcess $record) {
            & taskkill.exe /PID $record.pid /T /F *> $null
            if ($LASTEXITCODE -ne 0 -and (Find-TrackedProcess $record)) {
                throw "Could not stop Refyn $($record.service)."
            }
            Write-Host "Stopped Refyn $($record.service)."
        }
    }
    Write-Tracked @()
}
function Check-Http($uri) {
    try { return (Invoke-WebRequest -Uri $uri -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200 }
    catch { return $false }
}
function Assert-Port([int]$port) {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $port)
    try { $listener.Server.ExclusiveAddressUse = $true; $listener.Start() }
    catch { throw "Port $port is in use. Stop the existing service or choose another local port." }
    finally { $listener.Stop() }
}
function Start-Refyn {
    if (!(Test-Path -LiteralPath $python) -or !(Test-Path frontend/node_modules)) {
        throw 'Run setup.bat before starting Refyn.'
    }
    $tracked = @(Read-Tracked | Where-Object { Find-TrackedProcess $_ })
    if ($tracked.Count) {
        if ($tracked.Count -eq 3 -and (Check-Http "$api/api/v1/health/ready") -and (Check-Http "$web/api/v1/health/ready")) {
            Write-Host "Refyn is already running at $browser."
            if ($env:REFYN_NO_BROWSER -ne '1') { Start-Process $browser }
            return
        }
        throw 'Refyn is starting or partially running. Check status.bat or use restart.bat.'
    }
    Assert-Port $env:REFYN_LOCAL_API_PORT
    Assert-Port $env:REFYN_LOCAL_WEB_PORT
    & $python -m scripts.local_check migrate
    if ($LASTEXITCODE) { throw 'Refyn could not validate or migrate the configured database.' }

    $records = @()
    $shell = (Get-Process -Id $PID).Path
    try {
        foreach ($service in 'Api','Worker','Frontend') {
            $arguments = @('-NoProfile', '-ExecutionPolicy','Bypass','-File', ('"{0}"' -f (Join-Path $root 'start.ps1')), $service)
            $process = Start-Process -FilePath $shell -ArgumentList $arguments -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $stateDir "$service.log") -RedirectStandardError (Join-Path $stateDir "$service.err.log")
            $records += @{service=$service; pid=$process.Id; started=("ticks-" + $process.StartTime.ToUniversalTime().Ticks)}
            Write-Tracked $records
        }
        $deadline = (Get-Date).AddSeconds(90)
        do {
            foreach ($record in $records) {
                if (!(Find-TrackedProcess $record)) { throw "$($record.service) exited. See $stateDir/$($record.service).err.log." }
            }
            if ((Check-Http "$api/api/v1/health/ready") -and (Check-Http "$web/api/v1/health/ready") -and (Check-Http "$web/")) {
                & $python -m scripts.local_check worker *> $null
                if ($LASTEXITCODE -eq 0) {
                    Write-Host "Refyn is ready at $browser."
                    if ($env:REFYN_NO_BROWSER -ne '1') { Start-Process $browser }
                    return
                }
            }
            Start-Sleep -Seconds 1
        } while ((Get-Date) -lt $deadline)
        throw 'Startup timed out waiting for the API, frontend or worker. See logs in $stateDir.'
    } catch {
        Stop-Refyn
        throw
    }
}
function Show-Status {
    foreach ($service in 'Api','Frontend','Worker') {
        $record = Read-Tracked | Where-Object service -eq $service | Select-Object -First 1
        $owned = $record -and (Find-TrackedProcess $record)
        $healthy = switch ($service) {
            'Api' { Check-Http "$api/api/v1/health/ready" }
            'Frontend' { (Check-Http "$web/") -and (Check-Http "$web/api/v1/health/ready") }
            'Worker' {
                if (Test-Path -LiteralPath $python) {
                    & $python -m scripts.local_check worker *> $null
                    $LASTEXITCODE -eq 0
                } else { $false }
            }
        }
        $label = if ($healthy -and $service -eq 'Worker' -and !$owned) { 'recent heartbeat; no launcher-owned worker' } elseif ($healthy) { 'ready' } elseif ($owned) { 'running, readiness check failed' } else { 'unavailable' }
        $ownership = if ($owned) { " (launcher PID $($record.pid))" } else { '' }
        Write-Host "${service}: $label$ownership"
    }
    if (Test-Path -LiteralPath $python) { & $python -m scripts.local_check database }
    else { Write-Host 'Database check unavailable. Run setup.bat.' }
    Write-Host ("Gemini: " + $(if ($env:GEMINI_API_KEY) {'key configured'} else {'key missing'}))
    $backend = switch ($env:REFYN_EXECUTION_BACKEND) {
        'docker' { 'Docker configured; verification requires a functioning reviewed runner' }
        'docker_remote' { 'Remote Docker configured; verification requires the authenticated tunnel and exact fixture review' }
        'docker_actions' { 'GitHub Actions evidence configured; verification requires a signed receipt for the saved revision' }
        'trusted_local' { 'trusted local configured; exact operator review required' }
        default { 'pending' }
    }
    Write-Host "Runtime verification: $backend"
    if (Test-Path -LiteralPath $python) { & $python -m scripts.local_check scanners }
}

$guard = $null
try {
    $guard = [IO.File]::Open((Join-Path $stateDir 'launcher.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    switch ($Action) {
        'Start' { Start-Refyn }
        'Stop' { Stop-Refyn }
        'Restart' { Stop-Refyn; Start-Refyn }
        'Status' { Show-Status }
    }
} finally {
    if ($guard) { $guard.Dispose() }
}
