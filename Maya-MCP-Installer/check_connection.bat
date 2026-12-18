@echo off
setlocal
if not exist "%LOCALAPPDATA%\MayaMCP\runtime\Scripts\python.exe" (
  echo Maya MCP runtime not found. Run install.bat first.
  pause
  exit /b 3
)
"%LOCALAPPDATA%\MayaMCP\runtime\Scripts\python.exe" "%~dp0check_connection.py"
set "CHECK_RESULT=%ERRORLEVEL%"
pause
exit /b %CHECK_RESULT%
