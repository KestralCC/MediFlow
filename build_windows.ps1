<#
 Builds MediFlow for Windows 10/11 (run in PowerShell from the project root).
   .\build_windows.ps1                 -> dist\MediFlow\MediFlow.exe  (+ portable zip)
   .\build_windows.ps1 -Installer      -> also builds the Inno Setup installer (needs Inno Setup 6)
#>
param(
    [switch]$Installer,
    [ValidateSet("gpl", "lgpl")][string]$FFmpegFlavor = "gpl",
    [switch]$SkipTests
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$version = (Select-String -Path "src\version.py" -Pattern '"(.+)"').Matches[0].Groups[1].Value

python -m venv .venv-build
& .\.venv-build\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt

if (-not $SkipTests) {
    $env:QT_QPA_PLATFORM = "offscreen"
    python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
}
if (-not (Test-Path "ffmpeg\ffmpeg.exe")) { & .\tools\fetch_ffmpeg.ps1 -Flavor $FFmpegFlavor }

pyinstaller --noconfirm --clean mediflow.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

# Smoke test of the packaged program (GUI exe: the result is its exit code)
$p = Start-Process -FilePath "dist\MediFlow\MediFlow.exe" -ArgumentList "--selftest" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Packaged executable self-test failed (exit code $($p.ExitCode))" }

Compress-Archive -Path "dist\MediFlow\*" -DestinationPath "dist\MediFlow-$version-portable-win64.zip" -Force

if ($Installer) {
    $iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
    if (-not $iscc) { $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" }
    & $iscc "/DMyAppVersion=$version" "installer\mediflow.iss"
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
}
Write-Host "Done. Output in .\dist"
