from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from alembic import command
from app.models import Base
from tests.conftest import TEST_DATABASE_URL, alembic_config, recreate_database

MIGRATION_DB_URL = make_url(TEST_DATABASE_URL).set(database="marmitex_migrations_test").render_as_string(
    hide_password=False)


def test_upgrade_downgrade_upgrade_and_models_match():
    recreate_database(MIGRATION_DB_URL)
    cfg = alembic_config(url=MIGRATION_DB_URL)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    engine = create_engine(MIGRATION_DB_URL)
    try:
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
            assert diff == [], f"Modelos e migrations divergem: {diff}"
            seeded = conn.execute(text("SELECT name, cost_type FROM cost_categories ORDER BY id")).all()
    finally:
        engine.dispose()
    assert len(seeded) == 12  # 10 iniciais + "Taxa de aplicativo" (0006) + "Desconto / cupom" (0008)
    assert ("Ingredientes", "CUSTO_DIARIO") in seeded
    assert ("Aluguel", "CUSTO_FIXO") in seeded
    assert sum(1 for _, t in seeded if t == "CUSTO_FIXO") == 5


def _model_check_names() -> set[str]:
    from sqlalchemy import CheckConstraint

    names = set()
    for table in Base.metadata.tables.values():
        for c in table.constraints:
            if isinstance(c, CheckConstraint):
                names.add(str(c.name))
    return names


def test_check_constraint_names_match_models():
    recreate_database(MIGRATION_DB_URL)
    command.upgrade(alembic_config(url=MIGRATION_DB_URL), "head")
    engine = create_engine(MIGRATION_DB_URL)
    try:
        with engine.connect() as conn:
            db_names = set(conn.execute(text(
                "SELECT conname FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace "
                "WHERE contype = 'c' AND nspname = 'public'"
            )).scalars())
    finally:
        engine.dispose()
    assert db_names == _model_check_names()


def test_0005_converts_existing_sales_and_seeds_prices():
    recreate_database(MIGRATION_DB_URL)
    cfg = alembic_config(url=MIGRATION_DB_URL)
    command.upgrade(cfg, "0004")
    engine = create_engine(MIGRATION_DB_URL)
    try:
        with engine.begin() as conn:
            company_id = conn.execute(text("INSERT INTO companies (name) VALUES ('Raimundo') RETURNING id")).scalar()
            for day, price in (("2026-11-01", "18.00"), ("2026-11-10", "19.50")):
                conn.execute(text(
                    "INSERT INTO sales (buyer_type, company_id, sale_date, unit_price, quantity, subtotal) "
                    f"VALUES ('COMPANY', {company_id}, '{day}', {price}, 10, {price} * 10)"))
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            kinds = conn.execute(text("SELECT DISTINCT product_kind FROM sales")).scalars().all()
            price = conn.execute(text(
                "SELECT bp.unit_price FROM buyer_prices bp JOIN products p ON p.id = bp.product_id "
                f"WHERE bp.company_id = {company_id} AND p.kind = 'MARMITA'")).scalar()
            products = conn.execute(text("SELECT name, kind, default_price FROM products ORDER BY sort_order")).all()
        command.downgrade(cfg, "0004")
        command.upgrade(cfg, "head")
    finally:
        engine.dispose()
    assert kinds == ["MARMITA"]
    assert str(price) == "19.50"  # preço da venda mais recente
    assert [(n, k) for n, k, _ in products[:4]] == [
        ("Almoço/Janta", "MARMITA"), ("Café da manhã", "CAFE_MANHA"), ("Café da tarde", "CAFE_TARDE"),
        ("Refrigerante", "BEBIDA")]
    assert str(products[3][2]) == "0.00"  # refrigerante: brinde por padrão
