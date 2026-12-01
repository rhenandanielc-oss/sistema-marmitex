"""Rotas de itens, preço combinado, contatos do WhatsApp e Pedidos do Dia."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.core import clock
from app.core.errors import ValidationFailed
from app.core.permissions import AdminUser, DbSession
from app.models.enums import BuyerType
from app.schemas.common import Page, SortOrder, VersionIn
from app.schemas.orders import (
    BuyerPriceRead,
    BuyerPricesIn,
    ContactCreate,
    ContactRead,
    DayIn,
    DayOut,
    ParseIn,
    ParseOut,
    ProductCreate,
    ProductRead,
    ProductUpdate,
)
from app.services import catalog_service as catalog
from app.services import contacts_service as contacts
from app.services import orders_service as orders

products = APIRouter(prefix="/products", tags=["Itens"])
prices = APIRouter(prefix="/buyer-prices", tags=["Preço combinado"])
whatsapp = APIRouter(prefix="/whatsapp-contacts", tags=["Contatos do WhatsApp"])
day_orders = APIRouter(prefix="/orders", tags=["Pedidos do Dia"])


# ---------- Itens ----------

@products.get("", response_model=Page[ProductRead], summary="Lista itens vendidos")
def list_products(admin: AdminUser, db: DbSession, q: str | None = None, active: bool | None = None,
                  sort: str | None = None, order: SortOrder = "asc", page: Annotated[int, Query(ge=1)] = 1,
                  page_size: Annotated[int, Query(ge=1, le=100)] = 50) -> Page[ProductRead]:
    items, total = catalog.list_products(db, q=q, active=active, sort=sort, order=order, page=page,
                                         page_size=page_size)
    return Page.build([ProductRead.model_validate(i) for i in items], total, page, page_size)


@products.post("", response_model=ProductRead, status_code=201, summary="Cria item")
def create_product(data: ProductCreate, admin: AdminUser, db: DbSession) -> ProductRead:
    return ProductRead.model_validate(catalog.create_product(db, data, admin))


@products.patch("/{product_id}", response_model=ProductRead, summary="Edita item")
def update_product(product_id: int, data: ProductUpdate, admin: AdminUser, db: DbSession) -> ProductRead:
    return ProductRead.model_validate(catalog.update_product(db, product_id, data, admin))


@products.post("/{product_id}/activate", response_model=ProductRead, summary="Ativa item")
def activate_product(product_id: int, data: VersionIn, admin: AdminUser, db: DbSession) -> ProductRead:
    return ProductRead.model_validate(catalog.set_product_active(db, product_id, True, data.version, admin))


@products.post("/{product_id}/deactivate", response_model=ProductRead, summary="Desativa item")
def deactivate_product(product_id: int, data: VersionIn, admin: AdminUser, db: DbSession) -> ProductRead:
    return ProductRead.model_validate(catalog.set_product_active(db, product_id, False, data.version, admin))


# ---------- Preço combinado ----------

@prices.get("", response_model=list[BuyerPriceRead], summary="Preços de um comprador (combinado e padrão)")
def list_prices(admin: AdminUser, db: DbSession, buyer_type: BuyerType,
                buyer_id: Annotated[int, Query(ge=1)]) -> list[BuyerPriceRead]:
    return [BuyerPriceRead(product=ProductRead.model_validate(r["product"]), default_price=r["default_price"],
                           custom_price=r["custom_price"], effective_price=r["effective_price"])
            for r in catalog.list_buyer_prices(db, buyer_type, buyer_id)]


@prices.put("", response_model=list[BuyerPriceRead], summary="Define o preço combinado (vazio = padrão)")
def set_prices(data: BuyerPricesIn, admin: AdminUser, db: DbSession) -> list[BuyerPriceRead]:
    catalog.set_buyer_prices(db, data.buyer_type, data.buyer_id, data.prices, admin)
    return list_prices(admin, db, data.buyer_type, data.buyer_id)


# ---------- Contatos do WhatsApp ----------

@whatsapp.get("", response_model=list[ContactRead], summary="Contatos do WhatsApp (de um comprador ou todos)")
def list_contacts(admin: AdminUser, db: DbSession, buyer_type: BuyerType | None = None,
                  buyer_id: int | None = None) -> list[ContactRead]:
    return [ContactRead(**contacts.contact_out(c)) for c in contacts.list_contacts(db, buyer_type, buyer_id)]


@whatsapp.post("", response_model=ContactRead, status_code=201, summary="Liga um contato a um comprador")
def create_contact(data: ContactCreate, admin: AdminUser, db: DbSession) -> ContactRead:
    return ContactRead(**contacts.contact_out(contacts.create_contact(db, data.label, data.buyer_type,
                                                                      data.buyer_id, admin)))


@whatsapp.delete("/{contact_id}", status_code=204, summary="Remove o vínculo do contato")
def delete_contact(contact_id: int, admin: AdminUser, db: DbSession) -> Response:
    contacts.delete_contact(db, contact_id, admin)
    return Response(status_code=204)


# ---------- Pedidos do Dia ----------

@day_orders.get("/day", response_model=DayOut, summary="Folha de pedidos do dia (padrão: hoje)")
def get_day(admin: AdminUser, db: DbSession, day: Annotated[date | None, Query(alias="date")] = None) -> DayOut:
    target = day or clock.today()
    if target > clock.today():
        raise ValidationFailed("A data não pode ser futura.", field="date")
    return DayOut.model_validate(orders.get_day(db, target))


@day_orders.put("/day", response_model=DayOut, summary="Salva as quantidades do dia (grava só as diferenças)")
def save_day(data: DayIn, admin: AdminUser, db: DbSession) -> DayOut:
    rows = [orders.RowInput(buyer_type=r.buyer_type.value, buyer_id=r.buyer_id, quantities=r.quantities,
                            prices=r.prices, payment_status=r.payment_status.value if r.payment_status else None,
                            notes=r.notes) for r in data.rows]
    orders.save_day(db, data.date, rows, admin)
    return DayOut.model_validate(orders.get_day(db, data.date))


@day_orders.post("/parse-whatsapp", response_model=ParseOut, summary="Lê pedidos colados do WhatsApp")
def parse_whatsapp(data: ParseIn, admin: AdminUser, db: DbSession) -> ParseOut:
    return ParseOut.model_validate(orders.parse_whatsapp(db, data.date, data.text))
