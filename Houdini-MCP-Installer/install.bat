@echo off
setlocal
cd /d "%~dp0"
echo Houdini MCP installer - Windows x64
echo Requires Python 3.11+ and an installed Houdini 20.5+.
py -3 -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0install.py"
  goto done
)
python -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  python "%~dp0install.py"
  goto done
)
echo Python 3.11+ was not found. Install Python from https://www.python.org/downloads/windows/
echo Enable the Python launcher or Add Python to PATH, then run this BAT again.
pause
exit /b 1
:done
set "INSTALL_RESULT=%ERRORLEVEL%"
if not "%INSTALL_RESULT%"=="0" echo Installation failed. See the error above and install.log.
pause
exit /b %INSTALL_RESULT%
