# Prueba de WhatsApp para BRAVO

Para simular una conversación sin cuenta de Meta, abrir `probar-bravo.bat`.

## Conectar un número de prueba

El conector usa Python 3.10 o superior y su biblioteca estándar. Desde esta carpeta, ejecutar `python -B -m unittest test_meta` para comprobarlo con datos ficticios.

Al preparar la prueba real, definir las siguientes variables en el entorno del proceso. Usar los datos de la aplicación y del número de prueba de Meta. Guardar los secretos fuera de Git y de carpetas sincronizadas.

| Variable | Valor |
|---|---|
| BRAVO_WABA_ID | Identificador de la cuenta de WhatsApp Business de prueba |
| BRAVO_PHONE_NUMBER_ID | Identificador del número de prueba asignado por Meta |
| BRAVO_GRAPH_VERSION | Versión admitida indicada en el panel, con formato vNN.N |
| BRAVO_ACCESS_TOKEN | Token con permiso para enviar mensajes en ese número |
| BRAVO_APP_SECRET | Secreto de la aplicación que firma los eventos |
| BRAVO_VERIFY_TOKEN | Secreto elegido para verificar la dirección de recepción |
| BRAVO_CATALOGO_URL | Enlace público al catálogo, opcional |

Ejecutar `python -B meta.py` en Windows. El servicio escucha en `127.0.0.1:8181`. Para la prueba desde un celular, dirigir una dirección HTTPS temporal al servicio y registrar la ruta `/whatsapp/bravo` en el panel de Meta con el mismo token de verificación. Suscribir la aplicación a los eventos `messages` de la cuenta de prueba y habilitar el celular participante en el entorno de prueba. Finalizar el conector con Ctrl+C.

El conector procesa mensajes de texto. Guarda conversaciones, teléfonos y respuestas de prueba en `%LOCALAPPDATA%\BravoWhatsAppPrueba\bot.sqlite3`. Una derivación pausa la conversación incluso al reiniciar. Esta versión carece de bandeja para operadores. Un envío con resultado incierto queda registrado para revisión manual y un rechazo por límite de frecuencia tiene reintentos acotados.
