"""Cadastro rápido de empresa: nome, telefone, local e preços (almoço/janta e cafés)."""

from sqlalchemy import func, select

from app.models import Company


def test_create_with_prices_and_list_shows_them(api):
    c = api.ok(api.post("/companies", {"name": "Raimundo Construções", "phone": "11 98888-7777",
                                       "location": "Obra Jardim", "prices": {"MARMITA": "18.50",
                                                                            "CAFE_MANHA": "8.00"}}), 201)
    assert c["prices"] == {"MARMITA": "18.50", "CAFE_MANHA": "8.00", "CAFE_TARDE": None}
    listed = api.ok(api.get("/companies"))["items"][0]
    assert listed["prices"]["MARMITA"] == "18.50"
    # O preço vale nos Pedidos do Dia.
    day = api.ok(api.get("/orders/day"))
    meal = next(p for p in day["products"] if p["kind"] == "MARMITA")
    row = next(r for r in day["rows"] if r["buyer"]["id"] == c["id"])
    assert row["prices"][str(meal["id"])] == "18.50"


def test_update_only_sent_prices_and_null_restores_default(api):
    c = api.ok(api.post("/companies", {"name": "Alfa", "prices": {"MARMITA": "19.00", "CAFE_TARDE": "7.00"}}), 201)
    c = api.ok(api.patch(f"/companies/{c['id']}", {"prices": {"MARMITA": "20.50"}, "version": c["version"]}))
    assert c["prices"] == {"MARMITA": "20.50", "CAFE_MANHA": None, "CAFE_TARDE": "7.00"}
    c = api.ok(api.patch(f"/companies/{c['id']}", {"prices": {"CAFE_TARDE": None}, "version": c["version"]}))
    assert c["prices"]["CAFE_TARDE"] is None
    # Editar sem mandar preços não mexe neles.
    c = api.ok(api.patch(f"/companies/{c['id']}", {"phone": "1133334444", "version": c["version"]}))
    assert c["prices"]["MARMITA"] == "20.50"


def test_invalid_price_creates_nothing(api, db):
    resp = api.post("/companies", {"name": "Beta", "prices": {"MARMITA": "0"}})
    assert resp.status_code == 422
    resp = api.post("/companies", {"name": "Beta", "prices": {"JANTA": "10.00"}})
    assert resp.status_code == 422
    assert db.scalar(select(func.count()).select_from(Company).where(Company.name == "Beta")) == 0


def test_only_name_is_required(api):
    c = api.ok(api.post("/companies", {"name": "Gama"}), 201)
    assert c["default_delivery_type"] == "OBRA" and c["billing_cycle"] == "MENSAL"
    assert c["prices"] == {"MARMITA": None, "CAFE_MANHA": None, "CAFE_TARDE": None}


def test_failure_inside_save_rolls_back_company(api, db):
    cafe = next(p for p in api.ok(api.get("/products"))["items"] if p["kind"] == "CAFE_TARDE")
    api.ok(api.post(f"/products/{cafe['id']}/deactivate", {"version": cafe["version"]}))
    resp = api.post("/companies", {"name": "Delta", "prices": {"MARMITA": "18.00", "CAFE_TARDE": "7.00"}})
    assert resp.status_code == 422 and "Itens" in resp.json()["error"]["details"][0]["message"]
    assert db.scalar(select(func.count()).select_from(Company).where(Company.name == "Delta")) == 0
