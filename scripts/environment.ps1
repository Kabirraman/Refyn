function Initialize-RefynWindowsSecurity {
    if ($PSVersionTable.PSEdition -eq 'Desktop') {
        # CMD can be launched from pwsh and inherit a PSModulePath containing Core modules.
        Import-Module (Join-Path $PSHOME 'Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1') -ErrorAction Stop
    }
}

function Import-RefynEnvironment {
    if (Test-Path -LiteralPath .env) {
        foreach ($line in Get-Content -LiteralPath .env -Encoding UTF8) {
            if ($line -match '^\s*([A-Z][A-Z0-9_]*)\s*=\s*(.*)$' -and $null -eq [Environment]::GetEnvironmentVariable($Matches[1])) {
                $name, $value = $Matches[1], $Matches[2].Trim()
                if ($value.Length -ge 2 -and ($value[0] -eq '"' -or $value[0] -eq "'") -and $value[0] -eq $value[-1]) {
                    $value = $value.Substring(1, $value.Length - 2)
                }
                [Environment]::SetEnvironmentVariable($name, $value)
            }
        }
    }
    if (!$env:DATABASE_URL) { $env:DATABASE_URL = 'sqlite:///./refyn-dev.sqlite3' }
    if (!$env:REFYN_LOCAL_API_PORT) { $env:REFYN_LOCAL_API_PORT = 8000 }
    if (!$env:REFYN_LOCAL_WEB_PORT) { $env:REFYN_LOCAL_WEB_PORT = 3000 }
    if (!$env:REFYN_API_ORIGIN) { $env:REFYN_API_ORIGIN = "http://127.0.0.1:$env:REFYN_LOCAL_API_PORT" }
}

function Read-RefynToken {
    Initialize-RefynWindowsSecurity
    if (!(Test-Path -LiteralPath .refyn-local-token)) { throw 'No Windows-encrypted token exists. Use your existing operator token.' }
    $secret = Get-Content -LiteralPath .refyn-local-token | ConvertTo-SecureString
    [System.Net.NetworkCredential]::new('', $secret).Password
}
