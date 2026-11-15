"""Schemas de itens, preço combinado, contatos do WhatsApp e Pedidos do Dia."""

from datetime import date, datetime
from decimal import Decimal

from pydantic import Field

from app.models.enums import BuyerType, PaymentStatus, ProductKind
from app.schemas.common import InputModel, MoneyOut, OptionalMoneyOut, OutputModel
from app.schemas.entries import BuyerRef
from app.services.financial_engine import MAX_UNIT_PRICE

# ---------- Itens ----------

class ProductCreate(InputModel):
    name: str = Field(min_length=2, max_length=60)
    kind: ProductKind
    default_price: Decimal = Field(ge=0, le=MAX_UNIT_PRICE, max_digits=12, decimal_places=2)
    sort_order: int = Field(100, ge=0, le=10000)


class ProductUpdate(InputModel):
    name: str | None = Field(None, min_length=2, max_length=60)
    kind: ProductKind | None = None
    default_price: Decimal | None = Field(None, ge=0, le=MAX_UNIT_PRICE, max_digits=12, decimal_places=2)
    sort_order: int | None = Field(None, ge=0, le=10000)
    version: int = Field(ge=1)


class ProductRead(OutputModel):
    id: int
    name: str
    kind: str
    default_price: MoneyOut
    sort_order: int
    is_active: bool
    version: int
    created_at: datetime


# ---------- Preço combinado ----------

class BuyerPriceItem(InputModel):
    product_id: int = Field(ge=1)
    unit_price: Decimal | None = Field(None, ge=0, le=MAX_UNIT_PRICE, max_digits=12, decimal_places=2)  # None = padrão


class BuyerPricesIn(InputModel):
    buyer_type: BuyerType
    buyer_id: int = Field(ge=1)
    prices: list[BuyerPriceItem] = Field(max_length=200)


class BuyerPriceRead(OutputModel):
    product: ProductRead
    default_price: MoneyOut
    custom_price: OptionalMoneyOut
    effective_price: MoneyOut


# ---------- Contatos do WhatsApp ----------

class ContactCreate(InputModel):
    label: str = Field(min_length=2, max_length=120)
    buyer_type: BuyerType
    buyer_id: int = Field(ge=1)


class ContactRead(OutputModel):
    id: int
    label: str
    buyer_type: str
    buyer_id: int


# ---------- Pedidos do Dia ----------

class DayBuyer(OutputModel):
    type: str
    id: int
    name: str
    location: str | None
    is_active: bool


class DayRow(OutputModel):
    buyer: DayBuyer
    default_payment_status: str
    payment_status: str | None  # PAGO, PENDENTE, MISTO ou None (sem pedido)
    prices: dict[int, MoneyOut]
    quantities: dict[int, int]
    total: MoneyOut
    pending: MoneyOut


class DayTotals(OutputModel):
    quantities: dict[int, int]
    revenue: MoneyOut
    pending: MoneyOut


class PreviousRow(OutputModel):
    buyer_type: str
    buyer_id: int
    quantities: dict[int, int]


class PreviousDay(OutputModel):
    date: date
    rows: list[PreviousRow]


class DayOut(OutputModel):
    date: date
    products: list[ProductRead]
    rows: list[DayRow]
    totals: DayTotals
    previous: PreviousDay | None


class DayRowIn(InputModel):
    buyer_type: BuyerType
    buyer_id: int = Field(ge=1)
    quantities: dict[int, int] = Field(max_length=50)
    prices: dict[int, Decimal] = Field(default_factory=dict, max_length=50)
    payment_status: PaymentStatus | None = None
    notes: str | None = Field(None, max_length=500)


class DayIn(InputModel):
    date: date
    rows: list[DayRowIn] = Field(max_length=500)


class ParseIn(InputModel):
    date: date
    text: str = Field(min_length=1, max_length=200_000)


class ParsedMessage(OutputModel):
    time: str | None
    text: str


class ParsedEntry(OutputModel):
    sender: str | None
    phone: str | None
    buyer: BuyerRef | None
    quantities: dict[int, int]
    notes: list[str]
    messages: list[ParsedMessage]
    reasons: list[str]
    status: str


class IgnoredMessage(OutputModel):
    sender: str | None
    date: date | None
    time: str | None
    text: str
    reason: str


class ParseOut(OutputModel):
    date: date
    entries: list[ParsedEntry]
    ignored: list[IgnoredMessage]
