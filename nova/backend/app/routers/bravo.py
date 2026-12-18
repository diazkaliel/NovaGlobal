"""Contratos de Bravo. No altera las rutas ni el comportamiento de Nova."""
from datetime import datetime, timezone, date
from decimal import Decimal
from uuid import UUID

from fastapi.responses import JSONResponse

from fastapi import APIRouter, Depends, HTTPException, Query, Header
from pydantic import BaseModel, Field, EmailStr, model_validator, ConfigDict
from sqlalchemy import select, func, text, or_, and_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.dependencies import get_current_user, get_current_admin, check_system_access
from app.db.database import get_db
from app.models.client import Client
from app.models.bravo_order import BravoOrderLine
from app.models.inventory import InventoryItem, RepairInventory, ProductRecipe
from app.models.repair import Repair, RepairComment, RepairHistory
from app.models.user import User
from app.schemas.client import ClientCreate, ClientResponse, ClientUpdate
from app.schemas.inventory import (
    InventoryItemCreate, InventoryItemUpdate, InventoryItemResponse, RepairInventoryCreate
)
from app.schemas.repair import RepairHistoryResponse
from app.services.client_service import resolve_or_create_client_in_tx
from app.services.inventory_service import (
    create_item, get_items, update_item, delete_item, use_items_in_repair
)
from app.services.repair_service import VALID_STATUSES
from app.services.bravo_catalog import quote_catalog_items
from app.services.idempotency import begin_operation
from app.services.whatsapp_outbound import (
    build_whatsapp_fallback_url,
    send_whatsapp_via_bridge,
)

async def require_bravo_access(user: User = Depends(get_current_user)):
    check_system_access(user, "bravo")


router = APIRouter(prefix="/bravo", tags=["Bravo"], dependencies=[Depends(require_bravo_access)])


class BravoOrderItemInput(BaseModel):
    catalog_product_id: int = Field(gt=0)
    variant: str = Field(default="", max_length=120)
    quantity: int = Field(ge=1, le=999)


class BravoOrderLineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    catalog_product_id: int | None
    product_name: str
    variant: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class BravoQuoteRequest(BaseModel):
    items: list[BravoOrderItemInput] = Field(min_length=1, max_length=30)


class BravoQuoteLine(BaseModel):
    catalog_product_id: int
    product_name: str
    variant: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class BravoQuoteResult(BaseModel):
    expected_total: Decimal
    items: list[BravoQuoteLine]


class BravoOrderCreate(BaseModel):
    client_id: int | None = None
    new_client: ClientCreate | None = None
    # Legacy Bravo orders can still be entered without catalog lines.
    device_type: str | None = Field(default=None, min_length=1, max_length=50)
    brand: str | None = Field(default=None, min_length=1, max_length=50)
    model: str | None = Field(default=None, min_length=1, max_length=100)
    reported_issue: str | None = Field(default=None, min_length=1)
    items: list[BravoOrderItemInput] | None = Field(default=None, min_length=1, max_length=30)
    agreed_total: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    expected_total: Decimal | None = Field(default=None, ge=0)
    used_items: list[RepairInventoryCreate] = Field(default_factory=list)
    accessories: str | None = None
    design_reference: str | None = Field(default=None, max_length=500)
    estimated_delivery: date | None = None
    repair_cost: Decimal | None = Field(default=None, ge=0)
    deposit: Decimal | None = Field(default=None, ge=0)
    deposit_payment_method: str | None = None
    design_file_url: str | None = None
    mockup_file_url: str | None = None
    print_technique: str | None = None
    print_location: str | None = None
    print_dimensions: str | None = None

    @model_validator(mode="after")
    def verify_input(self):
        if (self.client_id is None) == (self.new_client is None):
            raise ValueError("Selecciona un cliente existente o registra uno nuevo")
        if self.items is not None:
            if self.repair_cost is not None:
                raise ValueError("El total del catálogo se calcula en el servidor")
            if self.agreed_total is None:
                raise ValueError("Ingresa el precio final acordado del pedido")
            if self.expected_total is None:
                raise ValueError("Debes confirmar el precio mostrado del catálogo")
            return self
        if self.agreed_total is not None:
            raise ValueError("Para pedidos libres indica el precio total del pedido")
        if not all([self.device_type, self.brand, self.model, self.reported_issue]):
            raise ValueError("Completa la descripción del pedido manual")
        if self.deposit is not None and self.repair_cost is not None and self.deposit > self.repair_cost:
            raise ValueError("El abono no puede superar el precio total")
        if self.deposit and self.repair_cost is None:
            raise ValueError("Indica el precio total si existe un abono")
        return self


class BravoOrderUpdate(BaseModel):
    device_type: str | None = None
    brand: str | None = None
    model: str | None = None
    reported_issue: str | None = None
    accessories: str | None = None
    design_reference: str | None = Field(default=None, max_length=500)
    estimated_delivery: date | None = None
    repair_cost: Decimal | None = Field(default=None, ge=0)
    deposit: Decimal | None = Field(default=None, ge=0)
    deposit_payment_method: str | None = None
    final_payment_method: str | None = None
    design_file_url: str | None = None
    mockup_file_url: str | None = None
    print_technique: str | None = None
    print_location: str | None = None
    print_dimensions: str | None = None
    client: ClientUpdate | None = None


class BravoStatusUpdate(BaseModel):
    new_status: str
    note: str | None = None
    payment_amount: Decimal | None = None
    payment_method: str | None = None
    notify_whatsapp: bool = False


class BravoOrderApproveRequest(BaseModel):
    repair_cost: Decimal = Field(..., gt=0, max_digits=10, decimal_places=2)
    deposit_suggested: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    estimated_delivery: date | None = None
    note: str | None = Field(default=None, max_length=600)
    used_items: list[RepairInventoryCreate] = Field(default_factory=list)
    send_whatsapp: bool = True


class BravoOrderRejectRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=400)
    send_whatsapp: bool = False


class BravoMaterialRead(BaseModel):
    id: int
    item_id: int
    name: str
    quantity: int


class BravoOrderList(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    order_number: str
    client_id: int
    client: ClientResponse | None = None
    device_type: str
    brand: str
    model: str
    reported_issue: str
    accessories: str | None = None
    design_reference: str | None = None
    estimated_delivery: date | None = None
    repair_cost: Decimal | None = None
    deposit: Decimal | None = None
    deposit_payment_method: str | None = None
    final_payment_method: str | None = None
    design_file_url: str | None = None
    mockup_file_url: str | None = None
    print_technique: str | None = None
    print_location: str | None = None
    print_dimensions: str | None = None
    is_split_child: bool = False
    parent_order_id: int | None = None
    status: str
    system: str
    created_at: datetime
    items: list[BravoOrderLineRead] = Field(default_factory=list)


class BravoOrderDetail(BravoOrderList):
    history: list[RepairHistoryResponse] = Field(default_factory=list)
    materials: list[BravoMaterialRead] = Field(default_factory=list)


class BravoOrderApproveResponse(BaseModel):
    order: BravoOrderDetail
    whatsapp_sent: bool
    whatsapp_error: str | None = None
    whatsapp_message: str
    whatsapp_fallback_url: str


class BravoOrderRejectResponse(BaseModel):
    order: BravoOrderDetail
    whatsapp_sent: bool
    whatsapp_error: str | None = None
    whatsapp_fallback_url: str


def format_clp(amount: Decimal | float | int | None) -> str:
    val = int(round(float(amount or 0)))
    return f"${val:,}".replace(",", ".")


async def scoped_order(db: AsyncSession, order_id: int, *, lock: bool = False) -> Repair:
    query = select(Repair).where(Repair.id == order_id, Repair.system == "bravo")
    if lock:
        query = query.with_for_update()
    order = (await db.execute(query)).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Orden Bravo no encontrada")
    return order


async def scoped_inventory(db: AsyncSession, item_id: int) -> InventoryItem:
    item = (await db.execute(
        select(InventoryItem).where(InventoryItem.id == item_id, InventoryItem.system == "bravo")
    )).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail="Producto Bravo no encontrado")
    return item


async def serialize_detail(db: AsyncSession, order_id: int) -> BravoOrderDetail:
    order = (await db.execute(
        select(Repair).options(
            selectinload(Repair.client),
            selectinload(Repair.history),
            selectinload(Repair.inventory_usage).selectinload(RepairInventory.item),
        ).where(Repair.id == order_id, Repair.system == "bravo")
    )).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Orden Bravo no encontrada")
    order_lines = (await db.execute(
        select(BravoOrderLine)
        .where(BravoOrderLine.repair_id == order_id)
        .order_by(BravoOrderLine.id)
    )).scalars().all()
    response = BravoOrderDetail.model_validate(order)
    return response.model_copy(update={
        "materials": [
            BravoMaterialRead(
                id=usage.id,
                item_id=usage.item_id,
                name=usage.item.name if usage.item else "Insumo retirado",
                quantity=usage.quantity,
            ) for usage in order.inventory_usage
        ],
        "items": [BravoOrderLineRead.model_validate(line) for line in order_lines],
    })


@router.post("/quote", response_model=BravoQuoteResult)
async def quote_order(
    payload: BravoQuoteRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # Un solo round trip permite recuperar precios cambiados sin perder el formulario.
    quoted_lines, expected_total = await quote_catalog_items(db, payload.items)
    return BravoQuoteResult(
        expected_total=expected_total,
        items=[
            BravoQuoteLine(
                catalog_product_id=line.catalog_product_id,
                product_name=line.product_name,
                variant=line.variant,
                quantity=line.quantity,
                unit_price=line.unit_price,
                line_total=line.line_total,
            )
            for line in quoted_lines
        ],
    )


@router.get("/orders", response_model=list[BravoOrderList])
async def list_orders(
    status: str | None = None,
    client_id: int | None = None,
    search: str | None = Query(default=None, max_length=120),
    active_only: bool = False,
    exclude_pending: bool = False,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = select(Repair).options(selectinload(Repair.client)).where(Repair.system == "bravo")
    if status:
        if status not in VALID_STATUSES:
            raise HTTPException(status_code=400, detail="Estado inválido")
        query = query.where(Repair.status == status)
    if client_id is not None:
        query = query.where(Repair.client_id == client_id)
    if active_only:
        excluded = ["entregado", "cancelado", "pendiente"] if exclude_pending else ["entregado", "cancelado"]
        query = query.where(Repair.status.not_in(excluded))
    elif exclude_pending:
        query = query.where(Repair.status != "pendiente")
    if search:
        term = f"%{search.strip()}%"
        query = query.join(Repair.client).where(or_(
            Repair.order_number.ilike(term), Repair.device_type.ilike(term),
            Repair.brand.ilike(term), Repair.model.ilike(term),
            Client.name.ilike(term), Client.phone.ilike(term)
        ))
    result = await db.execute(query.order_by(Repair.id.desc()).offset(skip).limit(limit))
    orders = result.scalars().all()
    if not orders:
        return []
    order_ids = [o.id for o in orders]
    lines_rows = (
        await db.execute(
            select(BravoOrderLine)
            .where(BravoOrderLine.repair_id.in_(order_ids))
            .order_by(BravoOrderLine.id)
        )
    ).scalars().all()
    lines_by_order: dict[int, list[BravoOrderLineRead]] = {}
    for line in lines_rows:
        lines_by_order.setdefault(line.repair_id, []).append(BravoOrderLineRead.model_validate(line))
    return [
        BravoOrderList.model_validate(o).model_copy(update={"items": lines_by_order.get(o.id, [])})
        for o in orders
    ]


@router.get("/orders/counts")
async def order_counts(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    counts = (await db.execute(
        select(Repair.status, func.count()).where(Repair.system == "bravo").group_by(Repair.status)
    )).all()
    overdue = await db.scalar(select(func.count()).select_from(Repair).where(
        Repair.system == "bravo", Repair.estimated_delivery < date.today(),
        Repair.status.not_in(["entregado", "cancelado", "pendiente"])
    ))
    return {"by_status": {state: quantity for state, quantity in counts},
            "total": sum(quantity for _, quantity in counts), "overdue": overdue or 0}


@router.get("/calendar", response_model=list[BravoOrderList])
async def calendar_orders(
    start: date,
    end: date,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if end < start or (end - start).days > 93:
        raise HTTPException(status_code=422, detail="Rango de calendario inválido")
    result = await db.execute(
        select(Repair)
        .options(selectinload(Repair.client))
        .where(
            Repair.system == "bravo",
            Repair.estimated_delivery >= start,
            Repair.estimated_delivery <= end,
            Repair.status.not_in(["entregado", "cancelado", "pendiente"]),
        )
        .order_by(Repair.estimated_delivery, Repair.id)
    )
    return result.scalars().all()


@router.get("/orders/{order_id}", response_model=BravoOrderDetail)
async def get_order(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await serialize_detail(db, order_id)


@router.post("/orders", response_model=BravoOrderDetail, status_code=201)
async def create_order(
    payload: BravoOrderCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    idempotency_key: UUID | None = Header(default=None),
):
    record = await begin_operation(
        db, user.id, idempotency_key, "bravo/orders", payload.model_dump(mode="json"),
    )
    if record is not None and record.response is not None:
        return JSONResponse(record.response, status_code=201)
    try:
        async with db.begin_nested():
            if payload.new_client is not None:
                client = await resolve_or_create_client_in_tx(db, payload.new_client, "bravo")
                client_id = client.id
            else:
                client_id = payload.client_id
                exists = await db.scalar(select(Client.id).where(Client.id == client_id))
                if exists is None:
                    raise HTTPException(status_code=404, detail="Cliente no encontrado")

            quoted_lines = []
            order_total = payload.repair_cost
            device_type = payload.device_type
            brand = payload.brand
            model = payload.model
            reported_issue = payload.reported_issue

            if payload.items is not None:
                quoted_lines, reference_total = await quote_catalog_items(db, payload.items)
                if reference_total != payload.expected_total:
                    raise HTTPException(
                        status_code=409,
                        detail="Los precios del catálogo cambiaron. Revisa el total antes de confirmar.",
                    )
                order_total = payload.agreed_total
                if payload.deposit is not None and payload.deposit > order_total:
                    raise HTTPException(status_code=422, detail="El abono no puede superar el total")
                first_product = quoted_lines[0]
                units_count = sum(line.quantity for line in quoted_lines)
                device_type = first_product.product_name[:50]
                brand = (first_product.variant or "Personalizado")[:50]
                model = f"{units_count} unidades · {len(quoted_lines)} productos"
                reported_issue = payload.reported_issue or "Personalización según detalle de productos"

            sequence_number = await db.scalar(text("SELECT nextval('bravo_order_number_seq')"))
            order = Repair(
                order_number=f"BRV-{sequence_number:05d}",
                client_id=client_id,
                device_type=device_type,
                brand=brand,
                model=model,
                reported_issue=reported_issue,
                accessories=payload.accessories,
                design_reference=payload.design_reference,
                estimated_delivery=payload.estimated_delivery,
                repair_cost=order_total,
                deposit=payload.deposit,
                deposit_payment_method=payload.deposit_payment_method,
                design_file_url=payload.design_file_url,
                mockup_file_url=payload.mockup_file_url,
                print_technique=payload.print_technique,
                print_location=payload.print_location,
                print_dimensions=payload.print_dimensions,
                status="recibido",
                system="bravo",
            )
            db.add(order)
            await db.flush()
            for line in quoted_lines:
                line.repair_id = order.id
                db.add(line)
            db.add(RepairHistory(
                repair_id=order.id,
                previous_status=None,
                new_status="recibido",
                note="Orden de personalización ingresada",
                changed_by_id=user.id,
                changed_at=datetime.now(timezone.utc).isoformat(),
            ))
            if payload.used_items:
                for used in payload.used_items:
                    await scoped_inventory(db, used.item_id)
                await use_items_in_repair(db, order.id, payload.used_items, commit=False)
            order_id = order.id
        response = await serialize_detail(db, order_id)
        if record is not None:
            record.response = response.model_dump(mode="json")
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Cliente duplicado o datos no válidos") from exc
    return response


@router.patch("/orders/{order_id}", response_model=BravoOrderDetail)
async def update_order(
    order_id: int,
    payload: BravoOrderUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        async with db.begin_nested():
            order = await scoped_order(db, order_id, lock=True)
            changes = payload.model_dump(exclude_unset=True, exclude={"client"})
            # Las líneas conservan el precio de catálogo aunque cambie el total acordado.
            has_catalog_lines = await db.scalar(
                select(BravoOrderLine.id).where(BravoOrderLine.repair_id == order_id).limit(1)
            )
            if has_catalog_lines and "repair_cost" in changes and changes["repair_cost"] is None:
                raise HTTPException(
                    status_code=422,
                    detail="Indica el precio final acordado del pedido",
                )
            for field, value in changes.items():
                setattr(order, field, value)
            if payload.client is not None:
                client = (await db.execute(
                    select(Client).where(Client.id == order.client_id).with_for_update()
                )).scalar_one()
                for field, value in payload.client.model_dump(exclude_unset=True).items():
                    setattr(client, field, value)
            if order.deposit is not None and order.repair_cost is not None and order.deposit > order.repair_cost:
                raise HTTPException(status_code=422, detail="El abono supera el precio total")
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Datos de cliente duplicados") from exc
    return await serialize_detail(db, order_id)


@router.patch("/orders/{order_id}/status", response_model=BravoOrderDetail)
async def set_status(
    order_id: int,
    payload: BravoStatusUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if payload.new_status == "cancelado":
        await get_current_admin(user)
    if payload.new_status not in VALID_STATUSES:
        raise HTTPException(status_code=422, detail="Estado inválido")
    async with db.begin_nested():
        order = await scoped_order(db, order_id, lock=True)
        if order.status == payload.new_status:
            if order.status == "cancelado":
                return await serialize_detail(db, order_id)
            raise HTTPException(status_code=409, detail="La orden ya tiene ese estado")
        if payload.payment_method:
            order.final_payment_method = payload.payment_method
        if payload.payment_amount is not None and payload.new_status == "entregado":
            current_deposit = Decimal(str(order.deposit or 0))
            order.deposit = current_deposit + payload.payment_amount
        db.add(RepairHistory(
            repair_id=order.id,
            previous_status=order.status,
            new_status=payload.new_status,
            note=payload.note,
            changed_by_id=user.id,
            changed_at=datetime.now(timezone.utc).isoformat(),
        ))
        order.status = payload.new_status
    await db.commit()
    detail = await serialize_detail(db, order_id)

    if payload.notify_whatsapp and payload.new_status == "listo" and detail.client and detail.client.phone:
        balance = max(Decimal("0"), Decimal(str(detail.repair_cost or 0)) - Decimal(str(detail.deposit or 0)))
        balance_line = f"\n• *Saldo pendiente:* {format_clp(balance)}" if balance > 0 else "\n• *Pago:* Saldado"
        ready_msg = (
            f"🎉 *¡Tu pedido {detail.order_number} ya está listo en BRAVO!*\n\n"
            f"• *Producto:* {detail.device_type} ({detail.model})"
            f"{balance_line}\n\n"
            "Puedes pasar a retirarlo en nuestro taller o coordinar el despacho respondiendo este mensaje."
        )
        await send_whatsapp_via_bridge(detail.client.phone, ready_msg)

    return detail


@router.post("/orders/{order_id}/approve", response_model=BravoOrderApproveResponse)
async def approve_order_and_send_cost(
    order_id: int,
    payload: BravoOrderApproveRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Aprueba una solicitud pendiente de Bravo, registra su precio final y fecha estimada,
    cambia el estado a 'presupuesto_enviado' y envía el detalle de costos al cliente vía WhatsApp.
    """
    deposit_suggested = (
        payload.deposit_suggested
        if payload.deposit_suggested is not None
        else Decimal(int(round(float(payload.repair_cost) * 0.5)))
    )
    if deposit_suggested > payload.repair_cost:
        raise HTTPException(status_code=422, detail="El abono sugerido no puede superar el valor total.")

    now_iso = datetime.now(timezone.utc).isoformat()
    async with db.begin_nested():
        order = await scoped_order(db, order_id, lock=True)
        if order.status in ("entregado", "cancelado"):
            raise HTTPException(
                status_code=409,
                detail="No se puede aprobar una orden ya entregada o cancelada.",
            )
        prev_status = order.status
        order.repair_cost = payload.repair_cost
        if payload.estimated_delivery is not None:
            order.estimated_delivery = payload.estimated_delivery
        order.status = "presupuesto_enviado"

        note_clean = (payload.note or "").strip()
        history_note = f"Orden aprobada por {user.name or user.email}. Total: {format_clp(payload.repair_cost)}."
        if note_clean:
            history_note = f"{history_note} Nota: {note_clean}"

        db.add(RepairHistory(
            repair_id=order.id,
            previous_status=prev_status,
            new_status="presupuesto_enviado",
            note=history_note,
            changed_by_id=user.id,
            changed_at=now_iso,
        ))
        db.add(RepairComment(
            repair_id=order.id,
            sender="admin",
            author_name=user.name or user.email,
            message=history_note,
            created_at=now_iso,
            is_read=True,
        ))
        if payload.used_items:
            for used in payload.used_items:
                await scoped_inventory(db, used.item_id)
            await use_items_in_repair(db, order.id, payload.used_items, commit=False)
    await db.commit()

    detail = await serialize_detail(db, order_id)
    delivery_str = (
        detail.estimated_delivery.strftime("%d/%m/%Y")
        if detail.estimated_delivery
        else "Por confirmar"
    )
    client_name = detail.client.name if detail.client else "cliente"
    extra_note_block = f"\n📝 *Detalle adicional:* {note_clean}\n" if note_clean else "\n"

    if len(detail.items) > 1:
        items_text = "\n".join(
            f"  • {it.product_name} × {it.quantity}" + (f" ({it.variant})" if it.variant else "")
            for it in detail.items
        )
        product_block = f"• *Objetos ({len(detail.items)}):*\n{items_text}"
    else:
        product_block = f"• *Producto:* {detail.device_type} ({detail.model})"

    wa_message = (
        f"✅ *¡Hola {client_name}! Tu pedido en Personalizaciones BRAVO fue aprobado.*\n\n"
        f"• *N° de Orden:* `{detail.order_number}`\n"
        f"{product_block}\n"
        f"• *Valor Total:* *{format_clp(payload.repair_cost)}*\n"
        f"• *Abono para iniciar producción (50%):* *{format_clp(deposit_suggested)}*\n"
        f"• *Entrega estimada:* {delivery_str}"
        f"{extra_note_block}\n"
        "Para comenzar la producción, envíanos el comprobante del abono por este mismo chat. "
        "¡Gracias por elegir BRAVO!"
    )

    phone = detail.client.phone if detail.client else None
    fallback_url = build_whatsapp_fallback_url(phone, wa_message)
    whatsapp_sent = False
    whatsapp_error = None
    if payload.send_whatsapp:
        whatsapp_sent, whatsapp_error = await send_whatsapp_via_bridge(phone, wa_message)

    return BravoOrderApproveResponse(
        order=detail,
        whatsapp_sent=whatsapp_sent,
        whatsapp_error=whatsapp_error,
        whatsapp_message=wa_message,
        whatsapp_fallback_url=fallback_url,
    )


@router.post("/orders/{order_id}/reject", response_model=BravoOrderRejectResponse)
async def reject_pending_order(
    order_id: int,
    payload: BravoOrderRejectRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Rechaza una solicitud pendiente de aprobación pasándola a 'cancelado'
    y opcionalmente avisa al cliente por WhatsApp.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    reason_clean = (payload.reason or "").strip() or "Solicitud rechazada en revisión de taller"

    async with db.begin_nested():
        order = await scoped_order(db, order_id, lock=True)
        if order.status != "pendiente":
            await get_current_admin(user)
        prev_status = order.status
        order.status = "cancelado"
        db.add(RepairHistory(
            repair_id=order.id,
            previous_status=prev_status,
            new_status="cancelado",
            note=f"Solicitud rechazada por {user.name or user.email}: {reason_clean}",
            changed_by_id=user.id,
            changed_at=now_iso,
        ))
    await db.commit()

    detail = await serialize_detail(db, order_id)
    client_name = detail.client.name if detail.client else "cliente"
    wa_message = (
        f"Hola {client_name}, revisamos tu solicitud `{detail.order_number}` en *Personalizaciones BRAVO* "
        f"y lamentablemente no podremos tomarla en este momento.\n"
        f"Motivo: {reason_clean}.\n"
        "Si quieres consultar otra alternativa, escríbenos por aquí."
    )
    phone = detail.client.phone if detail.client else None
    fallback_url = build_whatsapp_fallback_url(phone, wa_message)
    whatsapp_sent = False
    whatsapp_error = None
    if payload.send_whatsapp:
        whatsapp_sent, whatsapp_error = await send_whatsapp_via_bridge(phone, wa_message)

    return BravoOrderRejectResponse(
        order=detail,
        whatsapp_sent=whatsapp_sent,
        whatsapp_error=whatsapp_error,
        whatsapp_fallback_url=fallback_url,
    )


@router.delete("/orders/{order_id}", status_code=204)
async def remove_order(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_admin),
):
    await set_status(
        order_id,
        BravoStatusUpdate(new_status="cancelado", note="Orden cancelada"),
        db,
        user,
    )


@router.get("/catalog", response_model=list[InventoryItemResponse])
async def search_catalog(
    search: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = select(InventoryItem).options(
        selectinload(InventoryItem.recipe_items).selectinload(ProductRecipe.insumo)
    ).where(
        InventoryItem.system == "bravo",
        InventoryItem.archived_at.is_(None),
    )
    if category and category != "all":
        query = query.where(InventoryItem.category == category)
    elif category is None:
        query = query.where(InventoryItem.category == "mercancia")
    if search and search.strip():
        query = query.where(InventoryItem.name.ilike(f"%{search.strip()}%"))
    products = (await db.execute(
        query.order_by(InventoryItem.name, InventoryItem.id).offset(skip).limit(limit)
    )).scalars().all()
    for product in products:
        product.is_low_stock = product.stock <= product.min_stock
    return products


@router.get("/inventory", response_model=list[InventoryItemResponse])
async def list_inventory(
    archived: bool = False,
    category: str | None = None,
    low_stock: bool = False,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    inventory = await get_items(db, category, low_stock, "bravo", skip, limit, archived=archived)
    for product in inventory:
        product.is_low_stock = product.stock <= product.min_stock
    return inventory


@router.get("/inventory/counts")
async def inventory_counts(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    count = await db.scalar(
        select(func.count()).select_from(InventoryItem).where(
            InventoryItem.system == "bravo", InventoryItem.archived_at.is_(None),
        )
    )
    return {"total": count or 0}


@router.post("/inventory", response_model=InventoryItemResponse, status_code=201)
async def add_inventory(
    payload: InventoryItemCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if payload.stock < 0 or payload.min_stock < 0 or payload.cost_price < 0 or payload.sale_price < 0:
        raise HTTPException(status_code=422, detail="Stock y precios no pueden ser negativos")
    product = await create_item(db, payload.model_copy(update={"system": "bravo"}))
    product.is_low_stock = product.stock <= product.min_stock
    return product


@router.patch("/inventory/{item_id}", response_model=InventoryItemResponse)
async def change_inventory(
    item_id: int,
    payload: InventoryItemUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await scoped_inventory(db, item_id)
    product = await update_item(db, item_id, payload.model_copy(update={"system": "bravo"}))
    product.is_low_stock = product.stock <= product.min_stock
    return product


@router.delete("/inventory/{item_id}", status_code=204)
async def remove_inventory(
    item_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_admin),
):
    await scoped_inventory(db, item_id)
    await delete_item(db, item_id)


@router.post("/orders/{order_id}/materials", response_model=list[BravoMaterialRead], status_code=201)
async def add_materials(
    order_id: int,
    materials: list[RepairInventoryCreate],
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    idempotency_key: UUID | None = Header(default=None),
):
    record = await begin_operation(
        db, user.id, idempotency_key, f"bravo/orders/{order_id}/materials",
        [material.model_dump(mode="json") for material in materials],
    )
    if record is not None and record.response is not None:
        return JSONResponse(record.response, status_code=201)
    order = await scoped_order(db, order_id, lock=True)
    if order.status == "cancelado":
        raise HTTPException(status_code=409, detail="Reabre la orden para registrar nuevos consumos.")
    for material in materials:
        item = await scoped_inventory(db, material.item_id)
        if item.category != "insumo":
            raise HTTPException(status_code=400, detail="Solo se pueden consumir insumos en esta operación")
    await use_items_in_repair(db, order_id, materials, commit=False)
    response = (await serialize_detail(db, order_id)).materials
    if record is not None:
        record.response = [material.model_dump(mode="json") for material in response]
    await db.commit()
    return response
