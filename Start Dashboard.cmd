@echo off
setlocal
cd /d "%~dp0"
if exist "D:\python.exe" (
  "D:\python.exe" dashboard.py %*
) else (
  py -3.15 dashboard.py %*
)
if errorlevel 1 pause
