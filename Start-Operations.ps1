# Start the local review UI with read-only Kipps checks by default.
param([string]$Reviewer = 'Vikas Sharma', [string]$ApprovedTemplate)
$ErrorActionPreference = 'Stop'
$previous = $env:KIPPS_AUTHORIZATION
$secret = $null
try {
    if (-not $previous) {
        $secret = Import-Clixml -LiteralPath (Join-Path $PSScriptRoot '.env.kipps.xml')
        $env:KIPPS_AUTHORIZATION = 'Api-Key ' + ([System.Net.NetworkCredential]::new('', $secret).Password.Trim() -replace '^Api-Key\s+', '')
    }
    $flags = @()
    if ($ApprovedTemplate) { $flags = @('--approved-template', $ApprovedTemplate) }
    python -u "$PSScriptRoot\operations.py" --live --reviewer $Reviewer @flags
} finally {
    $env:KIPPS_AUTHORIZATION = $previous
    if ($secret) { $secret.Dispose() }
}
