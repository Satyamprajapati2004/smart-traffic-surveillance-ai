@echo off
REM One-time setup on Windows. Run from the project folder (double-click or from cmd).
setlocal
where python >nul 2>nul || (echo Python not found. Install Python 3.11 from python.org and tick "Add to PATH". & exit /b 1)
if not exist venv (python -m venv venv || exit /b 1)
call venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt || (echo. & echo pip install failed - see docs\INSTALLATION.md ^(Troubleshooting^). & exit /b 1)
if not exist .env copy .env.example .env >nul
python manage.py makemigrations traffic
python manage.py migrate || exit /b 1
echo.
echo Create your administrator account:
python manage.py createsuperuser
python verify_setup.py
echo.
echo Setup finished. Start the app with run_server.bat
endlocal
