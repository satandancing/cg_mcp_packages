@echo off
setlocal
"%LOCALAPPDATA%\HoudiniMCP\runtime\Scripts\python.exe" "%~dp0check_connection.py"
set "CHECK_RESULT=%ERRORLEVEL%"
pause
exit /b %CHECK_RESULT%
