"""Pedidos vindos do sistema de impressão (iFood, 99Food e WhatsApp) — INTEGRACAO.md.

Fluxo:
* O sistema de impressão envia cada pedido (já interpretado pelo Haiku) com `status` CONFIRMADO ou PENDENTE.
* CONFIRMADO e sem dúvidas aqui → vira venda(s) e, nos aplicativos, um custo "Taxa de aplicativo".
* Qualquer dúvida (do Haiku ou destas checagens) → fica PENDENTE até o ADMIN confirmar ou descartar.
* O mesmo pedido (origem + número) nunca é lançado duas vezes. CANCELADO desfaz a venda e o custo.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, NotFound, Unauthenticated, ValidationFailed
from app.core.permissions import CurrentUser
from app.models import (
    Company,
    Cost,
    CostCategory,
    Customer,
    IntegrationKey,
    IntegrationOrder,
    Product,
    Sale,
    SalesChannel,
)
from app.models.enums import AuditAction, BuyerType, DeliveryType, PaymentStatus, ProductKind
from app.services import audit
from app.services import catalog_service as catalog
from app.services.common import check_version, commit, flush
from app.services.contacts_service import ContactMatcher
from app.services.financial_engine import ZERO, sale_subtotal

FEE_CATEGORY = "Taxa de aplicativo"
DELIVERY_ITEM = "Taxa de entrega"
DISCOUNT_CATEGORY = "Desconto / cupom"
APPS = ("IFOOD", "99FOOD")
HUNDRED = Decimal(100)


# ---------------------------------------------------------------- chave

def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def create_key(db: Session, label: str, actor: CurrentUser) -> tuple[IntegrationKey, str]:
    """Gera uma chave nova. O texto da chave só aparece aqui, uma vez."""
    plain = "mx_" + secrets.token_urlsafe(32)
    key = IntegrationKey(label=label, key_hash=_hash(plain), created_by=actor.id, updated_by=actor.id)
    db.add(key)
    flush(db)
    audit.record(db, action=AuditAction.CREATE, entity_type="integration_key", entity_id=key.id, user_id=actor.id,
                 after={"label": label})
    commit(db)
    return key, plain


def list_keys(db: Session) -> list[IntegrationKey]:
    return list(db.scalars(select(IntegrationKey).order_by(IntegrationKey.id.desc())))


def revoke_key(db: Session, key_id: int, actor: CurrentUser) -> IntegrationKey:
    key = db.get(IntegrationKey, key_id)
    if key is None:
        raise NotFound("Chave não encontrada.")
    if key.revoked_at is None:
        key.revoked_at = clock.now()
        key.updated_by = actor.id
        audit.record(db, action=AuditAction.DEACTIVATE, entity_type="integration_key", entity_id=key.id,
                     user_id=actor.id, after={"label": key.label})
        commit(db)
    return key


def authenticate(db: Session, key: str | None) -> IntegrationKey:
    if not key:
        raise Unauthenticated("Chave de integração ausente.")
    digest = _hash(key)
    found = db.scalar(select(IntegrationKey).where(IntegrationKey.key_hash == digest,
                                                   IntegrationKey.revoked_at.is_(None)))
    if found is None or not hmac.compare_digest(found.key_hash, digest):
        raise Unauthenticated("Chave de integração inválida ou revogada.")
    found.last_used_at = clock.now()
    return found


# ---------------------------------------------------------------- canais e taxas

def list_channels(db: Session) -> list[SalesChannel]:
    return list(db.scalars(select(SalesChannel).order_by(SalesChannel.id)))


def update_channel(db: Session, code: str, data: dict[str, Any], version: int, actor: CurrentUser) -> SalesChannel:
    channel = db.scalar(select(SalesChannel).where(SalesChannel.code == code))
    if channel is None:
        raise NotFound("Canal não encontrado.")
    check_version(channel, version)
    before = audit.snapshot(channel)
    for field in ("commission_own_pct", "commission_app_pct", "payment_fee_pct"):
        if data.get(field) is not None:
            setattr(channel, field, data[field])
    channel.updated_by = actor.id
    flush(db)
    audit.record(db, action=AuditAction.UPDATE, entity_type="sales_channel", entity_id=channel.id,
                 user_id=actor.id, before=before, after=audit.snapshot(channel))
    commit(db)
    return channel


def _pct(base: Decimal, pct: Decimal) -> Decimal:
    return (base * pct / HUNDRED).quantize(ZERO, rounding=ROUND_HALF_UP)


def compute_fee(channel: SalesChannel, base: Decimal, delivered_by: str | None, paid_online: bool,
                app_delivery_fee: Decimal) -> Decimal:
    """Taxa do aplicativo (FINANCIAL-RULES.md F-20): comissão conforme quem entregou + pagamento online + frete."""
    commission = channel.commission_app_pct if delivered_by == "APP" else channel.commission_own_pct
    fee = _pct(base, commission)
    if paid_online:
        fee += _pct(base, channel.payment_fee_pct)
    return fee + app_delivery_fee


# ---------------------------------------------------------------- recebimento

@dataclass
class Resolved:
    """Pedido pronto para lançar, ou com os motivos para ficar pendente."""

    buyer: Company | Customer | None
    buyer_type: str | None
    lines: list[tuple[Product, int, Decimal]]
    total: Decimal
    fee: Decimal
    reasons: list[str]
    discount: Decimal = ZERO  # cupom/desconto bancado pelo restaurante (F-22)


def _channel(db: Session, code: str) -> SalesChannel:
    channel = db.scalar(select(SalesChannel).where(SalesChannel.code == code))
    if channel is None:
        raise ValidationFailed(f"Canal {code} não configurado.", field="source")
    return channel


def _resolve(db: Session, order: IntegrationOrder, data: dict[str, Any]) -> Resolved:
    reasons: list[str] = []
    channel = _channel(db, order.source)

    # Comprador: aplicativos → cliente do canal. WhatsApp → empresa reconhecida, senão "WhatsApp (delivery)".
    buyer: Company | Customer | None = None
    buyer_type: str | None = None
    if data.get("buyer_type") and data.get("buyer_id"):
        buyer_type = data["buyer_type"]
        buyer = catalog.get_buyer(db, buyer_type, int(data["buyer_id"]))
    elif order.source in APPS:
        buyer_type, buyer = BuyerType.CUSTOMER, db.get(Customer, channel.customer_id)
    else:
        hint = data.get("company_hint") or data.get("sender")
        matcher = ContactMatcher(db)
        match = matcher.match(data.get("company_hint")) or matcher.match(data.get("sender"))
        if match:
            buyer_type, buyer = match[0], catalog.get_buyer(db, *match)
        elif data.get("is_company"):
            reasons.append(f"empresa não reconhecida ({hint or 'sem nome'}) — escolha o comprador")
        else:
            buyer_type, buyer = BuyerType.CUSTOMER, db.get(Customer, channel.customer_id)
    if buyer is not None and not buyer.is_active:
        reasons.append(f"{buyer.name} está inativo")

    # Itens: tipo informado pelo sistema de impressão → item ativo do mesmo tipo.
    by_kind: dict[str, Product] = {}
    for p in catalog.active_products(db):
        by_kind.setdefault(p.kind, p)
    lines: list[tuple[Product, int, Decimal]] = []
    items = data.get("items") or []
    if not items:
        reasons.append("pedido sem itens")
    for item in items:
        kind = str(item.get("kind") or "").upper()
        product = (db.get(Product, int(item["product_id"])) if item.get("product_id") else by_kind.get(kind))
        if product is None:
            reasons.append(f"item não reconhecido: {item.get('name') or kind or 'item'} — escolha o item")
            continue
        name = item.get("name") or product.name
        qty = int(item.get("quantity") or 0)
        if qty <= 0 or qty > 10000:
            reasons.append(f"quantidade inválida em {name}")
            continue
        raw_price = item.get("unit_price")
        if raw_price is None:  # sem preço: combinado do comprador, ou padrão do item enquanto ele não é escolhido
            price = (catalog.resolve_price(db, product, buyer_type, buyer.id) if buyer is not None and buyer_type
                     else product.default_price)
        else:
            price = Decimal(str(raw_price if raw_price is not None else "0")).quantize(ZERO)
        if price < 0 or (price == 0 and product.kind not in (ProductKind.BEBIDA, ProductKind.OUTRO)):
            reasons.append(f"preço inválido em {name} ({price})")
            continue
        lines.append((product, qty, price))

    items_total = sum((sale_subtotal(p, q) for _, q, p in lines), ZERO)
    # Taxa de entrega paga pelo cliente: receita nossa quando a entrega é nossa (com entregador do app, é do app).
    delivery_fee = Decimal(str(data.get("customer_delivery_fee") or "0")).quantize(ZERO)
    if delivery_fee > 0 and order.delivered_by != "APP":
        delivery_product = db.scalar(select(Product).where(func.lower(Product.name) == DELIVERY_ITEM.lower()))
        if delivery_product is None:
            reasons.append(f"item '{DELIVERY_ITEM}' não cadastrado — cadastre em Itens")
        else:
            lines.append((delivery_product, 1, delivery_fee))
    total = sum((sale_subtotal(p, q) for _, q, p in lines), ZERO)
    fee = ZERO
    if order.source in APPS:
        if order.delivered_by is None:
            reasons.append("não informado quem entregou (loja ou entregador do app)")
        app_fee = Decimal(str(data.get("app_delivery_fee") or "0")).quantize(ZERO)
        # A comissão é calculada sobre os itens (sem a taxa de entrega).
        if data.get("real_fee") is not None:  # relatório do app: taxa realmente cobrada
            fee = Decimal(str(data["real_fee"])).quantize(ZERO)
        else:
            fee = compute_fee(channel, items_total, order.delivered_by, bool(data.get("paid_online")), app_fee)
        if fee > total and total > 0:
            reasons.append(f"taxa ({fee}) maior que o pedido ({total}) — confira as porcentagens")
    if data.get("real_discount") is not None:  # relatório do app: cupom/desconto realmente pago pela loja
        discount = Decimal(str(data["real_discount"])).quantize(ZERO)
    else:
        discount = _discount(data, items_total + delivery_fee, reasons)
    if order.order_date > clock.today():
        reasons.append("data do pedido no futuro")
    return Resolved(buyer, buyer_type, lines, total, fee, reasons, discount)


def _discount(data: dict[str, Any], expected: Decimal, reasons: list[str]) -> Decimal:
    """Cupom do restaurante = itens + taxa de entrega − total pago pelo cliente − parte bancada pelo app.

    Sem `order_total`, não há como saber (0). Diferença negativa (ex.: taxa de serviço do app cobrada do cliente)
    não é cupom e é ignorada.
    """
    if data.get("order_total") in (None, ""):
        return ZERO
    paid = Decimal(str(data["order_total"])).quantize(ZERO)
    app_funded = Decimal(str(data.get("app_funded_discount") or "0")).quantize(ZERO)
    discount = expected - paid - app_funded
    if discount <= 0:
        return ZERO
    if discount >= expected:
        reasons.append(f"desconto ({discount}) igual ou maior que o pedido ({expected}) — confira o total pago")
    return discount


def _launch(db: Session, order: IntegrationOrder, r: Resolved, data: dict[str, Any], user_id: int | None) -> None:
    """Cria as vendas e o custo da taxa (mesma transação)."""
    assert r.buyer is not None and r.buyer_type is not None
    is_app = order.source in APPS
    delivery: str
    payment: str
    if is_app or order.source == "WHATSAPP" and r.buyer_type == BuyerType.CUSTOMER:
        delivery = DeliveryType.ENTREGA if data.get("delivery", True) else DeliveryType.RETIRADA
        # Delivery: Pix só é enviado depois do comprovante; dinheiro/cartão são cobrados na entrega.
        paid = is_app or data.get("paid") or data.get("payment_method") in ("PIX", "DINHEIRO", "CARTAO", "APP")
        payment = PaymentStatus.PAGO if paid else PaymentStatus.PENDENTE
    else:
        delivery = r.buyer.default_delivery_type
        payment = PaymentStatus.PAGO if data.get("paid") else r.buyer.default_payment_status
    label = {"IFOOD": "iFood", "99FOOD": "99Food", "WHATSAPP": "WhatsApp"}[order.source]
    note_parts = [f"{label} #{order.external_id}"]
    if data.get("customer_name"):
        note_parts.append(str(data["customer_name"]))
    if data.get("payment_method"):
        note_parts.append({"PIX": "Pix", "DINHEIRO": "dinheiro", "CARTAO": "cartão", "APP": "pago no app"}.get(
            str(data["payment_method"]), str(data["payment_method"])))
    if data.get("notes"):
        note_parts.append(str(data["notes"]))
    notes = " · ".join(note_parts)[:500]
    for product, qty, price in r.lines:
        sale = Sale(
            buyer_type=r.buyer_type,
            company_id=r.buyer.id if r.buyer_type == BuyerType.COMPANY else None,
            customer_id=r.buyer.id if r.buyer_type == BuyerType.CUSTOMER else None,
            sale_date=order.order_date, product_id=product.id, product_kind=product.kind, unit_price=price,
            quantity=qty, subtotal=sale_subtotal(price, qty), delivery_type=delivery, payment_status=payment,
            notes=notes, integration_order_id=order.id, created_by=user_id, updated_by=user_id,
        )
        db.add(sale)
        flush(db)
        audit.record(db, action=AuditAction.CREATE, entity_type="sale", entity_id=sale.id, user_id=user_id,
                     after={**audit.snapshot(sale), "origem": f"integracao_{order.source.lower()}"})
    if r.fee > 0:
        who = "entregador do app" if order.delivered_by == "APP" else "entrega própria"
        _add_cost(db, order, FEE_CATEGORY, r.fee, f"Taxa {label} #{order.external_id} ({who})", user_id)
    if r.discount > 0:
        _add_cost(db, order, DISCOUNT_CATEGORY, r.discount, f"Cupom/desconto {label} #{order.external_id}", user_id)
    order.status = "CONFIRMADO"
    order.total, order.fee_amount, order.discount_amount = r.total, r.fee, r.discount
    order.buyer_type, order.buyer_id = r.buyer_type, r.buyer.id
    order.reasons = []


def _add_cost(db: Session, order: IntegrationOrder, category_name: str, amount: Decimal, description: str,
              user_id: int | None) -> None:
    category = db.scalar(select(CostCategory).where(func.lower(CostCategory.name) == category_name.lower()))
    if category is None:
        raise ValidationFailed(f"Tipo de custo '{category_name}' não encontrado.")
    cost = Cost(category_id=category.id, cost_type=category.cost_type, cost_date=order.order_date, amount=amount,
                description=description[:500], integration_order_id=order.id, created_by=user_id, updated_by=user_id)
    db.add(cost)
    flush(db)
    audit.record(db, action=AuditAction.CREATE, entity_type="cost", entity_id=cost.id, user_id=user_id,
                 after={**audit.snapshot(cost), "origem": f"integracao_{order.source.lower()}"})


def _undo(db: Session, order: IntegrationOrder, user_id: int | None) -> None:
    """Exclui logicamente as vendas e o custo gerados pelo pedido."""
    now = clock.now()
    entities: list[tuple[Sale | Cost, str]] = [
        *((s, "sale") for s in db.scalars(select(Sale).where(Sale.integration_order_id == order.id,
                                                              Sale.deleted_at.is_(None)))),
        *((c, "cost") for c in db.scalars(select(Cost).where(Cost.integration_order_id == order.id,
                                                              Cost.deleted_at.is_(None)))),
    ]
    for entity, kind in entities:
        before = audit.snapshot(entity)
        entity.deleted_at, entity.deleted_by = now, user_id
        flush(db)
        audit.record(db, action=AuditAction.DELETE, entity_type=kind, entity_id=entity.id, user_id=user_id,
                     before=before, after=audit.snapshot(entity))


def _order_date(data: dict[str, Any]) -> date:
    value = data.get("order_date")
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)) if value else clock.today()


def receive(db: Session, data: dict[str, Any]) -> tuple[IntegrationOrder, str]:
    """Recebe um pedido do sistema de impressão. Devolve (pedido, resultado)."""
    source, external_id = data["source"], data["external_id"]
    order = db.scalar(select(IntegrationOrder).where(IntegrationOrder.source == source,
                                                     IntegrationOrder.external_id == external_id))
    requested = data.get("status", "CONFIRMADO")

    if order is not None:
        if requested == "CANCELADO":
            if order.status in ("CONFIRMADO", "PENDENTE"):
                _undo(db, order, None)
                order.status = "CANCELADO"
                commit(db)
                return order, "cancelado"
            return order, "sem_alteracao"
        if order.status == "PENDENTE":  # atualização de um pendente: troca o conteúdo e reavalia
            db.delete(order)
            flush(db)
        else:
            return order, "duplicado"
    elif requested == "CANCELADO":
        order = IntegrationOrder(source=source, external_id=external_id, order_date=_order_date(data),
                                 status="CANCELADO", payload=data, reasons=[])
        db.add(order)
        commit(db)
        return order, "cancelado"

    order = IntegrationOrder(source=source, external_id=external_id,
                             order_date=_order_date(data), status="PENDENTE",
                             payload=data, reasons=[], delivered_by=data.get("delivered_by"))
    db.add(order)
    flush(db)
    r = _resolve(db, order, data)
    reasons = [*(data.get("reasons") or []), *r.reasons]
    if requested == "PENDENTE" and not data.get("reasons"):
        reasons.insert(0, "marcado para conferência pelo sistema de impressão")
    order.total, order.fee_amount, order.discount_amount = r.total, r.fee, r.discount
    order.buyer_type = r.buyer_type
    order.buyer_id = r.buyer.id if r.buyer else None
    if reasons:
        order.reasons = list(dict.fromkeys(str(x) for x in reasons))
        commit(db)
        return order, "pendente"
    _launch(db, order, r, data, None)
    commit(db)
    return order, "lancado"


# ---------------------------------------------------------------- fila do ADMIN

def list_orders(db: Session, status: str | None, start: date | None, end: date | None,
                page: int, page_size: int) -> tuple[list[IntegrationOrder], int]:
    stmt = select(IntegrationOrder)
    if status:
        stmt = stmt.where(IntegrationOrder.status == status)
    if start:
        stmt = stmt.where(IntegrationOrder.order_date >= start)
    if end:
        stmt = stmt.where(IntegrationOrder.order_date <= end)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(IntegrationOrder.order_date.desc(), IntegrationOrder.id.desc())
                       .offset((page - 1) * page_size).limit(page_size))
    return list(items), int(total)


def pending_count(db: Session) -> int:
    return int(db.scalar(select(func.count()).where(IntegrationOrder.status == "PENDENTE")) or 0)


def _get(db: Session, order_id: int) -> IntegrationOrder:
    order = db.get(IntegrationOrder, order_id)
    if order is None:
        raise NotFound("Pedido não encontrado.")
    return order


def confirm(db: Session, order_id: int, corrections: dict[str, Any], actor: CurrentUser) -> IntegrationOrder:
    """O ADMIN confere, corrige (comprador, itens, quem entregou, pagamento) e lança."""
    order = _get(db, order_id)
    if order.status != "PENDENTE":
        raise Conflict("Este pedido já foi resolvido.")
    data = {**order.payload, **{k: v for k, v in corrections.items() if v is not None}}
    if corrections.get("delivered_by"):
        order.delivered_by = corrections["delivered_by"]
    r = _resolve(db, order, data)
    blocking = [x for x in r.reasons if not x.startswith("taxa (")]
    if r.buyer is None or not r.lines or blocking:
        raise ValidationFailed("Ainda falta corrigir: " + "; ".join(blocking or ["escolha o comprador e os itens"]))
    order.payload = data
    _launch(db, order, r, data, actor.id)
    order.decided_by, order.decided_at = actor.id, clock.now()
    audit.record(db, action=AuditAction.UPDATE, entity_type="integration_order", entity_id=order.id,
                 user_id=actor.id, after={"status": "CONFIRMADO"})
    commit(db)
    return order


def discard(db: Session, order_id: int, actor: CurrentUser) -> IntegrationOrder:
    order = _get(db, order_id)
    if order.status == "CONFIRMADO":
        _undo(db, order, actor.id)
    elif order.status != "PENDENTE":
        raise Conflict("Este pedido já foi resolvido.")
    order.status = "DESCARTADO"
    order.decided_by, order.decided_at = actor.id, clock.now()
    audit.record(db, action=AuditAction.UPDATE, entity_type="integration_order", entity_id=order.id,
                 user_id=actor.id, after={"status": "DESCARTADO"})
    commit(db)
    return order


def buyer_name(db: Session, order: IntegrationOrder) -> str | None:
    if order.buyer_type is None or order.buyer_id is None:
        return None
    buyer: Company | Customer | None = (db.get(Company, order.buyer_id) if order.buyer_type == BuyerType.COMPANY
                                        else db.get(Customer, order.buyer_id))
    return buyer.name if buyer else None
