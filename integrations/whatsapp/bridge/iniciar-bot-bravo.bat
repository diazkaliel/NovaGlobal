@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================================
echo    BRAVO - Bot WhatsApp de Pedidos (Conexion por QR)
echo ========================================================
echo.

if not exist "node_modules" (
    echo Instalando dependencias de Node.js por primera vez...
    call npm install
    if errorlevel 1 (
        echo Error instalando dependencias. Revisa tu conexion a internet.
        pause
        exit /b 1
    )
)

echo Iniciando puente WhatsApp para Bravo...
echo Asegurate de tener corriendo el backend FastAPI (start-all.ps1).
echo.
node "%~dp0index.js"
pause
