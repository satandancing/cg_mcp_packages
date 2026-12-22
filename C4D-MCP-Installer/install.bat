@echo off
setlocal
cd /d "%~dp0"
echo Cinema 4D MCP installer - Windows x64
echo Configures Maxon's built-in Cinema 4D MCP Server for Codex.
echo Requires Python 3.11+ and Cinema 4D 2026.4+.
py -3 -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0install.py" %*
  goto done
)
python -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  python "%~dp0install.py" %*
  goto done
)
echo Python 3.11+ was not found. Install Python from https://www.python.org/downloads/windows/
echo Enable the Python launcher or Add Python to PATH, then run this BAT again.
pause
exit /b 1
:done
set "INSTALL_RESULT=%ERRORLEVEL%"
if not "%INSTALL_RESULT%"=="0" echo Installation failed. See the error above and install.log.
echo %* | findstr /i /c:"--no-pause" >nul
if errorlevel 1 pause
exit /b %INSTALL_RESULT%
