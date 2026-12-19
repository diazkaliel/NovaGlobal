from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import re
import unicodedata

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.settings import settings
from app.models.bravo_order import BravoOrderLine
from app.models.client import Client
from app.models.inventory import InventoryItem
from app.models.repair import Repair, RepairComment, RepairHistory
from app.models.whatsapp_session import WhatsAppSession
from app.services.bravo_admin_assistant import (
    handle_admin_whatsapp_query,
    is_admin_whatsapp_user,
    notify_bravo_supervisors,
)
from app.services.bravo_gemini_ai import analyze_with_gemini, is_gemini_configured
from app.services.repair_service import generate_order_number
from app.services.whatsapp_bot import get_active_config


WEEKDAYS_ES = {
    "lunes": 0,
    "martes": 1,
    "miercoles": 2,
    "jueves": 3,
    "viernes": 4,
    "sabado": 5,
    "domingo": 6,
}

MONTHS_ES = {
    "ene": 1, "enero": 1,
    "feb": 2, "febrero": 2,
    "mar": 3, "marzo": 3,
    "abr": 4, "abril": 4,
    "may": 5, "mayo": 5,
    "jun": 6, "junio": 6,
    "jul": 7, "julio": 7,
    "ago": 8, "agosto": 8,
    "sep": 9, "sept": 9, "septiembre": 9, "setiembre": 9,
    "oct": 10, "octubre": 10,
    "nov": 11, "noviembre": 11,
    "dic": 12, "diciembre": 12,
}

BRAVO_STATUS_LABELS = {
    "pendiente": "⏳ Pendiente de revisión",
    "recibido": "📥 Recibido (Agendado en taller)",
    "diagnostico": "🎨 En Diseño / Revisión de muestra",
    "esperando_repuesto": "🧵 Esperando prenda o insumo",
    "presupuesto_enviado": "💰 Cotización enviada",
    "diseno_aprobado": "✅ Diseño aprobado",
    "en_reparacion": "🛠️ En Producción / Estampado",
    "listo": "🎉 Listo para retiro o despacho",
    "entregado": "📦 Entregado",
    "cancelado": "❌ Cancelado",
}

GREETING_WORDS = {
    "hola", "holi", "buenas", "buenos dias", "buenas tardes", "buenas noches",
    "inicio", "menu", "ayuda", "start", "hi", "hello", "volver",
}

ORDER_INTENT_KEYWORDS = (
    "agendar", "pedido", "pedir", "encargar", "cotizar", "cotizacion",
    "quiero hacer", "necesito estampar", "estampar", "personalizar",
)

HUMAN_INTENT_KEYWORDS = (
    "hablar con alguien", "hablar con una persona", "persona", "humano",
    "ejecutivo", "asesor", "vendedor", "llamar", "soporte",
)

SKIP_DESIGN_WORDS = {
    "no", "omitir", "saltar", "despues", "luego", "mas tarde", "aun no",
    "todavia no", "sin diseño", "sin diseno", "sin imagen", "no tengo", "ninguno",
}

CONFIRM_WORDS = {
    "1", "si", "sip", "ok", "okay", "confirmo", "confirmar", "dale",
    "listo", "perfecto", "agendar", "de acuerdo", "yes", "correcto",
}

EDIT_WORDS = {"2", "editar", "corregir", "cambiar", "modificar"}
CANCEL_WORDS = {"3", "cancelar", "anular", "salir", "no quiero"}


@dataclass
class BotTurnResult:
    reply: str | None
    paused: bool = False
    stage: str = "menu"
    order_number: str | None = None
    order_id: int | None = None


def strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFD", text or "")
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(text).strip().lower())


def is_emoji_or_emoticon_only(text: str) -> bool:
    """Devuelve True si el texto contiene solo emojis, emoticones clásicos o signos sin letras/números."""
    trimmed = (text or "").strip()
    if not trimmed:
        return False
    cleaned = re.sub(r"(?:[:;=8][\-o*']?[)D(\[\]pP/\\|@3]|<3|\^\^)", "", trimmed).strip()
    if not cleaned:
        return True
    return not any(ch.isalnum() for ch in cleaned)


def clean_digits(value: str | None) -> str:
    if not value:
        return ""
    # Si llega un JID de WhatsApp (56912345678@s.whatsapp.net o con :device), quedarse con la parte izquierda
    head = value.split("@", 1)[0].split(":", 1)[0]
    return "".join(c for c in head if c.isdigit())


def normalize_phone(value: str | None) -> str:
    digits = clean_digits(value)
    if not digits:
        return ""
    return f"+{digits}"[:20]


def parse_quantity(text: str) -> int | None:
    norm = normalize_text(text)
    if norm in {"una", "uno", "un"}:
        return 1
    match = re.search(r"\b(\d{1,4})\b", norm)
    if not match:
        return None
    qty = int(match.group(1))
    if 1 <= qty <= 5000:
        return qty
    return None


def parse_estimated_delivery(text: str, today: date | None = None) -> tuple[date | None, str]:
    """
    Intenta convertir texto natural en español a una fecha real para el calendario de Bravo.
    Siempre retorna (fecha_o_None, texto_legible_para_mostrar).
    """
    ref = today or date.today()
    raw = text.strip()
    norm = normalize_text(raw)

    if any(p in norm for p in ("por definir", "sin apuro", "no se", "cuando puedan", "lo antes posible", "indefinido")):
        return None, "Por definir"

    if "pasado manana" in norm:
        target = ref + timedelta(days=2)
        return target, target.strftime("%d/%m/%Y")
    if "manana" in norm:
        target = ref + timedelta(days=1)
        return target, target.strftime("%d/%m/%Y")
    if norm == "hoy" or "para hoy" in norm:
        return ref, ref.strftime("%d/%m/%Y")

    # Formato ISO YYYY-MM-DD
    iso_match = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", norm)
    if iso_match:
        try:
            target = date(int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3)))
            return target, target.strftime("%d/%m/%Y")
        except ValueError:
            pass

    # Formato DD/MM/YYYY o DD-MM-YYYY o DD/MM
    dmy_match = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", norm)
    if dmy_match:
        day = int(dmy_match.group(1))
        month = int(dmy_match.group(2))
        year_str = dmy_match.group(3)
        year = ref.year
        if year_str:
            year = int(year_str) + 2000 if len(year_str) == 2 else int(year_str)
        try:
            target = date(year, month, day)
            if not year_str and target < ref:
                target = date(year + 1, month, day)
            return target, target.strftime("%d/%m/%Y")
        except ValueError:
            pass

    # Formato "20 de diciembre" o "20 dic"
    month_match = re.search(r"\b(\d{1,2})\s*(?:de\s+)?([a-z]{3,10})\b", norm)
    if month_match and month_match.group(2) in MONTHS_ES:
        day = int(month_match.group(1))
        month = MONTHS_ES[month_match.group(2)]
        try:
            target = date(ref.year, month, day)
            if target < ref:
                target = date(ref.year + 1, month, day)
            return target, target.strftime("%d/%m/%Y")
        except ValueError:
            pass

    # Día de la semana ("viernes", "el proximo lunes")
    for name, weekday_idx in WEEKDAYS_ES.items():
        if re.search(rf"\b{name}\b", norm):
            delta = (weekday_idx - ref.weekday()) % 7
            if delta == 0:
                delta = 7
            target = ref + timedelta(days=delta)
            return target, target.strftime("%d/%m/%Y")

    # Si escribió texto libre que no pudimos parsear (ej. "fines de mes"), lo guardamos como referencia
    return None, raw[:80]


def detect_print_technique(product: str, details: str) -> str:
    combined = normalize_text(f"{product} {details}")
    if any(k in combined for k in ("dtf uv", "uv", "termo", "stanley", "vidrio", "botella", "vaso")):
        return "dtf_uv"
    if any(k in combined for k in ("sublim", "tazon", "mug", "chopero", "ceramica", "lanyard")):
        return "sublimacion"
    if "vinilo" in combined:
        return "vinilo"
    if "serigraf" in combined:
        return "serigrafia"
    return "dtf_textil"


def build_menu_message(contact_name: str | None = None) -> str:
    saludo = f"¡Hola {contact_name}!" if contact_name else "¡Hola!"
    return (
        f"{saludo} Bienvenido a *Personalizaciones BRAVO*.\n\n"
        "¿En qué te puedo ayudar hoy? Responde con el número:\n\n"
        "1️⃣ *Agendar un pedido personalizado*\n"
        "2️⃣ *Ver productos y precios referenciales*\n"
        "3️⃣ *Consultar estado de mi orden* (ej. `BRV-00012`)\n"
        "4️⃣ *Dirección, horario y contacto*\n"
        "5️⃣ *Hablar con una persona del taller*\n\n"
        "_Escribe *menu* en cualquier momento para volver aquí._"
    )


async def get_or_create_session(
    db: AsyncSession,
    phone: str,
    system: str = "bravo",
    contact_name: str | None = None,
) -> WhatsAppSession:
    stmt = select(WhatsAppSession).where(
        WhatsAppSession.phone == phone,
        WhatsAppSession.system == system,
    )
    session = (await db.execute(stmt)).scalar_one_or_none()
    if session is None:
        session = WhatsAppSession(
            phone=phone,
            system=system,
            contact_name=(contact_name or "").strip()[:120] or None,
            stage="menu",
            draft_data={},
            last_message_at=datetime.now(timezone.utc),
        )
        db.add(session)
        await db.flush()
    else:
        if contact_name and contact_name.strip() and not session.contact_name:
            session.contact_name = contact_name.strip()[:120]
        session.last_message_at = datetime.now(timezone.utc)
    return session


async def find_or_create_bravo_client(
    db: AsyncSession,
    phone: str,
    contact_name: str | None = None,
) -> Client:
    """
    Busca un cliente existente de Bravo por teléfono exacto o últimos 9 dígitos
    para no duplicar fichas cuando cambia el formato (+56 9 vs 9XXXXXXXX).
    """
    target_digits = clean_digits(phone)
    exact_res = await db.execute(
        select(Client).where(Client.phone == phone, Client.system == "bravo")
    )
    client = exact_res.scalar_one_or_none()

    if client is None and len(target_digits) >= 8:
        tail = target_digits[-9:]
        candidates = (
            await db.execute(select(Client).where(Client.system == "bravo"))
        ).scalars().all()
        for candidate in candidates:
            cand_digits = clean_digits(candidate.phone)
            if cand_digits and (cand_digits == target_digits or cand_digits.endswith(tail)):
                client = candidate
                break

    clean_name = (contact_name or "").strip()[:100]
    if client is not None:
        if clean_name and client.name.lower().startswith(("cliente ", "visitante ")):
            client.name = clean_name
            db.add(client)
            await db.flush()
        return client

    fallback_name = clean_name or f"Cliente WhatsApp ({target_digits[-4:] if len(target_digits) >= 4 else 'Bravo'})"
    client = Client(
        name=fallback_name,
        phone=phone,
        system="bravo",
    )
    db.add(client)
    await db.flush()
    return client


async def build_catalog_reply(db: AsyncSession) -> str:
    items = (
        await db.execute(
            select(InventoryItem)
            .where(
                InventoryItem.system == "bravo",
                InventoryItem.archived_at.is_(None),
                InventoryItem.stock > 0,
            )
            .order_by(InventoryItem.name.asc())
            .limit(12)
        )
    ).scalars().all()

    lines = ["👕 *Catálogo disponible en BRAVO:*\n"]
    if items:
        for item in items:
            price_val = int(round(float(item.sale_price or 0)))
            price_str = f" — desde ${price_val:,}".replace(",", ".") if price_val > 0 else ""
            lines.append(f"• *{item.name}*{price_str}")
    else:
        config = await get_active_config(db, system="bravo")
        refs = config.reference_prices or []
        if refs:
            for ref in refs[:10]:
                dev = ref.get("device", "Producto")
                srv = ref.get("service", "")
                prc = ref.get("price", "")
                price_part = f" — ${int(prc):,}".replace(",", ".") if str(prc).isdigit() else ""
                lines.append(f"• *{dev}* ({srv}){price_part}")
        else:
            lines.extend([
                "• *Poleras y Polerones* (DTF Textil Ultra HD)",
                "• *Tazones y Mugs* (Sublimación Full Color)",
                "• *Jockeys Trucker / Snapback*",
                "• *Termos, Vasos Stanley y Botellas* (DTF UV 3D)",
                "• *Metros de DTF Textil y DTF UV*",
            ])

    lines.append(
        "\nTrabajamos desde *1 unidad* y tenemos precios por mayor desde 10 unidades.\n"
        "Si quieres agendar un pedido ahora, responde *1*."
    )
    return "\n".join(lines)


async def lookup_order_status(db: AsyncSession, order_number: str, phone: str) -> str:
    order = (
        await db.execute(
            select(Repair)
            .options(selectinload(Repair.client), selectinload(Repair.history))
            .where(Repair.order_number == order_number.upper(), Repair.system == "bravo")
        )
    ).scalar_one_or_none()

    if order is None:
        return (
            f"No encontré la orden *{order_number.upper()}* en Bravo.\n"
            "Revisa el código (ejemplo: `BRV-00012`) o escribe *menu* para volver."
        )

    # Validar que el WhatsApp desde el que consulta coincide con el teléfono del cliente
    sender_digits = clean_digits(phone)
    client_digits = clean_digits(order.client.phone if order.client else "")
    phone_matches = bool(
        sender_digits
        and client_digits
        and (
            sender_digits == client_digits
            or (len(sender_digits) >= 8 and client_digits.endswith(sender_digits[-8:]))
            or (len(client_digits) >= 8 and sender_digits.endswith(client_digits[-8:]))
        )
    )
    if not phone_matches:
        return (
            f"Por privacidad, la orden *{order.order_number}* está asociada a otro número de teléfono.\n"
            "Si necesitas ayuda con este pedido, responde *5* para hablar con una persona del taller."
        )

    status_label = BRAVO_STATUS_LABELS.get(order.status, order.status.upper())
    delivery_str = order.estimated_delivery.strftime("%d/%m/%Y") if order.estimated_delivery else "Por definir"
    cost_str = (
        f"${int(round(float(order.repair_cost))):,}".replace(",", ".")
        if order.repair_cost
        else "Pendiente de cotización"
    )

    return (
        f"📋 *Estado de tu orden {order.order_number}*\n\n"
        f"• *Producto:* {order.device_type} ({order.model})\n"
        f"• *Estado:* {status_label}\n"
        f"• *Entrega estimada:* {delivery_str}\n"
        f"• *Total:* {cost_str}\n\n"
        "Escribe *menu* si necesitas algo más."
    )


def extract_draft_items(draft: dict) -> list[dict]:
    """
    Consolida los objetos del pedido desde `draft['items']` y/o los campos individuales
    (`product`, `details`, `quantity`) en una lista normalizada de ítems.
    """
    items: list[dict] = []
    raw_items = draft.get("items")
    if isinstance(raw_items, list):
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            prod = str(entry.get("product") or "").strip()
            det = str(entry.get("details") or "").strip() or "Por confirmar"
            qty = int(entry.get("quantity") or 0)
            if prod and qty > 0:
                items.append({
                    "product": prod[:150],
                    "details": det[:250],
                    "quantity": qty,
                    "print_technique": entry.get("print_technique") or detect_print_technique(prod, det),
                })

    if draft.get("product") and draft.get("quantity"):
        single_prod = str(draft["product"]).strip()[:150]
        single_det = str(draft.get("details") or "Por confirmar").strip()[:250]
        single_qty = int(draft["quantity"])
        if single_prod and single_qty > 0:
            # Evitar duplicar si ya está representado en items
            already_present = any(
                i["product"].lower() == single_prod.lower()
                and i["quantity"] == single_qty
                and i["details"].lower() == single_det.lower()
                for i in items
            )
            if not already_present:
                items.append({
                    "product": single_prod,
                    "details": single_det,
                    "quantity": single_qty,
                    "print_technique": draft.get("print_technique") or detect_print_technique(single_prod, single_det),
                })

    return items


def build_confirmation_summary(draft: dict) -> str:
    items = extract_draft_items(draft)
    delivery_text = draft.get("estimated_delivery_text", "Por definir")
    has_design = "Sí (imagen recibida)" if draft.get("design_file_url") else "Se enviará después"

    if len(items) > 1:
        items_block = "\n".join(
            f"  {idx}. *{it['product']}* × {it['quantity']} — {it['details']}"
            for idx, it in enumerate(items, 1)
        )
        detail_section = f"• *Objetos ({len(items)}):*\n{items_block}\n"
    elif len(items) == 1:
        it = items[0]
        detail_section = (
            f"• *Producto:* {it['product']}\n"
            f"• *Detalle / Color / Talla:* {it['details']}\n"
            f"• *Cantidad:* {it['quantity']} unidad(es)\n"
        )
    else:
        detail_section = (
            f"• *Producto:* {draft.get('product', 'No indicado')}\n"
            f"• *Detalle / Color / Talla:* {draft.get('details', 'Sin detalles')}\n"
            f"• *Cantidad:* {draft.get('quantity', 1)} unidad(es)\n"
        )

    return (
        "📝 *Resumen de tu pedido para agendar en BRAVO:*\n\n"
        f"{detail_section}"
        f"• *Fecha estimada:* {delivery_text}\n"
        f"• *Imagen/Diseño:* {has_design}\n\n"
        "¿Confirmas que agendemos esta orden en taller?\n"
        "1️⃣ *Sí, agendar pedido*\n"
        "2️⃣ *Editar datos*\n"
        "3️⃣ *Cancelar*\n"
        "4️⃣ *Agregar otro objeto a esta orden*"
    )


async def create_order_from_draft(
    db: AsyncSession,
    phone: str,
    contact_name: str | None,
    draft: dict,
) -> Repair:
    client = await find_or_create_bravo_client(db, phone, contact_name)
    order_number = await generate_order_number(db, system="bravo")

    items = extract_draft_items(draft)
    if not items:
        fallback_prod = (draft.get("product") or "Pedido Personalizado").strip()
        fallback_det = (draft.get("details") or "Por confirmar con el cliente").strip()
        fallback_qty = max(1, int(draft.get("quantity") or 1))
        items = [{
            "product": fallback_prod,
            "details": fallback_det,
            "quantity": fallback_qty,
            "print_technique": draft.get("print_technique") or detect_print_technique(fallback_prod, fallback_det),
        }]

    total_units = sum(it["quantity"] for it in items)
    first_item = items[0]

    delivery_iso = draft.get("estimated_delivery_iso")
    delivery_text = draft.get("estimated_delivery_text") or "Por definir"
    design_url = draft.get("design_file_url")

    estimated_delivery: date | None = None
    if delivery_iso:
        try:
            estimated_delivery = date.fromisoformat(delivery_iso)
        except ValueError:
            estimated_delivery = None

    if len(items) == 1:
        device_type = first_item["product"][:150]
        brand = first_item["details"][:150] or "Personalizado"
        model = f"{total_units} unid. · WhatsApp"
        design_ref = first_item["details"][:500]
        reported_issue = (
            f"[Agendado vía WhatsApp]\n"
            f"Producto: {first_item['product']}\n"
            f"Cantidad: {first_item['quantity']} unidad(es)\n"
            f"Detalles/Talla/Color: {first_item['details']}\n"
            f"Fecha solicitada: {delivery_text}"
        )
    else:
        device_type = f"{first_item['product']} (+{len(items) - 1} más)"[:150]
        brand = "Pedido Multi-Objeto"
        model = f"{total_units} unid. · {len(items)} objetos · WhatsApp"
        items_lines = "\n".join(
            f"{idx}. {it['product']} x{it['quantity']} — {it['details']}"
            for idx, it in enumerate(items, 1)
        )
        design_ref = items_lines[:500]
        reported_issue = (
            f"[Agendado vía WhatsApp · {len(items)} objetos]\n"
            f"{items_lines}\n"
            f"Fecha solicitada: {delivery_text}"
        )

    technique = first_item.get("print_technique") or detect_print_technique(
        first_item["product"], first_item["details"]
    )

    order = Repair(
        order_number=order_number,
        client_id=client.id,
        device_type=device_type,
        brand=brand,
        model=model,
        reported_issue=reported_issue,
        design_reference=design_ref,
        estimated_delivery=estimated_delivery,
        design_file_url=design_url,
        print_technique=technique,
        status="pendiente",
        system="bravo",
    )
    db.add(order)
    await db.flush()

    # Guardar cada objeto como línea formal en bravo_order_lines
    for it in items:
        db.add(
            BravoOrderLine(
                repair_id=order.id,
                catalog_product_id=None,
                product_name=it["product"][:150],
                variant=it["details"][:120],
                quantity=int(it["quantity"]),
                unit_price=Decimal("0.00"),
            )
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    db.add(
        RepairHistory(
            repair_id=order.id,
            previous_status=None,
            new_status="pendiente",
            note="Solicitud agendada vía WhatsApp — pendiente de aprobación y cotización",
            changed_by_id=None,
            changed_at=now_iso,
        )
    )
    db.add(
        RepairComment(
            repair_id=order.id,
            sender="client",
            author_name=client.name,
            message=reported_issue,
            created_at=now_iso,
            is_read=False,
        )
    )
    return order


async def register_human_takeover(
    db: AsyncSession,
    raw_phone: str,
    owner_text: str = "",
    system: str = "bravo",
) -> dict:
    """
    Se ejecuta cuando el dueño responde manualmente desde su celular en un chat.
    - '/bot on' reactiva el bot inmediatamente para ese cliente.
    - '/bot off' pausa el bot por 30 días para ese cliente.
    - Cualquier mensaje normal del dueño pausa el bot por WHATSAPP_HUMAN_PAUSE_MINUTES.
    """
    phone = normalize_phone(raw_phone)
    if not phone:
        return {"status": "ignored", "reason": "invalid_phone"}

    session = await get_or_create_session(db, phone, system=system)
    cmd = normalize_text(owner_text)
    now = datetime.now(timezone.utc)

    if cmd in {"/bot on", "/bot activar", "#bot on"}:
        session.paused_until = None
        session.stage = "menu"
        session.draft_data = {}
        await db.commit()
        return {"status": "resumed", "phone": phone, "paused": False}

    if cmd in {"/bot off", "/bot pausar", "#bot off"}:
        session.paused_until = now + timedelta(days=30)
        session.stage = "human_handoff"
        await db.commit()
        return {"status": "paused_indefinitely", "phone": phone, "paused": True}

    pause_minutes = max(15, int(settings.WHATSAPP_HUMAN_PAUSE_MINUTES or 240))
    session.paused_until = now + timedelta(minutes=pause_minutes)
    session.stage = "human_handoff"
    await db.commit()
    return {
        "status": "paused_by_human",
        "phone": phone,
        "paused": True,
        "paused_until": session.paused_until.isoformat(),
    }


async def _build_catalog_context_for_ai(db: AsyncSession) -> str:
    items = (
        await db.execute(
            select(InventoryItem)
            .where(
                InventoryItem.system == "bravo",
                InventoryItem.archived_at.is_(None),
                InventoryItem.stock > 0,
            )
            .order_by(InventoryItem.name.asc())
            .limit(20)
        )
    ).scalars().all()

    if items:
        lines = []
        for item in items:
            price_val = int(round(float(item.sale_price or 0)))
            price_str = f" (${price_val:,} CLP ref.)".replace(",", ".") if price_val > 0 else ""
            lines.append(f"  * {item.name} [stock: {item.stock}]{price_str}")
        return "\n".join(lines)

    config = await get_active_config(db, system="bravo")
    refs = config.reference_prices or []
    if refs:
        return "\n".join(
            f"  * {r.get('device', 'Producto')} ({r.get('service', '')}) - ${r.get('price', '')} ({r.get('time', '')})"
            for r in refs[:12]
        )
    return "  * Poleras, polerones, tazones, jockeys, vasos Stanley y metros de DTF Textil / DTF UV."


def _append_ai_history(draft: dict, user_msg: str, model_reply: str) -> list[dict]:
    history = list(draft.get("ai_history") or [])
    if user_msg:
        history.append({"role": "user", "text": user_msg[:900]})
    if model_reply:
        history.append({"role": "model", "text": model_reply[:900]})
    return history[-16:]


async def _handle_with_gemini_mode(
    *,
    db: AsyncSession,
    session: WhatsAppSession,
    phone: str,
    raw_text: str,
    media_url: str | None,
    audio_base64: str | None,
    audio_mimetype: str | None,
    image_base64: str | None,
    image_mimetype: str | None,
    video_base64: str | None,
    video_mimetype: str | None,
    extra_images: list[tuple[str, str]] | None = None,
    extra_audios: list[tuple[str, str]] | None = None,
    extra_videos: list[tuple[str, str]] | None = None,
    now: datetime,
) -> BotTurnResult | None:
    """
    Maneja el turno usando Gemini (texto, audio e imágenes).
    Retorna None si Gemini no está disponible para caer limpiamente al flujo guiado.
    """
    draft = dict(session.draft_data or {})
    if media_url:
        draft["design_file_url"] = media_url

    config = await get_active_config(db, system="bravo")
    schedule = (config.content or {}).get("contact", {}).get(
        "schedule", "Lunes a Viernes 09:30 a 18:30 hrs | Sábados 10:00 a 14:00 hrs"
    )
    catalog_summary = await _build_catalog_context_for_ai(db)
    was_awaiting_confirmation = session.stage == "ai_confirm"

    training_rules = (config.content or {}).get("ai_training_rules") or []
    gemini_kwargs = dict(
        text=raw_text,
        history=list(draft.get("ai_history") or []),
        catalog_summary=catalog_summary,
        address=config.address or "Quillota",
        schedule=schedule,
        whatsapp=config.whatsapp or "+56 9 6754 7300",
        contact_name=session.contact_name,
        draft=draft,
        awaiting_confirmation=was_awaiting_confirmation,
        last_order_number=session.last_order_number,
        audio_base64=audio_base64,
        audio_mimetype=audio_mimetype,
        image_base64=image_base64,
        image_mimetype=image_mimetype,
        video_base64=video_base64,
        video_mimetype=video_mimetype,
    )
    if training_rules:
        gemini_kwargs["training_rules"] = training_rules
    if extra_images:
        gemini_kwargs["extra_images"] = extra_images
    if extra_audios:
        gemini_kwargs["extra_audios"] = extra_audios
    if extra_videos:
        gemini_kwargs["extra_videos"] = extra_videos

    decision = await analyze_with_gemini(**gemini_kwargs)
    if decision is None:
        return None

    # Mezclar cualquier campo nuevo extraído por Gemini
    updates = decision.draft_updates or {}
    if updates.get("items"):
        draft["items"] = updates["items"]
        # Mantener campos individuales sincronizados con el primer ítem para compatibilidad
        first_it = updates["items"][0]
        draft["product"] = first_it["product"]
        draft["details"] = first_it["details"]
        draft["quantity"] = first_it["quantity"]
        if first_it.get("print_technique"):
            draft["print_technique"] = first_it["print_technique"]
    else:
        if updates.get("product"):
            draft["product"] = str(updates["product"])[:150]
        if updates.get("details"):
            draft["details"] = str(updates["details"])[:450]
        if updates.get("quantity"):
            draft["quantity"] = int(updates["quantity"])
        if updates.get("print_technique"):
            draft["print_technique"] = str(updates["print_technique"])
    if updates.get("estimated_delivery_text"):
        parsed_date, display_date = parse_estimated_delivery(str(updates["estimated_delivery_text"]))
        draft["estimated_delivery_iso"] = parsed_date.isoformat() if parsed_date else None
        draft["estimated_delivery_text"] = display_date

    user_turn_summary = raw_text
    if decision.transcript:
        user_turn_summary = f"[Audio]: {decision.transcript}"
    elif video_base64 and not user_turn_summary:
        user_turn_summary = "[Cliente envió un video de referencia]"
    elif media_url and not user_turn_summary:
        user_turn_summary = "[Cliente envió una imagen de diseño]"

    # Acción: derivar a humano
    if decision.action == "handoff_human":
        pause_minutes = max(15, int(settings.WHATSAPP_HUMAN_PAUSE_MINUTES or 240))
        session.stage = "human_handoff"
        session.paused_until = now + timedelta(minutes=pause_minutes)
        draft["ai_history"] = _append_ai_history(draft, user_turn_summary, decision.reply)
        session.draft_data = draft
        await db.commit()
        await notify_bravo_supervisors(
            f"🙋 *Atención humana solicitada en BRAVO*\n\n"
            f"• *Cliente:* {session.contact_name or 'Sin nombre'} ({phone})\n"
            f"• *Mensaje:* {(user_turn_summary or raw_text)[:300]}\n\n"
            "_El bot se pausó en ese chat para que puedan responder directamente._",
            exclude_phone=phone,
        )
        return BotTurnResult(reply=decision.reply, paused=True, stage="human_handoff")

    # Acción: consultar estado de una orden existente
    if decision.action == "lookup_order" and decision.order_number_to_lookup:
        order_reply = await lookup_order_status(db, decision.order_number_to_lookup, phone)
        draft["ai_history"] = _append_ai_history(draft, user_turn_summary, order_reply)
        session.draft_data = draft
        session.stage = "menu"
        await db.commit()
        return BotTurnResult(reply=order_reply, stage="menu")

    # Acción: cancelar borrador
    if decision.action == "cancel_draft":
        preserved_history = _append_ai_history(draft, user_turn_summary, decision.reply)
        session.stage = "menu"
        session.draft_data = {"ai_history": preserved_history}
        await db.commit()
        return BotTurnResult(reply=decision.reply, stage="menu")

    # Acción: confirmar y agendar la orden real en PostgreSQL
    extracted_items = extract_draft_items(draft)
    has_required_fields = bool(extracted_items and draft.get("estimated_delivery_text"))

    if decision.action == "confirm_order":
        if not has_required_fields:
            # Guardia: nunca crear una orden incompleta; pedir lo que falta
            session.stage = "ai_chat"
            draft["ai_history"] = _append_ai_history(draft, user_turn_summary, decision.reply)
            session.draft_data = draft
            await db.commit()
            return BotTurnResult(reply=decision.reply, stage="ai_chat")

        if not was_awaiting_confirmation:
            # Guardia anti-agendamiento prematuro: primero mostrar resumen para confirmación explícita
            summary_msg = build_confirmation_summary(draft)
            session.stage = "ai_confirm"
            draft["ai_history"] = _append_ai_history(draft, user_turn_summary, summary_msg)
            session.draft_data = draft
            await db.commit()
            return BotTurnResult(reply=summary_msg, stage="ai_confirm")

        order = await create_order_from_draft(db, phone, session.contact_name, draft)
        session.last_order_number = order.order_number
        delivery_str = (
            order.estimated_delivery.strftime("%d/%m/%Y")
            if order.estimated_delivery
            else draft.get("estimated_delivery_text", "Por definir")
        )
        final_reply = (
            f"✅ *¡Solicitud recibida y agendada para aprobación!*\n\n"
            f"• *N° de Orden:* `{order.order_number}`\n"
            f"• *Producto:* {order.device_type} ({draft.get('quantity', 1)} unid.)\n"
            f"• *Fecha solicitada:* {delivery_str}\n\n"
            "Nuestro equipo revisará tu pedido y te enviará por este mismo WhatsApp la *aprobación con el valor total* y los datos para el *abono del 50%*.\n\n"
            f"Puedes consultar el avance cuando quieras escribiendo `{order.order_number}`."
        )
        preserved_history = _append_ai_history(draft, user_turn_summary, final_reply)
        session.stage = "menu"
        session.draft_data = {"ai_history": preserved_history}
        await db.commit()
        await notify_bravo_supervisors(
            f"🆕 *Nueva orden agendada por WhatsApp (Por Aprobar)*\n\n"
            f"• *Orden:* `{order.order_number}`\n"
            f"• *Cliente:* {session.contact_name or 'Sin nombre'} ({phone})\n"
            f"• *Pedido:* {order.device_type} ({order.model})\n"
            f"• *Entrega solicitada:* {delivery_str}\n"
            f"• *Diseño adjunto:* {'Sí' if order.design_file_url else 'No'}\n\n"
            "_Ya está en la bandeja Por Aprobar del panel Bravo._",
            exclude_phone=phone,
        )
        return BotTurnResult(
            reply=final_reply,
            stage="menu",
            order_number=order.order_number,
            order_id=order.id,
        )

    # Conversación normal en modo IA
    next_stage = "ai_confirm" if (decision.awaiting_confirmation and has_required_fields) else "ai_chat"
    draft["ai_history"] = _append_ai_history(draft, user_turn_summary, decision.reply)
    session.draft_data = draft
    session.stage = next_stage
    await db.commit()
    return BotTurnResult(reply=decision.reply, stage=next_stage)


async def handle_bravo_whatsapp_message(
    db: AsyncSession,
    raw_phone: str,
    text: str = "",
    contact_name: str | None = None,
    media_url: str | None = None,
    audio_base64: str | None = None,
    audio_mimetype: str | None = None,
    image_base64: str | None = None,
    image_mimetype: str | None = None,
    video_base64: str | None = None,
    video_mimetype: str | None = None,
    extra_images: list[tuple[str, str]] | None = None,
    extra_audios: list[tuple[str, str]] | None = None,
    extra_videos: list[tuple[str, str]] | None = None,
    is_self_chat: bool = False,
    system: str = "bravo",
) -> BotTurnResult:
    """
    Procesa un mensaje entrante de un cliente de WhatsApp y maneja el flujo completo
    de atención y agendamiento de órdenes en Bravo.
    Si GEMINI_API_KEY está configurada, usa lenguaje natural + comprensión de audios, imágenes y videos
    con respaldo automático al flujo guiado paso a paso.
    """
    phone = normalize_phone(raw_phone)
    if not phone:
        return BotTurnResult(reply=None, paused=False, stage="ignored")

    session = await get_or_create_session(db, phone, system=system, contact_name=contact_name)
    now = datetime.now(timezone.utc)
    raw_text = (text or "").strip()
    norm = normalize_text(raw_text)

    # 0. Modo Dueño / Asistente Interno del Taller (desde número autorizado o chat propio de Bravo)
    if is_admin_whatsapp_user(phone, is_self_chat=is_self_chat):
        draft_check = dict(session.draft_data or {})
        if norm in {"/modo cliente", "modo cliente"}:
            draft_check["admin_test_as_client"] = True
            session.draft_data = draft_check
            session.stage = "menu"
            await db.commit()
            return BotTurnResult(
                reply="🧪 Cambiado a *Modo Prueba Cliente*. Ahora te atenderé como a un cliente normal. Escribe `/modo admin` cuando quieras volver al Modo Dueño.",
                stage="menu",
            )
        if norm in {"/modo admin", "modo admin", "/modo dueno", "modo dueno", "/admin"}:
            draft_check.pop("admin_test_as_client", None)
            session.draft_data = draft_check
            session.stage = "admin_assistant"
            await db.commit()
            return BotTurnResult(
                reply="🛠️ Volviste al *Modo Dueño BRAVO*. Pregúntame en texto o audio qué órdenes tienes pendientes o usa `/resumen`.",
                stage="admin_assistant",
            )
        if not draft_check.get("admin_test_as_client"):
            has_admin_input = bool(raw_text or audio_base64 or image_base64 or extra_audios or extra_images)
            if not has_admin_input:
                await db.commit()
                return BotTurnResult(reply=None, paused=False, stage=session.stage)
            admin_reply = await handle_admin_whatsapp_query(
                db=db,
                session=session,
                raw_phone=phone,
                raw_text=raw_text,
                is_self_chat=is_self_chat,
                media_url=media_url,
                audio_base64=audio_base64,
                audio_mimetype=audio_mimetype,
                image_base64=image_base64,
                image_mimetype=image_mimetype,
                extra_images=extra_images,
                extra_audios=extra_audios,
            )
            return BotTurnResult(reply=admin_reply, paused=False, stage="admin_assistant")

    # 1. Respetar pausa humana activa (si el dueño intervino desde su celular o el cliente pidió persona)
    if session.paused_until is not None:
        paused_until = session.paused_until
        if paused_until.tzinfo is None:
            paused_until = paused_until.replace(tzinfo=timezone.utc)
        if paused_until > now:
            await db.commit()
            return BotTurnResult(reply=None, paused=True, stage="human_handoff")
        # La pausa expiró: volvemos a estado normal
        session.paused_until = None
        if session.stage == "human_handoff":
            session.stage = "menu"

    # Ignorar silenciosamente stickers, reacciones, GIFs sin texto o mensajes compuestos solo por emojis/emoticones
    has_media = bool(media_url or audio_base64 or video_base64 or extra_images or extra_audios or extra_videos)
    if not has_media and (not raw_text or is_emoji_or_emoticon_only(raw_text)):
        await db.commit()
        return BotTurnResult(reply=None, paused=False, stage=session.stage)

    # 2. Modo IA conversacional (Gemini) si hay GEMINI_API_KEY configurada
    if is_gemini_configured():
        ai_result = await _handle_with_gemini_mode(
            db=db,
            session=session,
            phone=phone,
            raw_text=raw_text,
            media_url=media_url,
            audio_base64=audio_base64,
            audio_mimetype=audio_mimetype,
            image_base64=image_base64,
            image_mimetype=image_mimetype,
            video_base64=video_base64,
            video_mimetype=video_mimetype,
            extra_images=extra_images,
            extra_audios=extra_audios,
            extra_videos=extra_videos,
            now=now,
        )
        if ai_result is not None:
            return ai_result

    # Si llegó solo audio o video pero Gemini no está configurado o falló temporalmente
    if (audio_base64 or video_base64) and not raw_text and not media_url:
        await db.commit()
        return BotTurnResult(
            reply=(
                "Recibí tu archivo, pero en este momento no pude procesarlo automáticamente.\n"
                "¿Me podrías escribir brevemente qué necesitas o responder *1* para agendar un pedido?"
            ),
            stage=session.stage,
        )

    # 3. Comandos globales en cualquier etapa (flujo guiado / fallback)
    if norm in {"menu", "volver", "inicio"}:
        session.stage = "menu"
        session.draft_data = {}
        await db.commit()
        return BotTurnResult(reply=build_menu_message(session.contact_name), stage="menu")

    if norm == "cancelar" and session.stage != "menu":
        session.stage = "menu"
        session.draft_data = {}
        await db.commit()
        return BotTurnResult(
            reply="Pedido cancelado sin problema. Escribe *menu* cuando quieras retomar.",
            stage="menu",
        )

    if any(k in norm for k in HUMAN_INTENT_KEYWORDS) or (session.stage == "menu" and norm == "5"):
        pause_minutes = max(15, int(settings.WHATSAPP_HUMAN_PAUSE_MINUTES or 240))
        session.stage = "human_handoff"
        session.paused_until = now + timedelta(minutes=pause_minutes)
        await db.commit()
        await notify_bravo_supervisors(
            f"🙋 *Atención humana solicitada en BRAVO*\n\n"
            f"• *Cliente:* {session.contact_name or 'Sin nombre'} ({phone})\n"
            f"• *Mensaje:* {(raw_text or 'Opción 5 - Hablar con persona')[:300]}\n\n"
            "_El bot se pausó en ese chat para que puedan responder directamente._",
            exclude_phone=phone,
        )
        return BotTurnResult(
            reply=(
                "Perfecto, dejo esta conversación en manos del equipo de *BRAVO*.\n"
                "Te responderemos personalmente en unos momentos."
            ),
            paused=True,
            stage="human_handoff",
        )

    # Si el cliente manda una imagen durante el flujo de pedido, la guardamos de inmediato en el borrador
    draft = dict(session.draft_data or {})
    if media_url:
        draft["design_file_url"] = media_url
        session.draft_data = draft

    # 3. Consulta directa de orden (BRV-XXXXX o ORD-XXXXX) desde el menú
    order_code_match = re.search(r"\b((?:brv|ord)-\d+)\b", norm)
    if order_code_match and session.stage == "menu":
        reply = await lookup_order_status(db, order_code_match.group(1), phone)
        await db.commit()
        return BotTurnResult(reply=reply, stage="menu")

    # 4. Máquina de estados del flujo de agendamiento
    if session.stage == "menu":
        if norm in GREETING_WORDS and not media_url:
            await db.commit()
            return BotTurnResult(reply=build_menu_message(session.contact_name), stage="menu")

        if norm == "1" or any(k in norm for k in ORDER_INTENT_KEYWORDS) or media_url:
            session.stage = "order_product"
            if media_url and not raw_text:
                await db.commit()
                return BotTurnResult(
                    reply=(
                        "¡Recibí tu imagen de diseño! 🎨 La dejé guardada para tu pedido.\n\n"
                        "¿En qué *producto* la quieres estampar? (Ej: polera, polerón, tazón, jockey, vaso Stanley)"
                    ),
                    stage="order_product",
                )
            await db.commit()
            return BotTurnResult(
                reply=(
                    "¡Genial! Vamos a agendar tu pedido en *BRAVO*.\n\n"
                    "1/5 · ¿Qué *producto* quieres personalizar?\n"
                    "_(Ej: poleras, polerón hoodie, tazones, jockeys, vaso Stanley, metros de DTF)_"
                ),
                stage="order_product",
            )

        if norm == "2" or any(k in norm for k in ("catalogo", "producto", "precio", "valor", "cuanto sale", "cuanto cuesta")):
            reply = await build_catalog_reply(db)
            await db.commit()
            return BotTurnResult(reply=reply, stage="menu")

        if norm == "3" or any(k in norm for k in ("estado", "mi pedido", "mi orden", "seguimiento")):
            last_hint = f" (tu última orden fue `{session.last_order_number}`)" if session.last_order_number else ""
            await db.commit()
            return BotTurnResult(
                reply=(
                    f"Envíame tu *número de orden*{last_hint} para revisar su estado.\n"
                    "Ejemplo: `BRV-00012`"
                ),
                stage="menu",
            )

        if norm == "4" or any(k in norm for k in ("direccion", "ubicacion", "donde quedan", "horario", "contacto")):
            config = await get_active_config(db, system="bravo")
            schedule = (config.content or {}).get("contact", {}).get(
                "schedule", "Lunes a Viernes 09:30 a 18:30 hrs | Sábados 10:00 a 14:00 hrs"
            )
            await db.commit()
            return BotTurnResult(
                reply=(
                    "📍 *Datos de Personalizaciones BRAVO*\n\n"
                    f"• *Dirección:* {config.address}\n"
                    f"• *Horario:* {schedule}\n"
                    f"• *WhatsApp:* {config.whatsapp}\n"
                    f"• *Instagram:* @personalizacionesbravo\n\n"
                    "Responde *1* si quieres agendar un pedido o *menu* para ver las opciones."
                ),
                stage="menu",
            )

        await db.commit()
        return BotTurnResult(reply=build_menu_message(session.contact_name), stage="menu")

    if session.stage == "order_product":
        if not raw_text:
            await db.commit()
            return BotTurnResult(
                reply="Indícame qué *producto* quieres personalizar (ej: polera negra, tazón blanco, jockey).",
                stage="order_product",
            )
        draft["product"] = raw_text[:150]
        session.draft_data = draft
        session.stage = "order_details"
        await db.commit()
        return BotTurnResult(
            reply=(
                f"Anotado: *{draft['product']}*.\n\n"
                "2/5 · Cuéntame los *detalles*: color, talla(s) y qué diseño o texto llevará.\n"
                "_(Ej: negro talla M, logo en el pecho y espalda)_"
            ),
            stage="order_details",
        )

    if session.stage == "order_details":
        if not raw_text and media_url:
            draft["details"] = "Según imagen enviada por WhatsApp"
        elif not raw_text:
            await db.commit()
            return BotTurnResult(
                reply="Indícame color, talla o detalle del diseño que necesitas.",
                stage="order_details",
            )
        else:
            draft["details"] = raw_text[:450]
        session.draft_data = draft
        session.stage = "order_quantity"
        await db.commit()
        return BotTurnResult(
            reply="3/5 · ¿Cuántas *unidades* necesitas? _(Escribe el número, ej: 5)_",
            stage="order_quantity",
        )

    if session.stage == "order_quantity":
        qty = parse_quantity(raw_text)
        if qty is None:
            await db.commit()
            return BotTurnResult(
                reply="No alcancé a leer la cantidad. Escríbela en números, por ejemplo: *1*, *5* o *20*.",
                stage="order_quantity",
            )
        draft["quantity"] = qty
        session.draft_data = draft
        # Si ya definió fecha en un objeto anterior de la misma orden, ir directo a resumen actualizado
        if draft.get("estimated_delivery_text"):
            session.stage = "order_confirm"
            await db.commit()
            return BotTurnResult(reply=build_confirmation_summary(draft), stage="order_confirm")
        session.stage = "order_date"
        await db.commit()
        return BotTurnResult(
            reply=(
                f"Perfecto, *{qty} unidad(es)*.\n\n"
                "4/5 · ¿Para qué *fecha* lo necesitas?\n"
                "_(Puedes escribir ej: *mañana*, *viernes*, *25/12* o *por definir*)_"
            ),
            stage="order_date",
        )

    if session.stage == "order_date":
        if not raw_text:
            await db.commit()
            return BotTurnResult(
                reply="Indícame la fecha estimada (ej: *viernes*, *25/12*) o escribe *por definir*.",
                stage="order_date",
            )
        parsed_date, display_date = parse_estimated_delivery(raw_text)
        draft["estimated_delivery_iso"] = parsed_date.isoformat() if parsed_date else None
        draft["estimated_delivery_text"] = display_date
        session.draft_data = draft

        # Si ya envió una imagen en pasos anteriores, pasamos directo a confirmación
        if draft.get("design_file_url"):
            session.stage = "order_confirm"
            await db.commit()
            return BotTurnResult(reply=build_confirmation_summary(draft), stage="order_confirm")

        session.stage = "order_design"
        await db.commit()
        return BotTurnResult(
            reply=(
                "5/5 · Si ya tienes la *imagen o logo* de tu diseño, envíamela ahora como foto.\n"
                "Si aún no la tienes lista, responde *omitir*."
            ),
            stage="order_design",
        )

    if session.stage == "order_design":
        if media_url:
            draft["design_file_url"] = media_url
            session.draft_data = draft
            session.stage = "order_confirm"
            await db.commit()
            return BotTurnResult(
                reply="¡Imagen recibida! 🎨\n\n" + build_confirmation_summary(draft),
                stage="order_confirm",
            )

        if norm in SKIP_DESIGN_WORDS or any(w in norm for w in ("omitir", "despues", "luego", "no tengo")):
            session.stage = "order_confirm"
            await db.commit()
            return BotTurnResult(reply=build_confirmation_summary(draft), stage="order_confirm")

        # Si escribió texto adicional sobre el diseño, lo anexamos a detalles y pasamos a confirmar
        if raw_text:
            prev_details = draft.get("details", "")
            draft["details"] = f"{prev_details} | Nota diseño: {raw_text}"[:450]
            session.draft_data = draft
            session.stage = "order_confirm"
            await db.commit()
            return BotTurnResult(reply=build_confirmation_summary(draft), stage="order_confirm")

    if session.stage == "order_confirm":
        if norm in CONFIRM_WORDS:
            order = await create_order_from_draft(db, phone, session.contact_name, draft)
            session.last_order_number = order.order_number
            session.stage = "menu"
            session.draft_data = {}
            await db.commit()

            delivery_str = (
                order.estimated_delivery.strftime("%d/%m/%Y")
                if order.estimated_delivery
                else draft.get("estimated_delivery_text", "Por definir")
            )
            await notify_bravo_supervisors(
                f"🆕 *Nueva orden agendada por WhatsApp (Por Aprobar)*\n\n"
                f"• *Orden:* `{order.order_number}`\n"
                f"• *Cliente:* {session.contact_name or 'Sin nombre'} ({phone})\n"
                f"• *Pedido:* {order.device_type} ({order.model})\n"
                f"• *Entrega solicitada:* {delivery_str}\n"
                f"• *Diseño adjunto:* {'Sí' if order.design_file_url else 'No'}\n\n"
                "_Ya está en la bandeja Por Aprobar del panel Bravo._",
                exclude_phone=phone,
            )
            return BotTurnResult(
                reply=(
                    f"✅ *¡Solicitud recibida y agendada para aprobación!*\n\n"
                    f"• *N° de Orden:* `{order.order_number}`\n"
                    f"• *Producto:* {order.device_type} ({draft.get('quantity', 1)} unid.)\n"
                    f"• *Fecha solicitada:* {delivery_str}\n\n"
                    "Nuestro equipo revisará tu pedido y te enviará por este mismo WhatsApp la *aprobación con el valor total* y los datos para el *abono del 50%*.\n\n"
                    f"Puedes consultar el avance cuando quieras escribiendo `{order.order_number}`."
                ),
                stage="menu",
                order_number=order.order_number,
                order_id=order.id,
            )

        if norm in EDIT_WORDS:
            session.stage = "order_product"
            session.draft_data = {"design_file_url": draft.get("design_file_url")} if draft.get("design_file_url") else {}
            await db.commit()
            return BotTurnResult(
                reply="Sin problema, empecemos de nuevo. ¿Qué *producto* quieres personalizar?",
                stage="order_product",
            )

        if norm in CANCEL_WORDS:
            session.stage = "menu"
            session.draft_data = {}
            await db.commit()
            return BotTurnResult(
                reply="Pedido cancelado. Si necesitas otra cosa, escribe *menu*.",
                stage="menu",
            )

        if norm in {"4", "agregar", "agregar otro", "otro producto", "otro objeto", "sumar otro"}:
            # Consolidar el ítem actual dentro de draft['items'] y volver a pedir el siguiente objeto
            current_items = extract_draft_items(draft)
            draft = {
                "items": current_items,
                "estimated_delivery_iso": draft.get("estimated_delivery_iso"),
                "estimated_delivery_text": draft.get("estimated_delivery_text"),
                "design_file_url": draft.get("design_file_url"),
            }
            session.draft_data = draft
            session.stage = "order_product"
            await db.commit()
            return BotTurnResult(
                reply=(
                    f"¡Perfecto! Ya llevamos *{len(current_items)} objeto(s)* en esta orden.\n\n"
                    "¿Qué otro *producto* quieres agregar?"
                ),
                stage="order_product",
            )

        await db.commit()
        return BotTurnResult(
            reply="Responde *1* para confirmar y agendar, *2* para editar, *3* para cancelar o *4* para agregar otro objeto.",
            stage="order_confirm",
        )

    # Fallback defensivo
    session.stage = "menu"
    session.draft_data = {}
    await db.commit()
    return BotTurnResult(reply=build_menu_message(session.contact_name), stage="menu")
