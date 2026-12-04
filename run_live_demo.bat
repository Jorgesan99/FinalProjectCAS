@echo off
rem Live demo of the CAS project: one email, one GPT reply, one Claude review (see dashboard\LIVE_DEMO.md).
rem The first run creates a Python virtual environment in %LOCALAPPDATA%\cas-live-demo and installs the packages
rem of dashboard\live_demo_requirements.txt (a few minutes, internet needed). Later runs start the page at once.
rem The API keys are read by the page from .env in this folder; this file never reads or shows them.
setlocal
cd /d "%~dp0"
set "DEMO_HOME=%LOCALAPPDATA%\cas-live-demo"
set "VENV=%DEMO_HOME%\venv"
set "CAS_SCRATCH=%DEMO_HOME%\scratch"
set "PYTHONDONTWRITEBYTECODE=1"
set "PORT=8502"

if exist "%VENV%\.installed" goto run

set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY python --version >nul 2>nul && set "PY=python"
if not defined PY goto nopython
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || goto oldpython

echo Creating the demo environment in %VENV% (first run only, a few minutes)...
%PY% -m venv "%VENV%" || goto fail
"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check --quiet --upgrade pip
"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check -r dashboard\live_demo_requirements.txt || goto fail
echo ok> "%VENV%\.installed"

:run
if not exist ".env" echo WARNING: no .env in this folder; the page needs OPENAI_API_KEY and ANTHROPIC_API_KEY in it.
echo.
echo Live demo: http://localhost:%PORT%  (the browser opens in a few seconds; close this window to stop the demo)
echo.
start "" /min cmd /c "ping -n 6 127.0.0.1 >nul & start http://localhost:%PORT%"
"%VENV%\Scripts\python.exe" -m streamlit run dashboard\live_demo.py --server.port %PORT% --server.address localhost --server.headless true --browser.gatherUsageStats false --client.toolbarMode minimal
goto end

:nopython
echo Python 3 was not found. Install it once, for example with:
echo     winget install -e --id Python.Python.3.12
echo or from https://www.python.org/downloads/ (tick "Add python.exe to PATH"), then run this file again.
pause
goto end

:oldpython
echo The live demo needs Python 3.10 or newer. Install it with:
echo     winget install -e --id Python.Python.3.12
echo then run this file again.
pause
goto end

:fail
echo The setup failed: see the messages above (the first run needs an internet connection).
echo Run this file again after fixing the problem.
pause

:end
endlocal
