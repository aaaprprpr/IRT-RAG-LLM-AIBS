@echo off
setlocal
set "ps=powershell.exe"
where.exe /q pwsh.exe && set "ps=pwsh.exe"
"%ps%" -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0start.ps1"
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
exit /b %rc%
