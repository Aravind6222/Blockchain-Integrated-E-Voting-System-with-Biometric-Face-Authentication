@echo off
setlocal
cd /d "%~dp0"

python -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1
if errorlevel 1 (
    echo Python 3.12 or newer is required but was not found on PATH.
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo Unable to create the virtual environment.
        exit /b 1
    )
)

echo Installing dependencies...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
    echo Unable to install dependencies.
    exit /b 1
)

echo Applying database migrations...
".venv\Scripts\python.exe" manage.py migrate --noinput
if errorlevel 1 (
    echo Database migration failed.
    exit /b 1
)

".venv\Scripts\python.exe" manage.py shell -v 0 -c "import sys; from django.contrib.auth.models import User; sys.exit(not User.objects.filter(is_superuser=True).exists())"
if errorlevel 1 (
    echo Create the administrator account. Choose a strong password.
    ".venv\Scripts\python.exe" manage.py createsuperuser
    if errorlevel 1 exit /b 1
)

echo Starting E-Voting at http://127.0.0.1:8000/
".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000 --insecure