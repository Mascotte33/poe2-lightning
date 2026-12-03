@echo off
rem Starts the worker and the dashboard in their own windows.
cd /d "%~dp0"
start "poe2-lightning worker" cmd /c start_worker.bat
start "poe2-lightning dashboard" cmd /c start_dashboard.bat
