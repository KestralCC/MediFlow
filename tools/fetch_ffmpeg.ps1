<#
 Downloads a Windows FFmpeg build into ./ffmpeg so that PyInstaller bundles it.
   -Flavor gpl   (default) includes libx264/libx265 (H.264/H.265 software encoders). GPL v3 build.
   -Flavor lgpl  LGPL build: no libx264/libx265; MediFlow then offers the other available encoders.
 Builds come from https://github.com/BtbN/FFmpeg-Builds . Read docs in THIRD_PARTY_NOTICES.md
 before redistributing the result.
#>
param(
    [ValidateSet("gpl", "lgpl")][string]$Flavor = "gpl",
    [string]$Destination = (Join-Path $PSScriptRoot "..\ffmpeg")
)
$ErrorActionPreference = "Stop"
$name = "ffmpeg-master-latest-win64-$Flavor"
$url  = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/$name.zip"
$zip  = Join-Path $env:TEMP "$name.zip"
$work = Join-Path $env:TEMP "$name-extract"

Write-Host "Downloading $url"
Invoke-WebRequest -Uri $url -OutFile $zip
if (Test-Path $work) { Remove-Item -Recurse -Force $work }
Expand-Archive -Path $zip -DestinationPath $work

$root = Join-Path $work $name
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
Copy-Item (Join-Path $root "bin\ffmpeg.exe")  $Destination -Force
Copy-Item (Join-Path $root "bin\ffprobe.exe") $Destination -Force
Copy-Item (Join-Path $root "LICENSE.txt")     $Destination -Force -ErrorAction SilentlyContinue

$version = (& (Join-Path $Destination "ffmpeg.exe") -version | Select-Object -First 1)
@"
This folder contains an unmodified FFmpeg build downloaded from:
  $url
Version string: $version
Flavor: $Flavor
FFmpeg source code: https://ffmpeg.org/download.html  (build scripts and patches: https://github.com/BtbN/FFmpeg-Builds)
License: see LICENSE.txt in this folder.
"@ | Set-Content -Encoding UTF8 (Join-Path $Destination "FFMPEG-SOURCE.txt")
Write-Host "FFmpeg ready in $Destination ($version)"
