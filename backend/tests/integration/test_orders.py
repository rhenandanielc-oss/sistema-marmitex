"""Pedidos do Dia, itens, preço combinado e WhatsApp."""

from sqlalchemy import select

from app.models import AuditLog, Sale

DAY = "2026-09-30"


def _products(api) -> dict[str, dict]:
    return {p["kind"]: p for p in api.ok(api.get("/products"))["items"]}


def _row(day: dict, buyer: dict, btype: str = "COMPANY") -> dict:
    return next(r for r in day["rows"] if r["buyer"]["type"] == btype and r["buyer"]["id"] == buyer["id"])


def _save(api, rows, day=DAY, status=200):
    return api.ok(api.put("/orders/day", {"date": day, "rows": rows}), status)


def test_seeded_products(api):
    p = _products(api)
    assert set(p) == {"MARMITA", "CAFE_MANHA", "CAFE_TARDE", "BEBIDA", "OUTRO"}
    assert p["OUTRO"]["name"] == "Taxa de entrega" and not p["OUTRO"]["is_active"]  # 0007, usado pela integração
    assert p["MARMITA"]["name"] == "Almoço/Janta"
    assert p["BEBIDA"]["default_price"] == "0.00"


def test_day_sheet_save_only_differences(api, db):
    p = _products(api)
    alfa = api.ok(api.post("/companies", {"name": "Alfa"}), 201)
    meal, cafe = str(p["MARMITA"]["id"]), str(p["CAFE_MANHA"]["id"])
    day = _save(api, [{"buyer_type": "COMPANY", "buyer_id": alfa["id"], "quantities": {meal: 20, cafe: 5}}])
    row = _row(day, alfa)
    assert row["quantities"] == {meal: 20, cafe: 5}
    assert row["total"] == "450.00"  # 20×20 + 5×10
    assert day["totals"]["quantities"][meal] == 20
    assert day["rows"][0]["buyer"]["id"] == alfa["id"]  # quem tem pedido no dia aparece primeiro

    # Salvar de novo com o mesmo valor não cria nada (idempotente).
    count = db.scalar(select(AuditLog.id).order_by(AuditLog.id.desc()).limit(1))
    _save(api, [{"buyer_type": "COMPANY", "buyer_id": alfa["id"], "quantities": {meal: 20, cafe: 5}}])
    assert db.scalar(select(AuditLog.id).order_by(AuditLog.id.desc()).limit(1)) == count

    # Aumentar atualiza a mesma linha; zerar exclui.
    day = _save(api, [{"buyer_type": "COMPANY", "buyer_id": alfa["id"], "quantities": {meal: 23, cafe: 0}}])
    assert _row(day, alfa)["quantities"] == {meal: 23}
    alive = db.scalars(select(Sale).where(Sale.company_id == alfa["id"], Sale.deleted_at.is_(None))).all()
    assert [(s.quantity, s.subtotal) for s in alive] == [(23, 460)]


def test_reduce_across_lines_from_newest(api, db):
    p = _products(api)
    alfa = api.ok(api.post("/companies", {"name": "Alfa"}), 201)
    for qty in (10, 5):
        api.ok(api.post("/sales", {"buyer_type": "COMPANY", "company_id": alfa["id"], "unit_price": "20.00",
                                    "quantity": qty}), 201)
    meal = str(p["MARMITA"]["id"])
    day = _save(api, [{"buyer_type": "COMPANY", "buyer_id": alfa["id"], "quantities": {meal: 8}}])
    assert _row(day, alfa)["quantities"] == {meal: 8}
    alive = db.scalars(select(Sale).where(Sale.company_id == alfa["id"], Sale.deleted_at.is_(None))).all()
    assert [s.quantity for s in alive] == [8]


def test_buyer_price_and_gift(api):
    p = _products(api)
    alfa = api.ok(api.post("/companies", {"name": "Alfa"}), 201)
    meal, cafe, refri = (str(p[k]["id"]) for k in ("MARMITA", "CAFE_TARDE", "BEBIDA"))
    prices = api.ok(api.put("/buyer-prices", {"buyer_type": "COMPANY", "buyer_id": alfa["id"], "prices": [
        {"product_id": int(meal), "unit_price": "18.50"}, {"product_id": int(cafe), "unit_price": None}]}))
    eff = {str(r["product"]["id"]): r for r in prices}
    assert eff[meal]["effective_price"] == "18.50" and eff[meal]["custom_price"] == "18.50"
    assert eff[cafe]["custom_price"] is None and eff[cafe]["effective_price"] == "10.00"

    day = _save(api, [{"buyer_type": "COMPANY", "buyer_id": alfa["id"],
                       "quantities": {meal: 10, refri: 2}}])
    row = _row(day, alfa)
    assert row["prices"][meal] == "18.50"
    assert row["total"] == "185.00"  # refrigerante é brinde

    # Refrigerante cobrado: preço informado na folha.
    day = _save(api, [{"buyer_type": "COMPANY", "buyer_id": alfa["id"], "quantities": {meal: 10, refri: 2},
                       "prices": {refri: "6.00"}}])
    assert _row(day, alfa)["total"] == "197.00"

    # Marmita não pode ter preço zero.
    resp = api.put("/orders/day", {"date": DAY, "rows": [{"buyer_type": "COMPANY", "buyer_id": alfa["id"],
                                                          "quantities": {meal: 10}, "prices": {meal: "0"}}]})
    assert resp.status_code == 422


def test_payment_status_and_defaults(api):
    p = _products(api)
    meal = str(p["MARMITA"]["id"])
    joao = api.ok(api.post("/customers", {"name": "João", "default_payment_status": "PAGO"}), 201)
    assert joao["default_payment_status"] == "PAGO"
    day = _save(api, [{"buyer_type": "CUSTOMER", "buyer_id": joao["id"], "quantities": {meal: 1}}])
    row = _row(day, joao, "CUSTOMER")
    assert row["payment_status"] == "PAGO" and row["pending"] == "0.00"
    day = _save(api, [{"buyer_type": "CUSTOMER", "buyer_id": joao["id"], "quantities": {meal: 1},
                       "payment_status": "PENDENTE"}])
    assert _row(day, joao, "CUSTOMER")["pending"] == "20.00"


def test_future_date_and_inactive_buyer(api):
    p = _products(api)
    meal = str(p["MARMITA"]["id"])
    alfa = api.ok(api.post("/companies", {"name": "Alfa"}), 201)
    assert api.get("/orders/day", params={"date": "2026-10-01"}).status_code == 422
    resp = api.put("/orders/day", {"date": "2026-10-01", "rows": []})
    assert resp.status_code == 422
    api.ok(api.post(f"/companies/{alfa['id']}/deactivate", {"version": alfa["version"]}))
    resp = api.put("/orders/day", {"date": DAY, "rows": [{"buyer_type": "COMPANY", "buyer_id": alfa["id"],
                                                          "quantities": {meal: 3}}]})
    assert resp.status_code == 422


def test_previous_day_for_repeat(api):
    p = _products(api)
    meal = str(p["MARMITA"]["id"])
    alfa = api.ok(api.post("/companies", {"name": "Alfa"}), 201)
    _save(api, [{"buyer_type": "COMPANY", "buyer_id": alfa["id"], "quantities": {meal: 17}}], day="2026-09-28")
    day = api.ok(api.get("/orders/day"))
    assert day["date"] == DAY
    assert day["previous"]["date"] == "2026-09-28"
    assert day["previous"]["rows"] == [{"buyer_type": "COMPANY", "buyer_id": alfa["id"], "quantities": {meal: 17}}]


def test_financial_rules_with_items(api):
    p = _products(api)
    meal, cafe, refri = (str(p[k]["id"]) for k in ("MARMITA", "CAFE_MANHA", "BEBIDA"))
    alfa = api.ok(api.post("/companies", {"name": "Alfa"}), 201)
    _save(api, [{"buyer_type": "COMPANY", "buyer_id": alfa["id"], "quantities": {meal: 10, cafe: 4, refri: 3}}])
    summary = api.ok(api.get("/dashboard/summary", params={"period": "today"}))
    assert summary["revenue"] == "240.00"  # 10×20 + 4×10 + 3 brindes
    assert summary["quantity"] == 10  # marmitas: só Almoço/Janta
    assert summary["sales_count"] == 1  # um pedido (comprador × dia), mesmo com 3 itens
    assert summary["average_price_per_meal"] == "20.00"  # receita de marmitas ÷ marmitas
    items = {i["kind"]: i for i in summary["items"]}
    assert items["MARMITA"]["quantity"] == 10
    assert items["BEBIDA"]["gift_quantity"] == 3


def test_products_crud(api):
    created = api.ok(api.post("/products", {"name": "Suco", "kind": "BEBIDA", "default_price": "0"}), 201)
    assert created["is_active"]
    upd = api.ok(api.patch(f"/products/{created['id']}", {"default_price": "5.00", "version": created["version"]}))
    assert upd["default_price"] == "5.00"
    off = api.ok(api.post(f"/products/{created['id']}/deactivate", {"version": upd["version"]}))
    assert not off["is_active"]
    assert api.post("/products", {"name": "suco", "kind": "BEBIDA", "default_price": "0"}).status_code == 409
    bad = api.post("/products", {"name": "Marmita P", "kind": "MARMITA", "default_price": "0"})
    assert bad.status_code == 422


def test_whatsapp_parse_contacts_and_unknown(api):
    p = _products(api)
    meal, cafe = str(p["MARMITA"]["id"]), str(p["CAFE_MANHA"]["id"])
    raimundo = api.ok(api.post("/companies", {"name": "Raimundo Construções"}), 201)
    api.ok(api.post("/whatsapp-contacts", {"label": "Raimundo", "buyer_type": "COMPANY",
                                           "buyer_id": raimundo["id"]}), 201)
    api.ok(api.post("/whatsapp-contacts", {"label": "+55 11 97777-1111", "buyer_type": "COMPANY",
                                           "buyer_id": raimundo["id"]}), 201)
    text = ("[07:10, 30/09/2026] Raimundo: 20 almoço e 5 café da manhã\n"
            "[07:30, 30/09/2026] 11 97777-1111: 3 almoço\n"
            "[08:00, 30/09/2026] +55 21 99999-0000: 2 marmita\n"
            "[08:05, 30/09/2026] Raimundo: bom dia\n"
            "[18:00, 29/09/2026] Raimundo: 15 almoço\n")
    out = api.ok(api.post("/orders/parse-whatsapp", {"date": DAY, "text": text}))
    entries = out["entries"]
    unknown = next(e for e in entries if e["buyer"] is None)
    assert unknown["phone"] == "21999990000" and unknown["status"] == "review"
    assert "21999990000" in unknown["reasons"][0]
    mine = [e for e in entries if e["buyer"] and e["buyer"]["id"] == raimundo["id"]]
    assert len(mine) == 2  # dono e funcionário: conferir se soma
    assert all(e["status"] == "review" for e in mine)
    owner = next(e for e in mine if e["sender"] == "Raimundo")
    assert owner["quantities"] == {meal: 20, cafe: 5}
    reasons = {i["reason"] for i in out["ignored"]}
    assert reasons == {"sem pedido identificado", "mensagem de outro dia"}
    # nada é gravado ao ler
    assert api.ok(api.get("/orders/day"))["totals"]["revenue"] == "0.00"


def test_contacts_crud(api):
    alfa = api.ok(api.post("/companies", {"name": "Alfa"}), 201)
    c = api.ok(api.post("/whatsapp-contacts", {"label": "Zé da Alfa", "buyer_type": "COMPANY",
                                               "buyer_id": alfa["id"]}), 201)
    assert api.post("/whatsapp-contacts", {"label": "ze da alfa", "buyer_type": "COMPANY",
                                           "buyer_id": alfa["id"]}).status_code == 409
    listed = api.ok(api.get("/whatsapp-contacts", params={"buyer_type": "COMPANY", "buyer_id": alfa["id"]}))
    assert [x["label"] for x in listed] == ["Zé da Alfa"]
    api.ok(api.delete(f"/whatsapp-contacts/{c['id']}"), 204)
    assert api.ok(api.get("/whatsapp-contacts")) == []
