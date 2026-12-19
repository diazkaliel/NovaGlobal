import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import json
import logging
import re
from zoneinfo import ZoneInfo
import httpx

from app.core.settings import settings

logger = logging.getLogger("nova.whatsapp.gemini")

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
REQUEST_TIMEOUT_SECONDS = 35.0
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
DEFAULT_FALLBACK_MODELS = (
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
)

WEEKDAY_NAMES_ES = [
    "lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"
]

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "reply": {
            "type": "STRING",
            "description": "Respuesta breve, cálida y natural para WhatsApp en español (máx. 600 caracteres).",
        },
        "action": {
            "type": "STRING",
            "enum": ["chat", "confirm_order", "cancel_draft", "lookup_order", "handoff_human"],
            "description": (
                "chat: conversación normal o pedir datos faltantes; "
                "confirm_order: SOLO si ya mostraste el resumen completo y el cliente confirmó explícitamente agendar; "
                "cancel_draft: el cliente canceló el pedido en curso; "
                "lookup_order: el cliente pregunta por el estado de un código BRV-XXXXX u ORD-XXXXX; "
                "handoff_human: el cliente pide hablar con una persona/humano o tiene un reclamo/caso especial."
            ),
        },
        "awaiting_confirmation": {
            "type": "BOOLEAN",
            "description": "true si en este mensaje le estás mostrando el resumen completo del pedido pidiendo su confirmación final.",
        },
        "order_number_to_lookup": {
            "type": "STRING",
            "nullable": True,
            "description": "Código de orden (ej. BRV-00012) si action es lookup_order.",
        },
        "transcript": {
            "type": "STRING",
            "nullable": True,
            "description": "Si el cliente envió un audio, resumen literal corto de lo que dijo.",
        },
        "draft_updates": {
            "type": "OBJECT",
            "description": "Extrae OBLIGATORIAMENTE cada dato del pedido mencionado por el cliente en este turno. Soporta uno o varios productos en la misma orden mediante `items`.",
            "properties": {
                "items": {
                    "type": "ARRAY",
                    "nullable": True,
                    "description": (
                        "Lista COMPLETA actualizada de todos los objetos/productos de esta orden "
                        "(si el cliente agrega un segundo producto, incluye el anterior + el nuevo)."
                    ),
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "product": {
                                "type": "STRING",
                                "description": "Nombre del producto/objeto (ej: 'Polera', 'Tazón blanco', 'Jockey').",
                            },
                            "details": {
                                "type": "STRING",
                                "description": "Color, tallas y/o detalle del diseño de este objeto.",
                            },
                            "quantity": {
                                "type": "INTEGER",
                                "description": "Cantidad de unidades de este objeto (>= 1).",
                            },
                            "print_technique": {
                                "type": "STRING",
                                "nullable": True,
                                "enum": ["dtf_textil", "sublimacion", "dtf_uv", "vinilo", "serigrafia"],
                            },
                        },
                        "required": ["product", "details", "quantity"],
                    },
                },
                "product": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Tipo de producto/prenda principal (si aún solo hay uno parcial).",
                },
                "details": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Color, tallas, ubicación del estampado o detalles del diseño.",
                },
                "quantity": {
                    "type": "INTEGER",
                    "nullable": True,
                    "description": "Cantidad numérica total de unidades.",
                },
                "estimated_delivery_text": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Fecha de entrega en formato DD/MM/YYYY (usando el calendario entregado) o 'Por definir'.",
                },
                "print_technique": {
                    "type": "STRING",
                    "nullable": True,
                    "enum": ["dtf_textil", "sublimacion", "dtf_uv", "vinilo", "serigrafia"],
                    "description": "Técnica inferida según el producto (dtf_textil para prendas, sublimacion para tazones, dtf_uv para termos/Stanley).",
                },
            },
            "required": ["items", "product", "details", "quantity", "estimated_delivery_text", "print_technique"],
        },
    },
    "required": ["reply", "action", "awaiting_confirmation", "draft_updates"],
}


@dataclass
class GeminiDecision:
    reply: str
    action: str = "chat"
    awaiting_confirmation: bool = False
    order_number_to_lookup: str | None = None
    transcript: str | None = None
    draft_updates: dict = field(default_factory=dict)


def is_gemini_configured() -> bool:
    return bool((settings.GEMINI_API_KEY or "").strip())


def _current_chile_datetime() -> datetime:
    try:
        return datetime.now(ZoneInfo("America/Santiago"))
    except Exception:
        return datetime.now()


def _strip_redundant_greeting(reply: str, has_prior_history: bool) -> str:
    """Si la conversación ya estaba en curso, evita saludos repetidos al inicio del mensaje."""
    if not has_prior_history or not reply:
        return reply
    pattern = re.compile(
        r"^(?:[¡!]?\s*(?:hola|buen(?:os|as)\s+(?:d[ií]as|tardes|noches)|qu[eé]\s+tal|saludos)"
        r"(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)?[!.,:\s]*(?:qu[eé]\s+gusto\s+saludarte[!.,:\s]*)?)",
        re.IGNORECASE,
    )
    cleaned = pattern.sub("", reply, count=1).lstrip(" ,.-–—:¡!\n")
    if len(cleaned) >= 12:
        return cleaned[0].upper() + cleaned[1:]
    return reply


def _build_system_instruction(
    *,
    catalog_summary: str,
    address: str,
    schedule: str,
    whatsapp: str,
    contact_name: str | None,
    draft: dict,
    awaiting_confirmation: bool,
    last_order_number: str | None,
    has_prior_history: bool = False,
    training_rules: list[dict] | None = None,
) -> str:
    now_cl = _current_chile_datetime()
    weekday_es = WEEKDAY_NAMES_ES[now_cl.weekday()]
    today_str = f"{weekday_es} {now_cl.strftime('%d/%m/%Y')} ({now_cl.strftime('%H:%M')} hora Chile)"
    upcoming_days = ", ".join(
        f"{WEEKDAY_NAMES_ES[(now_cl + timedelta(days=i)).weekday()]} {(now_cl + timedelta(days=i)).strftime('%d/%m/%Y')}"
        for i in range(1, 8)
    )

    clean_draft = {
        "items": draft.get("items") or [],
        "product": draft.get("product"),
        "details": draft.get("details"),
        "quantity": draft.get("quantity"),
        "estimated_delivery_text": draft.get("estimated_delivery_text"),
        "has_design_image": bool(draft.get("design_file_url")),
        "print_technique": draft.get("print_technique"),
    }

    rules_block = ""
    if training_rules:
        formatted_rules = "\n".join(
            f"  {idx}. {str(r.get('rule') if isinstance(r, dict) else r).strip()}"
            for idx, r in enumerate(training_rules, 1)
            if (r.get("rule") if isinstance(r, dict) else r)
        )
        if formatted_rules:
            rules_block = (
                "\nÓRDENES Y REGLAS DIRECTAS DEL ENTRENADOR / DUEÑO DE BRAVO "
                "(CUMPLIMIENTO OBLIGATORIO Y MÁXIMA PRIORIDAD AL ATENDER CLIENTES):\n"
                f"{formatted_rules}\n"
            )

    return (
        "Eres el asistente virtual de WhatsApp de *Personalizaciones BRAVO* (taller de estampado y personalización en Quillota, Chile).\n"
        f"Fecha y hora actual: {today_str}.\n"
        f"Próximos 7 días exactos: {upcoming_days}.\n"
        f"Cliente: {contact_name or 'Sin nombre registrado'}.\n"
        f"Última orden del cliente: {last_order_number or 'Ninguna'}.\n\n"
        "INFORMACIÓN REAL DEL NEGOCIO (NUNCA inventes servicios ni precios fuera de esto):\n"
        f"- Dirección: {address}\n"
        f"- Horario: {schedule}\n"
        f"- WhatsApp oficial: {whatsapp} | Instagram: @personalizacionesbravo\n"
        "- Técnicas que SÍ realizamos: DTF Textil Ultra HD, Sublimación (tazones/mugs/choperos), DTF UV con relieve 3D (termos/Stanley/vidrio), Vinilo Textil.\n"
        "- NO realizamos bordado ni grabado láser (si preguntan, acláralo amablemente y ofrece DTF o DTF UV).\n"
        "- Reglas comerciales: sin mínimo de compra (desde 1 unidad), precios por mayor desde 10 unidades, abono previo del 50% para pasar a producción, siempre se envía muestra digital para aprobación antes de estampar.\n"
        f"- Catálogo / precios referenciales actuales:\n{catalog_summary}\n"
        f"{rules_block}\n"
        f"ESTADO ACTUAL DEL BORRADOR DEL PEDIDO:\n{json.dumps(clean_draft, ensure_ascii=False)}\n"
        f"¿Resumen ya mostrado esperando confirmación del cliente?: {'SÍ' if awaiting_confirmation else 'NO'}\n"
        f"¿Conversación ya iniciada (ya hubo mensajes/saludo previo)?: {'SÍ — NO vuelvas a saludar' if has_prior_history else 'NO (primer contacto)'}\n\n"
        "REGLAS DE CONVERSACIÓN Y AGENDAMIENTO:\n"
        "1. Responde natural, cercano y directo (estilo WhatsApp, sin menús numéricos robóticos salvo que el cliente pregunte qué opciones hay).\n"
        "1b. REGLA DE SALUDOS: Si la conversación YA está iniciada (SÍ), PROHIBIDO volver a saludar (NO empieces con 'Hola', '¡Hola!', 'Buenos días', 'Buenas tardes', 'Qué gusto saludarte', ni te presentes de nuevo). Continúa directo el hilo de la conversación. Incluso si el cliente escribe varios mensajes seguidos en un mismo turno, responde UNA sola vez sin repetir saludos.\n"
        "1c. PENSAMIENTO INTEGRAL: Antes de responder, analiza en su TOTALIDAD todo el historial previo, el estado actual del borrador y TODOS los mensajes, imágenes o audios recibidos en este turno como un solo conjunto coherente. NUNCA vuelvas a preguntar un dato que el cliente ya entregó en un mensaje anterior o en otra línea de este mismo turno.\n"
        "2. Si el cliente envía un AUDIO (nota de voz), escúchalo completo, pon un resumen fiel en `transcript`, extrae todos los datos del pedido en `draft_updates` y respóndele de forma natural sin decir 'no puedo escuchar audios'. Si el audio no contiene voz comprensible (solo ruido o silencio), dilo honestamente y pídele que repita o escriba su pedido sin inventar palabras.\n"
        "3. Si el cliente envía una IMAGEN o un VIDEO corto de referencia, obsérvalo completo, describe brevemente lo relevante (ej. prenda, diseño o referencia) y confírmale que quedó registrado para su pedido.\n"
        "4. Una misma orden puede tener UNO O VARIOS productos/objetos (ej. 3 poleras + 2 tazones + 1 jockey). Guarda cada objeto en `draft_updates.items` con `product`, `details` (color/tallas/diseño) y `quantity` (entero >= 1), y además reúne `estimated_delivery_text` (fecha deseada o 'Por definir'). La imagen de diseño es opcional.\n"
        "5. Extrae SIEMPRE en `draft_updates` cualquier dato nuevo mencionado en este mensaje. Si el cliente agrega otro producto a un pedido en curso, devuelve en `draft_updates.items` la lista COMPLETA (los anteriores + los nuevos). Para fechas relativas como 'este viernes' o 'mañana', conviértelas a formato DD/MM/YYYY usando el calendario entregado.\n"
        "6. Pide SOLO los datos que todavía falten (de forma breve, 1 o 2 preguntas naturales).\n"
        "7. Cuando ya tengas `product`, `details`, `quantity` y `estimated_delivery_text`, y todavía NO hayas pedido confirmación, muestra un resumen claro con viñetas, pregunta si confirma agendar la orden y devuelve `action='chat'` y `awaiting_confirmation=true`.\n"
        "8. Devuelve `action='confirm_order'` ÚNICAMENTE cuando ya se mostró el resumen (`awaiting_confirmation` previo = SÍ) y el cliente acaba de confirmar explícitamente (ej. 'sí', 'confirmo', 'dale', 'agéndalo').\n"
        "9. Si el cliente menciona un código `BRV-XXXXX` u `ORD-XXXXX` preguntando por su estado, usa `action='lookup_order'` y pon el código en `order_number_to_lookup`.\n"
        "10. Si el cliente pide hablar con una persona, un ejecutivo o tiene un reclamo complejo, usa `action='handoff_human'`.\n"
        "11. Nunca prometas precios finales cerrados si el pedido requiere revisión de diseño; aclara que el equipo confirmará el valor final y muestra digital.\n"
        "12. DATOS BANCARIOS: NUNCA inventes cuentas bancarias, RUTs ficticios (como 12.345.678-9) ni envíes plantillas con corchetes como `[Banco]` o `[RUT]`. Si el cliente pide datos para transferir y NO están entregados explícitamente en las REGLAS DEL ENTRENADOR arriba, usa `action='handoff_human'` indicando amablemente que el equipo le enviará los datos oficiales de transferencia en un momento."
    )


def _candidate_models() -> list[str]:
    primary = (settings.GEMINI_MODEL or "gemini-3.5-flash-lite").strip()
    raw_fallbacks = (getattr(settings, "GEMINI_FALLBACK_MODELS", "") or "").strip()
    fallback_list = [m.strip() for m in raw_fallbacks.split(",") if m.strip()] or list(DEFAULT_FALLBACK_MODELS)
    candidates: list[str] = []
    for model_name in [primary, *fallback_list]:
        if model_name and model_name not in candidates:
            candidates.append(model_name)
    return candidates


async def analyze_with_gemini(
    *,
    text: str,
    history: list[dict],
    catalog_summary: str,
    address: str,
    schedule: str,
    whatsapp: str,
    contact_name: str | None,
    draft: dict,
    awaiting_confirmation: bool,
    last_order_number: str | None,
    audio_base64: str | None = None,
    audio_mimetype: str | None = None,
    image_base64: str | None = None,
    image_mimetype: str | None = None,
    video_base64: str | None = None,
    video_mimetype: str | None = None,
    extra_images: list[tuple[str, str]] | None = None,
    extra_audios: list[tuple[str, str]] | None = None,
    extra_videos: list[tuple[str, str]] | None = None,
    training_rules: list[dict] | None = None,
) -> GeminiDecision | None:
    """
    Llama a Gemini con salida JSON estructurada soportando texto, notas de voz e imágenes.
    Reintenta automáticamente con modelos de respaldo ante saturación temporal (HTTP 503/429).
    Retorna None ante cualquier fallo definitivo para permitir fallback limpio al flujo guiado.
    """
    api_key = (settings.GEMINI_API_KEY or "").strip()
    if not api_key:
        return None

    candidate_models = _candidate_models()
    has_prior_history = any((t.get("text") or "").strip() for t in history)

    system_instruction = _build_system_instruction(
        catalog_summary=catalog_summary,
        address=address,
        schedule=schedule,
        whatsapp=whatsapp,
        contact_name=contact_name,
        draft=draft,
        awaiting_confirmation=awaiting_confirmation,
        last_order_number=last_order_number,
        has_prior_history=has_prior_history,
        training_rules=training_rules,
    )

    contents: list[dict] = []
    for turn in history[-16:]:
        role = "model" if turn.get("role") == "model" else "user"
        turn_text = (turn.get("text") or "").strip()
        if turn_text:
            contents.append({"role": role, "parts": [{"text": turn_text}]})

    all_audios: list[tuple[str, str]] = []
    if audio_base64 and audio_mimetype:
        all_audios.append((audio_base64, audio_mimetype))
    for b64, mime in (extra_audios or []):
        if b64 and mime and (b64, mime) not in all_audios:
            all_audios.append((b64, mime))

    all_images: list[tuple[str, str]] = []
    if image_base64 and image_mimetype:
        all_images.append((image_base64, image_mimetype))
    for b64, mime in (extra_images or []):
        if b64 and mime and (b64, mime) not in all_images:
            all_images.append((b64, mime))

    all_videos: list[tuple[str, str]] = []
    if video_base64 and video_mimetype:
        all_videos.append((video_base64, video_mimetype))
    for b64, mime in (extra_videos or []):
        if b64 and mime and (b64, mime) not in all_videos:
            all_videos.append((b64, mime))

    user_parts: list[dict] = []
    if text:
        user_parts.append({"text": text})
    for a_b64, a_mime in all_audios:
        clean_audio_mime = a_mime.split(";", 1)[0].strip().lower()
        user_parts.append({
            "inline_data": {
                "mime_type": clean_audio_mime,
                "data": a_b64,
            }
        })
    if all_audios and not text:
        user_parts.append({
            "text": (
                "El cliente envió nota(s) de voz por WhatsApp. Escúchala(s) completa(s) en conjunto, "
                "transcribe brevemente en `transcript` y responde de forma integral."
            )
        })
    for i_b64, i_mime in all_images:
        clean_img_mime = i_mime.split(";", 1)[0].strip().lower()
        user_parts.append({
            "inline_data": {
                "mime_type": clean_img_mime,
                "data": i_b64,
            }
        })
    if all_images and not text and not all_audios and not all_videos:
        user_parts.append({
            "text": (
                f"El cliente envió {len(all_images)} imagen(es) por WhatsApp "
                "(posible diseño o referencia de producto)."
            )
        })
    for v_b64, v_mime in all_videos:
        clean_video_mime = v_mime.split(";", 1)[0].strip().lower()
        user_parts.append({
            "inline_data": {
                "mime_type": clean_video_mime,
                "data": v_b64,
            }
        })
    if all_videos and not text and not all_audios and not all_images:
        user_parts.append({
            "text": "El cliente envió este video corto por WhatsApp mostrando su idea, prenda o diseño. Obsérvalo y respóndele de forma natural."
        })

    if not user_parts:
        return None

    contents.append({"role": "user", "parts": user_parts})

    payload = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": contents,
        "generationConfig": {
            "temperature": 0.3,
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
        },
    }

    data = None
    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            for idx, candidate_model in enumerate(candidate_models):
                url = f"{GEMINI_API_BASE}/{candidate_model}:generateContent"
                try:
                    resp = await client.post(
                        url,
                        headers={
                            "x-goog-api-key": api_key,
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                except Exception as exc:
                    logger.warning("Error conectando con Gemini API (%s): %r", candidate_model, exc)
                    if idx + 1 < len(candidate_models):
                        await asyncio.sleep(0.5)
                        continue
                    return None

                if resp.status_code == 200:
                    data = resp.json()
                    break

                logger.warning(
                    "Gemini (%s) devolvió HTTP %s: %s",
                    candidate_model,
                    resp.status_code,
                    resp.text[:300],
                )
                if resp.status_code in RETRYABLE_STATUS_CODES or resp.status_code == 404:
                    if idx + 1 < len(candidate_models):
                        await asyncio.sleep(0.5)
                        continue
                return None
    except Exception as exc:
        logger.warning("Error inesperado en cliente HTTP de Gemini: %r", exc)
        return None

    if data is None:
        return None

    try:
        candidates = data.get("candidates") or []
        parts = candidates[0]["content"]["parts"]
        raw_json = "".join(p.get("text", "") for p in parts).strip()
        parsed = json.loads(raw_json)
    except Exception as exc:
        logger.warning("Respuesta inesperada de Gemini: %s", exc)
        return None

    reply = _strip_redundant_greeting((parsed.get("reply") or "").strip(), has_prior_history)
    reply = re.sub(r"\*\*([^*]+)\*\*", r"*\1*", reply)
    if not reply:
        return None

    action = parsed.get("action") or "chat"
    if action not in {"chat", "confirm_order", "cancel_draft", "lookup_order", "handoff_human"}:
        action = "chat"

    raw_updates = parsed.get("draft_updates") or {}
    clean_updates: dict = {}
    if isinstance(raw_updates, dict):
        raw_items = raw_updates.get("items")
        if isinstance(raw_items, list):
            normalized_items = []
            for entry in raw_items[:20]:
                if not isinstance(entry, dict):
                    continue
                prod = str(entry.get("product") or "").strip()[:150]
                det = str(entry.get("details") or "").strip()[:250]
                qty_raw = entry.get("quantity")
                qty_val = int(qty_raw) if isinstance(qty_raw, int) and 1 <= qty_raw <= 5000 else None
                if prod and qty_val:
                    tech = entry.get("print_technique")
                    normalized_items.append({
                        "product": prod,
                        "details": det or "Por confirmar",
                        "quantity": qty_val,
                        "print_technique": tech if isinstance(tech, str) and tech.strip() else None,
                    })
            if normalized_items:
                clean_updates["items"] = normalized_items

        for key in ("product", "details", "estimated_delivery_text", "print_technique"):
            val = raw_updates.get(key)
            if isinstance(val, str) and val.strip():
                clean_updates[key] = val.strip()
        qty = raw_updates.get("quantity")
        if isinstance(qty, int) and 1 <= qty <= 5000:
            clean_updates["quantity"] = qty

    return GeminiDecision(
        reply=reply,
        action=action,
        awaiting_confirmation=bool(parsed.get("awaiting_confirmation")),
        order_number_to_lookup=(parsed.get("order_number_to_lookup") or None),
        transcript=(parsed.get("transcript") or None),
        draft_updates=clean_updates,
    )


ADMIN_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "reply": {
            "type": "STRING",
            "description": "Respuesta clara, ejecutiva y accionable para el entrenador/dueño de BRAVO en formato WhatsApp (máx. 1800 caracteres).",
        },
        "action": {
            "type": "STRING",
            "enum": [
                "chat",
                "add_training_rule",
                "remove_training_rule",
                "list_training_rules",
                "send_report_all",
                "send_whatsapp_message",
                "update_order_status",
                "create_bravo_order",
                "update_order_payment",
                "cash_summary",
                "record_cash_transaction",
                "approve_or_reject_order",
                "edit_bravo_order",
                "adjust_inventory",
                "shopping_list",
                "client_history",
                "control_client_bot",
            ],
            "description": (
                "chat: responder consultas generales de órdenes, entregas, stock o chats; "
                "add_training_rule / remove_training_rule / list_training_rules: gestionar reglas de entrenamiento; "
                "send_report_all: difundir reporte al dueño y a Bravo; "
                "send_whatsapp_message: enviar un WhatsApp directo a un número o cliente; "
                "update_order_status: cambiar el estado de una orden existente; "
                "create_bravo_order: agendar una orden nueva en Bravo; "
                "update_order_payment: actualizar precio total, abono o pago de una orden; "
                "cash_summary: consultar resumen/cierre de caja (hoy, semana o mes) y saldos por cobrar; "
                "record_cash_transaction: registrar un gasto/egreso o ingreso en la caja de Bravo; "
                "approve_or_reject_order: aprobar una orden pendiente con precio y enviar cotización, o rechazarla; "
                "edit_bravo_order: editar fecha de entrega, notas, técnica/ubicación o sumar productos a una orden existente; "
                "adjust_inventory: sumar, restar o fijar stock de insumos/productos en inventario; "
                "shopping_list: generar la lista de compras sugerida de insumos agotados o en mínimo; "
                "client_history: ver ficha e historial completo de un cliente (órdenes, gastado y deuda); "
                "control_client_bot: pausar o reactivar el bot en el chat de un cliente específico."
            ),
        },
        "training_rule_text": {
            "type": "STRING",
            "nullable": True,
            "description": "Si action='add_training_rule', redacta la regla clara, concisa e imperativa que el bot deberá seguir al atender clientes.",
        },
        "training_rule_to_remove": {
            "type": "STRING",
            "nullable": True,
            "description": "Si action='remove_training_rule', el número de la regla (ej. '2') o palabra clave exacta a eliminar.",
        },
        "target_phone": {
            "type": "STRING",
            "nullable": True,
            "description": "OBLIGATORIO (no null) si action='send_whatsapp_message': número de teléfono destinatario (ej. '+56912345678' o '912345678'). Si nombró un cliente u orden, extrae su teléfono desde los DATOS REALES DEL TALLER.",
        },
        "target_message": {
            "type": "STRING",
            "nullable": True,
            "description": "OBLIGATORIO (no null) si action='send_whatsapp_message': el texto completo, claro y cordial que se enviará por WhatsApp a ese destinatario.",
        },
        "order_to_update": {
            "type": "STRING",
            "nullable": True,
            "description": "OBLIGATORIO (no null) si action='update_order_status': código de orden exacto (ej. 'BRV-00082') tomado de los DATOS REALES DEL TALLER, o el nombre del cliente si no dio código.",
        },
        "new_order_status": {
            "type": "STRING",
            "nullable": True,
            "enum": [
                "pendiente",
                "recibido",
                "diagnostico",
                "esperando_repuesto",
                "presupuesto_enviado",
                "diseno_aprobado",
                "en_reparacion",
                "listo",
                "entregado",
                "cancelado",
                "critico",
            ],
            "description": "OBLIGATORIO (no null) si action='update_order_status': estado técnico destino exacto.",
        },
        "status_note": {
            "type": "STRING",
            "nullable": True,
            "description": "Opcional si action='update_order_status': nota breve del motivo o comentario del cambio.",
        },
        "notify_client_on_status": {
            "type": "BOOLEAN",
            "nullable": True,
            "description": "Si action='update_order_status': true SOLO si el admin pidió avisar/notificar al cliente del cambio; en caso contrario false.",
        },
        "order_to_create": {
            "type": "OBJECT",
            "nullable": True,
            "description": "OBLIGATORIO (no null) si action='create_bravo_order': todos los detalles del pedido nuevo a agendar en Bravo.",
            "properties": {
                "client_name": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Nombre del cliente (ej. 'Juan Pérez', 'Empresa X'). Si no indicó nombre, null.",
                },
                "client_phone": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Teléfono del cliente si lo indicó o aparece en los datos del taller.",
                },
                "items": {
                    "type": "ARRAY",
                    "nullable": True,
                    "description": "Lista de uno o varios productos del pedido.",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "product": {"type": "STRING", "description": "Nombre del producto (ej. 'Polera algodón', 'Tazón blanco')."},
                            "details": {"type": "STRING", "description": "Color, tallas, ubicación del estampado y detalles del diseño."},
                            "quantity": {"type": "INTEGER", "description": "Cantidad de unidades (>= 1)."},
                            "print_technique": {
                                "type": "STRING",
                                "nullable": True,
                                "enum": ["dtf_textil", "sublimacion", "dtf_uv", "vinilo", "serigrafia"],
                            },
                            "unit_price": {
                                "type": "NUMBER",
                                "nullable": True,
                                "description": "Precio unitario en CLP si el admin lo indicó; si no, null.",
                            },
                        },
                        "required": ["product", "details", "quantity"],
                    },
                },
                "estimated_delivery_text": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Fecha de entrega en formato DD/MM/YYYY usando el calendario entregado, o 'Por definir'.",
                },
                "total_cost": {
                    "type": "NUMBER",
                    "nullable": True,
                    "description": "Precio total acordado en CLP (ej. 85000) si el admin lo mencionó; si no, null.",
                },
                "deposit": {
                    "type": "NUMBER",
                    "nullable": True,
                    "description": "Abono pagado en CLP (ej. 40000) si el admin lo mencionó; si no, null.",
                },
                "deposit_payment_method": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Método de pago del abono si se indicó (ej. 'transferencia', 'efectivo', 'debito', 'credito').",
                },
                "initial_status": {
                    "type": "STRING",
                    "nullable": True,
                    "enum": [
                        "pendiente",
                        "recibido",
                        "diagnostico",
                        "esperando_repuesto",
                        "presupuesto_enviado",
                        "diseno_aprobado",
                        "en_reparacion",
                        "listo",
                        "critico",
                    ],
                    "description": "Estado inicial solicitado; si el admin no especificó otro, usa 'recibido'.",
                },
                "print_location": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Ubicación del estampado (ej. 'pecho y espalda') si se mencionó.",
                },
                "notes": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Cualquier instrucción adicional, observación o detalle especial indicado por el admin.",
                },
                "notify_client": {
                    "type": "BOOLEAN",
                    "nullable": True,
                    "description": "true SOLO si el admin pidió avisar/confirmar al cliente por WhatsApp al crear la orden.",
                },
            },
            "required": [
                "client_name",
                "client_phone",
                "items",
                "estimated_delivery_text",
                "total_cost",
                "deposit",
                "deposit_payment_method",
                "initial_status",
                "print_location",
                "notes",
                "notify_client",
            ],
        },
        "payment_update": {
            "type": "OBJECT",
            "nullable": True,
            "description": "OBLIGATORIO (no null) si action='update_order_payment': datos de precio total, abono o pago a registrar en una orden existente.",
            "properties": {
                "order_ref": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Código de orden exacto (ej. 'BRV-00088') o nombre/teléfono del cliente.",
                },
                "total_cost": {
                    "type": "NUMBER",
                    "nullable": True,
                    "description": "Nuevo precio total de la orden en CLP si el admin lo indicó; si no lo mencionó, null.",
                },
                "deposit_amount": {
                    "type": "NUMBER",
                    "nullable": True,
                    "description": "Monto del abono o pago en CLP si el admin lo indicó; si no lo mencionó, null.",
                },
                "deposit_mode": {
                    "type": "STRING",
                    "nullable": True,
                    "enum": ["set", "add"],
                    "description": "'set' si indica el abono total/fijo (ej. 'su abono es de $14.000'); 'add' si indica un pago adicional que se suma a lo ya abonado (ej. 'abonó $10.000 más', 'pagó $15.000 de saldo').",
                },
                "mark_paid_full": {
                    "type": "BOOLEAN",
                    "nullable": True,
                    "description": "true si el admin indica que la orden quedó pagada completa / saldada / pagó el resto.",
                },
                "payment_method": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Método de pago si lo mencionó (ej. 'transferencia', 'efectivo', 'debito', 'credito').",
                },
                "note": {
                    "type": "STRING",
                    "nullable": True,
                    "description": "Nota breve opcional del pago.",
                },
                "notify_client": {
                    "type": "BOOLEAN",
                    "nullable": True,
                    "description": "true SOLO si el admin pidió avisar/confirmar el pago al cliente por WhatsApp.",
                },
            },
            "required": [
                "order_ref",
                "total_cost",
                "deposit_amount",
                "deposit_mode",
                "mark_paid_full",
                "payment_method",
                "note",
                "notify_client",
            ],
        },
        "cash_period": {
            "type": "STRING",
            "nullable": True,
            "enum": ["hoy", "semana", "mes"],
            "description": "Si action='cash_summary': período solicitado ('hoy', 'semana' o 'mes').",
        },
        "cash_tx": {
            "type": "OBJECT",
            "nullable": True,
            "description": "OBLIGATORIO si action='record_cash_transaction': movimiento de caja (gasto/egreso o ingreso).",
            "properties": {
                "transaction_type": {"type": "STRING", "enum": ["egreso", "ingreso"]},
                "amount": {"type": "NUMBER", "description": "Monto en CLP (> 0)."},
                "description": {"type": "STRING", "description": "Concepto o detalle del gasto/ingreso."},
                "payment_method": {"type": "STRING", "nullable": True, "description": "efectivo, transferencia, debito o credito."},
            },
            "required": ["transaction_type", "amount", "description", "payment_method"],
        },
        "approval_action": {
            "type": "OBJECT",
            "nullable": True,
            "description": "OBLIGATORIO si action='approve_or_reject_order': datos para aprobar o rechazar una orden.",
            "properties": {
                "order_ref": {"type": "STRING", "description": "Código BRV-XXXXX o nombre/teléfono del cliente."},
                "decision": {"type": "STRING", "enum": ["approve", "reject"]},
                "total_cost": {"type": "NUMBER", "nullable": True, "description": "Valor total CLP si decision='approve'."},
                "deposit_suggested": {"type": "NUMBER", "nullable": True, "description": "Abono sugerido opcional (si null se calcula 50%)."},
                "estimated_delivery_text": {"type": "STRING", "nullable": True, "description": "Fecha DD/MM/YYYY opcional."},
                "note": {"type": "STRING", "nullable": True, "description": "Nota adicional de aprobación o motivo de rechazo."},
                "used_items": {
                    "type": "ARRAY",
                    "nullable": True,
                    "description": "Insumos/prendas a descontar del inventario al aprobar, si el admin los mencionó.",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "item_query": {"type": "STRING"},
                            "quantity": {"type": "INTEGER"},
                        },
                        "required": ["item_query", "quantity"],
                    },
                },
                "send_whatsapp": {"type": "BOOLEAN", "nullable": True, "description": "true por defecto salvo que el admin diga no avisar."},
            },
            "required": ["order_ref", "decision", "total_cost", "deposit_suggested", "estimated_delivery_text", "note", "used_items", "send_whatsapp"],
        },
        "order_edit": {
            "type": "OBJECT",
            "nullable": True,
            "description": "OBLIGATORIO si action='edit_bravo_order': cambios a aplicar a una orden existente.",
            "properties": {
                "order_ref": {"type": "STRING", "description": "Código BRV-XXXXX o nombre/teléfono del cliente."},
                "estimated_delivery_text": {"type": "STRING", "nullable": True, "description": "Nueva fecha DD/MM/YYYY."},
                "print_technique": {"type": "STRING", "nullable": True},
                "print_location": {"type": "STRING", "nullable": True},
                "append_note": {"type": "STRING", "nullable": True, "description": "Nota técnica o comentario adicional a agregar."},
                "add_items": {
                    "type": "ARRAY",
                    "nullable": True,
                    "description": "Nuevos productos a sumar a la orden existente.",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "product": {"type": "STRING"},
                            "details": {"type": "STRING"},
                            "quantity": {"type": "INTEGER"},
                            "unit_price": {"type": "NUMBER", "nullable": True},
                        },
                        "required": ["product", "details", "quantity"],
                    },
                },
            },
            "required": ["order_ref", "estimated_delivery_text", "print_technique", "print_location", "append_note", "add_items"],
        },
        "inventory_adjustments": {
            "type": "ARRAY",
            "nullable": True,
            "description": "OBLIGATORIO si action='adjust_inventory': lista de ajustes de stock.",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "item_query": {"type": "STRING", "description": "Nombre, talla, color o ID del producto/insumo."},
                    "quantity": {"type": "INTEGER", "description": "Cantidad numérica (>= 0)."},
                    "mode": {"type": "STRING", "enum": ["add", "subtract", "set"], "description": "add=sumar, subtract=descontar, set=dejar en cantidad exacta."},
                },
                "required": ["item_query", "quantity", "mode"],
            },
        },
        "client_query": {
            "type": "STRING",
            "nullable": True,
            "description": "OBLIGATORIO si action='client_history': nombre, teléfono o código BRV-XXXXX del cliente.",
        },
        "bot_control": {
            "type": "OBJECT",
            "nullable": True,
            "description": "OBLIGATORIO si action='control_client_bot': pausar o reactivar el bot en el chat de un cliente.",
            "properties": {
                "target_query": {"type": "STRING", "description": "Teléfono, nombre del cliente o código BRV-XXXXX."},
                "mode": {"type": "STRING", "enum": ["pause", "resume"]},
                "pause_minutes": {"type": "INTEGER", "nullable": True, "description": "Duración en minutos si pausa (ej. 43200 para indefinido, null para defecto)."},
            },
            "required": ["target_query", "mode", "pause_minutes"],
        },
        "transcript": {
            "type": "STRING",
            "nullable": True,
            "description": "Si el entrenador/dueño envió un audio, resumen breve y fiel de lo que dijo.",
        },
    },
    "required": [
        "reply",
        "action",
        "training_rule_text",
        "training_rule_to_remove",
        "target_phone",
        "target_message",
        "order_to_update",
        "new_order_status",
        "status_note",
        "notify_client_on_status",
        "order_to_create",
        "payment_update",
        "cash_period",
        "cash_tx",
        "approval_action",
        "order_edit",
        "inventory_adjustments",
        "client_query",
        "bot_control",
    ],
}


@dataclass
class AdminGeminiReply:
    reply: str
    action: str = "chat"
    training_rule_text: str | None = None
    training_rule_to_remove: str | None = None
    target_phone: str | None = None
    target_message: str | None = None
    order_to_update: str | None = None
    new_order_status: str | None = None
    status_note: str | None = None
    notify_client_on_status: bool = False
    order_to_create: dict | None = None
    payment_update: dict | None = None
    cash_period: str | None = None
    cash_tx: dict | None = None
    approval_action: dict | None = None
    order_edit: dict | None = None
    inventory_adjustments: list[dict] | None = None
    client_query: str | None = None
    bot_control: dict | None = None
    transcript: str | None = None


async def ask_gemini_admin_assistant(
    *,
    text: str,
    history: list[dict],
    workshop_context: str,
    training_rules_context: str = "",
    owner_name: str | None = None,
    is_trainer: bool = False,
    audio_base64: str | None = None,
    audio_mimetype: str | None = None,
    image_base64: str | None = None,
    image_mimetype: str | None = None,
    extra_images: list[tuple[str, str]] | None = None,
    extra_audios: list[tuple[str, str]] | None = None,
) -> AdminGeminiReply | None:
    """
    Asistente operativo interno y entrenable (Modo Dueño / Entrenador) para BRAVO.
    Recibe el estado real en vivo de la base de datos y las reglas activas de atención,
    responde preguntas y obedece órdenes de entrenamiento del entrenador.
    """
    api_key = (settings.GEMINI_API_KEY or "").strip()
    if not api_key:
        return None

    candidate_models = _candidate_models()
    has_prior_history = any((t.get("text") or "").strip() for t in history)
    now_cl = _current_chile_datetime()
    weekday_es = WEEKDAY_NAMES_ES[now_cl.weekday()]
    today_str = f"{weekday_es} {now_cl.strftime('%d/%m/%Y')} ({now_cl.strftime('%H:%M')} hora Chile)"
    upcoming_days = ", ".join(
        f"{WEEKDAY_NAMES_ES[(now_cl + timedelta(days=i)).weekday()]} {(now_cl + timedelta(days=i)).strftime('%d/%m/%Y')}"
        for i in range(1, 8)
    )
    role_label = "Entrenador Principal y Supervisor de BRAVO" if is_trainer else "Administrador / Taller BRAVO"

    system_instruction = (
        "Eres el *Asistente Operativo Interno* de *Personalizaciones BRAVO* (taller de estampado y personalización).\n"
        f"Fecha y hora actual: {today_str}.\n"
        f"Próximos 7 días exactos: {upcoming_days}.\n"
        f"Quién te escribe: {owner_name or 'Supervisor BRAVO'} ({role_label}).\n"
        f"¿Conversación ya iniciada?: {'SÍ — NO vuelvas a saludar' if has_prior_history else 'NO'}.\n\n"
        "REGLAS ESTRICTAS:\n"
        "1. Hablas DIRECTAMENTE con tu supervisor/entrenador (tono ejecutivo, cercano, obediente y natural; NO lo llames literalmente 'dueño'). Usa formato WhatsApp limpio con saltos de línea reales (`\\n`) entre bloques, viñetas (`•`) y negritas con UN solo asterisco `*texto*` (nunca `**doble asterisco**`).\n"
        "2. Basa TODA tu respuesta operativa EXCLUSIVAMENTE en los DATOS REALES DEL TALLER proporcionados abajo. NUNCA inventes órdenes, clientes, precios ni cantidades.\n"
        "3. ENTRENAMIENTO Y ÓRDENES DE ATENCIÓN:\n"
        "   - Si el usuario te da una instrucción, corrección, regla o política sobre cómo debes atender a los clientes (ej. 'desde hoy di que...', 'cuando pregunten por X responde Y', 'anota esta regla...', 'nunca ofrezcas...', 'recuerda decirles...'), devuelve `action='add_training_rule'`, pon la instrucción limpia en `training_rule_text` y confirma brevemente que quedó guardada y que la aplicarás desde ya al atender clientes.\n"
        "   - Si pide borrar u olvidar una regla existente, devuelve `action='remove_training_rule'` e indica el número o frase clave en `training_rule_to_remove`.\n"
        "   - Si pregunta qué reglas o entrenamiento tienes activo, devuelve `action='list_training_rules'`.\n"
        "   - Si pide explícitamente mandar el reporte a los dos números (al suyo y al de Bravo), devuelve `action='send_report_all'` con el reporte listo en `reply`.\n"
        "3b. ENVÍO REAL DE MENSAJES POR WHATSAPP:\n"
        "   - SÍ tienes capacidad real para enviar mensajes de WhatsApp cuando el supervisor te lo ordena.\n"
        "   - Si te pide enviar un mensaje a un número (ej. 'mándale un mensaje al 912345678 diciendo...', 'escribe al +569... que...') o a un cliente/orden del taller (ej. 'avísale a Lau que su tazón está listo', 'mándale mensaje al cliente de la BRV-00080'), devuelve OBLIGATORIAMENTE `action='send_whatsapp_message'`, pon el teléfono en `target_phone` (buscándolo en los DATOS REALES DEL TALLER si nombró a un cliente u orden) y pon el mensaje exacto a enviar en `target_message`.\n"
        "   - NUNCA digas que enviaste un mensaje usando `action='chat'`. Si falta el número o qué texto enviar, pídelo brevemente con `action='chat'`.\n"
        "3c. CAMBIO REAL DE ESTADO DE ÓRDENES EN BRAVO:\n"
        "   - SÍ tienes poder real para cambiar el estado de cualquier orden de Bravo en la base de datos cuando el admin/entrenador te lo pida.\n"
        "   - Mapeo exacto de estados:\n"
        "     * 'por aprobar' / 'pendiente' -> `pendiente`\n"
        "     * 'recibido' / 'agendado' -> `recibido`\n"
        "     * 'en diseño' / 'diseño' / 'muestra' -> `diagnostico`\n"
        "     * 'esperando insumo' / 'esperando prenda' -> `esperando_repuesto`\n"
        "     * 'presupuesto enviado' / 'cotizado' -> `presupuesto_enviado`\n"
        "     * 'diseño aprobado' / 'aprobado' -> `diseno_aprobado`\n"
        "     * 'en producción' / 'producción' / 'estampando' -> `en_reparacion`\n"
        "     * 'listo' / 'listo para retiro' / 'terminado' -> `listo`\n"
        "     * 'entregado' / 'retirado' / 'completado' -> `entregado`\n"
        "     * 'cancelado' / 'anulado' -> `cancelado`\n"
        "     * 'crítico' / 'urgente' -> `critico`\n"
        "   - Si te piden cambiar el estado (ej. 'pasa la BRV-00080 a listo', 'marca como entregada la orden de Lau', 'pon la 82 en producción y avísale al cliente'), devuelve OBLIGATORIAMENTE `action='update_order_status'`, `order_to_update` (código `BRV-XXXXX` si aparece en el reporte, o nombre del cliente), `new_order_status` y `notify_client_on_status` (`true` solo si pidieron avisar al cliente).\n"
        "   - NUNCA digas que cambiaste el estado usando `action='chat'`.\n"
        "3d. AGENDAR / CREAR UNA NUEVA ORDEN EN BRAVO:\n"
        "   - SÍ tienes poder real para crear y agendar nuevas órdenes (`BRV-XXXXX`) en la base de datos de Bravo cuando el admin/entrenador te lo pida.\n"
        "   - Si te pide agendar/crear un pedido u orden (ej. 'agéndame 10 poleras negras talla M para Juan 912345678 para el viernes total $85.000 abono $40.000', 'agenda la orden de Katherine 56956705120 con abono de $14.000', 'anota este pedido en Bravo...'), devuelve OBLIGATORIAMENTE `action='create_bravo_order'` y llena `order_to_create` con TODOS los datos entregados. IMPORTANTE: revisa también la sección `CHATS RECIENTES DE CLIENTES EN WHATSAPP` abajo — si el cliente ya tiene un borrador o conversó por WhatsApp sobre sus productos/fecha, extrae esos productos, cantidades, teléfono y fecha directamente desde su chat para crear la orden sin hacer repetir nada al admin.\n"
        "   - Si el admin ya te dio el producto (o el cliente tiene borrador/productos claros en su chat de WhatsApp), CREA la orden de inmediato sin exigir datos opcionales. Solo pide aclaración con `action='chat'` si ni el admin ni el chat del cliente indican qué producto es.\n"
        "   - NUNCA digas que agendaste una orden usando `action='chat'`.\n"
        "3e. REGISTRAR ABONOS, PRECIOS TOTALES Y PAGOS EN ÓRDENES EXISTENTES:\n"
        "   - SÍ tienes poder real para actualizar el precio total (`repair_cost`), registrar abonos (`deposit`), marcar una orden como pagada/saldada y registrar el método de pago en Bravo.\n"
        "   - Si el admin dice ej. 'anota abono de $14.000 por transferencia a la BRV-00088', 'ponle valor total $35.000 a la orden de Ara', 'marca pagada completa la BRV-00082 en efectivo', devuelve OBLIGATORIAMENTE `action='update_order_payment'` y llena `payment_update`.\n"
        "   - NUNCA digas que registraste un abono o precio usando `action='chat'`.\n"
        "3f. OTRAS ACCIONES ADMINISTRATIVAS REALES (OBLIGATORIO usar su `action` correspondiente y NUNCA simularlas con `chat`):\n"
        "   - Caja / cierre / cuánto entró hoy/semana/mes -> `action='cash_summary'` + `cash_period`.\n"
        "   - Registrar gasto/egreso o ingreso en caja (ej. 'anota gasto de $18.500 en tintas efectivo') -> `action='record_cash_transaction'` + `cash_tx`.\n"
        "   - Aprobar o rechazar orden de Por Aprobar (ej. 'aprueba la BRV-00086 en $28.000 y mándale cotización', 'rechaza la BRV-00085 porque no hay talla') -> `action='approve_or_reject_order'` + `approval_action`.\n"
        "   - Editar orden existente (cambiar fecha, agregar nota, sumar producto) -> `action='edit_bravo_order'` + `order_edit`.\n"
        "   - Sumar, descontar o fijar stock en inventario (ej. 'llegaron 15 poleras negras L, súmalas al stock') -> `action='adjust_inventory'` + `inventory_adjustments`.\n"
        "   - Lista de compras / reposición para proveedor -> `action='shopping_list'`.\n"
        "   - Ficha o historial de un cliente (ej. 'historial de Lau', 'cuánto nos debe Camila') -> `action='client_history'` + `client_query`.\n"
        "   - Pausar o reactivar el bot en el chat de un cliente (ej. 'pausa el bot con Katherine', 'reactiva el bot al 991846378') -> `action='control_client_bot'` + `bot_control`.\n"
        "4. PRIORIDADES OPERATIVAS (cuando consulte estado del taller):\n"
        "   - Primero: órdenes *ATRASADAS* y entregas de *HOY / MAÑANA*.\n"
        "   - Segundo: solicitudes en bandeja *Por Aprobar* (`pendiente`) que esperan precio/cotización.\n"
        "   - Tercero: órdenes en diseño/producción, listas para retiro con saldo por cobrar o sin abono.\n"
        "   - Cuarto: alertas de *stock crítico / agotado* si son relevantes o si pregunta por inventario.\n"
        "5. Si envía un AUDIO, escúchalo completo, pon un resumen fiel en `transcript` y ejecuta exactamente lo que pidió (consulta o regla de entrenamiento).\n"
        "6. Si la conversación ya estaba iniciada, NO repitas saludos ('Hola', 'Buenos días'). Ve directo al punto.\n\n"
        f"REGLAS DE ENTRENAMIENTO ACTIVAS PARA ATENDER CLIENTES:\n{training_rules_context or '(Ninguna regla personalizada guardada todavía)'}\n\n"
        f"DATOS REALES EN VIVO DEL TALLER BRAVO:\n{workshop_context}"
    )

    contents: list[dict] = []
    for turn in history[-12:]:
        role = "model" if turn.get("role") == "model" else "user"
        turn_text = (turn.get("text") or "").strip()
        if turn_text:
            contents.append({"role": role, "parts": [{"text": turn_text}]})

    all_audios: list[tuple[str, str]] = []
    if audio_base64 and audio_mimetype:
        all_audios.append((audio_base64, audio_mimetype))
    for b64, mime in (extra_audios or []):
        if b64 and mime and (b64, mime) not in all_audios:
            all_audios.append((b64, mime))

    all_images: list[tuple[str, str]] = []
    if image_base64 and image_mimetype:
        all_images.append((image_base64, image_mimetype))
    for b64, mime in (extra_images or []):
        if b64 and mime and (b64, mime) not in all_images:
            all_images.append((b64, mime))

    user_parts: list[dict] = []
    if text:
        user_parts.append({"text": text})
    for a_b64, a_mime in all_audios:
        clean_audio_mime = a_mime.split(";", 1)[0].strip().lower()
        user_parts.append({
            "inline_data": {
                "mime_type": clean_audio_mime,
                "data": a_b64,
            }
        })
    if all_audios and not text:
        user_parts.append({
            "text": "El dueño envió esta nota de voz consultando sobre el taller. Escúchala, transcríbela en `transcript` y respóndele con los datos reales."
        })
    for i_b64, i_mime in all_images:
        clean_img_mime = i_mime.split(";", 1)[0].strip().lower()
        user_parts.append({
            "inline_data": {
                "mime_type": clean_img_mime,
                "data": i_b64,
            }
        })
    if not user_parts:
        return None

    contents.append({"role": "user", "parts": user_parts})

    payload = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": contents,
        "generationConfig": {
            "temperature": 0.25,
            "responseMimeType": "application/json",
            "responseSchema": ADMIN_RESPONSE_SCHEMA,
        },
    }

    data = None
    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            for idx, candidate_model in enumerate(candidate_models):
                url = f"{GEMINI_API_BASE}/{candidate_model}:generateContent"
                try:
                    resp = await client.post(
                        url,
                        headers={
                            "x-goog-api-key": api_key,
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                except Exception as exc:
                    logger.warning("Error conectando con Gemini Admin (%s): %r", candidate_model, exc)
                    if idx + 1 < len(candidate_models):
                        await asyncio.sleep(0.5)
                        continue
                    return None

                if resp.status_code == 200:
                    data = resp.json()
                    break

                logger.warning(
                    "Gemini Admin (%s) devolvió HTTP %s: %s",
                    candidate_model,
                    resp.status_code,
                    resp.text[:300],
                )
                if resp.status_code in RETRYABLE_STATUS_CODES or resp.status_code == 404:
                    if idx + 1 < len(candidate_models):
                        await asyncio.sleep(0.5)
                        continue
                return None
    except Exception as exc:
        logger.warning("Error inesperado en Gemini Admin: %r", exc)
        return None

    if data is None:
        return None

    try:
        candidates = data.get("candidates") or []
        parts = candidates[0]["content"]["parts"]
        raw_json = "".join(p.get("text", "") for p in parts).strip()
        parsed = json.loads(raw_json)
    except Exception as exc:
        logger.warning("Respuesta inesperada de Gemini Admin: %s", exc)
        return None

    reply = _strip_redundant_greeting((parsed.get("reply") or "").strip(), has_prior_history)
    reply = re.sub(r"\*\*([^*]+)\*\*", r"*\1*", reply)
    if not reply:
        return None

    action = (parsed.get("action") or "chat").strip()
    valid_admin_actions = {
        "chat",
        "add_training_rule",
        "remove_training_rule",
        "list_training_rules",
        "send_report_all",
        "send_whatsapp_message",
        "update_order_status",
        "create_bravo_order",
        "update_order_payment",
        "cash_summary",
        "record_cash_transaction",
        "approve_or_reject_order",
        "edit_bravo_order",
        "adjust_inventory",
        "shopping_list",
        "client_history",
        "control_client_bot",
    }
    if action not in valid_admin_actions:
        action = "chat"

    raw_order_create = parsed.get("order_to_create")
    order_to_create = raw_order_create if isinstance(raw_order_create, dict) else None
    raw_payment_upd = parsed.get("payment_update")
    payment_update = raw_payment_upd if isinstance(raw_payment_upd, dict) else None
    raw_cash_tx = parsed.get("cash_tx")
    cash_tx = raw_cash_tx if isinstance(raw_cash_tx, dict) else None
    raw_approval = parsed.get("approval_action")
    approval_action = raw_approval if isinstance(raw_approval, dict) else None
    raw_edit = parsed.get("order_edit")
    order_edit = raw_edit if isinstance(raw_edit, dict) else None
    raw_inv_adj = parsed.get("inventory_adjustments")
    inventory_adjustments = raw_inv_adj if isinstance(raw_inv_adj, list) else None
    raw_bot_ctrl = parsed.get("bot_control")
    bot_control = raw_bot_ctrl if isinstance(raw_bot_ctrl, dict) else None

    return AdminGeminiReply(
        reply=reply,
        action=action,
        training_rule_text=(parsed.get("training_rule_text") or "").strip() or None,
        training_rule_to_remove=(parsed.get("training_rule_to_remove") or "").strip() or None,
        target_phone=(parsed.get("target_phone") or "").strip() or None,
        target_message=(parsed.get("target_message") or "").strip() or None,
        order_to_update=(parsed.get("order_to_update") or "").strip() or None,
        new_order_status=(parsed.get("new_order_status") or "").strip() or None,
        status_note=(parsed.get("status_note") or "").strip() or None,
        notify_client_on_status=bool(parsed.get("notify_client_on_status")),
        order_to_create=order_to_create,
        payment_update=payment_update,
        cash_period=(parsed.get("cash_period") or "").strip() or None,
        cash_tx=cash_tx,
        approval_action=approval_action,
        order_edit=order_edit,
        inventory_adjustments=inventory_adjustments,
        client_query=(parsed.get("client_query") or "").strip() or None,
        bot_control=bot_control,
        transcript=(parsed.get("transcript") or None),
    )
