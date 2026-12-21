@echo off
title BRAVO - Iniciando Servidor de Produccion
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-prod.ps1"
