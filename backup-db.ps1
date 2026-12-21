<#
.SYNOPSIS
    Respaldo automático completo de NovaGlobal / Bravo (PostgreSQL + uploads/).
.DESCRIPTION
    Lee DATABASE_URL desde nova\backend\.env, genera un respaldo comprimido (.dump)
    de PostgreSQL y un archivo .zip de nova\backend\uploads (diseños y fotos)
    en %LOCALAPPDATA%\NovaGlobalBackups (fuera de OneDrive) conservando los últimos 14 días.
#>
param(
    [int]$KeepDays = 14,
    [string]$BackupDir = (Join-Path $env:LOCALAPPDATA "NovaGlobalBackups")
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$EnvFile = Join-Path $ProjectRoot "nova\backend\.env"
$UploadsDir = Join-Path $ProjectRoot "nova\backend\uploads"

if (-not (Test-Path $EnvFile)) {
    Write-Error "No se encontró $EnvFile"
    exit 1
}

$DbUrl = $null
Get-Content $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -match "^DATABASE_URL=(.+)$") {
        $DbUrl = $Matches[1].Trim().Trim('"').Trim("'")
    }
}

if (-not $DbUrl) {
    Write-Error "DATABASE_URL no está definido en $EnvFile"
    exit 1
}

$NormalizedUrl = $DbUrl -replace "^postgresql\+asyncpg://", "postgresql://"
$Uri = [System.Uri]$NormalizedUrl
$UserInfoParts = $Uri.UserInfo.Split(":", 2)
$DbUser = [System.Uri]::UnescapeDataString($UserInfoParts[0])
$DbPass = if ($UserInfoParts.Length -gt 1) { [System.Uri]::UnescapeDataString($UserInfoParts[1]) } else { "" }
$DbHost = $Uri.Host
$DbPort = if ($Uri.Port -gt 0) { $Uri.Port } else { 5432 }
$DbName = $Uri.AbsolutePath.TrimStart("/")

$PgDump = (Get-Command pg_dump -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1)
if (-not $PgDump) {
    $PgDump = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\pg_dump.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending |
        Select-Object -ExpandProperty FullName -First 1
}
if (-not $PgDump) {
    Write-Error "No se encontró pg_dump.exe. Verifica la instalación de PostgreSQL."
    exit 1
}

New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
$Timestamp = Get-Date -Format "yyyy-MM-dd_HH-mm-ss"
$DbOutputFile = Join-Path $BackupDir "${DbName}_${Timestamp}.dump"

# 1. Respaldo de base de datos PostgreSQL
$env:PGPASSWORD = $DbPass
try {
    & $PgDump -h $DbHost -p $DbPort -U $DbUser -F c -f $DbOutputFile $DbName
    if ($LASTEXITCODE -ne 0) {
        throw "pg_dump finalizó con código $LASTEXITCODE"
    }
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}

$DbSizeKB = [Math]::Round((Get-Item $DbOutputFile).Length / 1KB, 1)
Write-Host "[BACKUP BD OK]      $DbOutputFile ($DbSizeKB KB)" -ForegroundColor Green

# 2. Respaldo de carpeta uploads/ (diseños, logos y mockups de clientes)
if (Test-Path $UploadsDir) {
    $UploadFiles = Get-ChildItem -Path $UploadsDir -File -ErrorAction SilentlyContinue
    if ($UploadFiles -and $UploadFiles.Count -gt 0) {
        $UploadsZip = Join-Path $BackupDir "uploads_${Timestamp}.zip"
        Compress-Archive -Path (Join-Path $UploadsDir "*") -DestinationPath $UploadsZip -CompressionLevel Optimal -Force
        $ZipSizeKB = [Math]::Round((Get-Item $UploadsZip).Length / 1KB, 1)
        Write-Host "[BACKUP UPLOADS OK] $UploadsZip ($ZipSizeKB KB, $($UploadFiles.Count) archivos)" -ForegroundColor Green
    } else {
        Write-Host "[BACKUP UPLOADS]    Carpeta uploads sin archivos para comprimir." -ForegroundColor DarkGray
    }
}

# 3. Rotación automática: eliminar respaldos más antiguos que $KeepDays días
$Cutoff = (Get-Date).AddDays(-$KeepDays)
Get-ChildItem -Path $BackupDir -File |
    Where-Object { ($_.Name -like "${DbName}_*.dump" -or $_.Name -like "uploads_*.zip") -and $_.LastWriteTime -lt $Cutoff } |
    ForEach-Object {
        Remove-Item $_.FullName -Force
        Write-Host "[ROTACION] Eliminado respaldo antiguo: $($_.Name)" -ForegroundColor DarkYellow
    }
