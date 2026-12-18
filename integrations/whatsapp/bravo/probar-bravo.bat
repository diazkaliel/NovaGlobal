@echo off
cd /d "%~dp0"
python -B simulador.py
if errorlevel 1 pause
