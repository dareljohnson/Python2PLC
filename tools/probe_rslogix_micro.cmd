@echo off
rem Run the RSLogix Micro probe. It needs Administrator because RSLogix Micro's
rem COM server refuses to start from a normal process on this machine.
setlocal
net session >nul 2>&1
if errorlevel 1 (
  echo RSLogix Micro's automation server needs Administrator.
  echo Right-click this file and choose "Run as administrator", or run it from
  echo an Administrator command prompt.
  pause
  exit /b 1
)
cscript //nologo "%~dp0probe_rslogix_micro.vbs" "%~dp0probe_rslogix_micro.txt"
echo.
echo The probe output is next to this script: probe_rslogix_micro.txt
pause
