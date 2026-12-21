<#
.SYNOPSIS
    Verificación previa al despliegue en el Notebook Servidor (Preflight de Producción).
.DESCRIPTION
    Valida en segundos que secretos, entorno, migraciones Alembic, compilado frontend
    y puente WhatsApp estén listos antes de abrir el servidor al público.
#>
$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $ProjectRoot "nova\backend"
$FrontendDir = Join-Path $ProjectRoot "nova\frontend"
$BridgeDir = Join-Path $ProjectRoot "integrations\whatsapp\bridge"
$EnvFile = Join-Path $BackendDir ".env"

$Fails = 0
$Warnings = 0

function Check-Ok([string]$Msg)   { Write-Host "  [OK]   $Msg" -ForegroundColor Green }
function Check-Warn([string]$Msg) { $script:Warnings++; Write-Host "  [WARN] $Msg" -ForegroundColor Yellow }
function Check-Fail([string]$Msg) { $script:Fails++; Write-Host "  [FAIL] $Msg" -ForegroundColor Red }

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "   PREFLIGHT DE PRODUCCION - BRAVO / NOVAGLOBAL         " -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan

# 1. Ubicación del proyecto (evitar OneDrive en servidor)
if ($ProjectRoot -match "OneDrive") {
    Check-Warn "El proyecto está dentro de OneDrive ($ProjectRoot). En el servidor muévelo a una ruta local (ej: C:\NovaGlobal)."
} else {
    Check-Ok "Ruta local fuera de OneDrive: $ProjectRoot"
}

# 2. Leer .env
$EnvMap = @{}
if (-not (Test-Path $EnvFile)) {
    Check-Fail "No existe $EnvFile"
} else {
    Check-Ok "Archivo .env presente"
    Get-Content $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $EnvMap[$parts[0].Trim()] = $parts[1].Trim().Trim('"').Trim("'")
        }
    }
}

# 3. Validar variables críticas
if ($EnvMap["ENVIRONMENT"] -eq "production") {
    Check-Ok "ENVIRONMENT=production"
} else {
    Check-Fail "ENVIRONMENT debe ser 'production' en el servidor (actual: '$($EnvMap["ENVIRONMENT"])')"
}

$SecretKey = $EnvMap["SECRET_KEY"]
if (-not $SecretKey -or $SecretKey.Length -lt 32 -or $SecretKey -match "development|change_in_production") {
    Check-Fail "SECRET_KEY es débil o usa valor de ejemplo. Genera una clave aleatoria de >= 32 caracteres."
} else {
    Check-Ok "SECRET_KEY configurado con longitud segura ($($SecretKey.Length) chars)"
}

$BridgeSecret = $EnvMap["WHATSAPP_BRIDGE_SECRET"]
if (-not $BridgeSecret -or $BridgeSecret.Length -lt 24 -or $BridgeSecret -match "dev-secret|change-this") {
    Check-Fail "WHATSAPP_BRIDGE_SECRET usa valor de ejemplo o es muy corto."
} else {
    Check-Ok "WHATSAPP_BRIDGE_SECRET configurado con longitud segura"
}

if ($EnvMap["WHATSAPP_ADMIN_PHONES"]) {
    Check-Ok "WHATSAPP_ADMIN_PHONES definido"
} else {
    Check-Warn "WHATSAPP_ADMIN_PHONES vacío (Modo Dueño de WhatsApp desactivado para números externos)"
}

if ($EnvMap["GEMINI_API_KEY"]) {
    Check-Ok "GEMINI_API_KEY presente (IA + audios + imágenes/videos habilitados)"
} else {
    Check-Warn "GEMINI_API_KEY vacío (el bot funcionará solo en modo menú guiado sin audios)"
}

if ($EnvMap["CLOUDFLARE_TUNNEL_TOKEN_BRAVO"]) {
    Check-Ok "CLOUDFLARE_TUNNEL_TOKEN_BRAVO definido"
} else {
    Check-Warn "CLOUDFLARE_TUNNEL_TOKEN_BRAVO vacío"
}

# 4. Alembic al día en PostgreSQL
$VenvAlembic = Join-Path $BackendDir ".venv\Scripts\alembic.exe"
if (Test-Path $VenvAlembic) {
    Push-Location $BackendDir
    try {
        $Heads = (& $VenvAlembic heads 2>$null | Select-String -Pattern "^[0-9a-f]+" | ForEach-Object { $_.Line.Split(" ")[0] })
        $Current = (& $VenvAlembic current 2>$null | Select-String -Pattern "^[0-9a-f]+" | ForEach-Object { $_.Line.Split(" ")[0] })
        if ($Heads -and $Current -and ($Heads -eq $Current)) {
            Check-Ok "Base de datos sincronizada con Alembic head ($Current)"
        } else {
            Check-Fail "Alembic desincronizado (actual: '$Current', head: '$Heads'). Ejecuta: alembic upgrade head"
        }
    } finally {
        Pop-Location
    }
} else {
    Check-Fail "No se encontró el entorno virtual en nova\backend\.venv"
}

# 5. Frontend compilado (dist/)
if (Test-Path (Join-Path $FrontendDir "dist\index.html")) {
    Check-Ok "Frontend compilado presente en nova\frontend\dist"
} else {
    Check-Fail "Falta nova\frontend\dist\index.html. Ejecuta: npm run build en nova\frontend"
}

# 6. Dependencias del puente WhatsApp
if (Test-Path (Join-Path $BridgeDir "node_modules\@whiskeysockets\baileys")) {
    Check-Ok "Puente WhatsApp (Baileys) instalado"
} else {
    Check-Fail "Faltan dependencias en integrations\whatsapp\bridge. Ejecuta: npm ci"
}

Write-Host "========================================================" -ForegroundColor Cyan
if ($Fails -eq 0) {
    Write-Host "   RESULTADO: LISTO PARA PRODUCCION ($Warnings aviso(s))" -ForegroundColor Green
    exit 0
} else {
    Write-Host "   RESULTADO: $Fails ERROR(ES) BLOQUEANTE(S), $Warnings aviso(s)" -ForegroundColor Red
    exit 1
}
