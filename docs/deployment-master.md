# Runbook de Despliegue a Producción — BRAVO (Notebook Servidor)

Este documento describe el procedimiento estándar para actualizar y operar **Bravo** en el **Notebook Servidor** (separado de tu PC de desarrollo).

---

## Reglas previas obligatorias

1. **Ubicación fuera de OneDrive:** en el Notebook Servidor, el repositorio debe vivir en una ruta local pura (ej. `C:\NovaGlobal`), nunca dentro de OneDrive.
2. **Un solo puente WhatsApp activo:** antes de conectar `+56 9 6754 7300` en el Notebook Servidor, asegúrate de cerrar cualquier instancia del puente Baileys en tu PC de desarrollo y desvincular el dispositivo de prueba desde tu celular.
3. **Respaldo antes de migrar:** siempre ejecuta `.\backup-db.ps1` antes de aplicar `git pull` o `alembic upgrade head`.

---

## Paso a paso en el Notebook Servidor

### 1. Respaldar BD y archivos `uploads/`
```powershell
cd C:\NovaGlobal
.\backup-db.ps1
```
Verifica que se generen tanto el `.dump` de PostgreSQL como el `.zip` de `uploads/` en `%LOCALAPPDATA%\NovaGlobalBackups`.

### 2. Detener servicios actuales
Cierra las ventanas del Backend, Frontend, Túneles y Puente WhatsApp para evitar escrituras durante la migración.

### 3. Traer cambios de `master` e instalar dependencias
```powershell
git pull --ff-only origin master

# Backend Python
cd C:\NovaGlobal\nova\backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Aplicar migraciones Alembic
.\.venv\Scripts\alembic.exe current
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
```
El resultado final de `alembic current` debe mostrar una sola cabecera: **`c2f9a4b81e10 (head)`**.
*(Si una migración falla, conserva el error y mantén el backend detenido; nunca uses `alembic stamp` para ocultar un error real.)*

```powershell
# Frontend compilado de producción (dist/)
cd C:\NovaGlobal\nova\frontend
npm ci
npm run build

# Puente WhatsApp (Baileys 7.x)
cd C:\NovaGlobal\integrations\whatsapp\bridge
npm ci
```

### 4. Verificar `.env` de producción (`nova/backend/.env`)
Confirma que el `.env` del servidor tenga valores propios de producción (distintos al PC de desarrollo):
* `ENVIRONMENT=production`
* `SECRET_KEY` aleatorio (`>= 32` caracteres)
* `WHATSAPP_BRIDGE_SECRET` aleatorio (`>= 24` caracteres)
* `GEMINI_API_KEY` vigente (rotada en Google AI Studio) y `GEMINI_MODEL=gemini-3.5-flash-lite`
* `WHATSAPP_ADMIN_PHONES=+569...` y `WHATSAPP_TRAINER_PHONES=+569...`
* `CLOUDFLARE_TUNNEL_TOKEN_BRAVO` (y `NOVA` si corresponde)

### 5. Correr Preflight e instalar respaldo nocturno automático
```powershell
cd C:\NovaGlobal
.\scripts\preflight-prod.ps1
.\scripts\instalar-backup-diario.ps1
```
El preflight debe terminar en **`LISTO PARA PRODUCCION`**.

### 6. Arrancar en modo producción
Ejecuta **`iniciar-prod.bat`** (o `.\start-prod.ps1`), que levanta:
* FastAPI **sin `--reload`** (`:8000`) con auto-reinicio.
* Frontend compilado `dist/` (`:5173`) con auto-reinicio.
* Túneles Cloudflare.
* Puente WhatsApp Baileys (`127.0.0.1:8182`) con auto-reinicio.

La primera vez en el servidor, escanea el **código QR** con `+56 9 6754 7300` en *WhatsApp → Dispositivos vinculados*.

---

## Verificación de humo post-despliegue (5 minutos)

1. Iniciar sesión en `/bravo/login` y recargar la página (confirma `refresh_token` deslizante).
2. Enviar un mensaje o nota de voz desde otro celular pidiendo 2 productos → confirmar que la orden entra en **`/bravo/approvals` (Por Aprobar)** sin aparecer aún en el Kanban ni el Calendario.
3. En **Por Aprobar**, ingresar un valor CLP (ej. `18000`), asignar un insumo del stock y presionar **Aprobar y Enviar Costo** → verificar que llega el WhatsApp al cliente y baja el stock.
4. En el Dashboard Kanban, pasar a **En Producción** → **Listo y Avisar** → **Entregar y Cobrar**.
5. Desde el celular del dueño (`WHATSAPP_ADMIN_PHONES`), pedir un resumen de caja/órdenes por WhatsApp.

---

## Cómo restaurar un respaldo en emergencia

```powershell
# Detener el backend primero, luego restaurar el .dump deseado:
$env:PGPASSWORD = "tu_password_postgres"
& "C:\Program Files\PostgreSQL\16\bin\pg_restore.exe" -h 127.0.0.1 -p 5432 -U postgres -d novaglobal_db --clean --if-exists "$env:LOCALAPPDATA\NovaGlobalBackups\novaglobal_db_FECHA.dump"
Remove-Item Env:PGPASSWORD
```
Para restaurar imágenes y diseños, descomprimir el archivo `uploads_FECHA.zip` correspondiente dentro de `nova\backend\uploads\`.
