@echo off
rem poe2-lightning background worker. Restarts after a crash; Ctrl+C stops it.
cd /d "%~dp0"
.venv\Scripts\python -m alembic upgrade head || exit /b 1
:loop
.venv\Scripts\python -m poe2_lightning.worker
set RC=%ERRORLEVEL%
if %RC%==0 exit /b 0
if %RC%==3 (echo Another worker is already running. & exit /b 3)
echo Worker exited with code %RC%, restarting in 30 s...
timeout /t 30 /nobreak >nul
goto loop
