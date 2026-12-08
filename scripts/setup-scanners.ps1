$root = Join-Path $PSScriptRoot '../.refyn-local/scanners'
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force $root | Out-Null

function Get-ScannerAsset($name, $url, $digest) {
    $asset = Join-Path $root $name
    if (!(Test-Path -LiteralPath $asset)) {
        Invoke-WebRequest -Uri $url -OutFile $asset
    }
    if ((Get-FileHash -LiteralPath $asset -Algorithm SHA256).Hash -ne $digest) {
        throw "Checksum mismatch for $name"
    }
    return (Resolve-Path -LiteralPath $asset).Path
}

if (Get-Command java.exe -ErrorAction SilentlyContinue) {
    try {
        if (!(Test-Path (Join-Path $root 'pmd-bin-7.18.0/lib'))) {
            $archive = Get-ScannerAsset 'pmd-dist-7.18.0-bin.zip' 'https://github.com/pmd/pmd/releases/download/pmd_releases%2F7.18.0/pmd-dist-7.18.0-bin.zip' '2edb886669c91e1dee6b745beb2f9129a899e7f402a21ad616f034455c0af74a'
            Expand-Archive -LiteralPath $archive -DestinationPath $root -Force
        }
    } catch { Write-Warning "PMD setup unavailable. $_" }
}
if ([System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -eq 'X64') {
    try {
        $destination = Join-Path (Resolve-Path -LiteralPath $root).Path 'cppcheck-2.18.0'
        if (!(Get-ChildItem -LiteralPath $destination -Filter cppcheck.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1)) {
            $msi = Get-ScannerAsset 'cppcheck-2.18.0-x64-Setup.msi' 'https://github.com/danmar/cppcheck/releases/download/2.18.0/cppcheck-2.18.0-x64-Setup.msi' '651c14395b8f8b2f18b7c08ff27533142ecafd60b6be0dc123f92fbd873cb638'
            # Administrative extraction creates a project-local image without registering an installation.
            $process = Start-Process -FilePath "$env:SystemRoot\System32\msiexec.exe" -ArgumentList @('/a', ('"' + $msi + '"'), '/qn', ('TARGETDIR="' + $destination + '"')) -WindowStyle Hidden -Wait -PassThru
            if ($process.ExitCode) { throw "Cppcheck extraction exited with $($process.ExitCode)" }
        }
    } catch { Write-Warning "Cppcheck setup unavailable. $_" }
}
try {
    $semgrepPython = Join-Path $root 'semgrep-env/Scripts/python.exe'
    if (!(Test-Path -LiteralPath $semgrepPython)) {
        & (Join-Path $PSScriptRoot '../.venv/Scripts/python.exe') -m venv (Join-Path $root 'semgrep-env')
        if ($LASTEXITCODE) { throw 'Semgrep environment creation failed.' }
    }
    & $semgrepPython -m pip install --requirement (Join-Path $PSScriptRoot 'semgrep-windows.lock')
    if ($LASTEXITCODE) { throw 'Pinned Semgrep installation failed.' }
} catch { Write-Warning "Semgrep setup unavailable. $_" }
