from datetime import datetime, timezone
from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.settings import settings
from app.models.cash_register import CashRegisterSession, CashRegisterTransaction
from app.models.client import Client
from app.models.inventory import InventoryItem, RepairInventory
from app.models.repair import Repair
from app.models.whatsapp_session import WhatsAppSession
from app.services import bravo_admin_assistant as admin_assistant
from app.services import bravo_admin_tools as admin_tools


def test_admin_and_trainer_phone_authorization(monkeypatch):
    monkeypatch.setattr(settings, "WHATSAPP_ADMIN_PHONES", "+56946528858")
    monkeypatch.setattr(settings, "WHATSAPP_TRAINER_PHONES", "+56946528858")

    assert admin_assistant.is_admin_whatsapp_user("+56946528858") is True
    assert admin_assistant.is_admin_whatsapp_user("56946528858@s.whatsapp.net") is True
    assert admin_assistant.is_admin_whatsapp_user("946528858") is True
    assert admin_assistant.is_admin_whatsapp_user("+56911112222") is False
    assert admin_assistant.is_admin_whatsapp_user("+56911112222", is_self_chat=True) is True

    assert admin_assistant.is_trainer_whatsapp_user("+56946528858") is True
    assert admin_assistant.is_trainer_whatsapp_user("+56911112222") is False


@pytest.mark.asyncio
async def test_inventory_adjust_and_shopping_list(db_session):
    unique_name = "Insumo DTF Test Admin WA 9981"
    inv = InventoryItem(
        name=unique_name,
        category="insumo",
        stock=10,
        min_stock=4,
        cost_price=2500,
        sale_price=6000,
        system="bravo",
    )
    db_session.add(inv)
    await db_session.commit()

    try:
        # 1. Sumar +5 -> 15
        res_add = await admin_tools.execute_inventory_adjust(
            db_session, [{"item_query": unique_name, "mode": "add", "quantity": 5}]
        )
        assert "10 → *15*" in res_add
        await db_session.refresh(inv)
        assert inv.stock == 15

        # 2. Intentar descontar más del stock disponible -> rechazado sin dejar negativo
        res_over = await admin_tools.execute_inventory_adjust(
            db_session, [{"item_query": unique_name, "mode": "subtract", "quantity": 50}]
        )
        assert "solo tiene 15" in res_over
        await db_session.refresh(inv)
        assert inv.stock == 15

        # 3. Fijar en 2 (bajo el mínimo de 4) -> aparece en lista de compras
        res_set = await admin_tools.execute_inventory_adjust(
            db_session, [{"item_query": unique_name, "mode": "set", "quantity": 2}]
        )
        assert "15 → *2*" in res_set
        await db_session.refresh(inv)
        assert inv.stock == 2

        shopping = await admin_tools.execute_shopping_list(db_session)
        assert unique_name in shopping
    finally:
        refreshed = (
            await db_session.execute(select(InventoryItem).where(InventoryItem.id == inv.id))
        ).scalar_one_or_none()
        if refreshed:
            await db_session.delete(refreshed)
            await db_session.commit()


@pytest.mark.asyncio
async def test_cash_transaction_validation_and_summary(db_session):
    # Monto <= 0 debe rechazarse sin escribir en BD
    bad = await admin_tools.execute_cash_transaction(
        db_session,
        transaction_type="egreso",
        amount=0,
        description="Gasto inválido",
    )
    assert "mayor a $0" in bad

    existing_open = (
        await db_session.execute(
            select(CashRegisterSession).where(
                CashRegisterSession.system == "bravo",
                CashRegisterSession.status == "open",
            )
        )
    ).scalar_one_or_none()
    prev_balance = float(existing_open.expected_balance) if existing_open else None
    marker_desc = "Prueba Egreso WA Admin 7741"

    try:
        res_tx = await admin_tools.execute_cash_transaction(
            db_session,
            transaction_type="egreso",
            amount=3500,
            description=marker_desc,
            payment_method="efectivo",
            author_label="TestSuite",
        )
        assert "$3.500" in res_tx
        assert "Gasto registrado" in res_tx

        summary = await admin_tools.execute_cash_summary(db_session, period="hoy")
        assert "Resumen de Caja BRAVO" in summary
    finally:
        # Limpiar la transacción de prueba y restaurar expected_balance
        txs = (
            await db_session.execute(
                select(CashRegisterTransaction).where(
                    CashRegisterTransaction.description.ilike(f"%{marker_desc}%")
                )
            )
        ).scalars().all()
        for tx in txs:
            sess = (
                await db_session.execute(
                    select(CashRegisterSession).where(CashRegisterSession.id == tx.session_id)
                )
            ).scalar_one_or_none()
            await db_session.delete(tx)
            if sess is not None:
                if existing_open is None:
                    await db_session.delete(sess)
                elif prev_balance is not None:
                    sess.expected_balance = prev_balance
        await db_session.commit()


@pytest.mark.asyncio
async def test_admin_approve_order_and_remote_bot_control(db_session, monkeypatch):
    sent_messages = []

    async def fake_send(phone, message):
        sent_messages.append((phone, message))
        return True, None

    monkeypatch.setattr(admin_tools, "send_whatsapp_via_bridge", fake_send)

    phone = "+56933221100"
    client_row = Client(name="Cliente Admin Tool Test", phone=phone, system="bravo")
    inv = InventoryItem(
        name="Polera Test Admin Approve 8842",
        category="mercancia",
        stock=8,
        min_stock=2,
        cost_price=3500,
        sale_price=12000,
        system="bravo",
    )
    db_session.add_all([client_row, inv])
    await db_session.flush()

    order = Repair(
        order_number="BRV-99882",
        client_id=client_row.id,
        device_type="Polera Test",
        brand="Negra M",
        model="2 unid. · WhatsApp",
        reported_issue="Prueba aprobación desde WhatsApp Dueño",
        status="pendiente",
        system="bravo",
    )
    db_session.add(order)
    await db_session.commit()

    loaded_order = (
        await db_session.execute(
            select(Repair)
            .options(selectinload(Repair.client))
            .where(Repair.id == order.id)
        )
    ).scalar_one()

    try:
        # 1. Aprobar orden desde WhatsApp con precio y descuento de stock
        reply = await admin_tools.execute_approve_or_reject_order(
            db_session,
            order=loaded_order,
            decision="approve",
            total_cost=24000,
            used_items_spec=[{"item_query": inv.name, "quantity": 2}],
            send_whatsapp=True,
            author_label="Dueño Test",
        )
        assert "aprobada" in reply.lower()
        assert "$24.000" in reply
        assert len(sent_messages) == 1
        assert "$24.000" in sent_messages[0][1]

        await db_session.refresh(inv)
        assert inv.stock == 6

        # 2. Pausar y reactivar remotamente el bot para ese cliente
        pause_reply = await admin_tools.execute_client_bot_control(
            db_session, target_query=phone, mode="pause", pause_minutes=120
        )
        assert "pausado" in pause_reply.lower()

        sess = (
            await db_session.execute(
                select(WhatsAppSession).where(
                    WhatsAppSession.phone == phone, WhatsAppSession.system == "bravo"
                )
            )
        ).scalar_one()
        assert sess.paused_until is not None
        assert sess.paused_until > datetime.now(timezone.utc)

        resume_reply = await admin_tools.execute_client_bot_control(
            db_session, target_query=phone, mode="resume"
        )
        assert "reactivado" in resume_reply.lower()
        await db_session.refresh(sess)
        assert sess.paused_until is None

    finally:
        for ri in (
            await db_session.execute(
                select(RepairInventory).where(RepairInventory.repair_id == order.id)
            )
        ).scalars().all():
            await db_session.delete(ri)
        for s in (
            await db_session.execute(
                select(WhatsAppSession).where(WhatsAppSession.phone == phone)
            )
        ).scalars().all():
            await db_session.delete(s)
        rep = (await db_session.execute(select(Repair).where(Repair.id == order.id))).scalar_one_or_none()
        if rep:
            await db_session.delete(rep)
        cli = (await db_session.execute(select(Client).where(Client.id == client_row.id))).scalar_one_or_none()
        if cli:
            await db_session.delete(cli)
        inv_ref = (await db_session.execute(select(InventoryItem).where(InventoryItem.id == inv.id))).scalar_one_or_none()
        if inv_ref:
            await db_session.delete(inv_ref)
        await db_session.commit()
