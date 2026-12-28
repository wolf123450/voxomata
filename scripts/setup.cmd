@echo off
rem Gets the Python packages and speech models that Voxomata needs. Safe to run again, for example after an update.
setlocal
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
  echo Voxomata needs uv. Install it, open a new window and run this again:
  echo https://docs.astral.sh/uv/getting-started/installation/
  goto failed
)
echo Getting the Python packages and speech models. This is several GB the first time.
uv sync --frozen --no-dev %*
if errorlevel 1 goto failed
uv run --frozen --no-dev python setup_models.py
if errorlevel 1 goto failed
echo.
echo Ready. Open voxomata.exe in this folder.
pause
exit /b 0
:failed
echo.
echo Voxomata is not ready yet. See the message above.
pause
exit /b 1
