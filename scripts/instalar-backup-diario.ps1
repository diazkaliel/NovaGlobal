<#
.SYNOPSIS
    Registra una tarea programada diaria en Windows para respaldar BD y uploads a las 23:00 hrs.
.DESCRIPTION
    Ejecutar una sola vez en el Notebook Servidor.
#>
param(
    [string]$Hora = "23:00",
    [string]$TaskName = "BravoNovaGlobalBackupDiario"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BackupScript = Join-Path $ProjectRoot "backup-db.ps1"

if (-not (Test-Path $BackupScript)) {
    Write-Error "No se encontró $BackupScript"
    exit 1
}

$Action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$BackupScript`""

$Trigger = New-ScheduledTaskTrigger -Daily -At $Hora
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Respaldo automático diario de PostgreSQL y uploads/ de Bravo y NovaGlobal" `
    -Force | Out-Null

Write-Host "[OK] Tarea programada '$TaskName' instalada para ejecutarse todos los días a las $Hora hrs." -ForegroundColor Green
Write-Host "     Script: $BackupScript" -ForegroundColor Gray
Write-Host "     Puedes probarla ahora con: Start-ScheduledTask -TaskName '$TaskName'" -ForegroundColor Cyan
