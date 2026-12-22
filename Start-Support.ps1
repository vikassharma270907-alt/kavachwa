# Start in the foreground using the local Windows user's encrypted developer key.
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
$previous = $env:KIPPS_AUTHORIZATION
$secret = $null
try {
    if (-not $env:KIPPS_AGENT_UUID) {
        $env:KIPPS_AGENT_UUID = Read-Host 'Kipps WhatsApp agent UUID'
    }
    if (-not $env:KIPPS_TEST_PHONE) {
        $env:KIPPS_TEST_PHONE = Read-Host 'Authorized test sender in E.164 format'
    }
    if (-not $env:KIPPS_REVIEWER) {
        $env:KIPPS_REVIEWER = Read-Host 'Exact Kipps staff name for delivery disputes'
    }
    if (-not $previous) {
        $secret = Import-Clixml -LiteralPath '.env.kipps.xml'
        $env:KIPPS_AUTHORIZATION = 'Api-Key ' + ([System.Net.NetworkCredential]::new('', $secret).Password.Trim() -replace '^Api-Key\s+', '')
    }
    python -u auto_support.py
} finally {
    $env:KIPPS_AUTHORIZATION = $previous
    if ($secret) { $secret.Dispose() }
    Pop-Location
}
