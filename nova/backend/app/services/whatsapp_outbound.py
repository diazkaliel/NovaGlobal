import logging
from urllib.parse import quote
import httpx

from app.core.settings import settings

logger = logging.getLogger("nova.whatsapp.outbound")


def clean_chile_phone_digits(phone: str | None) -> str:
    digits = "".join(c for c in (phone or "") if c.isdigit())
    if not digits:
        return ""
    if len(digits) == 9 and digits.startswith("9"):
        return f"56{digits}"
    if len(digits) == 8:
        return f"569{digits}"
    return digits


def build_whatsapp_fallback_url(phone: str | None, message: str) -> str:
    digits = clean_chile_phone_digits(phone)
    if not digits:
        return ""
    return f"https://wa.me/{digits}?text={quote(message)}"


async def send_whatsapp_via_bridge(phone: str | None, message: str) -> tuple[bool, str | None]:
    """
    Envía un mensaje saliente al cliente a través del puente local Baileys.
    Nunca lanza excepción para no bloquear operaciones del taller si el puente está apagado.
    """
    digits = clean_chile_phone_digits(phone)
    if not digits:
        return False, "El cliente no tiene un número de teléfono válido."

    bridge_url = (settings.WHATSAPP_BRIDGE_URL or "").strip().rstrip("/")
    secret = (settings.WHATSAPP_BRIDGE_SECRET or "").strip()
    if not bridge_url or not secret:
        return False, "Puente local de WhatsApp no configurado."

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                f"{bridge_url}/send",
                headers={"X-WhatsApp-Bridge-Secret": secret},
                json={"phone": f"+{digits}", "message": message},
            )
            if resp.status_code == 200:
                return True, None
            detail = ""
            try:
                detail = resp.json().get("detail", "")
            except Exception:
                detail = resp.text[:160]
            return False, detail or f"El puente respondió HTTP {resp.status_code}"
    except Exception as exc:
        logger.info("Puente WhatsApp no disponible al enviar notificación: %s", exc)
        return False, "El puente local de WhatsApp no está conectado en este momento."
