"""Importação do relatório "Dados do pedido" da 99Food (mesmo cabeçalho do arquivo real do portal)."""

import io

from openpyxl import Workbook
from sqlalchemy import select

from app.models import Cost, IntegrationOrder, Sale

HEADER = [
    "Data", "Nome do estabelecimento", "ID do loja", "Cidade", "Nome do signatário", "ID do signatário",
    "ID do pedido", "Horário do pedido", "Horário da conclusão", "Horário do cancelamento", "Tempo de pós-venda",
    "Receita de vendas", "Preço original do item", "Receita real da loja", "Despesas de marketing",
    "Despesas de comissão", "Taxas de processamento de pagamento", "Recompensas da plataforma", "Gorjeta",
    "Contagem do item", "Taxa de entrega original da loja", "Taxa de entrega paga por novos clientes",
    "ID do cliente que fez o pedido", "Quantidade de pedidos anteriores do cliente na loja", "Valor do reembolso",
    "Custo líquido da loja na oferta de entrega grátis", "Custos logísticos", "Tempo de preparo (minutos)",
    "Clicou em “Pronto para ser retirado”?", "Forma de pagamento", "Método de entrega", "Preparação atrasada?",
    "Parte responsável pelo cancelamento", "Motivos de cancelamentos por parte da loja", "Entrega verificada?",
    "Itens em falta", "Data da avaliação", "Nível de avaliação do cliente", "Conteúdo de avaliação do cliente",
    "Tag de avaliação do cliente", "Tempo para aceitação do pedido (segundos)",
    "Tempo de finalização do pedido (segundos)", "Duração da entrega (segundos)",
    "Tempo para confirmação do entregador parceiro (segundos)",
    "Tempo que o entregador parceiro levará para chegar à loja (segundos)",
    "Tempo entre o pedido ficar pronto e a chegada do entregador parceiro à loja (segundos)",
    "Tempo de espera da retirada pelo entregador parceiro (segundos)",
    "Tempo que o entregador parceiro levará para ir até o cliente (segundos)",
    "Tempo de espera do entregador parceiro pelo cliente (segundos)",
]


def row(**v):
    base = {"Data": "2026-09-30", "Nome do estabelecimento": "Marmitex", "Cidade": "Bragança Paulista",
            "Horário do pedido": "2026-09-30 11:40:00", "Forma de pagamento": "Pagamento online"}
    base.update(v)
    return [base.get(h) for h in HEADER]


def xlsx(*rows, header=HEADER):
    wb = Workbook()
    ws = wb.active
    ws.append(header)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def post(api, content, confirm=False):
    return api.client.post("/api/v1/integration/import/99food", content=content,
                           params={"confirm": str(confirm).lower()},
                           headers={**api.headers, "Content-Type": "application/octet-stream"})


OWN = row(**{"ID do pedido": "5001", "Preço original do item": 50, "Receita de vendas": 50, "Contagem do item": 2,
             "Taxa de entrega original da loja": 6, "Despesas de comissão": 5.45,
             "Taxas de processamento de pagamento": 1.79, "Despesas de marketing": 3,
             "Receita real da loja": 45.76, "Método de entrega": "Entrega própria da loja"})
APP = row(**{"ID do pedido": "5002", "Preço original do item": "R$ 40,00", "Contagem do item": 1,
             "Taxa de entrega original da loja": 7, "Despesas de comissão": -3.56,
             "Taxas de processamento de pagamento": -1.28, "Custos logísticos": -4.5,
             "Receita real da loja": "30,66", "Método de entrega": "Entrega pela plataforma 99"})
CANCELLED = row(**{"ID do pedido": "5003", "Preço original do item": 22, "Horário do cancelamento": "2026-09-30 12:00",
                   "Parte responsável pelo cancelamento": "Cliente", "Método de entrega": "Entrega própria"})
MISMATCH = row(**{"ID do pedido": "5004", "Preço original do item": 30, "Despesas de comissão": 3.27,
                  "Receita real da loja": 20, "Método de entrega": "Entrega própria"})
SPLIT = row(**{"ID do pedido": "5005", "Preço original do item": 50, "Contagem do item": 3,
               "Despesas de comissão": 5.45, "Receita real da loja": 44.55, "Método de entrega": "Retirada na loja"})


def test_preview_writes_nothing_then_import(api, db):
    content = xlsx(OWN, APP, CANCELLED, MISMATCH, SPLIT)
    prev = api.ok(post(api, content))
    assert prev["confirmed"] is False
    assert prev["summary"] == {"lancar": 3, "ignorar_cancelado": 1, "pendente": 1}
    assert db.scalar(select(IntegrationOrder).where(IntegrationOrder.external_id == "5001")) is None

    done = api.ok(post(api, content, confirm=True))
    by_id = {i["order_id"]: i for i in done["items"]}
    assert by_id["5001"]["result"] == "lancado" and by_id["5004"]["result"] == "pendente"
    assert "conferência não bateu" in by_id["5004"]["reasons"][0]

    def order(ext):
        return db.scalar(select(IntegrationOrder).where(IntegrationOrder.source == "99FOOD",
                                                        IntegrationOrder.external_id == ext))

    def sales(ext):
        return db.scalars(select(Sale).where(Sale.integration_order_id == order(ext).id,
                                             Sale.deleted_at.is_(None))).all()

    def costs(ext):
        return {c.category.name: str(c.amount) for c in db.scalars(select(Cost).where(
            Cost.integration_order_id == order(ext).id, Cost.deleted_at.is_(None)))}

    # Entrega própria: itens + taxa de entrega; taxas e marketing REAIS do relatório.
    assert sum(s.subtotal for s in sales("5001")) == 56
    assert costs("5001") == {"Taxa de aplicativo": "7.24", "Desconto / cupom": "3.00"}
    assert sales("5001")[0].customer.name == "99Food" and sales("5001")[0].sale_date.isoformat() == "2026-09-30"
    # Entregador da 99: valores negativos viram custo positivo; taxa de entrega fica com o app.
    assert sum(s.subtotal for s in sales("5002")) == 40 and costs("5002") == {"Taxa de aplicativo": "9.34"}
    # 3 itens por 50,00: preço exato (16,66 + 16,66 + 16,68), 3 marmitas.
    assert sum(s.subtotal for s in sales("5005")) == 50 and sum(s.quantity for s in sales("5005")) == 3
    assert order("5003") is None  # cancelado nunca lançado

    # Reimportar o mesmo arquivo não duplica.
    before = len(db.scalars(select(Sale).where(Sale.deleted_at.is_(None))).all())
    again = api.ok(post(api, content, confirm=True))
    assert again["summary"]["ja_importado"] == 3
    assert len(db.scalars(select(Sale).where(Sale.deleted_at.is_(None))).all()) == before

    # Relatório da semana seguinte traz o 5001 cancelado: desfaz venda e custos.
    cancelled = row(**{**dict(zip(HEADER, OWN, strict=True)), "Horário do cancelamento": "2026-09-30 13:00"})
    out = api.ok(post(api, xlsx(cancelled), confirm=True))
    assert out["items"][0]["action"] == "cancelar" and out["items"][0]["result"] == "cancelado"
    assert sales("5001") == [] and costs("5001") == {}


def test_unknown_delivery_method_goes_pending(api):
    r = row(**{"ID do pedido": "6001", "Preço original do item": 20, "Método de entrega": "Outro"})
    out = api.ok(post(api, xlsx(r), confirm=True))
    assert out["items"][0]["action"] == "pendente" and "método de entrega" in out["items"][0]["reasons"][0]


def test_wrong_files_are_refused(api):
    item_report = ["Data", "Nome do estabelecimento", "ID do loja", "Cidade", "Nome do item", "Receita do item"]
    resp = post(api, xlsx(header=item_report))
    assert resp.status_code == 422 and "Dados do pedido" in resp.json()["error"]["details"][0]["message"]
    resp = post(api, b"PK\x03\x04 isto nao e uma planilha")
    assert resp.status_code == 422 and ".xlsx" in resp.json()["error"]["details"][0]["message"]
    assert post(api, b"").status_code == 422
    # Relatório vazio (só cabeçalho), como o do portal sem vendas: nada a importar.
    assert api.ok(post(api, xlsx()))["items"] == []


def test_requires_login(client):
    assert client.post("/api/v1/integration/import/99food", content=xlsx(OWN)).status_code == 401
