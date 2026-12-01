"""Folha "Pedidos do Dia" e leitura de pedidos do WhatsApp.

A folha trabalha com a **quantidade do dia** de cada item por comprador. Ao salvar, o sistema compara com
o que já está lançado e grava só a diferença (ajusta/cria/exclui linhas de venda), com auditoria.
Salvar de novo os mesmos números não muda nada (idempotente) — colar a mesma conversa duas vezes é seguro.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from statistics import median
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import ValidationFailed
from app.core.permissions import CurrentUser
from app.models import Company, Customer, Product, Sale
from app.models.enums import AuditAction, BuyerType, PaymentStatus, ProductKind
from app.services import audit
from app.services import catalog_service as catalog
from app.services.common import commit, flush
from app.services.contacts_service import ContactMatcher, phone_digits
from app.services.financial_engine import ZERO, sale_subtotal
from app.services.order_parser import KIND_LABEL, extract_items, split_messages

BuyerKey = tuple[str, int]


def _buyer_col(buyer_type: str) -> Any:
    return Sale.company_id if buyer_type == BuyerType.COMPANY else Sale.customer_id


def _key(sale: Sale) -> BuyerKey:
    return (sale.buyer_type, int(sale.company_id or sale.customer_id or 0))


def _day_sales(db: Session, day: date) -> list[Sale]:
    return list(db.scalars(select(Sale).where(Sale.sale_date == day, Sale.deleted_at.is_(None))
                           .order_by(Sale.id)).unique())


def _check_day(day: date) -> date:
    if day > clock.today():
        raise ValidationFailed("A data não pode ser futura.", field="date")
    return day


def _order_frequency(db: Session, until: date) -> dict[BuyerKey, int]:
    """Quantos dias cada comprador pediu nos últimos 30 dias (quem mais compra aparece primeiro)."""
    rows = db.execute(
        select(Sale.buyer_type, func.coalesce(Sale.company_id, Sale.customer_id),
               func.count(func.distinct(Sale.sale_date)))
        .where(Sale.deleted_at.is_(None), Sale.sale_date.between(until - timedelta(days=30), until))
        .group_by(Sale.buyer_type, func.coalesce(Sale.company_id, Sale.customer_id))
    ).all()
    return {(r[0], int(r[1])): int(r[2]) for r in rows}


def previous_order_day(db: Session, day: date) -> date | None:
    return db.scalar(select(func.max(Sale.sale_date)).where(Sale.deleted_at.is_(None), Sale.sale_date < day))


def _quantities(sales: list[Sale]) -> dict[BuyerKey, dict[int, int]]:
    out: dict[BuyerKey, dict[int, int]] = defaultdict(dict)
    for s in sales:
        out[_key(s)][s.product_id] = out[_key(s)].get(s.product_id, 0) + s.quantity
    return out


def get_day(db: Session, day: date) -> dict[str, Any]:
    """Monta a folha do dia: compradores ativos (e inativos com pedido no dia), preços e quantidades."""
    products = catalog.active_products(db)
    sales = _day_sales(db, day)
    day_products = {s.product_id for s in sales}
    extra = [p for p in db.scalars(select(Product).where(Product.id.in_(day_products))) if not p.is_active]
    products = products + sorted(extra, key=lambda p: (p.sort_order, p.id))
    prices = catalog.all_buyer_prices(db)
    qty = _quantities(sales)
    totals: dict[BuyerKey, Decimal] = defaultdict(lambda: ZERO)
    pending: dict[BuyerKey, Decimal] = defaultdict(lambda: ZERO)
    payment: dict[BuyerKey, set[str]] = defaultdict(set)
    for s in sales:
        totals[_key(s)] += s.subtotal
        payment[_key(s)].add(s.payment_status)
        if s.payment_status == PaymentStatus.PENDENTE:
            pending[_key(s)] += s.subtotal

    buyers: list[tuple[BuyerKey, Company | Customer]] = []
    in_day = set(qty)
    for company in db.scalars(select(Company)):
        if company.is_active or (BuyerType.COMPANY, company.id) in in_day:
            buyers.append(((BuyerType.COMPANY, company.id), company))
    for customer in db.scalars(select(Customer)):
        if customer.is_active or (BuyerType.CUSTOMER, customer.id) in in_day:
            buyers.append(((BuyerType.CUSTOMER, customer.id), customer))
    freq = _order_frequency(db, day)
    buyers.sort(key=lambda b: (b[0] not in in_day, -freq.get(b[0], 0), b[0][0] != BuyerType.COMPANY,
                               b[1].name.lower()))

    rows = []
    for key, buyer in buyers:
        statuses = payment.get(key, set())
        rows.append({
            "buyer": {"type": key[0], "id": key[1], "name": buyer.name, "location": buyer.location,
                      "is_active": buyer.is_active},
            "default_payment_status": buyer.default_payment_status,
            "payment_status": (statuses.pop() if len(statuses) == 1 else ("MISTO" if statuses else None)),
            "prices": {p.id: prices.get((key[0], key[1], p.id), p.default_price) for p in products},
            "quantities": qty.get(key, {}),
            "total": totals[key],
            "pending": pending[key],
        })

    prev_day = previous_order_day(db, day)
    previous = None
    if prev_day:
        prev_qty = _quantities(_day_sales(db, prev_day))
        previous = {"date": prev_day, "rows": [{"buyer_type": k[0], "buyer_id": k[1], "quantities": v}
                                                for k, v in prev_qty.items()]}
    by_product = {p.id: 0 for p in products}
    for s in sales:
        by_product[s.product_id] = by_product.get(s.product_id, 0) + s.quantity
    return {
        "date": day,
        "products": products,
        "rows": rows,
        "totals": {"quantities": by_product, "revenue": sum(totals.values(), ZERO),
                   "pending": sum(pending.values(), ZERO)},
        "previous": previous,
    }


@dataclass
class RowInput:
    buyer_type: str
    buyer_id: int
    quantities: dict[int, int]
    prices: dict[int, Decimal] = field(default_factory=dict)
    payment_status: str | None = None
    notes: str | None = None


def save_day(db: Session, day: date, rows: list[RowInput], actor: CurrentUser) -> None:
    """Grava as quantidades do dia (só as diferenças), numa única transação."""
    _check_day(day)
    sales = _day_sales(db, day)
    by_key_product: dict[tuple[BuyerKey, int], list[Sale]] = defaultdict(list)
    by_key: dict[BuyerKey, list[Sale]] = defaultdict(list)
    for s in sales:
        by_key_product[(_key(s), s.product_id)].append(s)
        by_key[_key(s)].append(s)

    for row in rows:
        key: BuyerKey = (row.buyer_type, row.buyer_id)
        buyer = catalog.get_buyer(db, row.buyer_type, row.buyer_id)
        for product_id, desired in row.quantities.items():
            if desired < 0 or desired > 10000:
                raise ValidationFailed("Quantidade inválida.", field=f"rows.{row.buyer_id}.{product_id}")
            product = catalog.get_product(db, product_id)
            lines = by_key_product.get((key, product_id), [])
            if not lines and desired == 0:
                continue
            current = sum(s.quantity for s in lines)
            price = row.prices.get(product_id)
            if price is None:
                price = lines[-1].unit_price if lines else catalog.resolve_price(db, product, row.buyer_type,
                                                                                  row.buyer_id)
            catalog.validate_price(product, price, f"rows.{row.buyer_id}.prices.{product_id}")
            for line in lines:  # preço alterado na folha vale para todo o dia daquele item
                if line.unit_price != price:
                    _update(db, line, actor, unit_price=price)
            if desired == current:
                continue
            if desired > current:
                if not buyer.is_active and not lines:
                    raise ValidationFailed(f"{buyer.name} está inativo — reative para lançar.",
                                           field=f"rows.{row.buyer_id}")
                if not product.is_active and not lines:
                    raise ValidationFailed(f"O item {product.name} está inativo.", field=f"rows.{row.buyer_id}")
                if lines:
                    _update(db, lines[-1], actor, quantity=lines[-1].quantity + desired - current)
                else:
                    new = _create(db, day, row, buyer, product, desired, price, actor)
                    by_key[key].append(new)
                continue
            remove = current - desired  # reduzir: desfaz das linhas mais recentes para as mais antigas
            for line in reversed(lines):
                if remove <= 0:
                    break
                if line.quantity <= remove:
                    remove -= line.quantity
                    _delete(db, line, actor)
                else:
                    _update(db, line, actor, quantity=line.quantity - remove)
                    remove = 0
        if row.payment_status in (PaymentStatus.PAGO, PaymentStatus.PENDENTE):
            for line in by_key.get(key, []):
                if line.deleted_at is None and line.payment_status != row.payment_status:
                    _update(db, line, actor, payment_status=row.payment_status)
    commit(db)


def _create(db: Session, day: date, row: RowInput, buyer: Company | Customer, product: Product, qty: int,
            price: Decimal, actor: CurrentUser) -> Sale:
    sale = Sale(
        buyer_type=row.buyer_type,
        company_id=row.buyer_id if row.buyer_type == BuyerType.COMPANY else None,
        customer_id=row.buyer_id if row.buyer_type == BuyerType.CUSTOMER else None,
        sale_date=day, product_id=product.id, product_kind=product.kind, unit_price=price, quantity=qty,
        subtotal=sale_subtotal(price, qty), delivery_type=buyer.default_delivery_type,
        payment_status=row.payment_status if row.payment_status in (PaymentStatus.PAGO, PaymentStatus.PENDENTE)
        else buyer.default_payment_status,
        notes=row.notes, created_by=actor.id, updated_by=actor.id,
    )
    db.add(sale)
    flush(db)
    audit.record(db, action=AuditAction.CREATE, entity_type="sale", entity_id=sale.id, user_id=actor.id,
                 after={**audit.snapshot(sale), "origem": "pedidos_do_dia"})
    return sale


def _update(db: Session, sale: Sale, actor: CurrentUser, **changes: Any) -> None:
    before = audit.snapshot(sale)
    for k, v in changes.items():
        setattr(sale, k, v)
    sale.subtotal = sale_subtotal(sale.unit_price, sale.quantity)
    sale.updated_by = actor.id
    flush(db)
    audit.record(db, action=AuditAction.UPDATE, entity_type="sale", entity_id=sale.id, user_id=actor.id,
                 before=before, after=audit.snapshot(sale))


def _delete(db: Session, sale: Sale, actor: CurrentUser) -> None:
    before = audit.snapshot(sale)
    sale.deleted_at = clock.now()
    sale.deleted_by = actor.id
    flush(db)
    audit.record(db, action=AuditAction.DELETE, entity_type="sale", entity_id=sale.id, user_id=actor.id,
                 before=before, after=audit.snapshot(sale))


# ---------------------------------------------------------------- WhatsApp

def _typical_meals(db: Session, day: date) -> dict[BuyerKey, int]:
    """Mediana de marmitas por dia de pedido (últimos 30 dias) — para alertar quantidade fora do normal."""
    rows = db.execute(
        select(Sale.buyer_type, func.coalesce(Sale.company_id, Sale.customer_id), Sale.sale_date,
               func.sum(Sale.quantity))
        .where(Sale.deleted_at.is_(None), Sale.product_kind == ProductKind.MARMITA,
               Sale.sale_date.between(day - timedelta(days=30), day - timedelta(days=1)))
        .group_by(Sale.buyer_type, func.coalesce(Sale.company_id, Sale.customer_id), Sale.sale_date)
    ).all()
    per_buyer: dict[BuyerKey, list[int]] = defaultdict(list)
    for r in rows:
        per_buyer[(r[0], int(r[1]))].append(int(r[3]))
    return {k: int(median(v)) for k, v in per_buyer.items() if len(v) >= 3}


def parse_whatsapp(db: Session, day: date, text: str) -> dict[str, Any]:
    """Lê o texto colado e devolve, por remetente, o pedido entendido e os motivos de conferência."""
    messages = split_messages(text)
    matcher = ContactMatcher(db)
    products = catalog.active_products(db)
    by_kind: dict[str, Product] = {}
    for p in products:
        by_kind.setdefault(p.kind, p)
    typical = _typical_meals(db, day)
    names: dict[BuyerKey, str] = {}

    groups: dict[str, dict[str, Any]] = {}
    ignored: list[dict[str, Any]] = []
    for msg in messages:
        if msg.date is not None and msg.date != day:
            ignored.append({"sender": msg.sender, "date": msg.date, "time": msg.time, "text": msg.text,
                            "reason": "mensagem de outro dia"})
            continue
        extraction = extract_items(msg.text, reference_year=day.year)
        if not extraction.quantities and not extraction.reasons:
            ignored.append({"sender": msg.sender, "date": msg.date, "time": msg.time, "text": msg.text,
                            "reason": "sem pedido identificado"})
            continue
        group_id = msg.sender or "(sem remetente)"
        group = groups.setdefault(group_id, {"sender": msg.sender, "messages": [], "per_kind": defaultdict(list),
                                             "reasons": [], "notes": []})
        group["messages"].append({"time": msg.time, "text": msg.text})
        group["notes"].extend(extraction.notes)
        group["reasons"].extend(extraction.reasons)
        for d in extraction.mentioned_dates:
            if d != day:
                group["reasons"].append(f"a mensagem menciona a data {d.strftime('%d/%m/%Y')}")
        for kind, qty in extraction.quantities.items():
            group["per_kind"][kind].append(qty)

    entries = []
    for group in groups.values():
        reasons: list[str] = list(dict.fromkeys(group["reasons"]))
        quantities: dict[int, int] = {}
        for kind, values in group["per_kind"].items():
            product = by_kind.get(kind)
            label = KIND_LABEL.get(kind, kind)
            if product is None:
                reasons.append(f"não há item ativo do tipo {label} — cadastre em Itens")
                continue
            if len(values) > 1:
                reasons.append(f"mais de uma mensagem com {label} ({' e '.join(map(str, values))}) — "
                               f"usada a última; confira se era acréscimo")
            quantities[product.id] = values[-1]
        buyer = matcher.match(group["sender"])
        phone = phone_digits(group["sender"]) if group["sender"] else None
        if buyer is None:
            reasons.insert(0, "contato desconhecido — escolha o comprador" + (f" (número {phone})" if phone else ""))
        else:
            if buyer not in names:
                b = catalog.get_buyer(db, *buyer)
                names[buyer] = b.name
            meal = by_kind.get(ProductKind.MARMITA)
            if meal and meal.id in quantities and buyer in typical:
                usual, got = typical[buyer], quantities[meal.id]
                if got > usual * 2 + 5 or got < usual / 3:
                    reasons.append(f"fora do normal: costuma pedir cerca de {usual} marmitas, veio {got}")
        entries.append({
            "sender": group["sender"],
            "phone": phone,
            "buyer": ({"type": buyer[0], "id": buyer[1], "name": names[buyer]} if buyer else None),
            "quantities": quantities,
            "notes": list(dict.fromkeys(group["notes"])),
            "messages": group["messages"],
            "reasons": reasons,
            "status": "ok" if not reasons else "review",
        })
    per_buyer: dict[tuple[str, int], int] = defaultdict(int)
    for e in entries:
        if e["buyer"]:
            per_buyer[(e["buyer"]["type"], e["buyer"]["id"])] += 1
    for e in entries:
        if e["buyer"] and per_buyer[(e["buyer"]["type"], e["buyer"]["id"])] > 1:
            e["reasons"].append(f"mais de um contato pediu para {e['buyer']['name']} — confira se é o mesmo "
                                f"pedido ou se deve somar")
            e["status"] = "review"
    entries.sort(key=lambda e: (e["status"] == "ok", (e["buyer"] or {}).get("name") or e["sender"] or ""))
    return {"date": day, "entries": entries, "ignored": ignored}
