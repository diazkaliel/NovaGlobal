from dataclasses import dataclass, field
from datetime import datetime, timedelta
import json
import logging
from zoneinfo import ZoneInfo
import httpx

from app.core.settings import settings

logger = logging.getLogger("nova.whatsapp.gemini")

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
REQUEST_TIMEOUT_SECONDS = 35.0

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
        f"- Catálogo / precios referenciales actuales:\n{catalog_summary}\n\n"
        f"ESTADO ACTUAL DEL BORRADOR DEL PEDIDO:\n{json.dumps(clean_draft, ensure_ascii=False)}\n"
        f"¿Resumen ya mostrado esperando confirmación del cliente?: {'SÍ' if awaiting_confirmation else 'NO'}\n\n"
        "REGLAS DE CONVERSACIÓN Y AGENDAMIENTO:\n"
        "1. Responde natural, cercano y directo (estilo WhatsApp, sin menús numéricos robóticos salvo que el cliente pregunte qué opciones hay).\n"
        "2. Si el cliente envía un AUDIO (nota de voz), escúchalo completo, pon un resumen breve en `transcript`, extrae todos los datos del pedido en `draft_updates` y respóndele de forma natural sin decir 'no puedo escuchar audios'.\n"
        "3. Si el cliente envía una IMAGEN o un VIDEO corto de referencia, obsérvalo completo, describe brevemente lo relevante (ej. prenda, diseño o referencia) y confírmale que quedó registrado para su pedido.\n"
        "4. Una misma orden puede tener UNO O VARIOS productos/objetos (ej. 3 poleras + 2 tazones + 1 jockey). Guarda cada objeto en `draft_updates.items` con `product`, `details` (color/tallas/diseño) y `quantity` (entero >= 1), y además reúne `estimated_delivery_text` (fecha deseada o 'Por definir'). La imagen de diseño es opcional.\n"
        "5. Extrae SIEMPRE en `draft_updates` cualquier dato nuevo mencionado en este mensaje. Si el cliente agrega otro producto a un pedido en curso, devuelve en `draft_updates.items` la lista COMPLETA (los anteriores + los nuevos). Para fechas relativas como 'este viernes' o 'mañana', conviértelas a formato DD/MM/YYYY usando el calendario entregado.\n"
        "6. Pide SOLO los datos que todavía falten (de forma breve, 1 o 2 preguntas naturales).\n"
        "7. Cuando ya tengas `product`, `details`, `quantity` y `estimated_delivery_text`, y todavía NO hayas pedido confirmación, muestra un resumen claro con viñetas, pregunta si confirma agendar la orden y devuelve `action='chat'` y `awaiting_confirmation=true`.\n"
        "8. Devuelve `action='confirm_order'` ÚNICAMENTE cuando ya se mostró el resumen (`awaiting_confirmation` previo = SÍ) y el cliente acaba de confirmar explícitamente (ej. 'sí', 'confirmo', 'dale', 'agéndalo').\n"
        "9. Si el cliente menciona un código `BRV-XXXXX` u `ORD-XXXXX` preguntando por su estado, usa `action='lookup_order'` y pon el código en `order_number_to_lookup`.\n"
        "10. Si el cliente pide hablar con una persona, un ejecutivo o tiene un reclamo complejo, usa `action='handoff_human'`.\n"
        "11. Nunca prometas precios finales cerrados si el pedido requiere revisión de diseño; aclara que el equipo confirmará el valor final y muestra digital."
    )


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
) -> GeminiDecision | None:
    """
    Llama a Gemini con salida JSON estructurada soportando texto, notas de voz e imágenes.
    Retorna None ante cualquier fallo para permitir fallback limpio al flujo guiado.
    """
    api_key = (settings.GEMINI_API_KEY or "").strip()
    if not api_key:
        return None

    model = (settings.GEMINI_MODEL or "gemini-3.5-flash-lite").strip()
    url = f"{GEMINI_API_BASE}/{model}:generateContent"

    system_instruction = _build_system_instruction(
        catalog_summary=catalog_summary,
        address=address,
        schedule=schedule,
        whatsapp=whatsapp,
        contact_name=contact_name,
        draft=draft,
        awaiting_confirmation=awaiting_confirmation,
        last_order_number=last_order_number,
    )

    contents: list[dict] = []
    for turn in history[-10:]:
        role = "model" if turn.get("role") == "model" else "user"
        turn_text = (turn.get("text") or "").strip()
        if turn_text:
            contents.append({"role": role, "parts": [{"text": turn_text}]})

    user_parts: list[dict] = []
    if text:
        user_parts.append({"text": text})
    if audio_base64 and audio_mimetype:
        clean_audio_mime = audio_mimetype.split(";", 1)[0].strip().lower()
        user_parts.append({
            "inline_data": {
                "mime_type": clean_audio_mime,
                "data": audio_base64,
            }
        })
        if not text:
            user_parts.append({
                "text": "El cliente envió esta nota de voz por WhatsApp. Escúchala, transcríbela brevemente en `transcript` y responde."
            })
    if image_base64 and image_mimetype:
        clean_img_mime = image_mimetype.split(";", 1)[0].strip().lower()
        user_parts.append({
            "inline_data": {
                "mime_type": clean_img_mime,
                "data": image_base64,
            }
        })
        if not text and not audio_base64 and not video_base64:
            user_parts.append({
                "text": "El cliente envió esta imagen por WhatsApp (posible diseño o referencia de producto)."
            })
    if video_base64 and video_mimetype:
        clean_video_mime = video_mimetype.split(";", 1)[0].strip().lower()
        user_parts.append({
            "inline_data": {
                "mime_type": clean_video_mime,
                "data": video_base64,
            }
        })
        if not text and not audio_base64 and not image_base64:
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

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            resp = await client.post(
                url,
                headers={
                    "x-goog-api-key": api_key,
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            if resp.status_code != 200:
                logger.warning(
                    "Gemini devolvió HTTP %s: %s",
                    resp.status_code,
                    resp.text[:300],
                )
                return None
            data = resp.json()
    except Exception as exc:
        logger.warning("Error conectando con Gemini API: %s", exc)
        return None

    try:
        candidates = data.get("candidates") or []
        parts = candidates[0]["content"]["parts"]
        raw_json = "".join(p.get("text", "") for p in parts).strip()
        parsed = json.loads(raw_json)
    except Exception as exc:
        logger.warning("Respuesta inesperada de Gemini: %s", exc)
        return None

    reply = (parsed.get("reply") or "").strip()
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
