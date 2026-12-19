"""
Modo Dueño / Asistente Operativo Interno de WhatsApp para Personalizaciones BRAVO.
Permite al dueño consultar órdenes pendientes, atrasos, bandeja Por Aprobar, cobros y stock
mediante lenguaje natural, notas de voz o atajos rápidos desde su número o el chat propio de Bravo.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import re
import unicodedata
from zoneinfo import ZoneInfo

from sqlalchemy import asc, desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.core.settings import settings
from app.models.bravo_order import BravoOrderLine
from app.models.client import Client
from app.models.inventory import InventoryItem
from app.models.repair import Repair, RepairComment, RepairHistory
from app.models.whatsapp_session import WhatsAppSession
from app.services.bravo_admin_tools import (
    execute_approve_or_reject_order,
    execute_cash_summary,
    execute_cash_transaction,
    execute_client_bot_control,
    execute_client_history,
    execute_edit_bravo_order,
    execute_inventory_adjust,
    execute_shopping_list,
)
from app.services.bravo_gemini_ai import (
    ask_gemini_admin_assistant,
    is_gemini_configured,
)
from app.services.repair_service import VALID_STATUSES, generate_order_number
from app.services.whatsapp_bot import get_active_config
from app.services.whatsapp_outbound import (
    clean_chile_phone_digits,
    send_whatsapp_via_bridge,
)

ACTIVE_EXCLUDED_STATUSES = ("entregado", "cancelado")

STATUS_LABELS = {
    "pendiente": "Por Aprobar",
    "recibido": "Recibido",
    "diagnostico": "En Diseño",
    "esperando_repuesto": "Esperando Insumo",
    "presupuesto_enviado": "Presupuesto Enviado",
    "diseno_aprobado": "Diseño Aprobado",
    "en_reparacion": "En Producción",
    "listo": "Listo para Retiro",
    "critico": "Crítico",
    "en_garantia": "En Garantía",
    "entregado": "Entregado",
    "cancelado": "Cancelado",
}

STATUS_ALIASES = {
    "pendiente": "pendiente",
    "por aprobar": "pendiente",
    "por_aprobar": "pendiente",
    "recibido": "recibido",
    "agendado": "recibido",
    "diagnostico": "diagnostico",
    "diseno": "diagnostico",
    "en diseno": "diagnostico",
    "muestra": "diagnostico",
    "esperando_repuesto": "esperando_repuesto",
    "esperando insumo": "esperando_repuesto",
    "esperando prenda": "esperando_repuesto",
    "insumo": "esperando_repuesto",
    "presupuesto_enviado": "presupuesto_enviado",
    "presupuesto enviado": "presupuesto_enviado",
    "presupuesto": "presupuesto_enviado",
    "cotizado": "presupuesto_enviado",
    "diseno_aprobado": "diseno_aprobado",
    "diseno aprobado": "diseno_aprobado",
    "aprobado": "diseno_aprobado",
    "en_reparacion": "en_reparacion",
    "en produccion": "en_reparacion",
    "produccion": "en_reparacion",
    "estampando": "en_reparacion",
    "listo": "listo",
    "listo para retiro": "listo",
    "terminado": "listo",
    "entregado": "entregado",
    "retirado": "entregado",
    "completado": "entregado",
    "cancelado": "cancelado",
    "anulado": "cancelado",
    "critico": "critico",
    "urgente": "critico",
}


def _digits_only(raw: str | None) -> str:
    if not raw:
        return ""
    base = str(raw).split("@", 1)[0].split(":", 1)[0]
    return re.sub(r"\D", "", base)


def _today_chile() -> date:
    try:
        return datetime.now(ZoneInfo("America/Santiago")).date()
    except Exception:
        return date.today()


def _format_clp(amount: float | int | None) -> str:
    val = int(round(float(amount or 0)))
    return f"${val:,}".replace(",", ".")


def _parse_phone_digits_list(raw: str | None) -> list[str]:
    clean_raw = (raw or "").strip()
    if not clean_raw:
        return []
    entries = re.split(r"[,;\n]+", clean_raw)
    result: list[str] = []
    seen_last9: set[str] = set()
    for entry in entries:
        digits = clean_chile_phone_digits(entry) or _digits_only(entry)
        if len(digits) < 8:
            continue
        key = digits[-9:] if len(digits) >= 9 else digits
        if key not in seen_last9:
            seen_last9.add(key)
            result.append(digits)
    return result


def get_configured_admin_digits() -> set[str]:
    admin = _parse_phone_digits_list(settings.WHATSAPP_ADMIN_PHONES)
    trainer = _parse_phone_digits_list(getattr(settings, "WHATSAPP_TRAINER_PHONES", ""))
    return set(admin + trainer)


def _phone_matches_set(raw_phone: str | None, allowed_digits: set[str]) -> bool:
    if not allowed_digits:
        return False
    base_digits = _digits_only(raw_phone)
    phone_digits = clean_chile_phone_digits(base_digits) or base_digits
    if not phone_digits:
        return False
    for allowed in allowed_digits:
        if phone_digits == allowed:
            return True
        if len(phone_digits) >= 9 and len(allowed) >= 9 and phone_digits[-9:] == allowed[-9:]:
            return True
    return False


def is_admin_whatsapp_user(raw_phone: str | None, *, is_self_chat: bool = False) -> bool:
    """
    Autoriza Modo Dueño si:
    1. El mensaje vino del chat propio del WhatsApp conectado de Bravo (is_self_chat=True), o
    2. El teléfono coincide con alguno de los números en WHATSAPP_ADMIN_PHONES / WHATSAPP_TRAINER_PHONES.
    """
    if is_self_chat:
        return True
    return _phone_matches_set(raw_phone, get_configured_admin_digits())


def is_trainer_whatsapp_user(raw_phone: str | None, *, is_self_chat: bool = False) -> bool:
    """Identifica al entrenador principal del modelo (WHATSAPP_TRAINER_PHONES) o admins autorizados."""
    trainer_digits = set(_parse_phone_digits_list(getattr(settings, "WHATSAPP_TRAINER_PHONES", "")))
    if trainer_digits:
        return _phone_matches_set(raw_phone, trainer_digits)
    return is_admin_whatsapp_user(raw_phone, is_self_chat=is_self_chat)


def get_bravo_report_phones() -> list[str]:
    """Retorna la lista deduplicada de teléfonos (+569...) a los que el bot debe reportarse."""
    raw = (settings.BRAVO_WHATSAPP_ALERT_TO or "").strip()
    if not raw:
        raw = ",".join(
            p for p in [
                getattr(settings, "WHATSAPP_TRAINER_PHONES", ""),
                settings.WHATSAPP_ADMIN_PHONES,
            ]
            if (p or "").strip()
        )
    digits_list = _parse_phone_digits_list(raw)
    return [f"+{d}" for d in digits_list]


async def notify_bravo_supervisors(
    message: str,
    *,
    exclude_phone: str | None = None,
) -> list[tuple[str, bool, str | None]]:
    """
    Envía un reporte operativo a todos los supervisores configurados (entrenador + número Bravo).
    Nunca lanza excepción para no interrumpir el flujo principal del cliente o del taller.
    """
    recipients = get_bravo_report_phones()
    excluded_digits = _digits_only(exclude_phone)
    results: list[tuple[str, bool, str | None]] = []
    for target in recipients:
        t_digits = _digits_only(target)
        if excluded_digits and t_digits and (
            t_digits == excluded_digits
            or (len(t_digits) >= 9 and len(excluded_digits) >= 9 and t_digits[-9:] == excluded_digits[-9:])
        ):
            continue
        ok, err = await send_whatsapp_via_bridge(target, message)
        results.append((target, ok, err))
    return results


async def get_bravo_training_rules(db: AsyncSession) -> list[dict]:
    config = await get_active_config(db, system="bravo")
    raw_rules = (config.content or {}).get("ai_training_rules") or []
    cleaned: list[dict] = []
    for item in raw_rules:
        if isinstance(item, dict) and (item.get("rule") or "").strip():
            cleaned.append({
                "rule": str(item["rule"]).strip()[:400],
                "added_by": str(item.get("added_by") or "Entrenador")[:60],
                "created_at": str(item.get("created_at") or ""),
            })
        elif isinstance(item, str) and item.strip():
            cleaned.append({
                "rule": item.strip()[:400],
                "added_by": "Entrenador",
                "created_at": "",
            })
    return cleaned


async def add_bravo_training_rule(
    db: AsyncSession,
    rule_text: str,
    *,
    added_by: str = "Entrenador",
) -> tuple[bool, list[dict]]:
    clean_rule = (rule_text or "").strip()[:400]
    if not clean_rule:
        return False, await get_bravo_training_rules(db)
    config = await get_active_config(db, system="bravo")
    content = dict(config.content or {})
    rules = await get_bravo_training_rules(db)
    norm_new = clean_rule.lower()
    if any(r["rule"].lower() == norm_new for r in rules):
        return False, rules
    rules.append({
        "rule": clean_rule,
        "added_by": (added_by or "Entrenador")[:60],
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    content["ai_training_rules"] = rules[-40:]
    config.content = content
    flag_modified(config, "content")
    await db.commit()
    return True, content["ai_training_rules"]


async def remove_bravo_training_rule(
    db: AsyncSession,
    selector: str,
) -> tuple[bool, str | None, list[dict]]:
    config = await get_active_config(db, system="bravo")
    content = dict(config.content or {})
    rules = await get_bravo_training_rules(db)
    if not rules:
        return False, None, []

    sel = (selector or "").strip()
    removed_rule: str | None = None

    # 1. Intentar por número (1-based), ej. "2" o "regla 2"
    num_match = re.search(r"\b(\d+)\b", sel)
    if num_match:
        idx = int(num_match.group(1)) - 1
        if 0 <= idx < len(rules):
            removed_rule = rules.pop(idx)["rule"]

    # 2. Si no era índice válido, buscar coincidencia por texto
    if removed_rule is None and sel:
        sel_low = sel.lower()
        for i, item in enumerate(rules):
            if sel_low in item["rule"].lower():
                removed_rule = rules.pop(i)["rule"]
                break

    if removed_rule is None:
        return False, None, rules

    content["ai_training_rules"] = rules
    config.content = content
    flag_modified(config, "content")
    await db.commit()
    return True, removed_rule, rules


def format_training_rules_for_prompt(rules: list[dict]) -> str:
    if not rules:
        return "(Ninguna regla personalizada guardada todavía)"
    return "\n".join(f"{idx}. {r['rule']}" for idx, r in enumerate(rules, 1))


def format_training_rules_for_whatsapp(rules: list[dict]) -> str:
    if not rules:
        return (
            "📋 *Reglas de entrenamiento activas:* Ninguna todavía.\n\n"
            "Puedes darme órdenes directamente en texto o audio (ej. _\"Desde hoy recuérdale a los clientes que...\"_) "
            "o usar `/entrenar <regla>`."
        )
    lines = "\n".join(f"{idx}. {r['rule']}" for idx, r in enumerate(rules, 1))
    return (
        f"📋 *Reglas de entrenamiento activas ({len(rules)}):*\n\n"
        f"{lines}\n\n"
        "_Para borrar una regla escribe `/borrar regla <número>` o pídemelo en texto/audio._"
    )


async def build_bravo_workshop_snapshot(db: AsyncSession) -> dict:
    """Consulta en vivo órdenes activas, bandeja Por Aprobar, pagos pendientes e inventario bajo de Bravo."""
    today = _today_chile()
    tomorrow = today + timedelta(days=1)
    week_limit = today + timedelta(days=7)

    orders_res = await db.execute(
        select(Repair)
        .options(selectinload(Repair.client))
        .where(
            Repair.system == "bravo",
            Repair.status.notin_(ACTIVE_EXCLUDED_STATUSES),
        )
        .order_by(
            Repair.estimated_delivery.is_(None),
            asc(Repair.estimated_delivery),
            asc(Repair.created_at),
        )
        .limit(80)
    )
    active_orders = orders_res.scalars().all()

    order_ids = [o.id for o in active_orders]
    lines_by_order: dict[int, list[BravoOrderLine]] = {}
    if order_ids:
        lines_res = await db.execute(
            select(BravoOrderLine).where(BravoOrderLine.repair_id.in_(order_ids))
        )
        for line in lines_res.scalars().all():
            lines_by_order.setdefault(line.repair_id, []).append(line)

    low_stock_res = await db.execute(
        select(InventoryItem)
        .where(
            InventoryItem.system == "bravo",
            InventoryItem.archived_at.is_(None),
            InventoryItem.stock <= InventoryItem.min_stock,
        )
        .order_by(asc(InventoryItem.stock), asc(InventoryItem.name))
        .limit(25)
    )
    low_stock_items = low_stock_res.scalars().all()

    serialized_orders: list[dict] = []
    overdue: list[dict] = []
    due_today: list[dict] = []
    due_tomorrow: list[dict] = []
    due_week: list[dict] = []
    pending_approval: list[dict] = []
    ready_for_pickup: list[dict] = []
    missing_deposit: list[dict] = []
    status_counts: dict[str, int] = {}

    for o in active_orders:
        cost = float(o.repair_cost or 0)
        deposit = float(o.deposit or 0)
        balance = max(0.0, cost - deposit)
        est = o.estimated_delivery
        days_delta = (est - today).days if est else None

        order_lines = lines_by_order.get(o.id, [])
        if order_lines:
            items_desc = "; ".join(
                f"{ln.product_name} x{ln.quantity}" + (f" ({ln.variant})" if ln.variant else "")
                for ln in order_lines
            )
        else:
            items_desc = f"{o.device_type} | {o.brand} | {o.model}".strip(" |")

        urgency = "sin_fecha"
        if est is not None:
            if est < today:
                urgency = f"ATRASADA ({abs(days_delta)}d)"
            elif est == today:
                urgency = "ENTREGA HOY"
            elif est == tomorrow:
                urgency = "ENTREGA MAÑANA"
            elif est <= week_limit:
                urgency = f"en {days_delta}d ({est.strftime('%d/%m')})"
            else:
                urgency = est.strftime("%d/%m/%Y")

        entry = {
            "order_number": o.order_number,
            "status": o.status,
            "status_label": STATUS_LABELS.get(o.status, o.status),
            "client_name": o.client.name if o.client else "Sin cliente",
            "client_phone": o.client.phone if o.client else "",
            "items_summary": items_desc[:260],
            "technique": o.print_technique or "sin definir",
            "estimated_delivery": est.strftime("%d/%m/%Y") if est else "Por definir",
            "urgency": urgency,
            "cost": cost,
            "deposit": deposit,
            "balance": balance,
            "has_design": bool(o.design_file_url),
            "has_mockup": bool(o.mockup_file_url),
            "notes": (o.reported_issue or "").replace("\n", " ").strip()[:220],
        }
        serialized_orders.append(entry)
        status_counts[o.status] = status_counts.get(o.status, 0) + 1

        if o.status == "pendiente":
            pending_approval.append(entry)
        if o.status == "listo":
            ready_for_pickup.append(entry)
        if est is not None:
            if est < today:
                overdue.append(entry)
            elif est == today:
                due_today.append(entry)
            elif est == tomorrow:
                due_tomorrow.append(entry)
            elif est <= week_limit:
                due_week.append(entry)
        if cost > 0 and deposit <= 0 and o.status not in ("pendiente", "listo"):
            missing_deposit.append(entry)

    low_stock_list = [
        {
            "name": item.name,
            "category": item.category,
            "stock": int(item.stock),
            "min_stock": int(item.min_stock),
        }
        for item in low_stock_items
    ]

    # Chats recientes de clientes en WhatsApp (para que el dueño pueda consultar o agendar directo desde ellos)
    admin_digits = get_configured_admin_digits()
    sessions_res = await db.execute(
        select(WhatsAppSession)
        .where(WhatsAppSession.system == "bravo")
        .order_by(desc(WhatsAppSession.updated_at))
        .limit(20)
    )
    recent_client_chats: list[dict] = []
    for sess in sessions_res.scalars().all():
        if _phone_matches_set(sess.phone, admin_digits):
            continue
        s_draft = sess.draft_data or {}
        history_turns = [
            f"{'Cliente' if t.get('role') == 'user' else 'Bot'}: {str(t.get('text') or '').replace(chr(10), ' ')[:140]}"
            for t in (s_draft.get("ai_history") or [])[-4:]
            if (t.get("text") or "").strip()
        ]
        draft_items = s_draft.get("items") or []
        if draft_items:
            draft_desc = "; ".join(
                f"{it.get('product', '?')} x{it.get('quantity', 1)} ({it.get('details', '')})"
                for it in draft_items[:6]
                if isinstance(it, dict)
            )
        elif s_draft.get("product"):
            draft_desc = (
                f"{s_draft.get('product')} x{s_draft.get('quantity') or 1} "
                f"({s_draft.get('details') or ''})"
            ).strip()
        else:
            draft_desc = ""
        if not draft_desc and not history_turns:
            continue
        recent_client_chats.append({
            "phone": sess.phone,
            "name": sess.contact_name or "Sin nombre",
            "stage": sess.stage,
            "last_order_number": sess.last_order_number,
            "draft_desc": draft_desc[:260],
            "estimated_delivery_text": s_draft.get("estimated_delivery_text") or "",
            "has_design": bool(s_draft.get("design_file_url")),
            "recent_messages": history_turns,
        })
        if len(recent_client_chats) >= 12:
            break

    return {
        "today_str": today.strftime("%d/%m/%Y"),
        "total_active": len(serialized_orders),
        "status_counts": status_counts,
        "overdue": overdue,
        "due_today": due_today,
        "due_tomorrow": due_tomorrow,
        "due_week": due_week,
        "pending_approval": pending_approval,
        "ready_for_pickup": ready_for_pickup,
        "missing_deposit": missing_deposit,
        "orders": serialized_orders,
        "low_stock": low_stock_list,
        "recent_client_chats": recent_client_chats,
    }


def format_snapshot_for_gemini(snapshot: dict) -> str:
    """Formatea el estado del taller en texto compacto y estructurado para el contexto de Gemini."""
    lines: list[str] = [
        f"RESUMEN GENERAL (Hoy {snapshot['today_str']}):",
        f"- Total órdenes activas: {snapshot['total_active']}",
        f"- Atrasadas: {len(snapshot['overdue'])} | Entregas HOY: {len(snapshot['due_today'])} | Entregas MAÑANA: {len(snapshot['due_tomorrow'])}",
        f"- Por Aprobar (bandeja pendiente): {len(snapshot['pending_approval'])}",
        f"- Listas para retiro: {len(snapshot['ready_for_pickup'])}",
        f"- Con cotización pero sin abono registrado: {len(snapshot['missing_deposit'])}",
        f"- Insumos/productos con stock crítico o bajo: {len(snapshot['low_stock'])}",
    ]

    if snapshot["status_counts"]:
        breakdown = ", ".join(
            f"{STATUS_LABELS.get(st, st)}: {cnt}"
            for st, cnt in snapshot["status_counts"].items()
        )
        lines.append(f"- Desglose por estado: {breakdown}")

    lines.append("\nLISTA DE ÓRDENES ACTIVAS (ordenadas por urgencia):")
    if not snapshot["orders"]:
        lines.append("  (No hay órdenes activas en este momento)")
    else:
        for o in snapshot["orders"][:45]:
            money = (
                f"Total {_format_clp(o['cost'])} | Abono {_format_clp(o['deposit'])} | Saldo {_format_clp(o['balance'])}"
                if o["cost"] > 0
                else "Sin precio asignado aún"
            )
            design_flag = "con diseño" if o["has_design"] else "sin archivo diseño"
            lines.append(
                f"- {o['order_number']} [{o['status_label']}] ({o['urgency']}) | "
                f"Cliente: {o['client_name']} ({o['client_phone']}) | "
                f"Pedido: {o['items_summary']} | Técnica: {o['technique']} | "
                f"{money} | {design_flag} | Notas: {o['notes']}"
            )

    lines.append("\nALERTAS DE STOCK BAJO / AGOTADO:")
    if not snapshot["low_stock"]:
        lines.append("  (Sin alertas de stock bajo)")
    else:
        for it in snapshot["low_stock"]:
            tag = "AGOTADO" if it["stock"] <= 0 else f"stock {it['stock']}/{it['min_stock']}"
            lines.append(f"- {it['name']} ({it['category']}): {tag}")

    recent_chats = snapshot.get("recent_client_chats") or []
    lines.append("\nCHATS RECIENTES DE CLIENTES EN WHATSAPP (borradores y últimos mensajes):")
    if not recent_chats:
        lines.append("  (Sin chats recientes de clientes)")
    else:
        for ch in recent_chats:
            draft_part = f"Borrador: {ch['draft_desc']}" if ch["draft_desc"] else "Sin borrador"
            date_part = f" | Fecha borrador: {ch['estimated_delivery_text']}" if ch["estimated_delivery_text"] else ""
            design_part = " | Con diseño adjunto" if ch["has_design"] else ""
            last_ord = f" | Última orden: {ch['last_order_number']}" if ch["last_order_number"] else ""
            msgs_part = " || ".join(ch["recent_messages"][-3:])
            lines.append(
                f"- {ch['name']} ({ch['phone']}) [etapa: {ch['stage']}{last_ord}] | "
                f"{draft_part}{date_part}{design_part} | Mensajes: {msgs_part}"
            )

    return "\n".join(lines)


def format_deterministic_admin_summary(snapshot: dict, focus: str = "general") -> str:
    """Formato determinista (atajos rápidos y respaldo si Gemini no responde)."""
    if focus == "stock":
        if not snapshot["low_stock"]:
            return "✅ *Stock Bravo:* No hay insumos ni productos en stock bajo."
        stock_lines = []
        for it in snapshot["low_stock"][:15]:
            status_txt = (
                "🚨 AGOTADO (0)"
                if it["stock"] <= 0
                else f"{it['stock']} unid. (mín. {it['min_stock']})"
            )
            stock_lines.append(f"• *{it['name']}*: {status_txt}")
        body = "\n".join(stock_lines)
        return f"📦 *Alertas de Stock Bajo ({len(snapshot['low_stock'])}):*\n\n{body}"

    if focus == "aprobar":
        pend = snapshot["pending_approval"]
        if not pend:
            return "✅ *Bandeja Por Aprobar:* No tienes solicitudes pendientes de revisión."
        body = "\n".join(
            f"• `{o['order_number']}` — *{o['client_name']}*: {o['items_summary']} (Entrega: {o['estimated_delivery']})"
            for o in pend[:12]
        )
        return f"⏳ *Por Aprobar ({len(pend)}):*\n\n{body}\n\n_Revísalas en la bandeja Por Aprobar del panel Bravo para enviar cotización._"

    if focus == "atrasadas":
        urgent = snapshot["overdue"] + snapshot["due_today"]
        if not urgent:
            return "✅ No tienes órdenes atrasadas ni entregas urgentes para hoy."
        body = "\n".join(
            f"• `{o['order_number']}` [{o['status_label']}] — *{o['client_name']}* ({o['urgency']}): {o['items_summary']}"
            for o in urgent[:12]
        )
        return f"🚨 *Urgentes / Atrasadas y Hoy ({len(urgent)}):*\n\n{body}"

    if focus == "ayuda":
        return (
            "🛠️ *Modo Entrenador / Dueño BRAVO activo*\n\n"
            "Puedes hablarme en *texto o nota de voz* para:\n"
            "• Consultar el taller: _\"¿Qué tengo atrasado y para hoy?\"_, _\"¿Qué falta por aprobar?\"_, _\"¿Cómo está el stock?\"_\n"
            "• *Enviar mensajes por WhatsApp*: _\"Envíale al 912345678 que su pedido está listo\"_ o `/enviar 912345678 Hola...`\n"
            "• *Cambiar estado de una orden*: _\"Pasa la BRV-00080 a listo y avísale al cliente\"_ o `/estado BRV-00080 listo`\n"
            "• *Agendar una orden nueva*: _\"Agéndale a Juan (912345678) 10 poleras negras talla M para el viernes, total $85.000, abono $40.000\"_ (o directo desde un chat de cliente: _\"Agenda el pedido de Katherine con abono $14.000\"_)\n"
            "• *Registrar abonos y precios*: _\"Anota abono de $14.000 por transferencia a BRV-00088\"_ o `/abono BRV-00088 14000 transferencia`\n"
            "• *Entrenarme / darme órdenes de atención*: _\"Desde hoy dile a los clientes que...\"_, _\"Anota esta regla:...\"_\n"
            "• Enviar reportes a tu número y al de Bravo: _\"Mándanos el reporte a los dos\"_ o `/reportar`\n\n"
            "*Atajos rápidos:*\n"
            "`/resumen` · `/aprobar` · `/atrasadas` · `/stock` · `/compras` · `/reportar`\n"
            "`/caja [hoy|semana|mes]` · `/gasto <monto> <método> <detalle>`\n"
            "`/aprobar <BRV-XXXXX> <total> [nota]` · `/rechazar <BRV-XXXXX> <motivo>`\n"
            "`/estado <BRV-XXXXX> <estado> [avisar]`\n"
            "`/abono <BRV-XXXXX> <monto> [método]` · `/precio <BRV-XXXXX> <total>`\n"
            "`/cliente <nombre o tel>` · `/pausar <cliente>` · `/reactivar <cliente>`\n"
            "`/enviar <número> <mensaje>`\n"
            "`/entrenar <regla>` · `/reglas` · `/borrar regla <n>`\n"
            "`/modo cliente` (probar como cliente) · `/modo admin` (volver)"
        )

    parts = [f"📊 *Resumen Taller BRAVO ({snapshot['today_str']})*"]
    parts.append(
        f"• Activas: *{snapshot['total_active']}* | Por aprobar: *{len(snapshot['pending_approval'])}*\n"
        f"• Atrasadas: *{len(snapshot['overdue'])}* | Hoy: *{len(snapshot['due_today'])}* | Mañana: *{len(snapshot['due_tomorrow'])}*\n"
        f"• Listas p/ retiro: *{len(snapshot['ready_for_pickup'])}* | Stock bajo: *{len(snapshot['low_stock'])}*"
    )

    priority_list = (snapshot["overdue"] + snapshot["due_today"] + snapshot["due_tomorrow"])[:6]
    if priority_list:
        lines = "\n".join(
            f"  - `{o['order_number']}` ({o['urgency']} · {o['status_label']}): *{o['client_name']}* — {o['items_summary'][:80]}"
            for o in priority_list
        )
        parts.append(f"\n🔥 *Prioridad inmediata:*\n{lines}")

    if snapshot["pending_approval"]:
        lines = "\n".join(
            f"  - `{o['order_number']}`: *{o['client_name']}* — {o['items_summary'][:80]}"
            for o in snapshot["pending_approval"][:5]
        )
        parts.append(f"\n⏳ *Pendientes por aprobar:*\n{lines}")

    if snapshot["low_stock"]:
        stock_names = ", ".join(
            f"{it['name']} ({it['stock']})" for it in snapshot["low_stock"][:5]
        )
        parts.append(f"\n⚠️ *Stock crítico:* {stock_names}")

    if snapshot["total_active"] == 0 and not snapshot["low_stock"]:
        parts.append("\n✅ ¡Todo al día! No hay órdenes pendientes ni alertas de stock.")

    return "\n".join(parts)


async def _resolve_target_phones(db: AsyncSession, raw_target: str | None) -> list[str]:
    """
    Resuelve uno o varios teléfonos destinatarios desde texto libre:
    - Números directos (ej. '912345678', '+56912345678', '67547300', varios separados por coma)
    - Código de orden (ej. 'BRV-00082')
    - Nombre de cliente en Bravo (búsqueda por coincidencia en tabla clients)
    """
    raw = (raw_target or "").strip()
    if not raw:
        return []

    # 1. Intentar extraer números explícitos (8 a 15 dígitos)
    direct_phones = _parse_phone_digits_list(raw)
    if direct_phones:
        return [f"+{d}" for d in direct_phones]

    # 2. Buscar por código de orden BRV-XXXXX / ORD-XXXXX
    code_match = re.search(r"\b((?:brv|ord)-\d+)\b", raw, re.IGNORECASE)
    if code_match:
        code = code_match.group(1).upper()
        res = await db.execute(
            select(Repair)
            .options(selectinload(Repair.client))
            .where(Repair.order_number == code)
            .limit(1)
        )
        order = res.scalar_one_or_none()
        if order and order.client and order.client.phone:
            digits = clean_chile_phone_digits(order.client.phone)
            if digits:
                return [f"+{digits}"]

    # 3. Buscar cliente de Bravo por nombre
    client_res = await db.execute(
        select(Client)
        .where(Client.system == "bravo", Client.name.ilike(f"%{raw}%"))
        .limit(3)
    )
    matches = [c for c in client_res.scalars().all() if c.phone]
    if len(matches) == 1:
        digits = clean_chile_phone_digits(matches[0].phone)
        if digits:
            return [f"+{digits}"]

    return []


async def _execute_direct_whatsapp_send(
    db: AsyncSession,
    raw_target: str | None,
    message_text: str | None,
) -> str:
    clean_msg = (message_text or "").strip()
    if not clean_msg:
        return "⚠️ Falta el texto del mensaje a enviar. Indícame qué quieres que le escriba."

    targets = await _resolve_target_phones(db, raw_target)
    if not targets:
        return (
            f"⚠️ No pude identificar un número de WhatsApp válido para *{raw_target or 'destinatario'}*.\n"
            "Indícame el número (ej. `912345678` o `+56912345678`) o el código de orden (`BRV-XXXXX`)."
        )

    sent_ok: list[str] = []
    sent_err: list[str] = []
    for target in targets[:5]:
        ok, err = await send_whatsapp_via_bridge(target, clean_msg)
        if ok:
            sent_ok.append(target)
        else:
            sent_err.append(f"{target} ({err or 'error al enviar'})")

    parts: list[str] = []
    if sent_ok:
        parts.append(
            f"✅ *Mensaje enviado a {', '.join(sent_ok)}:*\n"
            f"_{clean_msg}_"
        )
    if sent_err:
        parts.append(
            f"❌ *No se pudo enviar a:* {', '.join(sent_err)}"
        )
    return "\n\n".join(parts)


def _normalize_status_input(raw_status: str | None) -> str | None:
    if not raw_status:
        return None
    clean = unicodedata.normalize("NFKD", raw_status.strip().lower())
    clean = "".join(ch for ch in clean if not unicodedata.combining(ch))
    clean = re.sub(r"\s+", " ", clean).strip()
    mapped = STATUS_ALIASES.get(clean)
    if mapped and mapped in VALID_STATUSES:
        return mapped
    underscored = clean.replace(" ", "_")
    if underscored in VALID_STATUSES:
        return underscored
    return None


async def _find_bravo_order_for_admin(
    db: AsyncSession,
    order_ref: str | None,
) -> tuple[Repair | None, list[Repair]]:
    """
    Busca una orden de Bravo por código (`BRV-00082`, `BRV-82`, `#82`) o por nombre de cliente.
    Retorna (orden_unica, lista_candidatas_si_hubo_ambiguedad).
    """
    raw = (order_ref or "").strip()
    if not raw:
        return None, []

    # 1. Código explícito BRV-XXXXX o número corto (#82 / 82)
    code_match = re.search(r"(?:brv[-\s]*)?(\d{1,6})\b", raw, re.IGNORECASE)
    if code_match and (
        re.search(r"\bbrv\b|brv-|#", raw, re.IGNORECASE) or raw.isdigit()
    ):
        num = int(code_match.group(1))
        formatted_code = f"BRV-{num:05d}"
        res = await db.execute(
            select(Repair)
            .options(selectinload(Repair.client))
            .where(Repair.system == "bravo", Repair.order_number == formatted_code)
            .limit(1)
        )
        found = res.scalar_one_or_none()
        if found:
            return found, []

    # 2. Coincidencia exacta de order_number
    res_exact = await db.execute(
        select(Repair)
        .options(selectinload(Repair.client))
        .where(Repair.system == "bravo", Repair.order_number.ilike(raw))
        .limit(1)
    )
    found_exact = res_exact.scalar_one_or_none()
    if found_exact:
        return found_exact, []

    # 3. Búsqueda por teléfono del cliente entre órdenes activas de Bravo
    ref_digits = clean_chile_phone_digits(raw)
    if len(ref_digits) >= 8 and not re.search(r"[a-zA-Z]{2,}", raw):
        res_all_active = await db.execute(
            select(Repair)
            .options(selectinload(Repair.client))
            .where(
                Repair.system == "bravo",
                Repair.status.notin_(ACTIVE_EXCLUDED_STATUSES),
            )
            .order_by(desc(Repair.id))
            .limit(80)
        )
        phone_matches = []
        for ord_row in res_all_active.scalars().all():
            c_digits = clean_chile_phone_digits(ord_row.client.phone if ord_row.client else "")
            if c_digits and (
                c_digits == ref_digits
                or (len(c_digits) >= 9 and len(ref_digits) >= 9 and c_digits[-9:] == ref_digits[-9:])
            ):
                phone_matches.append(ord_row)
        if len(phone_matches) == 1:
            return phone_matches[0], []
        if len(phone_matches) > 1:
            return None, phone_matches[:6]

    # 4. Búsqueda por nombre de cliente entre órdenes activas de Bravo
    res_client = await db.execute(
        select(Repair)
        .join(Client, Repair.client_id == Client.id)
        .options(selectinload(Repair.client))
        .where(
            Repair.system == "bravo",
            Repair.status.notin_(ACTIVE_EXCLUDED_STATUSES),
            Client.name.ilike(f"%{raw}%"),
        )
        .order_by(asc(Repair.created_at))
        .limit(6)
    )
    matches = res_client.scalars().all()
    if len(matches) == 1:
        return matches[0], []
    return None, list(matches)


async def _execute_order_status_update(
    db: AsyncSession,
    order_ref: str | None,
    raw_status: str | None,
    *,
    note: str | None = None,
    notify_client: bool = False,
    author_label: str = "Admin WhatsApp",
) -> str:
    new_status = _normalize_status_input(raw_status)
    if not new_status:
        valid_human = ", ".join(
            f"`{k}` ({v})"
            for k, v in STATUS_LABELS.items()
            if k in {"pendiente", "recibido", "diagnostico", "presupuesto_enviado", "diseno_aprobado", "en_reparacion", "listo", "entregado", "cancelado"}
        )
        return f"⚠️ No reconocí el estado *{raw_status or ''}*.\nEstados válidos: {valid_human}."

    order, ambiguous = await _find_bravo_order_for_admin(db, order_ref)
    if ambiguous:
        lines = "\n".join(
            f"• `{o.order_number}` ({STATUS_LABELS.get(o.status, o.status)}) — *{o.client.name if o.client else 'Sin cliente'}*: {o.device_type}"
            for o in ambiguous
        )
        return (
            f"⚠️ Encontré varias órdenes activas para *{order_ref}*:\n\n{lines}\n\n"
            "Indícame el código exacto (`BRV-XXXXX`) que quieres actualizar."
        )
    if order is None:
        return f"⚠️ No encontré ninguna orden de Bravo con referencia *{order_ref or '(vacía)'}*."

    previous_status = order.status
    prev_label = STATUS_LABELS.get(previous_status, previous_status)
    new_label = STATUS_LABELS.get(new_status, new_status)

    if previous_status == new_status:
        return f"ℹ️ La orden `{order.order_number}` ya se encuentra en estado *{new_label}*."

    history_note = (note or "").strip() or f"Estado cambiado vía WhatsApp por {author_label}"
    order.status = new_status
    db.add(
        RepairHistory(
            repair_id=order.id,
            previous_status=previous_status,
            new_status=new_status,
            note=history_note[:500],
            changed_by_id=None,
            changed_at=datetime.now(timezone.utc).isoformat(),
        )
    )
    await db.commit()

    client_name = order.client.name if order.client else "Sin cliente"
    reply_lines = [
        f"✅ *Estado actualizado en BRAVO*",
        f"• *Orden:* `{order.order_number}` ({client_name})",
        f"• *Cambio:* {prev_label} → *{new_label}*",
    ]

    if notify_client:
        client_phone = order.client.phone if order.client else None
        if client_phone:
            balance = max(0.0, float(order.repair_cost or 0) - float(order.deposit or 0))
            if new_status == "listo":
                balance_line = (
                    f"\n• *Saldo pendiente:* {_format_clp(balance)}"
                    if balance > 0
                    else "\n• *Pago:* Saldado"
                )
                client_msg = (
                    f"🎉 *¡Tu pedido {order.order_number} ya está listo en BRAVO!*\n\n"
                    f"• *Producto:* {order.device_type} ({order.model})"
                    f"{balance_line}\n\n"
                    "Puedes pasar a retirarlo en nuestro taller o coordinar el despacho respondiendo este mensaje."
                )
            else:
                client_msg = (
                    f"📌 *Actualización de tu pedido {order.order_number} en BRAVO*\n\n"
                    f"• *Producto:* {order.device_type}\n"
                    f"• *Nuevo estado:* *{new_label}*\n\n"
                    "Si tienes alguna duda, escríbenos por este mismo WhatsApp."
                )
            ok, err = await send_whatsapp_via_bridge(client_phone, client_msg)
            if ok:
                reply_lines.append(f"• *Cliente notificado:* Sí ({client_phone})")
            else:
                reply_lines.append(f"• *Aviso al cliente falló:* {err}")
        else:
            reply_lines.append("• *Aviso al cliente:* No enviado (el cliente no tiene teléfono registrado).")

    return "\n".join(reply_lines)


async def _find_or_create_admin_order_client(
    db: AsyncSession,
    client_name: str | None,
    client_phone: str | None,
) -> Client:
    clean_name = (client_name or "").strip()[:100]
    digits = clean_chile_phone_digits(client_phone)
    formatted_phone = f"+{digits}" if digits else ""

    if digits:
        res = await db.execute(
            select(Client)
            .where(Client.system == "bravo")
            .order_by(asc(Client.id))
        )
        for existing in res.scalars().all():
            ex_digits = clean_chile_phone_digits(existing.phone)
            if ex_digits and (
                ex_digits == digits
                or (len(ex_digits) >= 9 and len(digits) >= 9 and ex_digits[-9:] == digits[-9:])
            ):
                if clean_name and (not existing.name or existing.name.lower().startswith("cliente whatsapp")):
                    existing.name = clean_name
                return existing

    if clean_name and not digits:
        res_name = await db.execute(
            select(Client)
            .where(Client.system == "bravo", Client.name.ilike(clean_name))
            .limit(1)
        )
        found = res_name.scalar_one_or_none()
        if found:
            return found

    new_client = Client(
        name=clean_name or (f"Cliente {formatted_phone}" if formatted_phone else "Cliente Bravo"),
        phone=formatted_phone or "Sin teléfono",
        system="bravo",
    )
    db.add(new_client)
    await db.flush()
    return new_client


def _infer_technique(product: str, details: str) -> str:
    combined = f"{product} {details}".lower()
    if any(k in combined for k in ("tazon", "tazón", "mug", "chopero", "sublima")):
        return "sublimacion"
    if any(k in combined for k in ("stanley", "termo", "vaso", "botella", "vidrio", "sticker", "dtf uv", "relieve", "uv")):
        return "dtf_uv"
    if any(k in combined for k in ("vinilo",)):
        return "vinilo"
    if any(k in combined for k in ("serigraf",)):
        return "serigrafia"
    return "dtf_textil"


def _parse_delivery_date_text(raw_text: str | None) -> tuple[date | None, str]:
    txt = (raw_text or "").strip()
    if not txt or txt.lower() in {"por definir", "sin fecha", "pendiente", "none", "null"}:
        return None, "Por definir"
    # DD/MM/YYYY o DD-MM-YYYY
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", txt)
    if m:
        day_i = int(m.group(1))
        month_i = int(m.group(2))
        year_raw = m.group(3)
        today = _today_chile()
        year_i = int(year_raw) if year_raw else today.year
        if year_i < 100:
            year_i += 2000
        try:
            parsed = date(year_i, month_i, day_i)
            return parsed, parsed.strftime("%d/%m/%Y")
        except ValueError:
            pass
    # YYYY-MM-DD
    m_iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", txt)
    if m_iso:
        try:
            parsed = date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
            return parsed, parsed.strftime("%d/%m/%Y")
        except ValueError:
            pass
    return None, txt[:60]


async def _find_client_whatsapp_session(
    db: AsyncSession,
    client_phone: str | None,
    client_name: str | None,
) -> WhatsAppSession | None:
    digits = clean_chile_phone_digits(client_phone)
    admin_digits = get_configured_admin_digits()
    res = await db.execute(
        select(WhatsAppSession)
        .where(WhatsAppSession.system == "bravo")
        .order_by(desc(WhatsAppSession.updated_at))
        .limit(40)
    )
    sessions = [s for s in res.scalars().all() if not _phone_matches_set(s.phone, admin_digits)]
    if digits:
        for s in sessions:
            s_digits = clean_chile_phone_digits(s.phone)
            if s_digits and (
                s_digits == digits
                or (len(s_digits) >= 9 and len(digits) >= 9 and s_digits[-9:] == digits[-9:])
            ):
                return s
    clean_name = (client_name or "").strip().lower()
    if clean_name and len(clean_name) >= 3:
        for s in sessions:
            s_name = (s.contact_name or "").strip().lower()
            if s_name and (clean_name in s_name or s_name in clean_name):
                return s
    return None


async def _execute_create_bravo_order(
    db: AsyncSession,
    order_spec: dict | None,
    *,
    design_file_url: str | None = None,
    author_label: str = "Admin WhatsApp",
) -> str:
    if not isinstance(order_spec, dict):
        return "⚠️ No recibí los detalles del pedido para agendar. Indícame al menos el producto y cantidad."

    client_session = await _find_client_whatsapp_session(
        db,
        order_spec.get("client_phone"),
        order_spec.get("client_name"),
    )
    session_draft = dict(client_session.draft_data or {}) if client_session else {}

    # Si no vino imagen directa del admin, rescatar la del borrador de WhatsApp del cliente
    if not design_file_url and session_draft.get("design_file_url"):
        design_file_url = str(session_draft["design_file_url"])

    raw_items = order_spec.get("items") or []
    items: list[dict] = []
    if isinstance(raw_items, list):
        for entry in raw_items[:20]:
            if not isinstance(entry, dict):
                continue
            prod = str(entry.get("product") or "").strip()[:150]
            if not prod:
                continue
            det = str(entry.get("details") or "").strip()[:250] or "Según indicaciones del taller"
            try:
                qty = max(1, min(5000, int(entry.get("quantity") or 1)))
            except Exception:
                qty = 1
            tech = str(entry.get("print_technique") or "").strip() or _infer_technique(prod, det)
            unit_price_val = Decimal("0.00")
            if entry.get("unit_price") is not None:
                try:
                    unit_price_val = max(Decimal("0.00"), Decimal(str(entry["unit_price"])))
                except Exception:
                    unit_price_val = Decimal("0.00")
            items.append({
                "product": prod,
                "details": det,
                "quantity": qty,
                "print_technique": tech,
                "unit_price": unit_price_val,
            })

    # Respaldo: si el admin solo nombró al cliente y este tiene borrador activo en WhatsApp, rescatar sus ítems
    if not items and session_draft:
        draft_items = session_draft.get("items") or []
        if isinstance(draft_items, list) and draft_items:
            for entry in draft_items[:20]:
                if not isinstance(entry, dict):
                    continue
                prod = str(entry.get("product") or "").strip()[:150]
                if not prod:
                    continue
                det = str(entry.get("details") or "").strip()[:250] or "Según chat WhatsApp"
                qty = max(1, min(5000, int(entry.get("quantity") or 1)))
                tech = str(entry.get("print_technique") or "").strip() or _infer_technique(prod, det)
                items.append({
                    "product": prod,
                    "details": det,
                    "quantity": qty,
                    "print_technique": tech,
                    "unit_price": Decimal("0.00"),
                })
        elif session_draft.get("product"):
            prod = str(session_draft["product"]).strip()[:150]
            det = str(session_draft.get("details") or "Según chat WhatsApp").strip()[:250]
            qty = max(1, min(5000, int(session_draft.get("quantity") or 1)))
            tech = str(session_draft.get("print_technique") or "").strip() or _infer_technique(prod, det)
            items.append({
                "product": prod,
                "details": det,
                "quantity": qty,
                "print_technique": tech,
                "unit_price": Decimal("0.00"),
            })

    if not items:
        return "⚠️ Para agendar la orden necesito al menos qué *producto* (y cantidad) deseas registrar."

    resolved_client_name = order_spec.get("client_name") or (client_session.contact_name if client_session else None)
    resolved_client_phone = order_spec.get("client_phone") or (client_session.phone if client_session else None)

    client = await _find_or_create_admin_order_client(
        db,
        resolved_client_name,
        resolved_client_phone,
    )
    order_number = await generate_order_number(db, system="bravo")

    total_units = sum(it["quantity"] for it in items)
    first_item = items[0]
    raw_delivery = order_spec.get("estimated_delivery_text") or session_draft.get("estimated_delivery_text")
    est_date, delivery_label = _parse_delivery_date_text(raw_delivery)
    extra_notes = str(order_spec.get("notes") or "").strip()[:500]
    print_location = str(order_spec.get("print_location") or "").strip()[:255] or None

    raw_status = order_spec.get("initial_status")
    initial_status = _normalize_status_input(raw_status) or "recibido"
    if initial_status in {"entregado", "cancelado"}:
        initial_status = "recibido"

    total_cost: Decimal | None = None
    if order_spec.get("total_cost") is not None:
        try:
            total_cost = max(Decimal("0.00"), Decimal(str(order_spec["total_cost"])))
        except Exception:
            total_cost = None
    elif any(it["unit_price"] > 0 for it in items):
        total_cost = sum(it["unit_price"] * it["quantity"] for it in items)

    deposit: Decimal | None = None
    if order_spec.get("deposit") is not None:
        try:
            deposit = max(Decimal("0.00"), Decimal(str(order_spec["deposit"])))
        except Exception:
            deposit = None

    deposit_method = str(order_spec.get("deposit_payment_method") or "").strip()[:50] or None

    if len(items) == 1:
        device_type = first_item["product"][:150]
        brand = first_item["details"][:150] or "Personalizado"
        model = f"{total_units} unid. · Admin WA"
        design_ref = first_item["details"][:500]
        reported_lines = [
            f"[Agendado por {author_label} vía WhatsApp]",
            f"Producto: {first_item['product']}",
            f"Cantidad: {first_item['quantity']} unidad(es)",
            f"Detalles: {first_item['details']}",
            f"Fecha entrega: {delivery_label}",
        ]
    else:
        device_type = f"{first_item['product']} (+{len(items) - 1} más)"[:150]
        brand = "Pedido Multi-Objeto"
        model = f"{total_units} unid. · {len(items)} objetos · Admin WA"
        items_text = "\n".join(
            f"{idx}. {it['product']} x{it['quantity']} — {it['details']}"
            for idx, it in enumerate(items, 1)
        )
        design_ref = items_text[:500]
        reported_lines = [
            f"[Agendado por {author_label} vía WhatsApp · {len(items)} objetos]",
            items_text,
            f"Fecha entrega: {delivery_label}",
        ]
    if extra_notes:
        reported_lines.append(f"Notas: {extra_notes}")
    reported_issue = "\n".join(reported_lines)

    order = Repair(
        order_number=order_number,
        client_id=client.id,
        device_type=device_type,
        brand=brand,
        model=model,
        reported_issue=reported_issue,
        design_reference=design_ref,
        estimated_delivery=est_date,
        repair_cost=total_cost,
        deposit=deposit,
        deposit_payment_method=deposit_method,
        design_file_url=design_file_url,
        print_technique=first_item["print_technique"],
        print_location=print_location,
        status=initial_status,
        system="bravo",
    )
    db.add(order)
    await db.flush()

    for it in items:
        db.add(
            BravoOrderLine(
                repair_id=order.id,
                catalog_product_id=None,
                product_name=it["product"][:150],
                variant=it["details"][:120],
                quantity=int(it["quantity"]),
                unit_price=it["unit_price"],
            )
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    db.add(
        RepairHistory(
            repair_id=order.id,
            previous_status=None,
            new_status=initial_status,
            note=f"Orden agendada vía WhatsApp por {author_label}",
            changed_by_id=None,
            changed_at=now_iso,
        )
    )
    db.add(
        RepairComment(
            repair_id=order.id,
            sender="staff",
            author_name=author_label[:100],
            message=reported_issue,
            created_at=now_iso,
            is_read=True,
        )
    )
    if client_session is not None:
        client_session.last_order_number = order_number
    await db.commit()

    items_bullets = "\n".join(
        f"  • {it['product']} x{it['quantity']} — {it['details']}"
        for it in items
    )
    status_label = STATUS_LABELS.get(initial_status, initial_status)
    reply_parts = [
        f"✅ *Orden agendada en BRAVO: `{order_number}`*",
        f"• *Cliente:* {client.name}" + (f" ({client.phone})" if client.phone and client.phone != "Sin teléfono" else ""),
        f"• *Estado:* {status_label}",
        f"• *Entrega:* {delivery_label}",
        f"• *Detalle:*\n{items_bullets}",
    ]
    if total_cost is not None:
        dep_val = deposit or Decimal("0.00")
        bal_val = max(Decimal("0.00"), total_cost - dep_val)
        reply_parts.append(
            f"• *Total:* {_format_clp(total_cost)} | *Abono:* {_format_clp(dep_val)} | *Saldo:* {_format_clp(bal_val)}"
        )
    elif deposit is not None:
        reply_parts.append(f"• *Abono registrado:* {_format_clp(deposit)}")
    if design_file_url:
        reply_parts.append("• *Diseño adjunto:* Guardado en la ficha")
    if extra_notes:
        reply_parts.append(f"• *Notas:* {extra_notes}")

    if order_spec.get("notify_client"):
        digits_client = clean_chile_phone_digits(client.phone)
        if digits_client:
            client_msg = (
                f"✅ *¡Tu pedido `{order_number}` fue agendado en BRAVO!*\n\n"
                f"• *Detalle:*\n{items_bullets}\n"
                f"• *Fecha estimada:* {delivery_label}\n"
            )
            if total_cost is not None:
                client_msg += f"• *Total:* {_format_clp(total_cost)}\n"
            client_msg += "\nPuedes consultar el estado cuando quieras escribiendo tu código de orden."
            ok, err = await send_whatsapp_via_bridge(f"+{digits_client}", client_msg)
            reply_parts.append(
                f"• *Cliente notificado:* Sí (+{digits_client})" if ok else f"• *Aviso al cliente falló:* {err}"
            )
        else:
            reply_parts.append("• *Aviso al cliente:* No enviado (sin teléfono registrado).")

    return "\n".join(reply_parts)


def _normalize_payment_method(raw_method: str | None) -> str | None:
    if not raw_method:
        return None
    clean = unicodedata.normalize("NFKD", raw_method.strip().lower())
    clean = "".join(ch for ch in clean if not unicodedata.combining(ch))
    if "transf" in clean:
        return "transferencia"
    if "efect" in clean or "cash" in clean:
        return "efectivo"
    if "deb" in clean:
        return "debito"
    if "cred" in clean or "tarj" in clean:
        return "credito"
    return clean[:50] or None


async def _execute_order_payment_update(
    db: AsyncSession,
    payment_spec: dict | None,
    *,
    author_label: str = "Admin WhatsApp",
) -> str:
    if not isinstance(payment_spec, dict):
        return "⚠️ No recibí los datos de pago/precio para actualizar."

    order_ref = payment_spec.get("order_ref")
    order, ambiguous = await _find_bravo_order_for_admin(db, order_ref)
    if ambiguous:
        lines = "\n".join(
            f"• `{o.order_number}` ({STATUS_LABELS.get(o.status, o.status)}) — *{o.client.name if o.client else 'Sin cliente'}*: {o.device_type}"
            for o in ambiguous
        )
        return (
            f"⚠️ Encontré varias órdenes activas para *{order_ref}*:\n\n{lines}\n\n"
            "Indícame el código exacto (`BRV-XXXXX`) donde quieres registrar el precio o abono."
        )
    if order is None:
        return f"⚠️ No encontré ninguna orden activa de Bravo para *{order_ref or '(vacío)'}*."

    changes: list[str] = []
    current_cost = Decimal(str(order.repair_cost or 0))
    current_deposit = Decimal(str(order.deposit or 0))
    new_cost = current_cost
    new_deposit = current_deposit

    if payment_spec.get("total_cost") is not None:
        try:
            parsed_cost = max(Decimal("0.00"), Decimal(str(payment_spec["total_cost"])))
            new_cost = parsed_cost
            order.repair_cost = new_cost
            changes.append(f"Total: {_format_clp(current_cost)} → {_format_clp(new_cost)}")
        except Exception:
            pass

    method = _normalize_payment_method(payment_spec.get("payment_method"))
    mark_paid_full = bool(payment_spec.get("mark_paid_full"))

    if mark_paid_full:
        if new_cost <= 0:
            return (
                f"⚠️ La orden `{order.order_number}` no tiene precio total asignado todavía. "
                "Indícame el valor total junto con el pago para marcarla saldada."
            )
        new_deposit = new_cost
        order.deposit = new_deposit
        if method:
            order.final_payment_method = method
            if not order.deposit_payment_method:
                order.deposit_payment_method = method
        changes.append(f"Pagada completa ({_format_clp(new_deposit)})")
    elif payment_spec.get("deposit_amount") is not None:
        try:
            dep_amount = max(Decimal("0.00"), Decimal(str(payment_spec["deposit_amount"])))
            mode = (payment_spec.get("deposit_mode") or "set").strip().lower()
            if mode == "add":
                new_deposit = current_deposit + dep_amount
                changes.append(f"Abono sumado +{_format_clp(dep_amount)} (total abonado: {_format_clp(new_deposit)})")
            else:
                new_deposit = dep_amount
                changes.append(f"Abono: {_format_clp(current_deposit)} → {_format_clp(new_deposit)}")
            order.deposit = new_deposit
            if method:
                if current_deposit <= 0:
                    order.deposit_payment_method = method
                else:
                    order.final_payment_method = method
        except Exception:
            pass

    if not changes:
        return (
            f"⚠️ No se detectó ningún monto válido para actualizar en `{order.order_number}`. "
            "Indícame el precio total o el monto del abono."
        )

    note_extra = str(payment_spec.get("note") or "").strip()
    method_str = f" ({method})" if method else ""
    history_note = f"Pago/precio actualizado vía WhatsApp por {author_label}: {'; '.join(changes)}{method_str}"
    if note_extra:
        history_note += f" · {note_extra}"

    db.add(
        RepairHistory(
            repair_id=order.id,
            previous_status=order.status,
            new_status=order.status,
            note=history_note[:500],
            changed_by_id=None,
            changed_at=datetime.now(timezone.utc).isoformat(),
        )
    )
    await db.commit()

    balance = max(Decimal("0.00"), new_cost - new_deposit)
    client_name = order.client.name if order.client else "Sin cliente"
    reply_lines = [
        f"💰 *Pago / Precio actualizado en `{order.order_number}`*",
        f"• *Cliente:* {client_name}",
        f"• *Total:* {_format_clp(new_cost)} | *Abonado:* {_format_clp(new_deposit)} | *Saldo:* {_format_clp(balance)}",
    ]
    if method:
        reply_lines.append(f"• *Método:* {method}")

    if payment_spec.get("notify_client"):
        client_phone = order.client.phone if order.client else None
        digits_client = clean_chile_phone_digits(client_phone)
        if digits_client:
            balance_msg = (
                f"• *Saldo pendiente:* {_format_clp(balance)}"
                if balance > 0
                else "• *Estado de pago:* Saldado completo ✅"
            )
            client_msg = (
                f"💳 *Confirmación de pago — Orden `{order.order_number}` (BRAVO)*\n\n"
                f"• *Total:* {_format_clp(new_cost)}\n"
                f"• *Abonado:* {_format_clp(new_deposit)}\n"
                f"{balance_msg}\n\n"
                "¡Muchas gracias! Seguimos avanzando con tu pedido."
            )
            ok, err = await send_whatsapp_via_bridge(f"+{digits_client}", client_msg)
            reply_lines.append(
                f"• *Cliente notificado:* Sí (+{digits_client})" if ok else f"• *Aviso al cliente falló:* {err}"
            )
        else:
            reply_lines.append("• *Aviso al cliente:* No enviado (sin teléfono registrado).")

    return "\n".join(reply_lines)


async def handle_admin_whatsapp_query(
    *,
    db: AsyncSession,
    session: WhatsAppSession,
    raw_phone: str,
    raw_text: str,
    is_self_chat: bool = False,
    media_url: str | None = None,
    audio_base64: str | None = None,
    audio_mimetype: str | None = None,
    image_base64: str | None = None,
    image_mimetype: str | None = None,
    extra_images: list[tuple[str, str]] | None = None,
    extra_audios: list[tuple[str, str]] | None = None,
) -> str:
    """Procesa consultas operativas, entrenamiento, agendamiento y reportes del dueño/entrenador."""
    clean_cmd = (raw_text or "").strip().lower()
    draft = dict(session.draft_data or {})
    if media_url:
        draft["last_admin_media_url"] = media_url
    admin_history = list(draft.get("admin_history") or [])
    trainer_flag = is_trainer_whatsapp_user(raw_phone, is_self_chat=is_self_chat)
    author_label = session.contact_name or ("Entrenador" if trainer_flag else "Admin BRAVO")

    if clean_cmd in {"/ayuda", "ayuda admin", "/comandos"}:
        return format_deterministic_admin_summary({}, focus="ayuda")

    # Atajos directos de entrenamiento (funcionan incluso sin Gemini)
    if clean_cmd in {"/reglas", "ver reglas", "/entrenamiento"}:
        rules = await get_bravo_training_rules(db)
        return format_training_rules_for_whatsapp(rules)

    if clean_cmd.startswith("/entrenar "):
        rule_text = raw_text.strip()[len("/entrenar "):].strip()
        added, rules = await add_bravo_training_rule(db, rule_text, added_by=author_label)
        if added:
            return (
                f"✅ *Regla de entrenamiento guardada (#{len(rules)}):*\n"
                f"_{rule_text}_\n\n"
                "La aplicaré de inmediato al atender a todos los clientes."
            )
        return "ℹ️ Esa regla ya estaba registrada (o venía vacía). Usa `/reglas` para verlas."

    if clean_cmd.startswith("/borrar regla "):
        selector = raw_text.strip()[len("/borrar regla "):].strip()
        removed, removed_text, rules = await remove_bravo_training_rule(db, selector)
        if removed:
            return f"🗑️ *Regla eliminada:* _{removed_text}_\nAhora quedan *{len(rules)}* regla(s) activa(s)."
        return "⚠️ No encontré esa regla. Escribe `/reglas` para ver los números disponibles."

    if clean_cmd.startswith("/enviar "):
        rest = raw_text.strip()[len("/enviar "):].strip()
        parts_cmd = rest.split(None, 1)
        if len(parts_cmd) < 2:
            return "⚠️ Uso: `/enviar <número> <mensaje>`\nEjemplo: `/enviar 912345678 Hola, tu pedido ya está listo.`"
        return await _execute_direct_whatsapp_send(db, parts_cmd[0], parts_cmd[1])

    if clean_cmd.startswith("/estado "):
        rest = raw_text.strip()[len("/estado "):].strip()
        tokens = rest.split()
        if len(tokens) < 2:
            return (
                "⚠️ Uso: `/estado <BRV-XXXXX> <nuevo_estado> [avisar]`\n"
                "Ejemplo: `/estado BRV-00080 listo avisar`"
            )
        order_ref = tokens[0]
        notify_flag = tokens[-1].lower() in {"avisar", "notificar", "si"} and len(tokens) >= 3
        status_tokens = tokens[1:-1] if notify_flag else tokens[1:]
        return await _execute_order_status_update(
            db,
            order_ref,
            " ".join(status_tokens),
            notify_client=notify_flag,
            author_label=author_label,
        )

    if clean_cmd.startswith("/abono "):
        tokens = raw_text.strip()[len("/abono "):].strip().split()
        if len(tokens) < 2:
            return "⚠️ Uso: `/abono <BRV-XXXXX> <monto> [método]`\nEjemplo: `/abono BRV-00088 14000 transferencia`"
        amount_digits = re.sub(r"\D", "", tokens[1])
        if not amount_digits:
            return "⚠️ Indica un monto numérico válido, ej.: `/abono BRV-00088 14000 transferencia`"
        return await _execute_order_payment_update(
            db,
            {
                "order_ref": tokens[0],
                "deposit_amount": int(amount_digits),
                "deposit_mode": "set",
                "payment_method": tokens[2] if len(tokens) >= 3 else None,
            },
            author_label=author_label,
        )

    if clean_cmd.startswith("/precio "):
        tokens = raw_text.strip()[len("/precio "):].strip().split()
        if len(tokens) < 2:
            return "⚠️ Uso: `/precio <BRV-XXXXX> <total>`\nEjemplo: `/precio BRV-00088 28000`"
        amount_digits = re.sub(r"\D", "", tokens[1])
        if not amount_digits:
            return "⚠️ Indica un monto numérico válido, ej.: `/precio BRV-00088 28000`"
        return await _execute_order_payment_update(
            db,
            {
                "order_ref": tokens[0],
                "total_cost": int(amount_digits),
            },
            author_label=author_label,
        )

    if clean_cmd == "/caja" or clean_cmd.startswith("/caja "):
        period_arg = clean_cmd[len("/caja"):].strip() or "hoy"
        return await execute_cash_summary(db, period=period_arg)

    if clean_cmd.startswith("/gasto "):
        tokens = raw_text.strip()[len("/gasto "):].strip().split(None, 2)
        if len(tokens) < 2:
            return "⚠️ Uso: `/gasto <monto> <método> <detalle>`\nEjemplo: `/gasto 18500 efectivo Tintas DTF`"
        amt_digits = re.sub(r"\D", "", tokens[0])
        if not amt_digits:
            return "⚠️ Indica un monto numérico, ej.: `/gasto 18500 efectivo Tintas DTF`"
        if len(tokens) == 2:
            method_arg, desc_arg = "efectivo", tokens[1]
        else:
            method_arg, desc_arg = tokens[1], tokens[2]
        return await execute_cash_transaction(
            db,
            transaction_type="egreso",
            amount=int(amt_digits),
            description=desc_arg,
            payment_method=method_arg,
            author_label=author_label,
        )

    if clean_cmd in {"/compras", "/lista compras"}:
        return await execute_shopping_list(db)

    if clean_cmd.startswith("/cliente "):
        return await execute_client_history(db, raw_text.strip()[len("/cliente "):].strip())

    if clean_cmd.startswith("/pausar "):
        return await execute_client_bot_control(
            db,
            target_query=raw_text.strip()[len("/pausar "):].strip(),
            mode="pause",
        )

    if clean_cmd.startswith("/reactivar "):
        return await execute_client_bot_control(
            db,
            target_query=raw_text.strip()[len("/reactivar "):].strip(),
            mode="resume",
        )

    if clean_cmd.startswith("/aprobar "):
        tokens = raw_text.strip()[len("/aprobar "):].strip().split(None, 2)
        if len(tokens) < 2:
            return "⚠️ Uso: `/aprobar <BRV-XXXXX> <total> [nota]`\nEjemplo: `/aprobar BRV-00086 28000`"
        amt_digits = re.sub(r"\D", "", tokens[1])
        if not amt_digits:
            return "⚠️ Indica el valor total numérico, ej.: `/aprobar BRV-00086 28000`"
        order, ambiguous = await _find_bravo_order_for_admin(db, tokens[0])
        if ambiguous or order is None:
            return f"⚠️ No encontré una orden única para *{tokens[0]}*."
        return await execute_approve_or_reject_order(
            db,
            order=order,
            decision="approve",
            total_cost=int(amt_digits),
            note=tokens[2] if len(tokens) >= 3 else None,
            send_whatsapp=True,
            author_label=author_label,
        )

    if clean_cmd.startswith("/rechazar "):
        tokens = raw_text.strip()[len("/rechazar "):].strip().split(None, 1)
        if not tokens:
            return "⚠️ Uso: `/rechazar <BRV-XXXXX> [motivo]`"
        order, ambiguous = await _find_bravo_order_for_admin(db, tokens[0])
        if ambiguous or order is None:
            return f"⚠️ No encontré una orden única para *{tokens[0]}*."
        return await execute_approve_or_reject_order(
            db,
            order=order,
            decision="reject",
            note=tokens[1] if len(tokens) >= 2 else None,
            send_whatsapp=True,
            author_label=author_label,
        )

    snapshot = await build_bravo_workshop_snapshot(db)

    if clean_cmd in {"/reportar", "/reporte todos"}:
        summary = format_deterministic_admin_summary(snapshot, focus="general")
        report_msg = f"📣 *Reporte Taller BRAVO*\n\n{summary}"
        delivered = await notify_bravo_supervisors(report_msg, exclude_phone=raw_phone)
        sent_to = [p for p, ok, _ in delivered if ok]
        footer = (
            f"\n\n✅ _Copia enviada también a: {', '.join(sent_to)}_"
            if sent_to
            else "\n\n_(Reporte entregado en este chat)_"
        )
        return summary + footer

    # Atajos instantáneos opcionales (sin gastar cuota ni esperar a Gemini)
    shortcut_map = {
        "/resumen": "general",
        "/hoy": "general",
        "/pendientes": "general",
        "/aprobar": "aprobar",
        "/atrasadas": "atrasadas",
        "/urgentes": "atrasadas",
        "/stock": "stock",
    }
    if clean_cmd in shortcut_map and not audio_base64 and not extra_audios:
        reply = format_deterministic_admin_summary(snapshot, focus=shortcut_map[clean_cmd])
        admin_history.append({"role": "user", "text": raw_text[:400]})
        admin_history.append({"role": "model", "text": reply[:900]})
        draft["admin_history"] = admin_history[-12:]
        session.draft_data = draft
        session.stage = "admin_assistant"
        await db.commit()
        return reply

    rules = await get_bravo_training_rules(db)
    workshop_context = format_snapshot_for_gemini(snapshot)
    training_rules_context = format_training_rules_for_prompt(rules)
    reply: str | None = None
    user_summary = raw_text

    if is_gemini_configured():
        ai_resp = await ask_gemini_admin_assistant(
            text=raw_text,
            history=admin_history,
            workshop_context=workshop_context,
            training_rules_context=training_rules_context,
            owner_name=author_label,
            is_trainer=trainer_flag,
            audio_base64=audio_base64,
            audio_mimetype=audio_mimetype,
            image_base64=image_base64,
            image_mimetype=image_mimetype,
            extra_images=extra_images,
            extra_audios=extra_audios,
        )
        if ai_resp is not None:
            reply = ai_resp.reply
            if ai_resp.transcript:
                user_summary = f"[Audio entrenador/dueño]: {ai_resp.transcript}"

            if ai_resp.action == "add_training_rule" and ai_resp.training_rule_text:
                added, updated_rules = await add_bravo_training_rule(
                    db, ai_resp.training_rule_text, added_by=author_label
                )
                if added:
                    reply = (
                        f"{reply}\n\n"
                        f"🧠 *Regla #{len(updated_rules)} guardada:* _{ai_resp.training_rule_text}_"
                    )
            elif ai_resp.action == "remove_training_rule" and ai_resp.training_rule_to_remove:
                removed, removed_text, updated_rules = await remove_bravo_training_rule(
                    db, ai_resp.training_rule_to_remove
                )
                if removed:
                    reply = (
                        f"{reply}\n\n"
                        f"🗑️ *Regla eliminada:* _{removed_text}_ (quedan {len(updated_rules)})."
                    )
            elif ai_resp.action == "list_training_rules":
                reply = format_training_rules_for_whatsapp(rules)
            elif ai_resp.action == "send_report_all":
                delivered = await notify_bravo_supervisors(
                    f"📣 *Reporte Taller BRAVO*\n\n{reply}",
                    exclude_phone=raw_phone,
                )
                sent_to = [p for p, ok, _ in delivered if ok]
                failed_to = [f"{p} ({err})" for p, ok, err in delivered if not ok]
                if sent_to:
                    reply = f"{reply}\n\n✅ _También reportado a: {', '.join(sent_to)}_"
                if failed_to:
                    reply = f"{reply}\n\n⚠️ _No se pudo entregar copia a: {', '.join(failed_to)}_"
            elif ai_resp.action == "send_whatsapp_message":
                reply = await _execute_direct_whatsapp_send(
                    db,
                    ai_resp.target_phone,
                    ai_resp.target_message,
                )
            elif ai_resp.action == "update_order_status":
                reply = await _execute_order_status_update(
                    db,
                    ai_resp.order_to_update,
                    ai_resp.new_order_status,
                    note=ai_resp.status_note,
                    notify_client=ai_resp.notify_client_on_status,
                    author_label=author_label,
                )
            elif ai_resp.action == "create_bravo_order":
                attached_design = media_url or draft.pop("last_admin_media_url", None)
                reply = await _execute_create_bravo_order(
                    db,
                    ai_resp.order_to_create,
                    design_file_url=attached_design,
                    author_label=author_label,
                )
            elif ai_resp.action == "update_order_payment":
                reply = await _execute_order_payment_update(
                    db,
                    ai_resp.payment_update,
                    author_label=author_label,
                )
            elif ai_resp.action == "cash_summary":
                reply = await execute_cash_summary(db, period=ai_resp.cash_period or "hoy")
            elif ai_resp.action == "record_cash_transaction" and ai_resp.cash_tx:
                reply = await execute_cash_transaction(
                    db,
                    transaction_type=ai_resp.cash_tx.get("transaction_type", "egreso"),
                    amount=ai_resp.cash_tx.get("amount"),
                    description=ai_resp.cash_tx.get("description"),
                    payment_method=ai_resp.cash_tx.get("payment_method"),
                    author_label=author_label,
                )
            elif ai_resp.action == "approve_or_reject_order" and ai_resp.approval_action:
                ap = ai_resp.approval_action
                ord_row, ambiguous = await _find_bravo_order_for_admin(db, ap.get("order_ref"))
                if ambiguous:
                    lines_amb = "\n".join(
                        f"• `{o.order_number}` ({STATUS_LABELS.get(o.status, o.status)}) — *{o.client.name if o.client else 'Sin cliente'}*"
                        for o in ambiguous
                    )
                    reply = f"⚠️ Encontré varias órdenes para *{ap.get('order_ref')}*:\n{lines_amb}\nIndícame el código exacto `BRV-XXXXX`."
                elif ord_row is None:
                    reply = f"⚠️ No encontré la orden *{ap.get('order_ref') or '(vacía)'}* en Bravo."
                else:
                    send_wa = True if ap.get("send_whatsapp") is None else bool(ap.get("send_whatsapp"))
                    reply = await execute_approve_or_reject_order(
                        db,
                        order=ord_row,
                        decision=ap.get("decision", "approve"),
                        total_cost=ap.get("total_cost"),
                        deposit_suggested=ap.get("deposit_suggested"),
                        estimated_delivery_text=ap.get("estimated_delivery_text"),
                        note=ap.get("note"),
                        used_items_spec=ap.get("used_items"),
                        send_whatsapp=send_wa,
                        author_label=author_label,
                    )
            elif ai_resp.action == "edit_bravo_order" and ai_resp.order_edit:
                ed = ai_resp.order_edit
                ord_row, ambiguous = await _find_bravo_order_for_admin(db, ed.get("order_ref"))
                if ambiguous:
                    lines_amb = "\n".join(
                        f"• `{o.order_number}` ({STATUS_LABELS.get(o.status, o.status)}) — *{o.client.name if o.client else 'Sin cliente'}*"
                        for o in ambiguous
                    )
                    reply = f"⚠️ Encontré varias órdenes para *{ed.get('order_ref')}*:\n{lines_amb}\nIndícame el código exacto `BRV-XXXXX`."
                elif ord_row is None:
                    reply = f"⚠️ No encontré la orden *{ed.get('order_ref') or '(vacía)'}* en Bravo."
                else:
                    reply = await execute_edit_bravo_order(
                        db,
                        order=ord_row,
                        edit_spec=ed,
                        author_label=author_label,
                    )
            elif ai_resp.action == "adjust_inventory":
                reply = await execute_inventory_adjust(db, ai_resp.inventory_adjustments)
            elif ai_resp.action == "shopping_list":
                reply = await execute_shopping_list(db)
            elif ai_resp.action == "client_history":
                reply = await execute_client_history(db, ai_resp.client_query)
            elif ai_resp.action == "control_client_bot" and ai_resp.bot_control:
                bc = ai_resp.bot_control
                reply = await execute_client_bot_control(
                    db,
                    target_query=bc.get("target_query"),
                    mode=bc.get("mode", "pause"),
                    pause_minutes=bc.get("pause_minutes"),
                )

    if not reply:
        reply = format_deterministic_admin_summary(snapshot, focus="general")

    if user_summary:
        admin_history.append({"role": "user", "text": user_summary[:600]})
    admin_history.append({"role": "model", "text": reply[:900]})
    draft["admin_history"] = admin_history[-12:]
    session.draft_data = draft
    session.stage = "admin_assistant"
    await db.commit()
    return reply
