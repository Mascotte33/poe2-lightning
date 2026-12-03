@echo off
rem Starts the worker and the dashboard in their own windows (kept open so errors stay readable).
cd /d "%~dp0"
rem Migrate once here so the two windows do not race on a pending migration.
.venv\Scripts\python -m alembic upgrade head || (pause & exit /b 1)
start "poe2-lightning worker" cmd /k start_worker.bat
start "poe2-lightning dashboard" cmd /k start_dashboard.bat
