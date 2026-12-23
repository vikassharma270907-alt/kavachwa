# Grab key frames from the recorded clips into one contact sheet for review.
# Usage: powershell -File contact_sheet.ps1 "clip.mp4:seconds" ... -Out sheet.png
param(
    [Parameter(Mandatory = $true, ValueFromRemainingArguments = $true)][string[]]$Frames,
    [string]$Out = "contact_sheet.png"
)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "clips")
$files = @()
$i = 0
foreach ($spec in $Frames) {
    $clip, $at = $spec -split ":", 2
    $i++
    $png = "sheet_{0}.png" -f $i
    ffmpeg -y -loglevel error -ss $at -i $clip -frames:v 1 -vf "scale=960:540" $png
    $files += $png
}
$inputs = @()
foreach ($f in $files) { $inputs += @("-i", $f) }
$n = $files.Count
$layout = @()
for ($k = 0; $k -lt $n; $k++) {
    $col = $k % 2
    $row = [math]::Floor($k / 2)
    $x = if ($col -eq 0) { "0" } else { "w0" }
    $y = if ($row -eq 0) { "0" } else { (@("h0") * $row) -join "+" }
    $layout += "${x}_${y}"
}
$labels = ($files | ForEach-Object -Begin { $j = 0 } -Process { "[$j]"; $j++ }) -join ""
ffmpeg -y -loglevel error @inputs -filter_complex "${labels}xstack=inputs=${n}:layout=$($layout -join '|'):fill=black" $Out
Write-Output "wrote $Out from $n frames"
