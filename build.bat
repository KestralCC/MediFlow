@echo off
rem Builds MediFlow for Windows. Double-click, or run from a terminal:
rem   build.bat               -> dist\MediFlow\MediFlow.exe + portable zip
rem   build.bat -Installer    -> also builds the installer (needs Inno Setup 6)
rem   build.bat -SkipTests    -> skip the test run
rem Any argument is passed to build_windows.ps1.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "build_windows.ps1" %*
if errorlevel 1 (
    echo.
    echo Build failed. See the messages above.
) else (
    echo.
    echo Build finished. Output is in the dist folder.
)
pause
