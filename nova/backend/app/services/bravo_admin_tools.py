"""
Herramientas administrativas de Bravo ejecutables desde WhatsApp (Modo Dueño / Entrenador):
1. Resumen y cierre de caja (hoy / semana / mes) + saldos por cobrar
2. Registro de gastos / ingresos en caja (CashRegisterSession / CashRegisterTransaction)
3. Aprobación o rechazo de órdenes pendientes (con descuento opcional de stock y aviso WhatsApp)
4. Edición de órdenes existentes (fecha entrega, notas, técnica/ubicación, agregar productos)
6. Ajuste de stock de inventario (sumar / restar / fijar)
7. Lista de compras automática para proveedor con costo estimado
8. Historial y ficha completa de un cliente
10. Control remoto del bot (pausar / reactivar) en chats de clientes
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import re
import unicodedata
from zoneinfo import ZoneInfo

from sqlalchemy import asc, desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.settings import settings
from app.models.bravo_order import BravoOrderLine
from app.models.cash_register import CashRegisterSession, CashRegisterTransaction
from app.models.client import Client
from app.models.inventory import InventoryItem, RepairInventory
from app.models.repair import Repair, RepairComment, RepairHistory
from app.models.sale import Sale
from app.models.user import User
from app.models.whatsapp_session import WhatsAppSession
from app.services import cash_service
from app.services.whatsapp_outbound import (
    clean_chile_phone_digits,
    send_whatsapp_via_bridge,
)

ACTIVE_EXCLUDED_STATUSES = ("entregado", "cancelado")

STATUS_LABELS_MAP = {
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


def _now_chile() -> datetime:
    try:
        return datetime.now(ZoneInfo("America/Santiago"))
    except Exception:
        return datetime.now()


def _format_clp(amount: float | int | Decimal | None) -> str:
    val = int(round(float(amount or 0)))
    return f"${val:,}".replace(",", ".")


def _strip_accents_lower(text: str | None) -> str:
    clean = unicodedata.normalize("NFKD", (text or "").strip().lower())
    return "".join(ch for ch in clean if not unicodedata.combining(ch))


def _normalize_payment_method(raw_method: str | None) -> str:
    clean = _strip_accents_lower(raw_method)
    if "transf" in clean:
        return "transferencia"
    if "deb" in clean:
        return "debito"
    if "cred" in clean or "tarj" in clean:
        return "credito"
    if "efect" in clean or "cash" in clean or not clean:
        return "efectivo"
    return clean[:50]


def _parse_date_text(raw_text: str | None) -> tuple[date | None, str]:
    txt = (raw_text or "").strip()
    if not txt or txt.lower() in {"por definir", "sin fecha", "pendiente", "none", "null"}:
        return None, "Por definir"
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", txt)
    if m:
        day_i = int(m.group(1))
        month_i = int(m.group(2))
        year_raw = m.group(3)
        year_i = int(year_raw) if year_raw else _now_chile().year
        if year_i < 100:
            year_i += 2000
        try:
            parsed = date(year_i, month_i, day_i)
            return parsed, parsed.strftime("%d/%m/%Y")
        except ValueError:
            pass
    m_iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", txt)
    if m_iso:
        try:
            parsed = date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
            return parsed, parsed.strftime("%d/%m/%Y")
        except ValueError:
            pass
    return None, txt[:60]


def _tokenize_search(text: str) -> list[str]:
    norm = _strip_accents_lower(text)
    raw_tokens = re.findall(r"[a-z0-9]+", norm)
    stop = {"de", "la", "el", "los", "las", "un", "una", "unos", "unas", "en", "con", "para", "del", "al", "talla", "color"}
    tokens: list[str] = []
    for tok in raw_tokens:
        if tok in stop:
            continue
        # Singularizar plurales simples en español (poleras -> polera, tazones -> tazon, polerones -> poleron)
        if len(tok) > 4 and tok.endswith("es") and not tok.endswith(("les", "nes", "res")):
            tok = tok[:-1]
        elif len(tok) > 4 and tok.endswith("ones"):
            tok = tok[:-2]
        elif len(tok) > 3 and tok.endswith("s") and tok not in {"xs", "xxl", "xxxl"}:
            tok = tok[:-1]
        tokens.append(tok)
    return tokens


async def _match_bravo_inventory_items(db: AsyncSession, query: str) -> list[InventoryItem]:
    """Busca insumos/productos activos de Bravo por coincidencia flexible de tokens."""
    res = await db.execute(
        select(InventoryItem)
        .where(
            InventoryItem.system == "bravo",
            InventoryItem.archived_at.is_(None),
        )
        .order_by(asc(InventoryItem.name))
    )
    all_items = res.scalars().all()
    if not all_items:
        return []

    raw_clean = _strip_accents_lower(query)
    if not raw_clean:
        return []

    # 1. Coincidencia exacta de nombre o ID numérico
    if raw_clean.isdigit():
        target_id = int(raw_clean)
        for it in all_items:
            if it.id == target_id:
                return [it]

    for it in all_items:
        if _strip_accents_lower(it.name) == raw_clean:
            return [it]

    # 2. Coincidencia por todos los tokens normalizados
    q_tokens = _tokenize_search(query)
    if not q_tokens:
        return []

    scored: list[tuple[int, InventoryItem]] = []
    for it in all_items:
        item_norm = _strip_accents_lower(it.name)
        item_tokens = set(_tokenize_search(it.name))
        matched = 0
        for qt in q_tokens:
            if qt in item_tokens or (len(qt) >= 2 and re.search(rf"\b{re.escape(qt)}", item_norm)):
                matched += 1
        if matched == len(q_tokens):
            scored.append((100 - len(item_tokens), it))

    if scored:
        scored.sort(key=lambda pair: (-pair[0], pair[1].name))
        return [it for _, it in scored[:8]]

    # 3. Coincidencia parcial (>= 70% de tokens)
    partial: list[tuple[int, InventoryItem]] = []
    min_req = max(1, int(len(q_tokens) * 0.7))
    for it in all_items:
        item_norm = _strip_accents_lower(it.name)
        matched = sum(1 for qt in q_tokens if qt in item_norm)
        if matched >= min_req:
            partial.append((matched, it))
    partial.sort(key=lambda pair: (-pair[0], pair[1].name))
    return [it for _, it in partial[:6]]


async def _resolve_default_admin_user_id(db: AsyncSession) -> int | None:
    res = await db.execute(
        select(User).order_by(asc(User.id)).limit(1)
    )
    user = res.scalar_one_or_none()
    return user.id if user else None


# ==============================================================================
# 1. RESUMEN Y CIERRE DE CAJA (hoy / semana / mes) + SALDOS POR COBRAR
# ==============================================================================
async def execute_cash_summary(db: AsyncSession, period: str = "hoy") -> str:
    norm_period = _strip_accents_lower(period)
    now_cl = _now_chile()
    now_utc_naive = datetime.now(timezone.utc).replace(tzinfo=None)

    if "mes" in norm_period or "30" in norm_period:
        days_back = 30
        label = "Últimos 30 días"
        since_utc = now_utc_naive - timedelta(days=30)
    elif "sem" in norm_period or "7" in norm_period:
        days_back = 7
        label = "Últimos 7 días"
        since_utc = now_utc_naive - timedelta(days=7)
    else:
        days_back = 1
        label = f"Hoy ({now_cl.strftime('%d/%m/%Y')})"
        # Inicio del día actual en Chile convertido a UTC naive
        start_cl = now_cl.replace(hour=0, minute=0, second=0, microsecond=0)
        since_utc = start_cl.astimezone(timezone.utc).replace(tzinfo=None)

    active_sess = await cash_service.get_active_session(db, "bravo")

    tx_res = await db.execute(
        select(CashRegisterTransaction)
        .join(CashRegisterSession, CashRegisterTransaction.session_id == CashRegisterSession.id)
        .where(
            CashRegisterSession.system == "bravo",
            CashRegisterTransaction.created_at >= since_utc,
        )
        .order_by(desc(CashRegisterTransaction.created_at))
    )
    txs = tx_res.scalars().all()

    ingresos_by_method: dict[str, Decimal] = {}
    egresos_by_method: dict[str, Decimal] = {}
    total_ingresos = Decimal("0")
    total_egresos = Decimal("0")
    for tx in txs:
        amt = Decimal(str(tx.amount or 0))
        meth = (tx.payment_method or "efectivo").lower()
        if tx.transaction_type == "egreso":
            total_egresos += amt
            egresos_by_method[meth] = egresos_by_method.get(meth, Decimal("0")) + amt
        else:
            total_ingresos += amt
            ingresos_by_method[meth] = ingresos_by_method.get(meth, Decimal("0")) + amt

    # Ventas registradas en tabla sales en el período
    since_aware = since_utc.replace(tzinfo=timezone.utc)
    sales_res = await db.execute(
        select(Sale).where(
            Sale.system == "bravo",
            Sale.created_at >= since_aware,
        )
    )
    sales_rows = sales_res.scalars().all()
    sales_total = sum((Decimal(str(s.total_amount or 0)) for s in sales_rows), Decimal("0"))
    sales_by_method: dict[str, Decimal] = {}
    for s in sales_rows:
        m = (s.payment_method or "efectivo").lower()
        sales_by_method[m] = sales_by_method.get(m, Decimal("0")) + Decimal(str(s.total_amount or 0))

    # Plata pendiente por cobrar en órdenes activas de Bravo
    active_orders = (
        await db.execute(
            select(Repair)
            .where(
                Repair.system == "bravo",
                Repair.status.notin_(ACTIVE_EXCLUDED_STATUSES),
            )
        )
    ).scalars().all()
    total_receivable = Decimal("0")
    ready_receivable = Decimal("0")
    ready_with_debt_count = 0
    for o in active_orders:
        cost = Decimal(str(o.repair_cost or 0))
        dep = Decimal(str(o.deposit or 0))
        bal = max(Decimal("0"), cost - dep)
        total_receivable += bal
        if o.status == "listo" and bal > 0:
            ready_receivable += bal
            ready_with_debt_count += 1

    lines = [f"💰 *Resumen de Caja BRAVO — {label}*"]

    if active_sess:
        lines.append(
            f"• *Caja abierta:* Sí (Inicial {_format_clp(active_sess.initial_balance)} · "
            f"Efectivo esperado en gaveta: *{_format_clp(active_sess.expected_balance)}*)"
        )
    else:
        lines.append("• *Caja abierta:* No hay sesión abierta en este momento")

    lines.append(
        f"\n*Movimientos de Caja ({len(txs)}):*\n"
        f"• *Ingresos:* {_format_clp(total_ingresos)}\n"
        f"• *Gastos / Egresos:* {_format_clp(total_egresos)}\n"
        f"• *Flujo neto caja:* *{_format_clp(total_ingresos - total_egresos)}*"
    )
    if ingresos_by_method:
        breakdown = " · ".join(f"{k}: {_format_clp(v)}" for k, v in ingresos_by_method.items())
        lines.append(f"  _Ingresos por método:_ {breakdown}")
    if egresos_by_method:
        breakdown_e = " · ".join(f"{k}: {_format_clp(v)}" for k, v in egresos_by_method.items())
        lines.append(f"  _Gastos por método:_ {breakdown_e}")

    if sales_rows:
        sales_break = " · ".join(f"{k}: {_format_clp(v)}" for k, v in sales_by_method.items())
        lines.append(f"\n*Ventas registradas ({len(sales_rows)}):* *{_format_clp(sales_total)}*\n  _{sales_break}_")

    lines.append(
        f"\n*Por cobrar en órdenes activas:* *{_format_clp(total_receivable)}*\n"
        f"• En pedidos *Listos para Retiro*: *{_format_clp(ready_receivable)}* ({ready_with_debt_count} orden/es)"
    )

    if txs and days_back == 1:
        recent_lines = "\n".join(
            f"  {'🔴' if t.transaction_type == 'egreso' else '🟢'} {_format_clp(t.amount)} ({t.payment_method}) — {t.description[:60]}"
            for t in txs[:6]
        )
        lines.append(f"\n*Últimos movimientos de hoy:*\n{recent_lines}")

    return "\n".join(lines)


# ==============================================================================
# 2. REGISTRAR GASTO / INGRESO EN CAJA DE BRAVO
# ==============================================================================
async def execute_cash_transaction(
    db: AsyncSession,
    *,
    transaction_type: str = "egreso",
    amount: float | int | Decimal | None,
    description: str | None,
    payment_method: str | None = "efectivo",
    author_label: str = "Admin WhatsApp",
) -> str:
    try:
        dec_amount = Decimal(str(amount or 0))
    except Exception:
        dec_amount = Decimal("0")
    if dec_amount <= 0:
        return "⚠️ Indica un monto mayor a $0 para registrar el movimiento en caja."

    tx_type = "ingreso" if _strip_accents_lower(transaction_type) == "ingreso" else "egreso"
    method = _normalize_payment_method(payment_method)
    desc_clean = (description or "").strip()[:300] or (
        "Ingreso manual vía WhatsApp" if tx_type == "ingreso" else "Gasto taller vía WhatsApp"
    )

    active_sess = await cash_service.get_active_session(db, "bravo")
    auto_opened = False
    if active_sess is None:
        user_id = await _resolve_default_admin_user_id(db)
        if user_id is None:
            return "⚠️ No hay usuarios registrados en el sistema para abrir una sesión de caja."
        active_sess = CashRegisterSession(
            system="bravo",
            opened_by_id=user_id,
            initial_balance=0.0,
            expected_balance=0.0,
            status="open",
        )
        db.add(active_sess)
        await db.flush()
        auto_opened = True

    tx = CashRegisterTransaction(
        session_id=active_sess.id,
        transaction_type=tx_type,
        amount=float(dec_amount),
        description=f"{desc_clean} [WA: {author_label}]",
        payment_method=method,
    )
    db.add(tx)
    await db.flush()

    if method == "efectivo":
        delta = float(dec_amount) if tx_type == "ingreso" else -float(dec_amount)
        active_sess.expected_balance = float(active_sess.expected_balance or 0.0) + delta

    await db.commit()

    icon = "🔴" if tx_type == "egreso" else "🟢"
    title = "Gasto registrado en Caja BRAVO" if tx_type == "egreso" else "Ingreso registrado en Caja BRAVO"
    extra_open = "\n• _Se abrió automáticamente la sesión de caja del día._" if auto_opened else ""
    return (
        f"{icon} *{title}*\n"
        f"• *Monto:* *{_format_clp(dec_amount)}* ({method})\n"
        f"• *Detalle:* {desc_clean}\n"
        f"• *Efectivo esperado en caja:* {_format_clp(active_sess.expected_balance)}"
        f"{extra_open}"
    )


# ==============================================================================
# 3. APROBAR O RECHAZAR ORDEN DE "POR APROBAR" DESDE WHATSAPP
# ==============================================================================
async def execute_approve_or_reject_order(
    db: AsyncSession,
    *,
    order: Repair,
    decision: str,
    total_cost: float | int | Decimal | None = None,
    deposit_suggested: float | int | Decimal | None = None,
    estimated_delivery_text: str | None = None,
    note: str | None = None,
    used_items_spec: list[dict] | None = None,
    send_whatsapp: bool = True,
    author_label: str = "Admin WhatsApp",
) -> str:
    now_iso = datetime.now(timezone.utc).isoformat()
    client_name = order.client.name if order.client else "cliente"
    client_phone = order.client.phone if order.client else None

    if _strip_accents_lower(decision) in {"reject", "rechazar", "rechazado"}:
        reason_clean = (note or "").strip() or "Solicitud rechazada en revisión de taller"
        prev_status = order.status
        order.status = "cancelado"
        db.add(
            RepairHistory(
                repair_id=order.id,
                previous_status=prev_status,
                new_status="cancelado",
                note=f"Solicitud rechazada vía WhatsApp por {author_label}: {reason_clean}",
                changed_by_id=None,
                changed_at=now_iso,
            )
        )
        await db.commit()

        lines = [
            f"❌ *Orden `{order.order_number}` rechazada / cancelada*",
            f"• *Cliente:* {client_name}",
            f"• *Motivo:* {reason_clean}",
        ]
        if send_whatsapp and client_phone:
            wa_msg = (
                f"Hola {client_name}, revisamos tu solicitud `{order.order_number}` en *Personalizaciones BRAVO* "
                f"y lamentablemente no podremos tomarla en este momento.\n"
                f"Motivo: {reason_clean}.\n"
                "Si quieres consultar otra alternativa, escríbenos por aquí."
            )
            ok, err = await send_whatsapp_via_bridge(client_phone, wa_msg)
            lines.append(f"• *Cliente notificado:* Sí" if ok else f"• *Aviso al cliente falló:* {err}")
        return "\n".join(lines)

    # Aprobar orden
    if order.status in ("entregado", "cancelado"):
        return f"⚠️ No se puede aprobar `{order.order_number}` porque ya está en estado *{STATUS_LABELS_MAP.get(order.status, order.status)}*."

    try:
        dec_cost = Decimal(str(total_cost if total_cost is not None else (order.repair_cost or 0)))
    except Exception:
        dec_cost = Decimal("0")
    if dec_cost <= 0:
        return f"⚠️ Para aprobar `{order.order_number}` indícame el *valor total* (ej.: `/aprobar {order.order_number} 28000`)."

    if deposit_suggested is not None:
        try:
            dec_dep_sug = max(Decimal("0"), min(dec_cost, Decimal(str(deposit_suggested))))
        except Exception:
            dec_dep_sug = Decimal(int(round(float(dec_cost) * 0.5)))
    else:
        dec_dep_sug = Decimal(int(round(float(dec_cost) * 0.5)))

    # Descuento opcional de insumos/prendas de inventario
    deducted_notes: list[str] = []
    if used_items_spec and isinstance(used_items_spec, list):
        resolved_deductions: list[tuple[InventoryItem, int]] = []
        for spec in used_items_spec[:10]:
            if not isinstance(spec, dict):
                continue
            item_q = str(spec.get("item_query") or spec.get("name") or "").strip()
            qty = max(1, int(spec.get("quantity") or 1))
            if not item_q:
                continue
            matches = await _match_bravo_inventory_items(db, item_q)
            if not matches:
                return f"⚠️ No encontré el insumo *{item_q}* en el inventario de Bravo. No aprobé la orden para no dejar stock mal descontado."
            if len(matches) > 1:
                opts = "\n".join(f"  • `{m.id}` — {m.name} (stock: {m.stock})" for m in matches[:5])
                return f"⚠️ Encontré varios ítems para *{item_q}*:\n{opts}\nIndícame el nombre exacto o ID."
            inv_item = matches[0]
            if inv_item.stock < qty:
                return f"⚠️ Stock insuficiente para *{inv_item.name}* (disponible: {inv_item.stock}, solicitado: {qty})."
            resolved_deductions.append((inv_item, qty))

        for inv_item, qty in resolved_deductions:
            inv_item.stock -= qty
            db.add(RepairInventory(repair_id=order.id, item_id=inv_item.id, quantity=qty))
            deducted_notes.append(f"{inv_item.name} (-{qty}, queda {inv_item.stock})")

    prev_status = order.status
    order.repair_cost = dec_cost
    if estimated_delivery_text:
        est_d, _ = _parse_date_text(estimated_delivery_text)
        if est_d is not None:
            order.estimated_delivery = est_d
    order.status = "presupuesto_enviado"

    note_clean = (note or "").strip()
    history_note = f"Orden aprobada vía WhatsApp por {author_label}. Total: {_format_clp(dec_cost)}."
    if note_clean:
        history_note += f" Nota: {note_clean}"
    if deducted_notes:
        history_note += f" Stock descontado: {', '.join(deducted_notes)}."

    db.add(
        RepairHistory(
            repair_id=order.id,
            previous_status=prev_status,
            new_status="presupuesto_enviado",
            note=history_note[:500],
            changed_by_id=None,
            changed_at=now_iso,
        )
    )
    db.add(
        RepairComment(
            repair_id=order.id,
            sender="admin",
            author_name=author_label[:100],
            message=history_note[:500],
            created_at=now_iso,
            is_read=True,
        )
    )
    await db.commit()

    # Armar detalle de líneas para el mensaje al cliente
    order_lines = (
        await db.execute(select(BravoOrderLine).where(BravoOrderLine.repair_id == order.id))
    ).scalars().all()
    if len(order_lines) > 1:
        items_text = "\n".join(
            f"  • {it.product_name} × {it.quantity}" + (f" ({it.variant})" if it.variant else "")
            for it in order_lines
        )
        product_block = f"• *Objetos ({len(order_lines)}):*\n{items_text}"
    else:
        product_block = f"• *Producto:* {order.device_type} ({order.model})"

    delivery_str = order.estimated_delivery.strftime("%d/%m/%Y") if order.estimated_delivery else "Por confirmar"
    extra_note_block = f"\n📝 *Detalle adicional:* {note_clean}\n" if note_clean else "\n"

    wa_msg = (
        f"✅ *¡Hola {client_name}! Tu pedido en Personalizaciones BRAVO fue aprobado.*\n\n"
        f"• *N° de Orden:* `{order.order_number}`\n"
        f"{product_block}\n"
        f"• *Valor Total:* *{_format_clp(dec_cost)}*\n"
        f"• *Abono para iniciar producción (50%):* *{_format_clp(dec_dep_sug)}*\n"
        f"• *Entrega estimada:* {delivery_str}"
        f"{extra_note_block}\n"
        "Para comenzar la producción, envíanos el comprobante del abono por este mismo chat. "
        "¡Gracias por elegir BRAVO!"
    )

    reply_lines = [
        f"✅ *Orden `{order.order_number}` aprobada (Presupuesto Enviado)*",
        f"• *Cliente:* {client_name}",
        f"• *Total:* *{_format_clp(dec_cost)}* | *Abono sugerido (50%):* {_format_clp(dec_dep_sug)}",
        f"• *Entrega:* {delivery_str}",
    ]
    if deducted_notes:
        reply_lines.append(f"• *Stock descontado:* {', '.join(deducted_notes)}")
    if send_whatsapp and client_phone:
        ok, err = await send_whatsapp_via_bridge(client_phone, wa_msg)
        reply_lines.append(
            f"• *Cotización enviada por WhatsApp:* Sí ({client_phone})"
            if ok
            else f"• *Aviso WhatsApp falló:* {err}"
        )
    elif send_whatsapp:
        reply_lines.append("• *Cotización WhatsApp:* No enviada (cliente sin teléfono).")

    return "\n".join(reply_lines)


# ==============================================================================
# 4. EDITAR ORDEN EXISTENTE (fecha, notas, técnica/ubicación, agregar ítems)
# ==============================================================================
async def execute_edit_bravo_order(
    db: AsyncSession,
    *,
    order: Repair,
    edit_spec: dict,
    author_label: str = "Admin WhatsApp",
) -> str:
    changes: list[str] = []
    now_iso = datetime.now(timezone.utc).isoformat()

    if edit_spec.get("estimated_delivery_text"):
        est_d, est_label = _parse_date_text(edit_spec["estimated_delivery_text"])
        if est_d is not None:
            old_str = order.estimated_delivery.strftime("%d/%m/%Y") if order.estimated_delivery else "Por definir"
            order.estimated_delivery = est_d
            changes.append(f"Entrega: {old_str} → {est_label}")

    if edit_spec.get("print_technique"):
        tech = str(edit_spec["print_technique"]).strip()[:50]
        if tech:
            order.print_technique = tech
            changes.append(f"Técnica: {tech}")

    if edit_spec.get("print_location"):
        loc = str(edit_spec["print_location"]).strip()[:255]
        if loc:
            order.print_location = loc
            changes.append(f"Ubicación: {loc}")

    if edit_spec.get("append_note"):
        note_txt = str(edit_spec["append_note"]).strip()[:400]
        if note_txt:
            order.reported_issue = f"{order.reported_issue or ''}\n[Nota {author_label}]: {note_txt}".strip()
            db.add(
                RepairComment(
                    repair_id=order.id,
                    sender="staff",
                    author_name=author_label[:100],
                    message=note_txt,
                    created_at=now_iso,
                    is_read=True,
                )
            )
            changes.append(f"Nota agregada: {note_txt[:80]}")

    raw_add_items = edit_spec.get("add_items") or []
    added_items_desc: list[str] = []
    if isinstance(raw_add_items, list) and raw_add_items:
        for entry in raw_add_items[:10]:
            if not isinstance(entry, dict):
                continue
            prod = str(entry.get("product") or "").strip()[:150]
            if not prod:
                continue
            det = str(entry.get("details") or "").strip()[:120] or "Agregado vía WhatsApp"
            qty = max(1, min(5000, int(entry.get("quantity") or 1)))
            unit_p = Decimal("0.00")
            if entry.get("unit_price") is not None:
                try:
                    unit_p = max(Decimal("0.00"), Decimal(str(entry["unit_price"])))
                except Exception:
                    unit_p = Decimal("0.00")
            db.add(
                BravoOrderLine(
                    repair_id=order.id,
                    catalog_product_id=None,
                    product_name=prod,
                    variant=det,
                    quantity=qty,
                    unit_price=unit_p,
                )
            )
            added_items_desc.append(f"{prod} x{qty} ({det})")

        if added_items_desc:
            await db.flush()
            all_lines = (
                await db.execute(select(BravoOrderLine).where(BravoOrderLine.repair_id == order.id))
            ).scalars().all()
            total_u = sum(ln.quantity for ln in all_lines)
            if len(all_lines) > 1:
                order.device_type = f"{all_lines[0].product_name} (+{len(all_lines) - 1} más)"[:150]
                order.model = f"{total_u} unid. · {len(all_lines)} objetos"
            order.reported_issue = (
                f"{order.reported_issue or ''}\n[Agregado por {author_label}]: "
                + "; ".join(added_items_desc)
            ).strip()
            changes.append("Productos sumados: " + ", ".join(added_items_desc))

    if not changes:
        return f"⚠️ No detecté ningún cambio concreto para aplicar en `{order.order_number}`."

    db.add(
        RepairHistory(
            repair_id=order.id,
            previous_status=order.status,
            new_status=order.status,
            note=f"Orden editada vía WhatsApp por {author_label}: {'; '.join(changes)}"[:500],
            changed_by_id=None,
            changed_at=now_iso,
        )
    )
    await db.commit()

    client_name = order.client.name if order.client else "Sin cliente"
    bullets = "\n".join(f"• {c}" for c in changes)
    return f"✏️ *Orden `{order.order_number}` actualizada ({client_name}):*\n{bullets}"


# ==============================================================================
# 6. SUMAR / DESCONTAR / FIJAR STOCK DE INVENTARIO
# ==============================================================================
async def execute_inventory_adjust(
    db: AsyncSession,
    adjustments: list[dict] | None,
) -> str:
    if not adjustments or not isinstance(adjustments, list):
        return "⚠️ Indícame qué producto/insumo y cuántas unidades quieres sumar o descontar."

    updated_lines: list[str] = []
    warning_lines: list[str] = []

    for adj in adjustments[:12]:
        if not isinstance(adj, dict):
            continue
        query = str(adj.get("item_query") or adj.get("name") or "").strip()
        mode = _strip_accents_lower(adj.get("mode") or "add")
        try:
            qty = int(adj.get("quantity") or 0)
        except Exception:
            qty = 0
        if not query or (qty <= 0 and mode != "set") or qty < 0:
            continue

        matches = await _match_bravo_inventory_items(db, query)
        if not matches:
            warning_lines.append(f"No encontré *{query}* en el inventario de Bravo.")
            continue
        if len(matches) > 1:
            opts = ", ".join(f"`{m.id}` {m.name} ({m.stock})" for m in matches[:4])
            warning_lines.append(f"*{query}* coincide con varios ítems ({opts}). Indícame el nombre exacto o ID.")
            continue

        item = matches[0]
        old_stock = int(item.stock)
        if mode in {"subtract", "remove", "restar", "descontar"}:
            if qty > old_stock:
                warning_lines.append(
                    f"*{item.name}* solo tiene {old_stock} unid. (no se descontaron {qty})."
                )
                continue
            item.stock = old_stock - qty
            sign = f"-{qty}"
        elif mode in {"set", "fijar", "dejar"}:
            item.stock = qty
            sign = f"={qty}"
        else:
            item.stock = old_stock + qty
            sign = f"+{qty}"

        updated_lines.append(f"• *{item.name}*: {old_stock} → *{item.stock}* ({sign})")

    if updated_lines:
        await db.commit()

    parts: list[str] = []
    if updated_lines:
        parts.append("📦 *Inventario BRAVO actualizado:*\n" + "\n".join(updated_lines))
    if warning_lines:
        parts.append("⚠️ *Avisos:*\n" + "\n".join(f"• {w}" for w in warning_lines))
    return "\n\n".join(parts) if parts else "⚠️ No se pudo aplicar ningún ajuste de stock."


# ==============================================================================
# 7. LISTA DE COMPRAS AUTOMÁTICA PARA PROVEEDOR
# ==============================================================================
async def execute_shopping_list(db: AsyncSession) -> str:
    res = await db.execute(
        select(InventoryItem)
        .where(
            InventoryItem.system == "bravo",
            InventoryItem.archived_at.is_(None),
            InventoryItem.stock <= InventoryItem.min_stock,
        )
        .order_by(asc(InventoryItem.stock), asc(InventoryItem.name))
        .limit(40)
    )
    items = res.scalars().all()
    if not items:
        return "✅ *Lista de compras:* Todo tu inventario de Bravo está sobre el stock mínimo."

    out_of_stock: list[str] = []
    low_stock: list[str] = []
    total_estimated = Decimal("0")

    for it in items:
        min_s = max(1, int(it.min_stock or 5))
        target = max(min_s * 2, 10)
        to_buy = max(1, target - int(it.stock))
        unit_cost = Decimal(str(it.cost_price or 0))
        est_line = unit_cost * to_buy
        total_estimated += est_line
        cost_str = f" (~{_format_clp(est_line)})" if unit_cost > 0 else ""
        line = f"• *{it.name}*: pedir *{to_buy}* unid. (actual: {it.stock}/mín. {min_s}){cost_str}"
        if it.stock <= 0:
            out_of_stock.append(line)
        else:
            low_stock.append(line)

    parts = [f"🛒 *Lista de Compras Sugerida BRAVO ({len(items)} ítems)*"]
    if out_of_stock:
        parts.append("\n🚨 *AGOTADOS (Prioridad 1):*\n" + "\n".join(out_of_stock[:15]))
    if low_stock:
        parts.append("\n⚠️ *STOCK BAJO (Reposición):*\n" + "\n".join(low_stock[:18]))
    if total_estimated > 0:
        parts.append(f"\n💵 *Inversión estimada (según costo registrado):* *{_format_clp(total_estimated)}*")
    return "\n".join(parts)


# ==============================================================================
# 8. HISTORIAL Y FICHA COMPLETA DE UN CLIENTE
# ==============================================================================
async def execute_client_history(db: AsyncSession, client_query: str | None) -> str:
    q = (client_query or "").strip()
    if not q:
        return "⚠️ Indícame el nombre, teléfono o código de orden del cliente que quieres revisar."

    client: Client | None = None

    # 1. Por código de orden BRV-XXXXX
    code_match = re.search(r"(?:brv[-\s]*)?(\d{1,6})\b", q, re.IGNORECASE)
    if code_match and re.search(r"\bbrv\b|brv-|#", q, re.IGNORECASE):
        formatted = f"BRV-{int(code_match.group(1)):05d}"
        ord_row = (
            await db.execute(
                select(Repair)
                .options(selectinload(Repair.client))
                .where(Repair.system == "bravo", Repair.order_number == formatted)
                .limit(1)
            )
        ).scalar_one_or_none()
        if ord_row and ord_row.client:
            client = ord_row.client

    # 2. Por teléfono
    if client is None:
        digits = clean_chile_phone_digits(q)
        if len(digits) >= 8 and not re.search(r"[a-zA-Z]{2,}", q):
            all_clients = (
                await db.execute(select(Client).where(Client.system == "bravo"))
            ).scalars().all()
            for c in all_clients:
                c_digits = clean_chile_phone_digits(c.phone)
                if c_digits and (
                    c_digits == digits
                    or (len(c_digits) >= 9 and len(digits) >= 9 and c_digits[-9:] == digits[-9:])
                ):
                    client = c
                    break

    # 3. Por nombre
    if client is None:
        matches = (
            await db.execute(
                select(Client)
                .where(Client.system == "bravo", Client.name.ilike(f"%{q}%"))
                .order_by(desc(Client.id))
                .limit(6)
            )
        ).scalars().all()
        if len(matches) == 1:
            client = matches[0]
        elif len(matches) > 1:
            opts = "\n".join(f"• *{c.name}* ({c.phone or 'sin tel.'})" for c in matches)
            return f"⚠️ Encontré varios clientes para *{q}*:\n{opts}\nIndícame el nombre completo o teléfono."

    if client is None:
        return f"⚠️ No encontré ningún cliente en Bravo para *{q}*."

    orders = (
        await db.execute(
            select(Repair)
            .where(Repair.system == "bravo", Repair.client_id == client.id)
            .order_by(desc(Repair.id))
            .limit(20)
        )
    ).scalars().all()

    total_spent = sum((Decimal(str(o.repair_cost or 0)) for o in orders if o.status != "cancelado"), Decimal("0"))
    total_paid = sum((Decimal(str(o.deposit or 0)) for o in orders if o.status != "cancelado"), Decimal("0"))
    active_debt = sum(
        (
            max(Decimal("0"), Decimal(str(o.repair_cost or 0)) - Decimal(str(o.deposit or 0)))
            for o in orders
            if o.status not in ACTIVE_EXCLUDED_STATUSES
        ),
        Decimal("0"),
    )

    lines = [
        f"👤 *Ficha Cliente BRAVO: {client.name}*",
        f"• *Teléfono:* {client.phone or 'Sin teléfono'}",
        f"• *Órdenes registradas:* {len(orders)}",
        f"• *Total histórico:* {_format_clp(total_spent)} | *Pagado:* {_format_clp(total_paid)}",
        f"• *Saldo pendiente activo:* *{_format_clp(active_debt)}*",
    ]
    if orders:
        ord_bullets = []
        for o in orders[:8]:
            st_lbl = STATUS_LABELS_MAP.get(o.status, o.status)
            cost_f = _format_clp(o.repair_cost) if o.repair_cost else "s/p"
            est_f = o.estimated_delivery.strftime("%d/%m/%Y") if o.estimated_delivery else "s/f"
            ord_bullets.append(
                f"  • `{o.order_number}` [{st_lbl}] — {o.device_type} | {cost_f} | Ent: {est_f}"
            )
        lines.append("\n*Últimas órdenes:*\n" + "\n".join(ord_bullets))

    return "\n".join(lines)


# ==============================================================================
# 10. CONTROL REMOTO DEL BOT EN CHATS DE CLIENTES (PAUSAR / REACTIVAR)
# ==============================================================================
async def execute_client_bot_control(
    db: AsyncSession,
    *,
    target_query: str | None,
    mode: str,
    pause_minutes: int | None = None,
) -> str:
    q = (target_query or "").strip()
    if not q:
        return "⚠️ Indícame el nombre o número de WhatsApp del cliente donde quieres pausar o reactivar el bot."

    session_row: WhatsAppSession | None = None
    digits = clean_chile_phone_digits(q)

    # 1. Buscar sesión por código de orden BRV-XXXXX -> teléfono del cliente
    code_match = re.search(r"(?:brv[-\s]*)?(\d{1,6})\b", q, re.IGNORECASE)
    if code_match and re.search(r"\bbrv\b|brv-|#", q, re.IGNORECASE):
        formatted = f"BRV-{int(code_match.group(1)):05d}"
        ord_row = (
            await db.execute(
                select(Repair)
                .options(selectinload(Repair.client))
                .where(Repair.system == "bravo", Repair.order_number == formatted)
                .limit(1)
            )
        ).scalar_one_or_none()
        if ord_row and ord_row.client and ord_row.client.phone:
            digits = clean_chile_phone_digits(ord_row.client.phone)

    all_sessions = (
        await db.execute(
            select(WhatsAppSession)
            .where(WhatsAppSession.system == "bravo")
            .order_by(desc(WhatsAppSession.updated_at))
            .limit(100)
        )
    ).scalars().all()

    if digits and len(digits) >= 8:
        for s in all_sessions:
            s_digits = clean_chile_phone_digits(s.phone)
            if s_digits and (
                s_digits == digits
                or (len(s_digits) >= 9 and len(digits) >= 9 and s_digits[-9:] == digits[-9:])
            ):
                session_row = s
                break
        if session_row is None:
            session_row = WhatsAppSession(
                phone=f"+{digits}",
                system="bravo",
                stage="menu",
                draft_data={},
            )
            db.add(session_row)
            await db.flush()
    else:
        q_low = _strip_accents_lower(q)
        matches = [
            s for s in all_sessions
            if s.contact_name and q_low in _strip_accents_lower(s.contact_name)
        ]
        if len(matches) == 1:
            session_row = matches[0]
        elif len(matches) > 1:
            opts = "\n".join(f"• *{s.contact_name}* ({s.phone})" for s in matches[:5])
            return f"⚠️ Encontré varios chats para *{q}*:\n{opts}\nIndícame el número de teléfono exacto."

    if session_row is None:
        return f"⚠️ No encontré ningún chat de WhatsApp para *{q}*. Indícame el número (ej. `912345678`)."

    norm_mode = _strip_accents_lower(mode)
    label = f"{session_row.contact_name} ({session_row.phone})" if session_row.contact_name else session_row.phone

    if norm_mode in {"resume", "reactivar", "activar", "on", "encender"}:
        session_row.paused_until = None
        if session_row.stage == "human_handoff":
            session_row.stage = "ai_chat"
        await db.commit()
        return f"▶️ *Bot REACTIVADO* en el chat de *{label}*. Volverá a responder automáticamente."

    mins = pause_minutes if (pause_minutes and pause_minutes > 0) else max(
        15, int(settings.WHATSAPP_HUMAN_PAUSE_MINUTES or 240)
    )
    session_row.paused_until = datetime.now(timezone.utc) + timedelta(minutes=mins)
    session_row.stage = "human_handoff"
    await db.commit()

    duration_label = (
        f"{mins // 1440} día(s)"
        if mins >= 1440
        else (f"{mins // 60} hora(s)" if mins >= 60 else f"{mins} min")
    )
    return f"⏸️ *Bot PAUSADO* en el chat de *{label}* por {duration_label}. Cuando quieras reactivarlo di _\"reactiva el bot con {session_row.phone}\"_."
