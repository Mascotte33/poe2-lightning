@echo off
rem poe2-lightning dashboard. Opens http://localhost:8501
cd /d "%~dp0"
.venv\Scripts\python -m alembic upgrade head || exit /b 1
.venv\Scripts\python -m streamlit run poe2_lightning\dashboard.py
