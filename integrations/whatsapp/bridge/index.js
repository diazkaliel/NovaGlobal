import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import pino from 'pino'
import qrcode from 'qrcode-terminal'
import makeWASocket, {
  DisconnectReason,
  downloadMediaMessage,
  fetchLatestBaileysVersion,
  useMultiFileAuthState,
} from '@whiskeysockets/baileys'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)
const PROJECT_ROOT = path.resolve(__dirname, '..', '..', '..')
const BACKEND_ENV_PATH = path.join(PROJECT_ROOT, 'nova', 'backend', '.env')

function loadEnvFromFile(filePath) {
  if (!fs.existsSync(filePath)) return {}
  const parsed = {}
  const lines = fs.readFileSync(filePath, 'utf8').split(/\r?\n/)
  for (const rawLine of lines) {
    const line = rawLine.trim()
    if (!line || line.startsWith('#') || !line.includes('=')) continue
    const idx = line.indexOf('=')
    const key = line.slice(0, idx).trim()
    const value = line.slice(idx + 1).trim().replace(/^["']|["']$/g, '')
    parsed[key] = value
  }
  return parsed
}

const fileEnv = loadEnvFromFile(BACKEND_ENV_PATH)
const BACKEND_URL = (process.env.BRAVO_BACKEND_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')
const BRIDGE_LISTEN_PORT = Number(process.env.WHATSAPP_BRIDGE_PORT || fileEnv.WHATSAPP_BRIDGE_PORT || 8182)
const BRIDGE_SECRET =
  process.env.WHATSAPP_BRIDGE_SECRET ||
  fileEnv.WHATSAPP_BRIDGE_SECRET ||
  'bravo-local-bridge-dev-secret'

// Guardar credenciales fuera de Git y fuera de OneDrive para evitar conflictos de sincronización
const LOCAL_APP_DATA = process.env.LOCALAPPDATA || path.join(os.homedir(), '.bravo-whatsapp')
const AUTH_DIR = process.env.BRAVO_WA_AUTH_DIR || path.join(LOCAL_APP_DATA, 'BravoWhatsAppBridge', 'auth')
const MAX_IMAGE_BYTES = 8 * 1024 * 1024
const MAX_AUDIO_BYTES = 10 * 1024 * 1024
const MAX_VIDEO_BYTES = 12 * 1024 * 1024

const logger = pino({ level: process.env.WA_LOG_LEVEL || 'fatal' })

// Baileys puede emitir rechazos internos (ej. bad-request al reintentar descifrar mensajes @lid antiguos).
// Capturamos errores no fatales para que el puente NUNCA se caiga por ruido interno de protocolo.
process.on('unhandledRejection', (reason) => {
  const msg = reason?.message || String(reason)
  if (msg.includes('bad-request') || reason?.isBoom) {
    return
  }
  console.warn('[BRAVO-WA] Promesa rechazada no fatal:', msg)
})

process.on('uncaughtException', (err) => {
  const msg = err?.message || String(err)
  if (msg.includes('bad-request') || err?.isBoom) {
    return
  }
  console.error('[BRAVO-WA] Excepción capturada en puente:', msg)
})

// Registro temporal de IDs enviados por el propio bot para distinguirlos de mensajes manuales del dueño
const botSentMessageIds = new Map()
// Cola secuencial por chat para evitar condiciones de carrera si el cliente envía varios mensajes seguidos
const chatQueues = new Map()
let activeSock = null
let socketConnected = false
let outboundServerStarted = false

function phoneToJid(rawPhone) {
  const digits = String(rawPhone || '').split('@')[0].replace(/\D/g, '')
  if (!digits || digits.length < 8) return null
  return `${digits}@s.whatsapp.net`
}

function readJsonBody(req, maxBytes = 128 * 1024) {
  return new Promise((resolve, reject) => {
    let total = 0
    const chunks = []
    req.on('data', (chunk) => {
      total += chunk.length
      if (total > maxBytes) {
        reject(new Error('Payload demasiado grande'))
        req.destroy()
        return
      }
      chunks.push(chunk)
    })
    req.on('end', () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}'))
      } catch {
        reject(new Error('JSON inválido'))
      }
    })
    req.on('error', reject)
  })
}

function startOutboundHttpServer() {
  if (outboundServerStarted) return
  outboundServerStarted = true

  const server = http.createServer(async (req, res) => {
    const sendJson = (statusCode, body) => {
      res.writeHead(statusCode, { 'Content-Type': 'application/json; charset=utf-8' })
      res.end(JSON.stringify(body))
    }

    const providedSecret = String(req.headers['x-whatsapp-bridge-secret'] || '').trim()
    if (!providedSecret || providedSecret !== BRIDGE_SECRET) {
      return sendJson(401, { detail: 'No autorizado' })
    }

    if (req.method === 'GET' && req.url === '/health') {
      return sendJson(200, {
        connected: socketConnected,
        user: activeSock?.user?.id || null,
      })
    }

    if (req.method === 'POST' && req.url === '/send') {
      if (!activeSock || !socketConnected) {
        return sendJson(503, { detail: 'WhatsApp aún no está conectado. Escanea el QR primero.' })
      }
      try {
        const body = await readJsonBody(req)
        const jid = phoneToJid(body.phone)
        const message = String(body.message || '').trim()
        if (!jid || !message) {
          return sendJson(400, { detail: 'Se requiere phone y message válidos.' })
        }

        let targetJid = jid
        try {
          const check = await activeSock.onWhatsApp(jid)
          if (Array.isArray(check) && check[0]?.exists && check[0]?.jid) {
            targetJid = check[0].jid
          }
        } catch {
          // Si falla la consulta de verificación, intentamos enviar al JID estándar
        }

        const sent = await activeSock.sendMessage(targetJid, { text: message })
        rememberBotMessage(sent?.key?.id)
        console.log(`[BRAVO-WA] Mensaje de aprobación/notificación enviado a ${body.phone}`)
        return sendJson(200, { sent: true, message_id: sent?.key?.id || null })
      } catch (err) {
        console.error('[BRAVO-WA] Error enviando mensaje saliente:', err.message)
        return sendJson(500, { detail: err.message })
      }
    }

    return sendJson(404, { detail: 'Ruta no encontrada' })
  })

  server.on('error', (err) => {
    if (err.code === 'EADDRINUSE') {
      console.error(`[BRAVO-WA] El puerto ${BRIDGE_LISTEN_PORT} ya está ocupado por otra ventana del bot. Cierra la ventana anterior y vuelve a abrir.`)
    } else {
      console.error('[BRAVO-WA] Error en servidor HTTP saliente:', err.message)
    }
  })

  server.listen(BRIDGE_LISTEN_PORT, '127.0.0.1', () => {
    console.log(`[BRAVO-WA] API local saliente lista en http://127.0.0.1:${BRIDGE_LISTEN_PORT}`)
  })
}

function rememberBotMessage(id) {
  if (!id) return
  const now = Date.now()
  botSentMessageIds.set(id, now)
  if (botSentMessageIds.size > 500) {
    for (const [msgId, ts] of botSentMessageIds.entries()) {
      if (now - ts > 15 * 60 * 1000) botSentMessageIds.delete(msgId)
    }
  }
}

function isBotSentMessage(id) {
  if (!id) return false
  return botSentMessageIds.has(id)
}

function enqueueChat(chatKey, taskFn) {
  const prev = chatQueues.get(chatKey) || Promise.resolve()
  const next = prev
    .catch(() => {})
    .then(taskFn)
    .finally(() => {
      if (chatQueues.get(chatKey) === next) {
        chatQueues.delete(chatKey)
      }
    })
  chatQueues.set(chatKey, next)
  return next
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function extractTextFromMessage(message) {
  if (!message) return ''
  if (message.conversation) return message.conversation
  if (message.extendedTextMessage?.text) return message.extendedTextMessage.text
  if (message.imageMessage?.caption) return message.imageMessage.caption
  if (message.videoMessage?.caption) return message.videoMessage.caption
  if (message.documentWithCaptionMessage?.message?.documentMessage?.caption) {
    return message.documentWithCaptionMessage.message.documentMessage.caption
  }
  if (message.ephemeralMessage?.message) {
    return extractTextFromMessage(message.ephemeralMessage.message)
  }
  if (message.viewOnceMessage?.message) {
    return extractTextFromMessage(message.viewOnceMessage.message)
  }
  return ''
}

function unwrapInnerMessage(message) {
  if (!message) return null
  if (message.ephemeralMessage?.message) return unwrapInnerMessage(message.ephemeralMessage.message)
  if (message.viewOnceMessage?.message) return unwrapInnerMessage(message.viewOnceMessage.message)
  if (message.viewOnceMessageV2?.message) return unwrapInnerMessage(message.viewOnceMessageV2.message)
  return message
}

function isEmojiOrEmoticonOnly(text) {
  const trimmed = String(text || '').trim()
  if (!trimmed) return false
  // Emoticones clásicos escritos con ASCII (ej: :), :D, ;), <3, :P, ^^)
  const withoutClassicEmoticons = trimmed.replace(/(?:[:;=8][\-o*']?[)D(\[\]pP\/\\|@3]|<3|\^\^)/g, '').trim()
  if (!withoutClassicEmoticons) return true
  // Si no contiene ninguna letra (incluyendo tildes/ñ) ni ningún dígito, son solo emojis o símbolos
  return !/[\p{L}\p{N}]/u.test(withoutClassicEmoticons)
}

function isSilentlyIgnoredMessage(inner, text) {
  if (!inner) return true
  // Nunca responder a stickers, reacciones, encuestas ni mensajes de protocolo
  if (
    inner.stickerMessage ||
    inner.reactionMessage ||
    inner.protocolMessage ||
    inner.pollUpdateMessage ||
    inner.senderKeyDistributionMessage
  ) {
    return true
  }
  // Ignorar GIFs enviados sin texto (se comportan como stickers/reacciones)
  if (inner.videoMessage?.gifPlayback && !text) {
    return true
  }
  // Ignorar mensajes de texto compuestos únicamente por emojis/emoticones sin adjuntos
  const hasMedia = Boolean(inner.imageMessage || inner.audioMessage || (inner.videoMessage && !inner.videoMessage.gifPlayback))
  if (!hasMedia && (!text || isEmojiOrEmoticonOnly(text))) {
    return true
  }
  return false
}

function resolveClientPhone(key) {
  const remoteJid = key?.remoteJid || ''
  // WhatsApp moderno puede usar @lid y entregar el teléfono real en remoteJidAlt
  if (remoteJid.endsWith('@lid') && key?.remoteJidAlt) {
    return key.remoteJidAlt
  }
  return remoteJid
}

function isPrivateUserJid(jid) {
  if (!jid) return false
  if (jid === 'status@broadcast') return false
  if (jid.endsWith('@g.us')) return false
  if (jid.endsWith('@newsletter')) return false
  if (jid.endsWith('@broadcast')) return false
  return jid.endsWith('@s.whatsapp.net') || jid.endsWith('@lid')
}

async function callBackend(endpoint, payload) {
  const response = await fetch(`${BACKEND_URL}${endpoint}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-WhatsApp-Bridge-Secret': BRIDGE_SECRET,
    },
    body: JSON.stringify(payload),
  })
  if (!response.ok) {
    const errBody = await response.text().catch(() => '')
    throw new Error(`Backend HTTP ${response.status}: ${errBody.slice(0, 200)}`)
  }
  return response.json()
}

async function checkBackendHealth() {
  try {
    const res = await fetch(`${BACKEND_URL}/whatsapp/bridge/health`, {
      headers: { 'X-WhatsApp-Bridge-Secret': BRIDGE_SECRET },
    })
    if (res.ok) {
      const info = await res.json().catch(() => ({}))
      console.log(`[BRAVO-WA] Backend FastAPI conectado en ${BACKEND_URL}`)
      if (info.ai_enabled) {
        console.log(`[BRAVO-WA] Modo IA Gemini ACTIVO (${info.gemini_model}): lenguaje natural, imágenes y notas de voz habilitados.`)
      } else {
        console.log('[BRAVO-WA] Modo Menú Guiado activo (agrega GEMINI_API_KEY en nova/backend/.env para activar IA y notas de voz).')
      }
      return true
    }
    console.warn(`[BRAVO-WA] Backend respondió HTTP ${res.status}. Revisa WHATSAPP_BRIDGE_SECRET en .env`)
  } catch {
    console.warn(
      `[BRAVO-WA] Aviso: No pude conectar con FastAPI en ${BACKEND_URL}. ` +
      'Asegúrate de iniciar el backend (start-all.ps1) para que el bot pueda responder y agendar.'
    )
  }
  return false
}

async function startBridge() {
  fs.mkdirSync(AUTH_DIR, { recursive: true })
  startOutboundHttpServer()
  await checkBackendHealth()

  const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR)
  const { version } = await fetchLatestBaileysVersion()
  const startupEpochSec = Math.floor(Date.now() / 1000) - 5

  console.log(`[BRAVO-WA] Iniciando puente WhatsApp (sesión en ${AUTH_DIR})...`)

  const sock = makeWASocket({
    version,
    auth: state,
    logger,
    printQRInTerminal: false,
    browser: ['Bravo Taller', 'Chrome', '1.0.0'],
    markOnlineOnConnect: false,
    syncFullHistory: false,
    maxMsgRetryCount: 1,
  })
  activeSock = sock
  socketConnected = false

  sock.ev.on('creds.update', saveCreds)

  sock.ev.on('connection.update', (update) => {
    const { connection, lastDisconnect, qr } = update

    if (qr) {
      console.log('\n==============================================================')
      console.log(' Escanea este QR en tu WhatsApp (+56 9 6754 7300):')
      console.log(' WhatsApp -> Dispositivos vinculados -> Vincular un dispositivo')
      console.log('==============================================================\n')
      qrcode.generate(qr, { small: true })
    }

    if (connection === 'open') {
      socketConnected = true
      const connectedId = sock.user?.id || 'desconocido'
      console.log(`\n[BRAVO-WA] Conectado correctamente como: ${connectedId}`)
      console.log('[BRAVO-WA] Escuchando mensajes entrantes de clientes (grupos ignorados).')
      console.log('[BRAVO-WA] Tip: Si respondes manualmente desde tu celular, el bot se pausa solo en ese chat.')
      console.log('[BRAVO-WA] Comandos desde tu celular en un chat: "/bot on" (reactivar) | "/bot off" (pausar)\n')
    }

    if (connection === 'close') {
      socketConnected = false
      const statusCode = lastDisconnect?.error?.output?.statusCode
      const loggedOut = statusCode === DisconnectReason.loggedOut

      if (loggedOut) {
        console.log('[BRAVO-WA] Sesión cerrada desde el celular. Limpiando credenciales para generar un nuevo QR...')
        fs.rmSync(AUTH_DIR, { recursive: true, force: true })
        setTimeout(() => startBridge().catch((err) => console.error('[BRAVO-WA] Error al reiniciar:', err)), 2000)
        return
      }

      console.warn(`[BRAVO-WA] Conexión interrumpida (código ${statusCode ?? 'desconocido'}). Reconectando en 4s...`)
      setTimeout(() => startBridge().catch((err) => console.error('[BRAVO-WA] Error al reconectar:', err)), 4000)
    }
  })

  sock.ev.on('messages.upsert', async ({ messages, type }) => {
    if (type !== 'notify') return

    for (const msg of messages) {
      const remoteJid = msg.key?.remoteJid
      if (!isPrivateUserJid(remoteJid)) continue

      // Ignorar mensajes históricos previos al arranque del puente
      const msgTimestamp = Number(msg.messageTimestamp || 0)
      if (msgTimestamp > 0 && msgTimestamp < startupEpochSec) continue

      const inner = unwrapInnerMessage(msg.message)
      if (!inner) continue

      const text = extractTextFromMessage(inner).trim()
      const clientPhone = resolveClientPhone(msg.key)

      // Si el mensaje salió desde tu celular y NO lo envió el bot -> pausa automática (human takeover)
      if (msg.key?.fromMe) {
        if (isBotSentMessage(msg.key.id)) continue
        if (inner.reactionMessage || inner.protocolMessage) continue
        enqueueChat(remoteJid, async () => {
          try {
            const res = await callBackend('/whatsapp/bridge/human-takeover', {
              phone: clientPhone,
              text,
              system: 'bravo',
            })
            console.log(`[BRAVO-WA] Intervención humana en ${clientPhone}: ${res.status}`)
          } catch (err) {
            console.error('[BRAVO-WA] Error registrando pausa humana:', err.message)
          }
        })
        continue
      }

      // Ignorar silenciosamente stickers, reacciones, GIFs sin texto y mensajes de solo emojis
      if (isSilentlyIgnoredMessage(inner, text)) {
        continue
      }

      enqueueChat(remoteJid, async () => {
        try {
          let mediaBase64 = null
          let mediaMimetype = null
          let audioBase64 = null
          let audioMimetype = null
          let videoBase64 = null
          let videoMimetype = null

          if (inner.imageMessage) {
            const declaredLength = Number(inner.imageMessage.fileLength || 0)
            if (declaredLength === 0 || declaredLength <= MAX_IMAGE_BYTES) {
              try {
                const buffer = await downloadMediaMessage(
                  msg,
                  'buffer',
                  {},
                  { logger, reuploadRequest: sock.updateMediaMessage }
                )
                if (buffer && buffer.length <= MAX_IMAGE_BYTES) {
                  mediaBase64 = buffer.toString('base64')
                  mediaMimetype = inner.imageMessage.mimetype || 'image/jpeg'
                }
              } catch (dlErr) {
                console.warn('[BRAVO-WA] No se pudo descargar imagen adjunta:', dlErr.message)
              }
            }
          }

          if (inner.audioMessage) {
            const declaredAudioLength = Number(inner.audioMessage.fileLength || 0)
            if (declaredAudioLength === 0 || declaredAudioLength <= MAX_AUDIO_BYTES) {
              try {
                const audioBuffer = await downloadMediaMessage(
                  msg,
                  'buffer',
                  {},
                  { logger, reuploadRequest: sock.updateMediaMessage }
                )
                if (audioBuffer && audioBuffer.length <= MAX_AUDIO_BYTES) {
                  audioBase64 = audioBuffer.toString('base64')
                  audioMimetype = inner.audioMessage.mimetype || 'audio/ogg; codecs=opus'
                }
              } catch (dlErr) {
                console.warn('[BRAVO-WA] No se pudo descargar nota de voz:', dlErr.message)
              }
            }
          }

          if (inner.videoMessage && !inner.videoMessage.gifPlayback) {
            const declaredVideoLength = Number(inner.videoMessage.fileLength || 0)
            if (declaredVideoLength === 0 || declaredVideoLength <= MAX_VIDEO_BYTES) {
              try {
                const videoBuffer = await downloadMediaMessage(
                  msg,
                  'buffer',
                  {},
                  { logger, reuploadRequest: sock.updateMediaMessage }
                )
                if (videoBuffer && videoBuffer.length <= MAX_VIDEO_BYTES) {
                  videoBase64 = videoBuffer.toString('base64')
                  videoMimetype = inner.videoMessage.mimetype || 'video/mp4'
                }
              } catch (dlErr) {
                console.warn('[BRAVO-WA] No se pudo descargar video adjunto:', dlErr.message)
              }
            }
          }

          const result = await callBackend('/whatsapp/bridge/incoming', {
            phone: clientPhone,
            text,
            contact_name: msg.pushName || null,
            media_base64: mediaBase64,
            media_mimetype: mediaMimetype,
            audio_base64: audioBase64,
            audio_mimetype: audioMimetype,
            video_base64: videoBase64,
            video_mimetype: videoMimetype,
            system: 'bravo',
          })

          if (!result.reply) {
            if (result.paused) {
              console.log(`[BRAVO-WA] Chat en pausa humana (${clientPhone}), sin respuesta automática.`)
            }
            return
          }

          // Pausa natural corta con indicador "escribiendo..." para respuesta fluida
          await sock.sendPresenceUpdate('composing', remoteJid).catch(() => {})
          const delayMs = 1100 + Math.floor(Math.random() * 900)
          await sleep(delayMs)

          const sent = await sock.sendMessage(remoteJid, { text: result.reply })
          rememberBotMessage(sent?.key?.id)
          await sock.sendPresenceUpdate('paused', remoteJid).catch(() => {})

          if (result.order_number) {
            console.log(`[BRAVO-WA] Orden agendada en Bravo: ${result.order_number} (cliente ${clientPhone})`)
          } else {
            console.log(`[BRAVO-WA] Respondido a ${clientPhone} (etapa: ${result.stage})`)
          }
        } catch (err) {
          console.error(`[BRAVO-WA] Error procesando mensaje de ${clientPhone}:`, err.message)
        }
      })
    }
  })
}

startBridge().catch((err) => {
  console.error('[BRAVO-WA] Fallo crítico al iniciar el puente:', err)
  process.exit(1)
})
