"""Integração com o sistema de impressão: iFood, 99Food e WhatsApp (INTEGRACAO.md)."""

import pytest
from sqlalchemy import select

from app.models import Cost, Sale


@pytest.fixture
def key(api):
    return api.ok(api.post("/integration/keys", {"label": "Notebook da impressora"}), 201)["key"]


def send(client, key, payload, status=200):
    resp = client.post("/api/v1/integration/orders", json=payload, headers={"X-Integration-Key": key})
    assert resp.status_code == status, resp.text
    return resp.json()


def alive_sales(db, order_id):
    return db.scalars(select(Sale).where(Sale.integration_order_id == order_id, Sale.deleted_at.is_(None))).all()


def alive_costs(db, order_id):
    return db.scalars(select(Cost).where(Cost.integration_order_id == order_id, Cost.deleted_at.is_(None))).all()


IFOOD = {"source": "IFOOD", "external_id": "A-1001", "customer_name": "Maria", "delivered_by": "LOJA",
         "paid_online": True, "items": [{"kind": "MARMITA", "name": "Marmitex G", "quantity": 2, "unit_price": "22.00"},
                                        {"kind": "BEBIDA", "name": "Coca lata", "quantity": 1, "unit_price": "6.00"}]}


def test_key_required_and_revocable(client, api, key):
    assert client.post("/api/v1/integration/orders", json=IFOOD).status_code == 401
    assert client.post("/api/v1/integration/orders", json=IFOOD,
                       headers={"X-Integration-Key": "mx_errada"}).status_code == 401
    keys = api.ok(api.get("/integration/keys"))
    assert "key" not in keys[0] and keys[0]["label"] == "Notebook da impressora"
    api.ok(api.post(f"/integration/keys/{keys[0]['id']}/revoke"))
    send(client, key, IFOOD, 401)


def test_ifood_own_delivery_paid_online(client, api, key, db):
    out = send(client, key, IFOOD)
    assert out["result"] == "lancado" and out["status"] == "CONFIRMADO"
    sales = alive_sales(db, out["id"])
    assert sorted((s.product_kind, s.quantity, str(s.subtotal)) for s in sales) == [
        ("BEBIDA", 1, "6.00"), ("MARMITA", 2, "44.00")]
    assert {s.payment_status for s in sales} == {"PAGO"} and {s.delivery_type for s in sales} == {"ENTREGA"}
    assert sales[0].customer.name == "iFood"
    [cost] = alive_costs(db, out["id"])
    assert str(cost.amount) == "7.60"  # 12% de 50,00 + 3,2% de 50,00 (pago pelo app)
    assert cost.category.name == "Taxa de aplicativo" and cost.cost_date.isoformat() == "2026-09-30"

    again = send(client, key, IFOOD)  # reimpressão: não duplica
    assert again["result"] == "duplicado" and again["id"] == out["id"]
    assert len(alive_sales(db, out["id"])) == 2

    by_buyer = api.ok(api.get("/dashboard/by-buyer", params={"period": "today"}))
    assert any(i["buyer"]["name"] == "iFood" and i["revenue"] == "50.00" for i in by_buyer["items"])


def test_99food_app_delivery_with_freight(client, key, db):
    out = send(client, key, {"source": "99FOOD", "external_id": "99-7", "delivered_by": "APP", "paid_online": False,
                             "app_delivery_fee": "5.00",
                             "items": [{"kind": "MARMITA", "quantity": 2, "unit_price": "20.00"}]})
    [cost] = alive_costs(db, out["id"])
    assert str(cost.amount) == "8.56"  # 8,9% de 40,00 + frete 5,00 (sem taxa de pagamento)
    assert "entregador do app" in cost.description


def test_unknown_delivery_goes_pending_then_confirm_and_discard(client, api, key, db):
    out = send(client, key, {**IFOOD, "external_id": "A-2", "delivered_by": None})
    assert out["result"] == "pendente" and "quem entregou" in out["reasons"][0]
    assert alive_sales(db, out["id"]) == []
    page = api.ok(api.get("/integration/orders", params={"status": "PENDENTE"}))
    assert page["pending"] == 1 and page["items"][0]["buyer_name"] == "iFood"

    done = api.ok(api.post(f"/integration/orders/{out['id']}/confirm", {"delivered_by": "APP"}))
    assert done["status"] == "CONFIRMADO" and done["fee_amount"] == "13.10"  # 23% + 3,2% de 50,00
    assert len(alive_sales(db, out["id"])) == 2
    assert api.post(f"/integration/orders/{out['id']}/confirm", {}).status_code == 409

    api.ok(api.post(f"/integration/orders/{out['id']}/discard"))
    assert alive_sales(db, out["id"]) == [] and alive_costs(db, out["id"]) == []


def test_haiku_doubt_stays_pending(client, key, db):
    out = send(client, key, {**IFOOD, "external_id": "A-3", "status": "PENDENTE",
                             "reasons": ["Haiku: não entendi se são 2 ou 12 marmitas"]})
    assert out["result"] == "pendente" and out["reasons"] == ["Haiku: não entendi se são 2 ou 12 marmitas"]
    assert alive_sales(db, out["id"]) == []
    # Nova versão do mesmo pedido, agora confirmada: substitui o pendente e lança.
    out2 = send(client, key, {**IFOOD, "external_id": "A-3"})
    assert out2["result"] == "lancado"


def test_cancel_undoes_sale_and_fee(client, key, db):
    out = send(client, key, {**IFOOD, "external_id": "A-4"})
    cancel = send(client, key, {"source": "IFOOD", "external_id": "A-4", "status": "CANCELADO"})
    assert cancel["result"] == "cancelado"
    assert alive_sales(db, out["id"]) == [] and alive_costs(db, out["id"]) == []


def test_whatsapp_company_via_contact_uses_combined_price(client, api, key, db):
    ray = api.ok(api.post("/companies", {"name": "Raimundo Construções"}), 201)
    api.ok(api.post("/whatsapp-contacts", {"label": "Raimundo", "buyer_type": "COMPANY", "buyer_id": ray["id"]}), 201)
    out = send(client, key, {"source": "WHATSAPP", "external_id": "wa-1", "sender": "Raimundo", "is_company": True,
                             "items": [{"kind": "MARMITA", "quantity": 20}, {"kind": "CAFE_MANHA", "quantity": 5}]})
    assert out["result"] == "lancado"
    sales = alive_sales(db, out["id"])
    assert {s.company_id for s in sales} == {ray["id"]}
    assert sorted(str(s.subtotal) for s in sales) == ["400.00", "50.00"]
    assert {s.payment_status for s in sales} == {"PENDENTE"}  # padrão da empresa
    assert alive_costs(db, out["id"]) == []  # WhatsApp não tem taxa


def test_whatsapp_unknown_company_pending_until_buyer_chosen(client, api, key, db):
    beta = api.ok(api.post("/companies", {"name": "Construtora Beta"}), 201)
    out = send(client, key, {"source": "WHATSAPP", "external_id": "wa-2", "sender": "+55 11 97777-0000",
                             "is_company": True, "items": [{"kind": "MARMITA", "quantity": 8}]})
    assert out["result"] == "pendente" and out["reasons"] == [
        "empresa não reconhecida (+55 11 97777-0000) — escolha o comprador"]
    bad = api.post(f"/integration/orders/{out['id']}/confirm", {})
    assert bad.status_code == 422
    api.ok(api.post(f"/integration/orders/{out['id']}/confirm", {"buyer_type": "COMPANY", "buyer_id": beta["id"]}))
    assert {s.company_id for s in alive_sales(db, out["id"])} == {beta["id"]}


def test_whatsapp_delivery_customer(client, key, db):
    out = send(client, key, {"source": "WHATSAPP", "external_id": "wa-3", "sender": "Ana", "paid": True,
                             "items": [{"kind": "MARMITA", "quantity": 1, "unit_price": "25.00"}]})
    [sale] = alive_sales(db, out["id"])
    assert sale.customer.name == "WhatsApp (delivery)" and sale.payment_status == "PAGO"


def test_unknown_item_and_zero_price_go_pending(client, key):
    out = send(client, key, {**IFOOD, "external_id": "A-5", "items": [{"name": "Pudim", "quantity": 1,
                                                                        "unit_price": "8.00"}]})
    assert out["result"] == "pendente" and "item não reconhecido: Pudim" in out["reasons"][0]
    out = send(client, key, {**IFOOD, "external_id": "A-6", "items": [{"kind": "MARMITA", "quantity": 1,
                                                                        "unit_price": "0"}]})
    assert out["result"] == "pendente" and "preço inválido" in out["reasons"][0]


def test_channel_fees_editable(client, api, key, db):
    chans = {c["code"]: c for c in api.ok(api.get("/integration/channels"))}
    assert chans["IFOOD"]["commission_own_pct"] == "12.00" and chans["99FOOD"]["commission_own_pct"] == "10.90"
    api.ok(api.patch("/integration/channels/IFOOD", {"commission_own_pct": "15", "payment_fee_pct": "0",
                                                     "version": chans["IFOOD"]["version"]}))
    out = send(client, key, {**IFOOD, "external_id": "A-7"})
    [cost] = alive_costs(db, out["id"])
    assert str(cost.amount) == "7.50"  # 15% de 50,00, sem taxa de pagamento


def test_dashboard_shows_what_each_app_takes(client, api, key):
    send(client, key, IFOOD)  # 50,00 bruto, 7,60 de taxa
    send(client, key, {**IFOOD, "external_id": "A-8", "delivered_by": "APP", "paid_online": False})  # 23% → 11,50
    send(client, key, {"source": "99FOOD", "external_id": "99-1", "delivered_by": "LOJA", "paid_online": False,
                       "items": [{"kind": "MARMITA", "quantity": 1, "unit_price": "20.00"}]})  # 10,9% → 2,18
    cancelled = send(client, key, {**IFOOD, "external_id": "A-9"})
    send(client, key, {"source": "IFOOD", "external_id": "A-9", "status": "CANCELADO"})  # não conta
    assert cancelled["result"] == "lancado"
    apps = {a["source"]: a for a in api.ok(api.get("/dashboard/summary", params={"period": "today"}))["apps"]}
    assert apps["IFOOD"] == {"source": "IFOOD", "name": "iFood", "orders": 2, "gross": "100.00", "fees": "19.10",
                             "coupons": "0.00", "net": "80.90", "fee_percent": "19.10"}
    assert apps["99FOOD"]["fees"] == "2.18" and apps["99FOOD"]["fee_percent"] == "10.90"
    summary = api.ok(api.get("/dashboard/summary", params={"period": "today"}))
    assert summary["apps_fees_total"] == "21.28"


def test_customer_delivery_fee_is_revenue_when_we_deliver(client, key, db):
    out = send(client, key, {"source": "WHATSAPP", "external_id": "wa-entrega", "sender": "Ana",
                             "payment_method": "PIX", "customer_delivery_fee": "5.00",
                             "items": [{"kind": "MARMITA", "name": "Marmitex G", "quantity": 2,
                                        "unit_price": "22.00"}]})
    assert out["result"] == "lancado"
    sales = alive_sales(db, out["id"])
    assert sorted((s.product.name, str(s.subtotal)) for s in sales) == [("Almoço/Janta", "44.00"),
                                                                      ("Taxa de entrega", "5.00")]
    assert {s.payment_status for s in sales} == {"PAGO"} and "Pix" in sales[0].notes

    # iFood com entrega nossa: a taxa de entrega é receita, mas a comissão é só sobre os itens.
    out = send(client, key, {**IFOOD, "external_id": "A-entrega", "paid_online": False,
                             "customer_delivery_fee": "6.00"})
    assert sum(s.subtotal for s in alive_sales(db, out["id"])) == 56
    assert str(alive_costs(db, out["id"])[0].amount) == "6.00"  # 12% de 50,00

    # Entregador do app: a taxa de entrega fica com o app, não entra como venda nossa.
    out = send(client, key, {**IFOOD, "external_id": "A-app", "delivered_by": "APP", "customer_delivery_fee": "6.00"})
    assert sum(s.subtotal for s in alive_sales(db, out["id"])) == 50


def test_delivery_fee_item_hidden_from_day_sheet(api, client, key):
    send(client, key, {"source": "WHATSAPP", "external_id": "wa-x", "sender": "Bia", "paid": True,
                       "customer_delivery_fee": "4.00",
                       "items": [{"kind": "MARMITA", "quantity": 1, "unit_price": "20"}]})
    names = [p["name"] for p in api.ok(api.get("/products", params={"active": "true"}))["items"]]
    assert "Taxa de entrega" not in names


def test_order_exactly_as_printing_system_sends(client, key, db):
    """Corpo como o src/b2b.js do sistema de impressão monta (com order_date, reasons vazio, notes...)."""
    body = {"source": "WHATSAPP", "external_id": "WA-20260930-001", "status": "CONFIRMADO", "reasons": [],
            "order_date": "2026-09-30", "customer_name": "Carlos", "customer_phone": "11988887777",
            "items": [{"kind": "MARMITA", "name": "Marmita G bife | sem feijão", "quantity": 2, "unit_price": "32.00"},
                      {"kind": "BEBIDA", "name": "Coca-Cola lata", "quantity": 1, "unit_price": "6.00"}],
            "customer_delivery_fee": "5.00", "payment_method": "DINHEIRO",
            "notes": "Rua Santa Clara, 200 - Centro | troco para 100.00", "sender": "Carlos", "delivery": True}
    out = send(client, key, body)
    assert out["result"] == "lancado"
    sales = alive_sales(db, out["id"])
    assert sum(s.subtotal for s in sales) == 75 and {s.sale_date.isoformat() for s in sales} == {"2026-09-30"}
    assert send(client, key, body)["result"] == "duplicado"
    # data passada também vale; data futura fica pendente
    out = send(client, key, {**body, "external_id": "WA-1", "order_date": "2026-09-28"})
    assert {s.sale_date.isoformat() for s in alive_sales(db, out["id"])} == {"2026-09-28"}
    out = send(client, key, {**body, "external_id": "WA-2", "order_date": "2026-10-01"})
    assert out["result"] == "pendente" and "data do pedido no futuro" in out["reasons"]
    # cancelamento de um pedido que nunca chegou, com data
    assert send(client, key, {"source": "IFOOD", "external_id": "X-9", "status": "CANCELADO",
                              "order_date": "2026-09-30", "items": []})["result"] == "cancelado"


def test_coupon_found_from_order_total(client, api, key, db):
    # Itens 50,00 + entrega 6,00 (nossa) = 56,00; cliente pagou 46,00 → 10,00 de desconto.
    base = {**IFOOD, "paid_online": False, "customer_delivery_fee": "6.00"}
    out = send(client, key, {**base, "external_id": "C-1", "order_total": "46.00"})
    assert out["result"] == "lancado"
    assert sum(s.subtotal for s in alive_sales(db, out["id"])) == 56  # venda pelo valor cheio
    costs = {c.category.name: str(c.amount) for c in alive_costs(db, out["id"])}
    assert costs == {"Taxa de aplicativo": "6.00", "Desconto / cupom": "10.00"}

    # Cupom de 10,00 com 4,00 bancados pelo iFood: o restaurante perde só 6,00.
    out = send(client, key, {**base, "external_id": "C-2", "order_total": "46.00", "app_funded_discount": "4.00"})
    assert {c.category.name: str(c.amount) for c in alive_costs(db, out["id"])}["Desconto / cupom"] == "6.00"

    # Total maior que itens + entrega (taxa de serviço do app cobrada do cliente): não é cupom.
    out = send(client, key, {**base, "external_id": "C-3", "order_total": "57.99"})
    assert [c.category.name for c in alive_costs(db, out["id"])] == ["Taxa de aplicativo"]

    # Sem total: não dá para saber, nenhum cupom.
    out = send(client, key, {**base, "external_id": "C-4"})
    assert [c.category.name for c in alive_costs(db, out["id"])] == ["Taxa de aplicativo"]

    # Cancelar desfaz também o cupom.
    send(client, key, {"source": "IFOOD", "external_id": "C-1", "status": "CANCELADO"})
    assert alive_costs(db, out["id"] - 3) == []

    apps = {a["source"]: a for a in api.ok(api.get("/dashboard/summary", params={"period": "today"}))["apps"]}
    assert apps["IFOOD"]["coupons"] == "6.00" and apps["IFOOD"]["fees"] == "18.00"
    assert apps["IFOOD"]["net"] == "144.00"  # 168,00 − 18,00 − 6,00
    orders = api.ok(api.get("/integration/orders", params={"status": "CONFIRMADO"}))["items"]
    assert {o["external_id"]: o["discount_amount"] for o in orders}["C-2"] == "6.00"
