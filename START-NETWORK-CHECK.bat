@echo off
cd /d "%~dp0"
set "BRAINOUT_NETCHECK_SCRIPT=%~dp0network-check.ps1"
powershell.exe -NoProfile -Command "try { $arguments = '-NoProfile -ExecutionPolicy Bypass -File ' + [char]34 + $env:BRAINOUT_NETCHECK_SCRIPT + [char]34; $p = Start-Process powershell.exe -Verb RunAs -ArgumentList $arguments -PassThru -Wait; exit $p.ExitCode } catch { Write-Host 'Windows administrator permission was not granted.'; exit 1 }"
echo.
echo The JSON report is in this folder. If Windows permission was cancelled, no new report was created.
pause
