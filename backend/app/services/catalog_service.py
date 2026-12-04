"""Itens vendidos (produtos) e preço combinado por comprador (FINANCIAL-RULES.md seção 3)."""

from decimal import Decimal
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.permissions import CurrentUser
from app.models import BuyerPrice, Company, Customer, Product, Sale
from app.models.enums import GIFTABLE_KINDS, AuditAction, BuyerType, ProductKind
from app.services import audit
from app.services.common import check_version, commit, flush, get_or_404, paginate, resolve_sort

PRODUCT_NOT_FOUND = "Item não encontrado."
PRODUCT_CONFLICT = "Já existe um item com este nome."
PRODUCT_SORTS = {"sort_order": Product.sort_order, "name": func.lower(Product.name)}


# ---------- Itens ----------

def list_products(db: Session, *, q: str | None, active: bool | None, sort: str | None, order: str, page: int,
                  page_size: int) -> tuple[list[Product], int]:
    stmt = select(Product)
    if q:
        stmt = stmt.where(Product.name.ilike(f"%{q.strip()}%"))
    if active is not None:
        stmt = stmt.where(Product.is_active.is_(active))
    return paginate(db, stmt, resolve_sort(sort, order, PRODUCT_SORTS, "sort_order"), Product.id, page, page_size)


def active_products(db: Session) -> list[Product]:
    return list(db.scalars(select(Product).where(Product.is_active.is_(True))
                           .order_by(Product.sort_order, Product.id)))


def get_product(db: Session, product_id: int) -> Product:
    return get_or_404(db, Product, product_id, PRODUCT_NOT_FOUND)


def default_meal_product(db: Session) -> Product:
    """Item padrão de uma venda sem item informado: o primeiro Almoço/Janta ativo."""
    product = db.scalar(select(Product).where(Product.kind == ProductKind.MARMITA)
                        .order_by(Product.is_active.desc(), Product.sort_order, Product.id).limit(1))
    if product is None:
        raise ValidationFailed("Cadastre um item do tipo Almoço/Janta.", field="product_id")
    return product


def validate_price(product: Product, price: Decimal, field: str = "unit_price") -> None:
    """Preço 0 (brinde) só para bebidas e outros itens (R-VEN-12)."""
    if price < 0:
        raise ValidationFailed("O preço não pode ser negativo.", field=field)
    if price == 0 and product.kind not in GIFTABLE_KINDS:
        raise ValidationFailed(f"{product.name} não pode sair como brinde (preço 0).", field=field)


def _name_taken(db: Session, name: str, exclude_id: int | None = None) -> None:
    stmt = select(Product.id).where(func.lower(Product.name) == name.lower())
    if exclude_id:
        stmt = stmt.where(Product.id != exclude_id)
    if db.scalar(stmt):
        raise Conflict(PRODUCT_CONFLICT)


def create_product(db: Session, data: Any, actor: CurrentUser) -> Product:
    _name_taken(db, data.name)
    product = Product(name=data.name, kind=data.kind.value, default_price=data.default_price,
                      sort_order=data.sort_order, created_by=actor.id, updated_by=actor.id)
    if product.kind not in GIFTABLE_KINDS:
        validate_price(product, data.default_price, "default_price")
    db.add(product)
    flush(db, PRODUCT_CONFLICT)
    audit.record(db, action=AuditAction.CREATE, entity_type="product", entity_id=product.id, user_id=actor.id,
                 after=audit.snapshot(product))
    commit(db, PRODUCT_CONFLICT)
    return product


def update_product(db: Session, product_id: int, data: Any, actor: CurrentUser) -> Product:
    product = get_product(db, product_id)
    check_version(product, data.version)
    before = audit.snapshot(product)
    fields = data.model_fields_set
    if "name" in fields and data.name is not None:
        _name_taken(db, data.name, exclude_id=product.id)
        product.name = data.name
    if "kind" in fields and data.kind is not None and data.kind != product.kind:
        if db.scalar(select(exists().where(Sale.product_id == product.id))):
            raise Conflict("Não é possível mudar o tipo de um item que já tem vendas.")
        product.kind = data.kind.value
    if "default_price" in fields and data.default_price is not None:
        product.default_price = data.default_price
    if "sort_order" in fields and data.sort_order is not None:
        product.sort_order = data.sort_order
    if product.kind not in GIFTABLE_KINDS:
        validate_price(product, product.default_price, "default_price")
    product.updated_by = actor.id
    flush(db, PRODUCT_CONFLICT)
    audit.record(db, action=AuditAction.UPDATE, entity_type="product", entity_id=product.id, user_id=actor.id,
                 before=before, after=audit.snapshot(product))
    commit(db, PRODUCT_CONFLICT)
    return product


def set_product_active(db: Session, product_id: int, active: bool, version: int, actor: CurrentUser) -> Product:
    product = get_product(db, product_id)
    check_version(product, version)
    if product.is_active == active:
        return product
    before = audit.snapshot(product)
    product.is_active = active
    product.updated_by = actor.id
    flush(db)
    audit.record(db, action=AuditAction.ACTIVATE if active else AuditAction.DEACTIVATE, entity_type="product",
                 entity_id=product.id, user_id=actor.id, before=before, after=audit.snapshot(product))
    commit(db)
    return product


# ---------- Preço combinado ----------

def _buyer_filter(buyer_type: str, buyer_id: int) -> Any:
    return BuyerPrice.company_id == buyer_id if buyer_type == BuyerType.COMPANY else BuyerPrice.customer_id == buyer_id


def get_buyer(db: Session, buyer_type: str, buyer_id: int) -> Company | Customer:
    buyer: Company | Customer | None = (
        db.get(Company, buyer_id) if buyer_type == BuyerType.COMPANY else db.get(Customer, buyer_id))
    if buyer is None:
        raise NotFound("Empresa não encontrada." if buyer_type == BuyerType.COMPANY else "Cliente não encontrado.")
    return buyer


def buyer_price_map(db: Session, buyer_type: str, buyer_id: int) -> dict[int, Decimal]:
    rows = db.execute(select(BuyerPrice.product_id, BuyerPrice.unit_price)
                      .where(BuyerPrice.buyer_type == buyer_type, _buyer_filter(buyer_type, buyer_id))).all()
    return {r[0]: r[1] for r in rows}


def all_buyer_prices(db: Session) -> dict[tuple[str, int, int], Decimal]:
    """(tipo, id do comprador, id do item) → preço combinado. Usado na folha do dia."""
    rows = db.execute(select(BuyerPrice.buyer_type, BuyerPrice.company_id, BuyerPrice.customer_id,
                             BuyerPrice.product_id, BuyerPrice.unit_price)).all()
    return {(r[0], r[1] if r[1] is not None else r[2], r[3]): r[4] for r in rows}


def resolve_price(db: Session, product: Product, buyer_type: str, buyer_id: int) -> Decimal:
    """Preço combinado do comprador para o item; senão, o preço padrão do item."""
    custom = db.scalar(select(BuyerPrice.unit_price).where(
        BuyerPrice.product_id == product.id, BuyerPrice.buyer_type == buyer_type, _buyer_filter(buyer_type, buyer_id)))
    return custom if custom is not None else product.default_price


def list_buyer_prices(db: Session, buyer_type: str, buyer_id: int) -> list[dict[str, Any]]:
    get_buyer(db, buyer_type, buyer_id)
    custom = buyer_price_map(db, buyer_type, buyer_id)
    products = list(db.scalars(select(Product).order_by(Product.is_active.desc(), Product.sort_order, Product.id)))
    return [{"product": p, "default_price": p.default_price, "custom_price": custom.get(p.id),
             "effective_price": custom.get(p.id, p.default_price)} for p in products]


PRICE_KINDS = (ProductKind.MARMITA, ProductKind.CAFE_MANHA, ProductKind.CAFE_TARDE)


def main_products(db: Session) -> dict[str, Product]:
    """Item principal (ativo, primeiro na ordem) de cada tipo do cadastro rápido: Almoço/Janta e cafés."""
    out: dict[str, Product] = {}
    for p in active_products(db):
        if p.kind in PRICE_KINDS:
            out.setdefault(p.kind, p)
    return out


def set_prices_by_kind(db: Session, buyer_type: str, buyer_id: int, prices: dict[str, Decimal | None],
                       actor: CurrentUser) -> None:
    """Preço combinado pelo tipo do item (cadastro rápido). Não faz commit: roda na transação do cadastro."""
    main = main_products(db)
    items = []
    for kind, price in prices.items():
        product = main.get(kind)
        if product is None:
            raise ValidationFailed(f"Não há item ativo do tipo {kind}. Cadastre em Itens.", field=f"prices.{kind}")
        items.append(_PriceItem(product.id, price))
    set_buyer_prices(db, buyer_type, buyer_id, items, actor, commit_now=False)


class _PriceItem:
    def __init__(self, product_id: int, unit_price: Decimal | None):
        self.product_id, self.unit_price = product_id, unit_price


def prices_by_kind(db: Session, buyer_type: str, buyer_ids: list[int]) -> dict[int, dict[str, Decimal | None]]:
    """Preço combinado de cada comprador para o item principal de cada tipo (None = usa o padrão)."""
    main = main_products(db)
    out: dict[int, dict[str, Decimal | None]] = {i: dict.fromkeys(main) for i in buyer_ids}
    if not buyer_ids or not main:
        return out
    col = BuyerPrice.company_id if buyer_type == BuyerType.COMPANY else BuyerPrice.customer_id
    kind_of = {p.id: k for k, p in main.items()}
    rows = db.execute(select(col, BuyerPrice.product_id, BuyerPrice.unit_price)
                      .where(BuyerPrice.buyer_type == buyer_type, col.in_(buyer_ids),
                             BuyerPrice.product_id.in_(list(kind_of)))).all()
    for buyer_id, product_id, price in rows:
        out[buyer_id][kind_of[product_id]] = price
    return out


def set_buyer_prices(db: Session, buyer_type: str, buyer_id: int, items: list[Any], actor: CurrentUser,
                     commit_now: bool = True) -> None:
    """Define (ou remove, com ``unit_price=None``) o preço combinado de cada item para o comprador."""
    get_buyer(db, buyer_type, buyer_id)
    for item in items:
        product = get_product(db, item.product_id)
        current = db.scalar(select(BuyerPrice).where(
            BuyerPrice.product_id == product.id, BuyerPrice.buyer_type == buyer_type,
            _buyer_filter(buyer_type, buyer_id)))
        before = audit.snapshot(current) if current else None
        if item.unit_price is None:
            if current is not None:
                db.delete(current)
                audit.record(db, action=AuditAction.DELETE, entity_type="buyer_price", entity_id=current.id,
                             user_id=actor.id, before=before)
            continue
        validate_price(product, item.unit_price, f"prices.{product.id}")
        if current is None:
            current = BuyerPrice(product_id=product.id, buyer_type=buyer_type,
                                 company_id=buyer_id if buyer_type == BuyerType.COMPANY else None,
                                 customer_id=buyer_id if buyer_type == BuyerType.CUSTOMER else None,
                                 unit_price=item.unit_price, created_by=actor.id, updated_by=actor.id)
            db.add(current)
            flush(db)
            audit.record(db, action=AuditAction.CREATE, entity_type="buyer_price", entity_id=current.id,
                         user_id=actor.id, after=audit.snapshot(current))
        elif current.unit_price != item.unit_price:
            current.unit_price = item.unit_price
            current.updated_by = actor.id
            flush(db)
            audit.record(db, action=AuditAction.UPDATE, entity_type="buyer_price", entity_id=current.id,
                         user_id=actor.id, before=before, after=audit.snapshot(current))
    if commit_now:
        commit(db)
