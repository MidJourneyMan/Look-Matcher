@echo off
rem Look Matcher installer for Windows. Run it from the Look Matcher folder. Safe to run again:
rem every step is skipped when it is already done.
setlocal
cd /d "%~dp0"

set PY=
where py >nul 2>nul && py -3.12 -c "" >nul 2>nul && set PY=py -3.12
if not defined PY where python >nul 2>nul && set PY=python
if not defined PY (
  echo Python 3.11 or newer is needed: https://www.python.org/downloads/
  exit /b 1
)

if not exist .venv\Scripts\python.exe (
  echo Creating the Python environment in .venv
  %PY% -m venv .venv || exit /b 1
)
.venv\Scripts\python -m pip install --upgrade pip || exit /b 1
.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cu130 || exit /b 1
.venv\Scripts\python -m pip install -e . || exit /b 1

.venv\Scripts\lookmatcher install %* || exit /b 1
.venv\Scripts\lookmatcher skill
echo.
echo Look Matcher is installed. Next: connect it to Perplexity (README, "Connect it to Perplexity").
