@echo off
setlocal
if not exist "%LOCALAPPDATA%\AEMCP\runtime\node_modules\@kumoproductions\mcp-aftereffects\dist\index.js" (
  echo After Effects MCP runtime not found. Run install.bat first.
  pause
  exit /b 3
)
py -3 -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0check_connection.py"
  goto done
)
python -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  python "%~dp0check_connection.py"
  goto done
)
echo Python 3.11+ was not found. Install Python from https://www.python.org/downloads/windows/
pause
exit /b 1
:done
set "CHECK_RESULT=%ERRORLEVEL%"
pause
exit /b %CHECK_RESULT%
