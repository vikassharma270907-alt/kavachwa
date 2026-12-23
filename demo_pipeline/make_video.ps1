# Rebuild the deck and render the demo video in one go.
# Usage (from demo_pipeline): powershell -ExecutionPolicy Bypass -File make_video.ps1 [-NoVideo]
param([switch]$NoVideo)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

& $py build_deck.py
if ($LASTEXITCODE -ne 0) { throw "build_deck.py failed" }

$renderArgs = @("render_video.py")
if ($NoVideo) { $renderArgs += "--no-video" }
& $py @renderArgs
if ($LASTEXITCODE -ne 0) { throw "render_video.py failed" }

if (-not $NoVideo) {
    ffprobe -v error -show_entries format=duration:stream=codec_type,codec_name,width,height -of compact FINAL_DEMO_VIDEO.mp4
}
