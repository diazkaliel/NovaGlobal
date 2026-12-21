<#
.SYNOPSIS
    Arranque de PRODUCCIÓN para el Notebook Servidor (Bravo / NovaGlobal).
.DESCRIPTION
    A diferencia de start-all.ps1 (desarrollo):
    - Corre FastAPI sin --reload (estable, sin reinicios accidentales).
    - Sirve el frontend compilado (dist/) mediante Vite preview en lugar de dev server.
    - Reinicia limpiamente el puente WhatsApp (Baileys) con auto-recuperación ante caídas.
    - Levanta túneles Cloudflare cerrando instancias huérfanas previas.
#>
$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "   BRAVO / NOVAGLOBAL - INICIO EN MODO PRODUCCION       " -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan

# 1. Cargar variables de entorno desde nova/backend/.env
$EnvFile = Join-Path $ProjectRoot "nova\backend\.env"
if (-not (Test-Path $EnvFile)) {
    Write-Error "No se encontró $EnvFile. Crea el .env de producción antes de iniciar."
    exit 1
}

Get-Content $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
        $parts = $line.Split("=", 2)
        [System.Environment]::SetEnvironmentVariable($parts[0].Trim(), $parts[1].Trim(), "Process")
    }
}

if ($env:ENVIRONMENT -ne "production") {
    Write-Host "ADVERTENCIA: ENVIRONMENT no es 'production' en .env (actual: '$($env:ENVIRONMENT)')." -ForegroundColor Yellow
}

# 2. Backend FastAPI (SIN --reload)
$BackendDir = Join-Path $ProjectRoot "nova\backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$PythonBin = if (Test-Path $VenvPython) { $VenvPython } else { "python" }

Write-Host "1. Iniciando Backend FastAPI en modo producción (puerto 8000)..." -ForegroundColor Green
$BackendCmd = "`$host.ui.RawUI.WindowTitle = '[PROD] Backend FastAPI (:8000)'; Set-Location '$BackendDir'; while (`$true) { & '$PythonBin' -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers; Write-Host '[PROD] Backend detenido. Reiniciando en 5s...' -ForegroundColor Yellow; Start-Sleep -Seconds 5 }"
Start-Process powershell.exe -WorkingDirectory "$BackendDir" -ArgumentList "-ExecutionPolicy", "Bypass", "-NoExit", "-Command", "$BackendCmd"

# 3. Frontend compilado (dist/ en puerto 5173)
$FrontendDir = Join-Path $ProjectRoot "nova\frontend"
$DistIndex = Join-Path $FrontendDir "dist\index.html"
if (-not (Test-Path $DistIndex)) {
    Write-Host "   Compilando frontend de producción (dist/ no encontrado)..." -ForegroundColor Yellow
    Push-Location $FrontendDir
    try {
        npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw "Falló npm run build" }
    } finally {
        Pop-Location
    }
}

Write-Host "2. Iniciando Frontend compilado (dist/ en puerto 5173)..." -ForegroundColor Green
$FrontendCmd = "`$host.ui.RawUI.WindowTitle = '[PROD] Frontend dist/ (:5173)'; Set-Location '$FrontendDir'; while (`$true) { npm.cmd run preview -- --host 0.0.0.0 --port 5173 --strictPort; Write-Host '[PROD] Frontend detenido. Reiniciando en 5s...' -ForegroundColor Yellow; Start-Sleep -Seconds 5 }"
Start-Process powershell.exe -WorkingDirectory "$FrontendDir" -ArgumentList "-ExecutionPolicy", "Bypass", "-NoExit", "-Command", "$FrontendCmd"

# 4. Túneles Cloudflare
$Tunnel1Token = $env:CLOUDFLARE_TUNNEL_TOKEN_NOVA
$Tunnel2Token = $env:CLOUDFLARE_TUNNEL_TOKEN_BRAVO
$CloudflaredPath = Join-Path $ProjectRoot "cloudflared.exe"

if (Test-Path $CloudflaredPath) {
    Get-Process -Name "cloudflared" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500

    if ($Tunnel1Token) {
        Write-Host "3. Iniciando Túnel Cloudflare (Nova)..." -ForegroundColor Green
        $Tunnel1Cmd = "`$host.ui.RawUI.WindowTitle = '[PROD] Tunel Cloudflare (Nova)'; Set-Location '$ProjectRoot'; & '$CloudflaredPath' tunnel run --token $Tunnel1Token"
        Start-Process powershell.exe -WorkingDirectory "$ProjectRoot" -ArgumentList "-ExecutionPolicy", "Bypass", "-NoExit", "-Command", "$Tunnel1Cmd"
    }

    if ($Tunnel2Token) {
        Write-Host "4. Iniciando Túnel Cloudflare (Bravo)..." -ForegroundColor Green
        $Tunnel2Cmd = "`$host.ui.RawUI.WindowTitle = '[PROD] Tunel Cloudflare (Bravo)'; Set-Location '$ProjectRoot'; & '$CloudflaredPath' tunnel run --token $Tunnel2Token"
        Start-Process powershell.exe -WorkingDirectory "$ProjectRoot" -ArgumentList "-ExecutionPolicy", "Bypass", "-NoExit", "-Command", "$Tunnel2Cmd"
    }
} else {
    Write-Host "Aviso: cloudflared.exe no encontrado en la raíz del proyecto." -ForegroundColor DarkYellow
}

# 5. Puente WhatsApp Bravo (Baileys QR con supervisión y sin instancias duplicadas)
$EnableWhatsAppBridge = ($env:ENABLE_WHATSAPP_BRIDGE -ne "false")
$BridgeDir = Join-Path $ProjectRoot "integrations\whatsapp\bridge"
$BridgeEntry = Join-Path $BridgeDir "index.js"
if ($EnableWhatsAppBridge -and (Test-Path $BridgeEntry)) {
    if (Get-Command node -ErrorAction SilentlyContinue) {
        Get-CimInstance Win32_Process -Filter "Name='node.exe'" -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -like "*integrations\whatsapp\bridge*index.js*" } |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Start-Sleep -Milliseconds 400
        Write-Host "5. Iniciando Bot WhatsApp Bravo (Baileys QR)..." -ForegroundColor Green
        $BridgeCmd = "`$host.ui.RawUI.WindowTitle = '[PROD] Bot WhatsApp Bravo (QR)'; Set-Location '$BridgeDir'; Start-Sleep -Seconds 4; if (-not (Test-Path 'node_modules')) { npm.cmd ci }; while (`$true) { node `"$BridgeEntry`"; Write-Host '[PROD] Puente WhatsApp detenido. Reiniciando en 6s...' -ForegroundColor Yellow; Start-Sleep -Seconds 6 }"
        Start-Process powershell.exe -WorkingDirectory "$BridgeDir" -ArgumentList "-ExecutionPolicy", "Bypass", "-NoExit", "-Command", "$BridgeCmd"
    } else {
        Write-Host "Aviso: Node.js no encontrado; puente WhatsApp omitido." -ForegroundColor DarkYellow
    }
}

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "   Servicios de PRODUCCION lanzados correctamente.      " -ForegroundColor Yellow
Write-Host "========================================================" -ForegroundColor Cyan
