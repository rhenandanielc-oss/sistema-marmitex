"""Integração com o sistema de impressão (pedidos do iFood, 99Food e WhatsApp)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import AuthorMixin, Base, IdMixin, TimestampMixin, VersionMixin

CHANNELS = ("IFOOD", "99FOOD", "WHATSAPP")
CHANNELS_SQL = "('IFOOD','99FOOD','WHATSAPP')"
ORDER_STATUSES_SQL = "('PENDENTE','CONFIRMADO','DESCARTADO','CANCELADO')"


class SalesChannel(IdMixin, TimestampMixin, VersionMixin, AuthorMixin, Base):
    """Canal de venda (aplicativo) com o cliente que recebe as vendas e as taxas cobradas."""

    __tablename__ = "sales_channels"
    __table_args__ = (
        CheckConstraint(f"code IN {CHANNELS_SQL}", name="code"),
        CheckConstraint("commission_own_pct >= 0 AND commission_own_pct <= 100", name="commission_own_range"),
        CheckConstraint("commission_app_pct >= 0 AND commission_app_pct <= 100", name="commission_app_range"),
        CheckConstraint("payment_fee_pct >= 0 AND payment_fee_pct <= 100", name="payment_fee_range"),
        UniqueConstraint("code", name="uq_sales_channels_code"),
    )

    code: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    customer_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("customers.id", ondelete="RESTRICT"),
                                             nullable=False)
    # Comissão quando o restaurante entrega / quando o entregador do app entrega; taxa do pagamento pelo app.
    commission_own_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    commission_app_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    payment_fee_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)


class IntegrationKey(IdMixin, TimestampMixin, AuthorMixin, Base):
    """Chave do sistema de impressão (guardada só como hash SHA-256)."""

    __tablename__ = "integration_keys"

    label: Mapped[str] = mapped_column(String(60), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IntegrationOrder(IdMixin, TimestampMixin, Base):
    """Pedido recebido do sistema de impressão. Vira venda (e custo da taxa) quando confirmado."""

    __tablename__ = "integration_orders"
    __table_args__ = (
        CheckConstraint(f"source IN {CHANNELS_SQL}", name="source"),
        CheckConstraint(f"status IN {ORDER_STATUSES_SQL}", name="status"),
        CheckConstraint("delivered_by IS NULL OR delivered_by IN ('LOJA','APP')", name="delivered_by"),
        UniqueConstraint("source", "external_id", name="uq_integration_orders_source_external"),
        Index("ix_integration_orders_status", "status", "order_date"),
    )

    source: Mapped[str] = mapped_column(String(10), nullable=False)
    external_id: Mapped[str] = mapped_column(String(80), nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    reasons: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    delivered_by: Mapped[str | None] = mapped_column(String(4))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    fee_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    buyer_type: Mapped[str | None] = mapped_column(String(10))
    buyer_id: Mapped[int | None] = mapped_column(BigInteger)
    decided_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
