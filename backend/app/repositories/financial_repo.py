"""Agregações financeiras no PostgreSQL (DATABASE.md seção 5).

Todas as consultas usam intervalo fechado [start, end] e ignoram lançamentos excluídos logicamente.
"""

from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import and_, case, distinct, func, select, tuple_
from sqlalchemy.orm import Session

from app.models import Company, Cost, CostCategory, Customer, IntegrationOrder, Product, Sale
from app.models.enums import BuyerType, CostType, PaymentStatus, ProductKind
from app.services.financial_engine import ZERO, BuyerTotals, CostTotals, SalesTotals


def _sales_filters(start: date, end: date, buyer_type: str | None = None, company_id: int | None = None,
                   customer_id: int | None = None, payment_status: str | None = None,
                   delivery_type: str | None = None) -> list[Any]:
    filters: list[Any] = [Sale.deleted_at.is_(None), Sale.sale_date.between(start, end)]
    if buyer_type:
        filters.append(Sale.buyer_type == buyer_type)
    if company_id is not None:
        filters.append(Sale.company_id == company_id)
    if customer_id is not None:
        filters.append(Sale.customer_id == customer_id)
    if payment_status:
        filters.append(Sale.payment_status == payment_status)
    if delivery_type:
        filters.append(Sale.delivery_type == delivery_type)
    return filters


_IS_MEAL = Sale.product_kind == ProductKind.MARMITA


def _sales_aggs() -> tuple[Any, Any, Any, Any]:
    """(receita, marmitas, pedidos, receita de marmitas).

    * marmitas: só itens Almoço/Janta (FINANCIAL-RULES.md F-02);
    * pedidos: compradores distintos por dia (F-08) — um pedido pode ter várias linhas (itens).
    """
    return (
        func.sum(Sale.subtotal),
        func.sum(case((_IS_MEAL, Sale.quantity), else_=0)),
        func.count(distinct(tuple_(Sale.buyer_type, func.coalesce(Sale.company_id, Sale.customer_id),
                                   Sale.sale_date))),
        func.sum(case((_IS_MEAL, Sale.subtotal), else_=0)),
    )


def _to_sales(revenue: Decimal | None, quantity: int | None, count: int | None,
              meal_revenue: Decimal | None = None) -> SalesTotals:
    return SalesTotals(revenue=revenue if revenue is not None else ZERO, quantity=int(quantity or 0),
                       sales_count=int(count or 0),
                       meal_revenue=Decimal(meal_revenue or 0).quantize(ZERO))


def sales_totals(db: Session, start: date, end: date, **filters: object) -> SalesTotals:
    row = db.execute(
        select(*_sales_aggs()).where(*_sales_filters(start, end, **filters))  # type: ignore[arg-type]
    ).one()
    return _to_sales(*row)


def sales_totals_by_type(db: Session, start: date, end: date) -> dict[str, SalesTotals]:
    rows = db.execute(
        select(Sale.buyer_type, *_sales_aggs()).where(*_sales_filters(start, end)).group_by(Sale.buyer_type)
    ).all()
    return {r[0]: _to_sales(*r[1:]) for r in rows}


def daily_sales(db: Session, start: date, end: date, **filters: object) -> dict[date, SalesTotals]:
    rows = db.execute(
        select(Sale.sale_date, *_sales_aggs())
        .where(*_sales_filters(start, end, **filters))  # type: ignore[arg-type]
        .group_by(Sale.sale_date)
    ).all()
    return {r[0]: _to_sales(*r[1:]) for r in rows}


def items_by_product(db: Session, start: date, end: date, **filters: object) -> list[dict[str, Any]]:
    """Quantidade e receita por item (Almoço/Janta, cafés, bebidas...), com brindes (preço 0) separados."""
    rows = db.execute(
        select(Product.id, Product.name, Product.kind, Product.sort_order,
               func.coalesce(func.sum(Sale.quantity), 0), func.coalesce(func.sum(Sale.subtotal), 0),
               func.coalesce(func.sum(case((Sale.unit_price == 0, Sale.quantity), else_=0)), 0))
        .join(Sale, and_(Sale.product_id == Product.id,
                         *_sales_filters(start, end, **filters)))  # type: ignore[arg-type]
        .group_by(Product.id, Product.name, Product.kind, Product.sort_order)
        .order_by(Product.sort_order, Product.id)
    ).all()
    return [{"product_id": r[0], "name": r[1], "kind": r[2], "quantity": int(r[4]),
             "revenue": Decimal(r[5]).quantize(ZERO), "gift_quantity": int(r[6])} for r in rows]


def _cost_sums() -> tuple:
    daily = func.coalesce(func.sum(case((Cost.cost_type == CostType.CUSTO_DIARIO, Cost.amount))), 0)
    fixed = func.coalesce(func.sum(case((Cost.cost_type == CostType.CUSTO_FIXO, Cost.amount))), 0)
    return daily, fixed, func.count(Cost.id)


def cost_filters(start: date, end: date, cost_type: str | None = None, category_id: int | None = None) -> list[Any]:
    filters: list[Any] = [Cost.deleted_at.is_(None), Cost.cost_date.between(start, end)]
    if cost_type:
        filters.append(Cost.cost_type == cost_type)
    if category_id is not None:
        filters.append(Cost.category_id == category_id)
    return filters


def cost_totals(db: Session, start: date, end: date, cost_type: str | None = None,
                category_id: int | None = None) -> CostTotals:
    daily, fixed, count = db.execute(select(*_cost_sums()).where(*cost_filters(start, end, cost_type,
                                                                               category_id))).one()
    return CostTotals(daily=Decimal(daily).quantize(ZERO), fixed=Decimal(fixed).quantize(ZERO), count=int(count))


def daily_costs(db: Session, start: date, end: date) -> dict[date, CostTotals]:
    rows = db.execute(
        select(Cost.cost_date, *_cost_sums()).where(*cost_filters(start, end)).group_by(Cost.cost_date)
    ).all()
    return {r[0]: CostTotals(daily=Decimal(r[1]).quantize(ZERO), fixed=Decimal(r[2]).quantize(ZERO),
                             count=int(r[3])) for r in rows}


def sales_by_buyer(db: Session, start: date, end: date, buyer_type: str | None = None) -> list[BuyerTotals]:
    """Faturamento agrupado por comprador (empresa ou cliente), com o nome do comprador."""
    result: list[BuyerTotals] = []
    sources: Sequence[tuple[str, type, object]] = (
        (BuyerType.COMPANY, Company, Sale.company_id),
        (BuyerType.CUSTOMER, Customer, Sale.customer_id),
    )
    for btype, model, fk in sources:
        if buyer_type and buyer_type != btype:
            continue
        rows = db.execute(
            select(model.id, model.name, *_sales_aggs(),  # type: ignore[attr-defined]
                   func.coalesce(func.sum(Sale.subtotal).filter(Sale.payment_status == PaymentStatus.PENDENTE), 0))
            .join(Sale, and_(fk == model.id, *_sales_filters(start, end, buyer_type=btype)))  # type: ignore[attr-defined]
            .group_by(model.id, model.name)  # type: ignore[attr-defined]
        ).all()
        result.extend(BuyerTotals(buyer_type=str(btype), buyer_id=r[0], name=r[1], totals=_to_sales(*r[2:6]),
                                  pending_revenue=Decimal(r[6]).quantize(ZERO)) for r in rows)
    return result


def daily_revenue_by_company(db: Session, start: date, end: date) -> dict[tuple[date, int], Decimal]:
    """Receita por (dia, empresa) — gráfico "histórico de vendas por empresa"."""
    rows = db.execute(
        select(Sale.sale_date, Sale.company_id, func.sum(Sale.subtotal))
        .where(*_sales_filters(start, end, buyer_type=BuyerType.COMPANY))
        .group_by(Sale.sale_date, Sale.company_id)
    ).all()
    return {(r[0], r[1]): r[2] for r in rows}


def app_fees(db: Session, start: date, end: date) -> list[dict[str, Any]]:
    """Por aplicativo (iFood, 99Food): pedidos, venda bruta, taxa paga, líquido e % perdido (F-21).

    Usa as vendas e os custos gerados pela integração que continuam valendo (não excluídos), na data do pedido.
    """
    sales: dict[str, Decimal] = dict(db.execute(  # type: ignore[arg-type]
        select(IntegrationOrder.source, func.sum(Sale.subtotal))
        .join(IntegrationOrder, Sale.integration_order_id == IntegrationOrder.id)
        .where(Sale.deleted_at.is_(None), Sale.sale_date.between(start, end),
               IntegrationOrder.source.in_(("IFOOD", "99FOOD")))
        .group_by(IntegrationOrder.source)).all())
    orders: dict[str, int] = dict(db.execute(  # type: ignore[arg-type]
        select(IntegrationOrder.source, func.count(distinct(IntegrationOrder.id)))
        .join(Sale, Sale.integration_order_id == IntegrationOrder.id)
        .where(Sale.deleted_at.is_(None), Sale.sale_date.between(start, end),
               IntegrationOrder.source.in_(("IFOOD", "99FOOD")))
        .group_by(IntegrationOrder.source)).all())
    is_coupon = func.lower(CostCategory.name) == "desconto / cupom"
    cost_rows = db.execute(
        select(IntegrationOrder.source, func.sum(case((is_coupon, 0), else_=Cost.amount)),
               func.sum(case((is_coupon, Cost.amount), else_=0)))
        .join(IntegrationOrder, Cost.integration_order_id == IntegrationOrder.id)
        .join(CostCategory, Cost.category_id == CostCategory.id)
        .where(Cost.deleted_at.is_(None), Cost.cost_date.between(start, end),
               IntegrationOrder.source.in_(("IFOOD", "99FOOD")))
        .group_by(IntegrationOrder.source)).all()
    fees = {r[0]: r[1] for r in cost_rows}
    coupons = {r[0]: r[2] for r in cost_rows}
    out = []
    for source, name in (("IFOOD", "iFood"), ("99FOOD", "99Food")):
        gross = Decimal(sales.get(source) or 0).quantize(ZERO)
        fee = Decimal(fees.get(source) or 0).quantize(ZERO)
        coupon = Decimal(coupons.get(source) or 0).quantize(ZERO)
        lost = fee + coupon
        pct = (lost * 100 / gross).quantize(ZERO, rounding=ROUND_HALF_UP) if gross else None
        out.append({"source": source, "name": name, "orders": int(orders.get(source) or 0), "gross": gross,
                    "fees": fee, "coupons": coupon, "net": gross - lost, "fee_percent": pct})
    return out
