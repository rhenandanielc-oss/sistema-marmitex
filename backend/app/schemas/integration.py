"""Schemas da integração com o sistema de impressão (INTEGRACAO.md)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import Field

from app.models.enums import BuyerType, ProductKind
from app.schemas.common import InputModel, MoneyOut, OptionalMoneyOut, OutputModel

Source = Literal["IFOOD", "99FOOD", "WHATSAPP"]
DeliveredBy = Literal["LOJA", "APP"]


class IncomingItem(InputModel):
    kind: ProductKind | None = None  # MARMITA (almoço/janta), CAFE_MANHA, CAFE_TARDE, BEBIDA, OUTRO
    product_id: int | None = Field(None, ge=1)
    name: str | None = Field(None, max_length=120)  # nome como aparece no app (só informativo)
    quantity: int = Field(ge=1, le=10000)
    unit_price: Decimal | None = Field(None, ge=0, le=Decimal("9999.99"), max_digits=12, decimal_places=2)


class IncomingOrder(InputModel):
    source: Source
    external_id: str = Field(min_length=1, max_length=80)
    status: Literal["CONFIRMADO", "PENDENTE", "CANCELADO"] = "CONFIRMADO"
    reasons: list[str] = Field(default_factory=list, max_length=20)
    order_date: date | None = None
    customer_name: str | None = Field(None, max_length=120)
    customer_phone: str | None = Field(None, max_length=30)
    sender: str | None = Field(None, max_length=120)  # WhatsApp: nome/número de quem mandou
    company_hint: str | None = Field(None, max_length=120)  # WhatsApp: empresa que o Haiku identificou
    is_company: bool = False  # WhatsApp: o Haiku acha que é pedido de empreiteira
    delivered_by: DeliveredBy | None = None
    paid_online: bool = False
    paid: bool = False
    delivery: bool = True
    app_delivery_fee: Decimal = Field(Decimal("0"), ge=0, le=Decimal("9999.99"), max_digits=12, decimal_places=2)
    # Taxa de entrega paga pelo cliente (vira receita no item "Taxa de entrega" quando a entrega é nossa)
    customer_delivery_fee: Decimal = Field(Decimal("0"), ge=0, le=Decimal("9999.99"), max_digits=12,
                                           decimal_places=2)
    payment_method: Literal["PIX", "DINHEIRO", "CARTAO", "APP"] | None = None
    # Total pago pelo cliente: com ele o B2B descobre o cupom (itens + entrega − total − parte do app)
    order_total: Decimal | None = Field(None, ge=0, le=Decimal("99999.99"), max_digits=12, decimal_places=2)
    app_funded_discount: Decimal = Field(Decimal("0"), ge=0, le=Decimal("99999.99"), max_digits=12,
                                         decimal_places=2)
    items: list[IncomingItem] = Field(default_factory=list, max_length=100)
    notes: str | None = Field(None, max_length=500)
    raw_text: str | None = Field(None, max_length=10000)


class IncomingResult(OutputModel):
    id: int
    status: str
    result: Literal["lancado", "pendente", "duplicado", "cancelado", "sem_alteracao"]
    reasons: list[str]


class OrderRead(OutputModel):
    id: int
    source: str
    external_id: str
    order_date: date
    status: str
    reasons: list[str]
    delivered_by: str | None
    total: MoneyOut
    fee_amount: MoneyOut
    discount_amount: MoneyOut
    buyer_type: str | None
    buyer_id: int | None
    buyer_name: str | None = None
    payload: dict[str, Any]
    created_at: datetime
    decided_at: datetime | None


class OrdersPage(OutputModel):
    items: list[OrderRead]
    total: int
    page: int
    page_size: int
    pages: int
    pending: int


class ConfirmIn(InputModel):
    buyer_type: BuyerType | None = None
    buyer_id: int | None = Field(None, ge=1)
    delivered_by: DeliveredBy | None = None
    paid_online: bool | None = None
    items: list[IncomingItem] | None = Field(None, max_length=100)


class ChannelRead(OutputModel):
    code: str
    name: str
    customer_id: int
    commission_own_pct: MoneyOut
    commission_app_pct: MoneyOut
    payment_fee_pct: MoneyOut
    version: int


class ChannelUpdate(InputModel):
    commission_own_pct: Decimal | None = Field(None, ge=0, le=100, max_digits=5, decimal_places=2)
    commission_app_pct: Decimal | None = Field(None, ge=0, le=100, max_digits=5, decimal_places=2)
    payment_fee_pct: Decimal | None = Field(None, ge=0, le=100, max_digits=5, decimal_places=2)
    version: int = Field(ge=1)


class KeyCreate(InputModel):
    label: str = Field(min_length=2, max_length=60)


class KeyRead(OutputModel):
    id: int
    label: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class KeyCreated(KeyRead):
    key: str  # mostrada uma única vez


class ImportItem(OutputModel):
    line: int
    order_id: str
    date: date | None
    action: Literal["lancar", "pendente", "cancelar", "ja_importado", "ignorar_cancelado", "erro"]
    result: str | None
    gross: MoneyOut
    fee: MoneyOut
    discount: MoneyOut
    store_net: OptionalMoneyOut
    delivered_by: str | None
    quantity: int
    reasons: list[str]
    error: str | None


class ImportResult(OutputModel):
    confirmed: bool
    summary: dict[str, int]
    items: list[ImportItem]
