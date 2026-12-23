# Run tools/kipps_setup.py with the Kipps key decrypted from the local DPAPI file.
# The key exists only in this process's environment and is never printed.
#   .\tools\Invoke-KippsSetup.ps1          # dry run (read-only)
#   .\tools\Invoke-KippsSetup.ps1 -Audit   # read-only workspace audit (templates, agents, workflows, voicebots)
#   .\tools\Invoke-KippsSetup.ps1 -Apply   # create missing custom fields and tags
param([switch]$Apply, [switch]$Audit)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$keyFile = Join-Path $root '.env.kipps.xml'
$previous = $env:KIPPS_API_KEY
$secret = $null
try {
    if (-not $env:KIPPS_API_KEY) {
        if (-not (Test-Path -LiteralPath $keyFile)) { throw "Set KIPPS_API_KEY or create $keyFile" }
        $secret = Import-Clixml -LiteralPath $keyFile
        $plain = [System.Net.NetworkCredential]::new('', $secret).Password.Trim() -replace '^Api-Key\s+', ''
        $env:KIPPS_API_KEY = $plain
    }
    $python = Join-Path $root 'backend\.venv\Scripts\python.exe'
    $argsList = @((Join-Path $PSScriptRoot 'kipps_setup.py'))
    if ($Audit) { $argsList += '--audit' }
    if ($Apply) { $argsList += '--apply' }
    & $python @argsList
    exit $LASTEXITCODE
} finally {
    $env:KIPPS_API_KEY = $previous
    if ($secret) { $secret.Dispose() }
}
