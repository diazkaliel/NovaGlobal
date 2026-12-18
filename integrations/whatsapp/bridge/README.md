# Bot de WhatsApp para BRAVO (Conexión por QR sin Meta for Developers)

Este puente conecta tu WhatsApp actual (`+56 9 6754 7300`) directo a tu backend FastAPI de **Bravo** para atender clientes y agendar pedidos reales en el panel (`BRV-XXXXX`), sin cerrar la sesión de tu celular.

## Cómo iniciarlo

1. Al ejecutar `start-all.ps1` (o `iniciar.bat`) en la raíz del proyecto, el bot se levanta automáticamente en su propia ventana `[BRAVO] Bot WhatsApp (QR)`.
   * Si algún día quieres iniciar Nova/Bravo **sin** el bot, pon `ENABLE_WHATSAPP_BRIDGE=false` en `nova/backend/.env`.
   * También puedes abrirlo por separado haciendo doble clic en `iniciar-bot-bravo.bat`.
2. La primera vez aparecerá un **código QR** en la ventana.
3. En tu celular abre **WhatsApp → Dispositivos vinculados → Vincular un dispositivo** y escanea el QR.

## Activar modo IA con Gemini (lenguaje natural + notas de voz)

Por defecto el bot funciona en **modo menú guiado** (costo \$0, sin claves externas).
Para activar comprensión de **lenguaje libre, notas de voz (audios) e imágenes** con Gemini:

1. Crea una API key en [Google AI Studio](https://aistudio.google.com/apikey).
2. Agrégala en `nova/backend/.env`:
   ```env
   GEMINI_API_KEY=tu_clave_aqui
   GEMINI_MODEL=gemini-3.5-flash-lite
   ```
3. Reinicia el backend. Si alguna vez falla la API de Gemini o te quedas sin cuota, el bot cae automáticamente al modo guiado sin dejar de responder.

Las credenciales de sesión se guardan fuera del repositorio en:
`%LOCALAPPDATA%\BravoWhatsAppBridge\auth`

## Qué hace el bot

* **Atención automática:** Muestra menú, catálogo real desde tu inventario de Bravo, ubicación/horario y consulta de estado de órdenes (`BRV-XXXXX`).
* **Agendamiento real de pedidos:** Pide producto, color/talla/diseño, cantidad, fecha estimada (entiende *"mañana"*, *"viernes"*, *"25/12"*, *"por definir"*) e imagen del diseño (se guarda en `uploads/`). Al confirmar, crea el cliente y la orden real **`BRV-XXXXX`** en Bravo (`status="recibido"`), visible al instante en el Kanban y en el Calendario.
* **Cero spam:** Solo responde a chats privados que te escriben primero. Ignora grupos, estados y mensajes antiguos.

## Control desde tu propio celular

* **Pausa automática:** En cuanto tú escribes manualmente en un chat desde tu celular, el bot **se pausa automáticamente** en esa conversación (por defecto 4 horas, configurable con `WHATSAPP_HUMAN_PAUSE_MINUTES` en `nova/backend/.env`).
* **Reactivar bot en un chat:** Escribe `/bot on` en esa conversación desde tu celular.
* **Pausar bot indefinidamente en un chat:** Escribe `/bot off` en esa conversación desde tu celular.
