from datetime import datetime
from sqlalchemy import DateTime, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base
from app.models.base import TimestampMixin


class WhatsAppSession(TimestampMixin, Base):
    """
    Mantiene el estado conversacional de cada cliente en WhatsApp por tienda.
    Permite retomar un pedido paso a paso aunque se reinicie el servidor y pausar
    al bot cuando una persona toma la conversación desde el celular.
    """
    __tablename__ = "whatsapp_sessions"
    __table_args__ = (
        UniqueConstraint("phone", "system", name="uq_whatsapp_session_phone_system"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    phone: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    system: Mapped[str] = mapped_column(String(20), nullable=False, default="bravo", server_default="bravo", index=True)
    contact_name: Mapped[str | None] = mapped_column(String(120), nullable=True)

    # Etapas: menu, order_product, order_details, order_quantity, order_date, order_design, order_confirm, human_handoff
    stage: Mapped[str] = mapped_column(String(30), nullable=False, default="menu", server_default="menu")
    draft_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    # Control de pausa cuando un operador responde desde el celular o el cliente pide un humano
    paused_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_order_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
