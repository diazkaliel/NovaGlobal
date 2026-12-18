import base64
import os
from datetime import date
import pytest
from sqlalchemy import select

from app.core.settings import settings
from app.models.client import Client
from app.models.repair import Repair, RepairHistory
from app.models.whatsapp_session import WhatsAppSession
from app.services.bravo_gemini_ai import GeminiDecision
from app.services.bravo_whatsapp_agent import (
    detect_print_technique,
    is_emoji_or_emoticon_only,
    parse_estimated_delivery,
    parse_quantity,
)


# Audio OGG mínimo ficticio en base64 para pruebas del endpoint
TINY_OGG_B64 = base64.b64encode(b"OggS\x00\x02dummy-opus-voice-note").decode("ascii")


# PNG mínimo válido de 1x1 píxel para probar recepción de imagen de diseño
TINY_PNG_B64 = base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
).decode("ascii")


def test_parsers_natural_spanish():
    ref = date(2026, 12, 17)  # jueves
    d_manana, _ = parse_estimated_delivery("para mañana porfa", today=ref)
    assert d_manana == date(2026, 12, 18)

    d_viernes, _ = parse_estimated_delivery("el viernes", today=ref)
    assert d_viernes == date(2026, 12, 18)

    d_explicit, label = parse_estimated_delivery("25/12/2026", today=ref)
    assert d_explicit == date(2026, 12, 25)
    assert label == "25/12/2026"

    d_undef, undef_label = parse_estimated_delivery("por definir", today=ref)
    assert d_undef is None
    assert undef_label == "Por definir"

    assert parse_quantity("necesito 12 unidades") == 12
    assert parse_quantity("una") == 1
    assert parse_quantity("muchas") is None

    assert detect_print_technique("Tazón blanco", "sublimado full color") == "sublimacion"
    assert detect_print_technique("Vaso Stanley 40oz", "logo en relieve") == "dtf_uv"
    assert detect_print_technique("Polera negra", "logo en el pecho") == "dtf_textil"

    assert is_emoji_or_emoticon_only("👍") is True
    assert is_emoji_or_emoticon_only("😂🔥❤️") is True
    assert is_emoji_or_emoticon_only(":) <3") is True
    assert is_emoji_or_emoticon_only("Hola 👍") is False
    assert is_emoji_or_emoticon_only("1") is False


@pytest.mark.asyncio
async def test_bridge_requires_valid_secret(client):
    resp = await client.get("/whatsapp/bridge/health")
    assert resp.status_code == 401

    resp_bad = await client.get(
        "/whatsapp/bridge/health",
        headers={"X-WhatsApp-Bridge-Secret": "wrong-secret"},
    )
    assert resp_bad.status_code == 401

    resp_ok = await client.get(
        "/whatsapp/bridge/health",
        headers={"X-WhatsApp-Bridge-Secret": settings.WHATSAPP_BRIDGE_SECRET},
    )
    assert resp_ok.status_code == 200
    assert resp_ok.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_full_bravo_whatsapp_order_scheduling_and_human_pause(client, db_session, monkeypatch):
    # Asegurar que esta prueba ejercite el flujo guiado determinista sin depender de Gemini
    import app.services.bravo_whatsapp_agent as agent_mod
    monkeypatch.setattr(agent_mod, "is_gemini_configured", lambda: False)

    # Asegurar que la tabla exista incluso si el lifespan no corrió en el entorno de test
    from app.db.database import Base
    conn = await db_session.connection()
    await conn.run_sync(lambda sync_conn: Base.metadata.create_all(sync_conn, tables=[WhatsAppSession.__table__]))

    headers = {"X-WhatsApp-Bridge-Secret": settings.WHATSAPP_BRIDGE_SECRET}
    phone_jid = "56988776655@s.whatsapp.net"
    uploaded_file_path = None

    try:
        # 1. Saludo inicial -> Menú
        r1 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "Hola", "contact_name": "Camila"},
        )
        assert r1.status_code == 200
        assert "Agendar un pedido" in r1.json()["reply"]
        assert r1.json()["stage"] == "menu"

        # 2. Elegir opción 1 -> pedir producto
        r2 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "1"},
        )
        assert r2.status_code == 200
        assert r2.json()["stage"] == "order_product"

        # 3. Indicar producto
        r3 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "Poleras algodón heavyweight"},
        )
        assert r3.status_code == 200
        assert r3.json()["stage"] == "order_details"

        # 4. Indicar detalles
        r4 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "Negras talla M y L, logo en pecho"},
        )
        assert r4.status_code == 200
        assert r4.json()["stage"] == "order_quantity"

        # 5. Indicar cantidad
        r5 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "8 unidades"},
        )
        assert r5.status_code == 200
        assert r5.json()["stage"] == "order_date"

        # 6. Indicar fecha
        r6 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "28/12/2026"},
        )
        assert r6.status_code == 200
        assert r6.json()["stage"] == "order_design"

        # 7. Enviar imagen del diseño -> pasa a confirmación
        r7 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={
                "phone": phone_jid,
                "text": "",
                "media_base64": TINY_PNG_B64,
                "media_mimetype": "image/png",
            },
        )
        assert r7.status_code == 200
        assert r7.json()["stage"] == "order_confirm"
        assert "imagen recibida" in r7.json()["reply"].lower()

        # 8. Confirmar pedido -> crea orden real en Bravo
        r8 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "1"},
        )
        assert r8.status_code == 200
        body8 = r8.json()
        assert body8["stage"] == "menu"
        assert body8["order_number"] is not None
        assert body8["order_number"].startswith("BRV-")
        assert body8["order_id"] is not None

        order = (
            await db_session.execute(select(Repair).where(Repair.id == body8["order_id"]))
        ).scalar_one()
        assert order.system == "bravo"
        assert order.status == "pendiente"
        assert order.estimated_delivery == date(2026, 12, 28)
        assert order.print_technique == "dtf_textil"
        assert order.design_file_url is not None
        assert order.design_file_url.startswith("/uploads/wa_")
        uploaded_file_path = order.design_file_url.lstrip("/")
        assert os.path.exists(uploaded_file_path)

        history_rows = (
            await db_session.execute(
                select(RepairHistory).where(RepairHistory.repair_id == order.id)
            )
        ).scalars().all()
        assert len(history_rows) == 1
        assert history_rows[0].new_status == "pendiente"

        # 9. Consultar estado de la orden recién creada desde el mismo WhatsApp
        r9 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": order.order_number},
        )
        assert r9.status_code == 200
        assert order.order_number in r9.json()["reply"]
        assert "28/12/2026" in r9.json()["reply"]

        # 10. Otro teléfono NO puede ver esa orden
        r10 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": "56911112222@s.whatsapp.net", "text": order.order_number},
        )
        assert r10.status_code == 200
        assert "privacidad" in r10.json()["reply"].lower()

        # 11. El dueño responde manualmente desde su celular -> pausa automática
        r_pause = await client.post(
            "/whatsapp/bridge/human-takeover",
            headers=headers,
            json={"phone": phone_jid, "text": "Hola Camila, te atiendo yo ahora"},
        )
        assert r_pause.status_code == 200
        assert r_pause.json()["paused"] is True

        # Cliente escribe mientras está en pausa -> bot se queda callado
        r_silent = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "Gracias!"},
        )
        assert r_silent.status_code == 200
        assert r_silent.json()["reply"] is None
        assert r_silent.json()["paused"] is True

        # 12. El dueño reactiva el bot con /bot on
        r_resume = await client.post(
            "/whatsapp/bridge/human-takeover",
            headers=headers,
            json={"phone": phone_jid, "text": "/bot on"},
        )
        assert r_resume.status_code == 200
        assert r_resume.json()["paused"] is False

        r_after = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "hola"},
        )
        assert r_after.status_code == 200
        assert r_after.json()["paused"] is False
        assert "Personalizaciones BRAVO" in r_after.json()["reply"]

    finally:
        # Limpiar datos de prueba persistidos por commits internos y el PNG temporal
        if uploaded_file_path and os.path.exists(uploaded_file_path):
            os.remove(uploaded_file_path)

        for ph in ("+56988776655", "+56911112222"):
            sessions = (
                await db_session.execute(
                    select(WhatsAppSession).where(WhatsAppSession.phone == ph)
                )
            ).scalars().all()
            for s in sessions:
                await db_session.delete(s)

            clients = (
                await db_session.execute(
                    select(Client).where(Client.phone == ph, Client.system == "bravo")
                )
            ).scalars().all()
            for c in clients:
                repairs = (
                    await db_session.execute(select(Repair).where(Repair.client_id == c.id))
                ).scalars().all()
                for rep in repairs:
                    await db_session.delete(rep)
                await db_session.delete(c)
        await db_session.commit()


@pytest.mark.asyncio
async def test_multi_object_whatsapp_order_and_atomic_stock_deduction_on_approve(client, db_session, monkeypatch):
    from app.core.dependencies import get_current_user
    from app.db.database import Base
    from app.main import app
    from app.models.bravo_order import BravoOrderLine
    from app.models.inventory import InventoryItem, RepairInventory
    from app.models.user import User
    import app.routers.bravo as bravo_router_mod
    import app.services.bravo_whatsapp_agent as agent_mod

    staff_user = (await db_session.execute(select(User).limit(1))).scalar_one_or_none()
    if staff_user is None:
        pytest.skip("No hay usuarios seed en la BD local.")

    conn = await db_session.connection()
    await conn.run_sync(lambda sync_conn: Base.metadata.create_all(sync_conn, tables=[WhatsAppSession.__table__]))

    app.dependency_overrides[get_current_user] = lambda: staff_user
    monkeypatch.setattr(agent_mod, "is_gemini_configured", lambda: True)

    sent_wa = []

    async def fake_send_wa(phone, message):
        sent_wa.append((phone, message))
        return True, None

    monkeypatch.setattr(bravo_router_mod, "send_whatsapp_via_bridge", fake_send_wa)

    calls = []

    async def fake_gemini_multi(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return GeminiDecision(
                reply="Anoté 3 poleras negras M y 2 tazones blancos para el 30/12/2026. ¿Confirmas?",
                action="chat",
                awaiting_confirmation=True,
                draft_updates={
                    "items": [
                        {"product": "Polera Negra", "details": "Talla M logo pecho", "quantity": 3, "print_technique": "dtf_textil"},
                        {"product": "Tazón Blanco 11oz", "details": "Sublimado foto familiar", "quantity": 2, "print_technique": "sublimacion"},
                    ],
                    "estimated_delivery_text": "30/12/2026",
                },
            )
        return GeminiDecision(reply="Agendado", action="confirm_order", awaiting_confirmation=False, draft_updates={})

    monkeypatch.setattr(agent_mod, "analyze_with_gemini", fake_gemini_multi)

    headers = {"X-WhatsApp-Bridge-Secret": settings.WHATSAPP_BRIDGE_SECRET}
    phone_jid = "56955443322@s.whatsapp.net"
    inv_polera = None
    inv_tazon = None
    order_id = None

    try:
        # Crear 2 insumos/prendas reales en inventario Bravo
        inv_polera = InventoryItem(
            name="Polera Negra M Test WA",
            category="mercancia",
            stock=10,
            min_stock=2,
            cost_price=4000,
            sale_price=12000,
            system="bravo",
        )
        inv_tazon = InventoryItem(
            name="Tazón Blanco Sublimación Test WA",
            category="insumo",
            stock=5,
            min_stock=1,
            cost_price=1200,
            sale_price=4500,
            system="bravo",
        )
        db_session.add_all([inv_polera, inv_tazon])
        await db_session.commit()

        # 1. Cliente agenda 2 objetos distintos en una sola orden vía WhatsApp
        r1 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "Quiero 3 poleras negras M y 2 tazones blancos para el 30/12", "contact_name": "Diego"},
        )
        assert r1.status_code == 200
        assert r1.json()["stage"] == "ai_confirm"

        r2 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "Sí, confirmo"},
        )
        assert r2.status_code == 200
        order_id = r2.json()["order_id"]
        assert order_id is not None

        # Verificar que se guardaron 2 BravoOrderLine y que aparecen en GET /bravo/orders?status=pendiente
        lines = (
            await db_session.execute(select(BravoOrderLine).where(BravoOrderLine.repair_id == order_id))
        ).scalars().all()
        assert len(lines) == 2

        pending_list = await client.get("/bravo/orders", params={"status": "pendiente", "limit": 100})
        assert pending_list.status_code == 200
        pending_card = next(o for o in pending_list.json() if o["id"] == order_id)
        assert len(pending_card["items"]) == 2

        # 2. Intentar aprobar descontando más stock del disponible -> 400 y rollback limpio
        bad_approve = await client.post(
            f"/bravo/orders/{order_id}/approve",
            json={
                "repair_cost": 45000,
                "used_items": [{"item_id": inv_tazon.id, "quantity": 99}],
                "send_whatsapp": True,
            },
        )
        assert bad_approve.status_code == 400
        assert len(sent_wa) == 0

        # 3. Aprobar descontando 3 poleras + 2 tazones -> stock baja atómicamente y envía WhatsApp con ambos objetos
        ok_approve = await client.post(
            f"/bravo/orders/{order_id}/approve",
            json={
                "repair_cost": 45000,
                "used_items": [
                    {"item_id": inv_polera.id, "quantity": 3},
                    {"item_id": inv_tazon.id, "quantity": 2},
                ],
                "send_whatsapp": True,
            },
        )
        assert ok_approve.status_code == 200
        body = ok_approve.json()
        assert body["whatsapp_sent"] is True
        assert len(body["order"]["materials"]) == 2
        assert "Polera Negra" in sent_wa[0][1]
        assert "Tazón Blanco 11oz" in sent_wa[0][1]
        assert "$45.000" in sent_wa[0][1]

        await db_session.refresh(inv_polera)
        await db_session.refresh(inv_tazon)
        assert inv_polera.stock == 7
        assert inv_tazon.stock == 3

    finally:
        app.dependency_overrides.pop(get_current_user, None)
        if order_id is not None:
            for ri in (await db_session.execute(select(RepairInventory).where(RepairInventory.repair_id == order_id))).scalars().all():
                await db_session.delete(ri)
            rep = (await db_session.execute(select(Repair).where(Repair.id == order_id))).scalar_one_or_none()
            if rep:
                await db_session.delete(rep)
        for s in (await db_session.execute(select(WhatsAppSession).where(WhatsAppSession.phone == "+56955443322"))).scalars().all():
            await db_session.delete(s)
        for c in (await db_session.execute(select(Client).where(Client.phone == "+56955443322", Client.system == "bravo"))).scalars().all():
            await db_session.delete(c)
        for inv in (inv_polera, inv_tazon):
            if inv is not None and inv.id is not None:
                refreshed = (await db_session.execute(select(InventoryItem).where(InventoryItem.id == inv.id))).scalar_one_or_none()
                if refreshed:
                    await db_session.delete(refreshed)
        await db_session.commit()



@pytest.mark.asyncio
async def test_bravo_approve_order_sends_cost_and_excludes_pending_from_active(client, db_session, monkeypatch):
    from app.core.dependencies import get_current_user
    from app.main import app
    from app.models.user import User
    import app.routers.bravo as bravo_router_mod

    # Usuario staff Bravo autenticado para probar aprobación
    staff_user = (await db_session.execute(select(User).limit(1))).scalar_one_or_none()
    if staff_user is None:
        pytest.skip("No hay usuarios seed en la BD local para probar aprobación.")

    app.dependency_overrides[get_current_user] = lambda: staff_user

    sent_messages = []

    async def fake_send_wa(phone, message):
        sent_messages.append((phone, message))
        return True, None

    monkeypatch.setattr(bravo_router_mod, "send_whatsapp_via_bridge", fake_send_wa)

    test_phone = "+56966554433"
    created_client = None
    created_order = None
    try:
        created_client = Client(name="Fernanda Test", phone=test_phone, system="bravo")
        db_session.add(created_client)
        await db_session.flush()

        created_order = Repair(
            order_number="BRV-99981",
            client_id=created_client.id,
            device_type="Polerón Hoodie",
            brand="Negro talla L",
            model="3 unid. · WhatsApp",
            reported_issue="[Agendado vía WhatsApp] 3 polerones negros",
            status="pendiente",
            system="bravo",
        )
        db_session.add(created_order)
        await db_session.commit()

        # 1. Mientras está pendiente, NO aparece en active_only + exclude_pending
        active_res = await client.get("/bravo/orders", params={"active_only": True, "exclude_pending": True, "limit": 100})
        assert active_res.status_code == 200
        assert all(item["id"] != created_order.id for item in active_res.json())

        # Sí aparece filtrando status=pendiente (Bandeja Por Aprobar)
        pending_res = await client.get("/bravo/orders", params={"status": "pendiente", "limit": 100})
        assert pending_res.status_code == 200
        assert any(item["id"] == created_order.id for item in pending_res.json())

        # 2. Aprobar con valor total $60.000 -> pasa a presupuesto_enviado y envía WhatsApp
        approve_res = await client.post(
            f"/bravo/orders/{created_order.id}/approve",
            json={
                "repair_cost": 60000,
                "estimated_delivery": "2026-12-29",
                "note": "Transferir a Cuenta RUT 12345678",
                "send_whatsapp": True,
            },
        )
        assert approve_res.status_code == 200
        body = approve_res.json()
        assert body["whatsapp_sent"] is True
        assert body["order"]["status"] == "presupuesto_enviado"
        assert float(body["order"]["repair_cost"]) == 60000.0
        assert len(sent_messages) == 1
        assert "$60.000" in sent_messages[0][1]
        assert "$30.000" in sent_messages[0][1]
        assert "Cuenta RUT 12345678" in sent_messages[0][1]

        # 3. Ahora SÍ aparece en el Kanban activo del taller
        active_after = await client.get("/bravo/orders", params={"active_only": True, "exclude_pending": True, "limit": 100})
        assert active_after.status_code == 200
        assert any(item["id"] == created_order.id for item in active_after.json())

    finally:
        app.dependency_overrides.pop(get_current_user, None)
        if created_order is not None:
            o = (await db_session.execute(select(Repair).where(Repair.id == created_order.id))).scalar_one_or_none()
            if o:
                await db_session.delete(o)
        if created_client is not None:
            c = (await db_session.execute(select(Client).where(Client.id == created_client.id))).scalar_one_or_none()
            if c:
                await db_session.delete(c)
        await db_session.commit()



@pytest.mark.asyncio
async def test_gemini_ai_voice_note_scheduling_and_fallback(client, db_session, monkeypatch):
    from app.db.database import Base
    import app.services.bravo_whatsapp_agent as agent_mod

    conn = await db_session.connection()
    await conn.run_sync(lambda sync_conn: Base.metadata.create_all(sync_conn, tables=[WhatsAppSession.__table__]))

    headers = {"X-WhatsApp-Bridge-Secret": settings.WHATSAPP_BRIDGE_SECRET}
    phone_jid = "56977665544@s.whatsapp.net"

    # Simular Gemini activo y respuestas estructuradas de 2 turnos (audio -> resumen -> confirmación)
    monkeypatch.setattr(agent_mod, "is_gemini_configured", lambda: True)
    captured_calls = []

    async def fake_analyze_with_gemini(**kwargs):
        captured_calls.append(kwargs)
        # Turno 1: cliente manda nota de voz pidiendo 10 tazones para el 30/12/2026
        if len(captured_calls) == 1:
            return GeminiDecision(
                reply=(
                    "¡Te escuché perfecto! Anoté 10 tazones blancos sublimados con el logo de tu empresa "
                    "para el 30/12/2026. ¿Confirmas que lo agendemos?"
                ),
                action="chat",
                awaiting_confirmation=True,
                transcript="Hola necesito 10 tazones blancos con el logo de mi empresa para el 30 de diciembre",
                draft_updates={
                    "product": "Tazón Blanco 11oz",
                    "details": "Logo empresa full color",
                    "quantity": 10,
                    "estimated_delivery_text": "30/12/2026",
                    "print_technique": "sublimacion",
                },
            )
        # Turno 2: cliente confirma -> agenda la orden real
        if len(captured_calls) == 2:
            return GeminiDecision(
                reply="¡Listo, agendado!",
                action="confirm_order",
                awaiting_confirmation=False,
                draft_updates={},
            )
        # Turno 3: simular caída temporal de Gemini -> debe hacer fallback limpio al flujo guiado
        return None

    monkeypatch.setattr(agent_mod, "analyze_with_gemini", fake_analyze_with_gemini)

    try:
        # 1. Cliente envía nota de voz sin texto
        r1 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={
                "phone": phone_jid,
                "text": "",
                "contact_name": "Matías",
                "audio_base64": TINY_OGG_B64,
                "audio_mimetype": "audio/ogg; codecs=opus",
            },
        )
        assert r1.status_code == 200
        assert r1.json()["stage"] == "ai_confirm"
        assert "10 tazones" in r1.json()["reply"]
        assert captured_calls[0]["audio_base64"] == TINY_OGG_B64
        assert captured_calls[0]["audio_mimetype"] == "audio/ogg"

        # 2. Cliente confirma en lenguaje natural -> crea orden real BRV-XXXXX en Bravo
        r2 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "Sí dale, agéndalo"},
        )
        assert r2.status_code == 200
        body2 = r2.json()
        assert body2["order_number"] is not None
        assert body2["order_number"].startswith("BRV-")
        assert body2["stage"] == "menu"

        order = (
            await db_session.execute(select(Repair).where(Repair.id == body2["order_id"]))
        ).scalar_one()
        assert order.system == "bravo"
        assert order.print_technique == "sublimacion"
        assert order.estimated_delivery == date(2026, 12, 30)

        # 3. Si Gemini falla (retorna None), cae automáticamente al flujo guiado sin error 500
        r3 = await client.post(
            "/whatsapp/bridge/incoming",
            headers=headers,
            json={"phone": phone_jid, "text": "hola"},
        )
        assert r3.status_code == 200
        assert "Personalizaciones BRAVO" in r3.json()["reply"]

    finally:
        sessions = (
            await db_session.execute(
                select(WhatsAppSession).where(WhatsAppSession.phone == "+56977665544")
            )
        ).scalars().all()
        for s in sessions:
            await db_session.delete(s)

        clients = (
            await db_session.execute(
                select(Client).where(Client.phone == "+56977665544", Client.system == "bravo")
            )
        ).scalars().all()
        for c in clients:
            repairs = (
                await db_session.execute(select(Repair).where(Repair.client_id == c.id))
            ).scalars().all()
            for rep in repairs:
                await db_session.delete(rep)
            await db_session.delete(c)
        await db_session.commit()

