"""Importação do relatório "Dados do pedido" do portal da 99Food (INTEGRACAO.md seção 8).

O portal exporta uma planilha .xlsx com uma linha por pedido. Cada pedido vira, no B2B:
* venda no cliente 99Food pelo preço original dos itens (+ taxa de entrega, quando a entrega é nossa);
* custo "Taxa de aplicativo" = comissão + processamento do pagamento + logística, com os valores REAIS cobrados;
* custo "Desconto / cupom" = marketing pago pela loja + entrega grátis bancada pela loja + reembolso.

Conferência: venda − taxa − cupom deve bater (±R$ 0,05) com a "Receita real da loja" do relatório; se não
bater, o pedido fica pendente para o dono olhar. Pedido cancelado não entra (e desfaz se já tinha entrado).
Reimportar o mesmo arquivo nunca duplica nada (origem + ID do pedido).
"""

import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import ValidationFailed
from app.models import IntegrationOrder
from app.services import integration_service as integration
from app.services.financial_engine import ZERO

MAX_BYTES = 5 * 1024 * 1024
TOLERANCE = Decimal("0.05")
SOURCE = "99FOOD"

# Colunas usadas (nome normalizado → chave interna). Demais colunas do relatório são ignoradas.
COLUMNS = {
    "id do pedido": "order_id",
    "data": "date",
    "horario do pedido": "ordered_at",
    "horario do cancelamento": "cancelled_at",
    "parte responsavel pelo cancelamento": "cancelled_by",
    "receita de vendas": "sales_revenue",
    "preco original do item": "items_price",
    "receita real da loja": "store_net",
    "despesas de marketing": "marketing",
    "despesas de comissao": "commission",
    "taxas de processamento de pagamento": "payment_fee",
    "recompensas da plataforma": "platform_rewards",
    "gorjeta": "tip",
    "contagem do item": "item_count",
    "taxa de entrega original da loja": "delivery_fee",
    "valor do reembolso": "refund",
    "custo liquido da loja na oferta de entrega gratis": "free_delivery_cost",
    "custos logisticos": "logistics",
    "forma de pagamento": "payment_method",
    "metodo de entrega": "delivery_method",
}
REQUIRED = ("order_id", "date", "items_price")


def _norm(text: Any) -> str:
    s = unicodedata.normalize("NFD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s)).strip()


def _money(value: Any) -> Decimal:
    """Aceita número ou texto ("R$ 1.234,56", "-12,30", "12.30"). Vazio = 0."""
    if value is None or value == "":
        return ZERO
    if isinstance(value, int | float | Decimal):
        return Decimal(str(value)).quantize(ZERO)
    s = str(value).replace("R$", "").replace(" ", "").replace(" ", "").strip()
    if not s or s in ("-", "--"):
        return ZERO
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return Decimal(s).quantize(ZERO)
    except InvalidOperation as exc:
        raise ValueError(f"valor inválido: {value!r}") from exc


def _br(value: Decimal) -> str:
    return f"R$ {value:.2f}".replace(".", ",")


def _date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, int | float) and 20000 < value < 80000:  # número de série do Excel
        return date.fromordinal(date(1899, 12, 30).toordinal() + int(value))
    s = re.split(r"[ T]", str(value or "").strip(), maxsplit=1)[0]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"data inválida: {value!r}")


def _delivered_by(method: Any) -> str | None:
    """Método de entrega → LOJA (nossa entrega/retirada) ou APP (entregador da 99). Desconhecido → None."""
    n = _norm(method)
    if not n:
        return None
    if any(w in n for w in ("loja", "propri", "estabelecimento", "restaurante", "retirada", "merchant", "self")):
        return "LOJA"
    if any(w in n for w in ("99", "plataforma", "parceiro", "entregador", "platform", "rider")):
        return "APP"
    return None


def _split_items(total: Decimal, qty: int) -> list[dict[str, Any]]:
    """Divide o valor dos itens em linhas com preço exato: (qtd − 1) × preço + 1 × resto."""
    if qty <= 1:
        return [{"kind": "MARMITA", "name": "Pedido 99Food", "quantity": 1, "unit_price": str(total)}]
    unit = (total / qty).quantize(ZERO, rounding=ROUND_DOWN)
    last = total - unit * (qty - 1)
    if last == unit:
        return [{"kind": "MARMITA", "name": "Pedido 99Food", "quantity": qty, "unit_price": str(unit)}]
    return [{"kind": "MARMITA", "name": "Pedido 99Food", "quantity": qty - 1, "unit_price": str(unit)},
            {"kind": "MARMITA", "name": "Pedido 99Food", "quantity": 1, "unit_price": str(last)}]


@dataclass
class Row:
    line: int
    order_id: str
    order_date: date | None = None
    cancelled: bool = False
    items_price: Decimal = ZERO
    delivery_fee: Decimal = ZERO
    delivered_by: str | None = None
    fee: Decimal = ZERO
    discount: Decimal = ZERO
    store_net: Decimal | None = None
    quantity: int = 1
    payment_method: str | None = None
    reasons: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def gross(self) -> Decimal:
        return self.items_price + (self.delivery_fee if self.delivered_by != "APP" else ZERO)

    @property
    def expected_net(self) -> Decimal:
        return self.gross - self.fee - self.discount


def read_report(content: bytes) -> list[Row]:
    if not content:
        raise ValidationFailed("Arquivo vazio.", field="file")
    if len(content) > MAX_BYTES:
        raise ValidationFailed("Arquivo grande demais (máximo 5 MB).", field="file")
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:  # arquivo que não é .xlsx
        raise ValidationFailed("Não consegui abrir o arquivo. Envie o .xlsx baixado do portal da 99Food "
                               "(extraia do .zip antes).", field="file") from exc
    ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = next(rows, None)
    if not header:
        raise ValidationFailed("A planilha está vazia.", field="file")
    index: dict[str, int] = {}
    for i, name in enumerate(header):
        key = COLUMNS.get(_norm(name))
        if key and key not in index:
            index[key] = i
    missing = [k for k in REQUIRED if k not in index]
    if missing:
        raise ValidationFailed("Este não é o relatório \"Dados do pedido\" da 99Food (faltam as colunas "
                               "ID do pedido, Data e Preço original do item).", field="file")

    def get(values: tuple[Any, ...], key: str) -> Any:
        i = index.get(key)
        return values[i] if i is not None and i < len(values) else None

    out: list[Row] = []
    for n, values in enumerate(rows, start=2):
        if not values or all(v in (None, "") for v in values):
            continue
        order_id = str(get(values, "order_id") or "").strip()
        if order_id.endswith(".0"):
            order_id = order_id[:-2]
        row = Row(line=n, order_id=order_id)
        out.append(row)
        if not order_id:
            row.error = "linha sem ID do pedido"
            continue
        try:
            row.order_date = _date(get(values, "date") or get(values, "ordered_at"))
            row.cancelled = bool(str(get(values, "cancelled_at") or "").strip()
                                 or str(get(values, "cancelled_by") or "").strip())
            row.items_price = abs(_money(get(values, "items_price")) or _money(get(values, "sales_revenue")))
            row.delivery_fee = abs(_money(get(values, "delivery_fee")))
            row.delivered_by = _delivered_by(get(values, "delivery_method"))
            # Despesas podem vir negativas no relatório: o custo é sempre o valor absoluto.
            row.fee = sum((abs(_money(get(values, k))) for k in ("commission", "payment_fee", "logistics")), ZERO)
            row.discount = sum((abs(_money(get(values, k))) for k in ("marketing", "free_delivery_cost", "refund")),
                               ZERO)
            net = get(values, "store_net")
            row.store_net = None if net in (None, "") else _money(net)
            count = get(values, "item_count")
            row.quantity = max(1, int(Decimal(str(count)))) if count not in (None, "") else 1
            row.payment_method = str(get(values, "payment_method") or "").strip() or None
        except (ValueError, InvalidOperation) as exc:
            row.error = str(exc)
            continue
        if row.cancelled:
            continue
        if row.items_price <= 0:
            row.reasons.append("pedido sem valor de itens")
        if row.delivered_by is None:
            row.reasons.append(f"método de entrega não reconhecido ({get(values, 'delivery_method') or 'vazio'}) "
                               f"— informe se foi entrega nossa ou do entregador da 99")
        if row.store_net is not None and abs(row.expected_net - row.store_net) > TOLERANCE:
            row.reasons.append(f"conferência não bateu: venda {_br(row.gross)} − taxa {_br(row.fee)} − cupom "
                               f"{_br(row.discount)} = {_br(row.expected_net)}, mas a 99Food informa receita real "
                               f"de {_br(row.store_net)}")
    return out


def _payload(row: Row) -> dict[str, Any]:
    data: dict[str, Any] = {
        "source": SOURCE, "external_id": row.order_id, "order_date": row.order_date.isoformat() if row.order_date
        else None, "items": _split_items(row.items_price, row.quantity),
        "real_fee": str(row.fee), "real_discount": str(row.discount),
        "customer_delivery_fee": str(row.delivery_fee), "notes": "Importado do relatório da 99Food"
        + (f" · {row.payment_method}" if row.payment_method else ""),
    }
    if row.delivered_by:
        data["delivered_by"] = row.delivered_by
    if row.reasons:
        data["status"] = "PENDENTE"
        data["reasons"] = row.reasons
    return data


def import_report(db: Session, content: bytes, confirm: bool) -> dict[str, Any]:
    """Prévia (confirm=False, não grava nada) ou importação (confirm=True)."""
    rows = read_report(content)
    existing = {o.external_id: o for o in db.scalars(select(IntegrationOrder).where(
        IntegrationOrder.source == SOURCE, IntegrationOrder.external_id.in_([r.order_id for r in rows if r.order_id])))}
    items: list[dict[str, Any]] = []
    for row in rows:
        current = existing.get(row.order_id)
        if row.error:
            action = "erro"
        elif row.cancelled:
            action = "cancelar" if current and current.status in ("CONFIRMADO", "PENDENTE") else "ignorar_cancelado"
        elif current is not None and current.status != "PENDENTE":
            action = "ja_importado"
        elif row.order_date and row.order_date > clock.today():
            action = "erro"
            row.error = "data no futuro"
        else:
            action = "pendente" if row.reasons else "lancar"
        result = None
        if confirm and action in ("lancar", "pendente", "cancelar"):
            payload = {"source": SOURCE, "external_id": row.order_id, "status": "CANCELADO"} \
                if action == "cancelar" else _payload(row)
            if action == "cancelar" and row.order_date:
                payload["order_date"] = row.order_date.isoformat()
            _, result = integration.receive(db, payload)
        items.append({
            "line": row.line, "order_id": row.order_id, "date": row.order_date, "action": action,
            "result": result, "gross": row.gross if not row.error else ZERO, "fee": row.fee, "discount": row.discount,
            "store_net": row.store_net, "delivered_by": row.delivered_by, "quantity": row.quantity,
            "reasons": row.reasons, "error": row.error,
        })
    summary: dict[str, int] = {}
    for item in items:
        action_name = str(item["action"])
        summary[action_name] = summary.get(action_name, 0) + 1
    return {"confirmed": confirm, "summary": summary, "items": items}
