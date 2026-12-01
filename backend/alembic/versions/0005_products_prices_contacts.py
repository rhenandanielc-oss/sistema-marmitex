"""products, buyer prices, whatsapp contacts and default payment

* products: itens vendidos (Almoço/Janta, Café da manhã, Café da tarde, Refrigerante), cadastráveis.
* sales.product_id/product_kind: cada venda é de um item; vendas existentes viram Almoço/Janta.
* sales.unit_price pode ser 0 (brinde) — a regra de quais itens aceitam brinde fica no serviço.
* buyer_prices: preço combinado por comprador e item (preenchido com o preço da última venda de cada um).
* whatsapp_contacts: vários contatos do WhatsApp por empresa/cliente.
* companies/customers.default_payment_status.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-15
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "('MARMITA','CAFE_MANHA','CAFE_TARDE','BEBIDA','OUTRO')"
SINGLE_BUYER = (
    "(buyer_type = 'COMPANY' AND company_id IS NOT NULL AND customer_id IS NULL) OR "
    "(buyer_type = 'CUSTOMER' AND customer_id IS NOT NULL AND company_id IS NULL)"
)


def _author_fks(table: str) -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id", name=f"fk_{table}_created_by_users")),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("users.id", name=f"fk_{table}_updated_by_users")),
    ]


# A migration 0004 criou alguns CHECK com prefixo duplicado (ex.: ck_sales_ck_sales_delivery_type).
DOUBLED = [
    ("sales", "ck_sales_ck_sales_delivery_type", "ck_sales_delivery_type"),
    ("sales", "ck_sales_ck_sales_payment_status", "ck_sales_payment_status"),
    ("companies", "ck_companies_ck_companies_default_delivery_type", "ck_companies_default_delivery_type"),
    ("customers", "ck_customers_ck_customers_default_delivery_type", "ck_customers_default_delivery_type"),
]


def _rename_constraint(table: str, old: str, new: str) -> None:
    op.execute(f"""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{old}') THEN
            ALTER TABLE {table} RENAME CONSTRAINT {old} TO {new};
          END IF;
        END $$;
    """)


def upgrade() -> None:
    for table, old, new in DOUBLED:
        _rename_constraint(table, old, new)
    # ---------- products ----------
    op.create_table(
        "products",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("default_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="100", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        *_author_fks("products"),
        sa.CheckConstraint(f"kind IN {KINDS}", name=op.f("ck_products_kind")),
        sa.CheckConstraint("length(trim(name)) >= 2", name=op.f("ck_products_name_min_length")),
        sa.CheckConstraint("default_price >= 0", name=op.f("ck_products_default_price_non_negative")),
        sa.UniqueConstraint("id", "kind", name="uq_products_id_kind"),
    )
    op.create_index("uq_products_name_lower", "products", [sa.literal_column("lower(name)")], unique=True)
    op.execute(
        "INSERT INTO products (name, kind, default_price, sort_order) VALUES "
        "('Almoço/Janta', 'MARMITA', 20.00, 1), "
        "('Café da manhã', 'CAFE_MANHA', 10.00, 2), "
        "('Café da tarde', 'CAFE_TARDE', 10.00, 3), "
        "('Refrigerante', 'BEBIDA', 0.00, 4)"
    )

    # ---------- sales.product ----------
    op.add_column("sales", sa.Column("product_id", sa.BigInteger(), nullable=True))
    op.add_column("sales", sa.Column("product_kind", sa.String(12), nullable=True))
    op.execute(
        "UPDATE sales SET product_kind = 'MARMITA', "
        "product_id = (SELECT id FROM products WHERE kind = 'MARMITA' ORDER BY sort_order, id LIMIT 1)"
    )
    op.alter_column("sales", "product_id", nullable=False)
    op.alter_column("sales", "product_kind", nullable=False)
    op.create_check_constraint(op.f("ck_sales_product_kind"), "sales", f"product_kind IN {KINDS}")
    op.create_foreign_key("fk_sales_product_kind", "sales", "products", ["product_id", "product_kind"],
                          ["id", "kind"], onupdate="RESTRICT", ondelete="RESTRICT")
    op.drop_constraint(op.f("ck_sales_unit_price_positive"), "sales", type_="check")
    op.create_check_constraint(op.f("ck_sales_unit_price_non_negative"), "sales", "unit_price >= 0")

    # ---------- default payment ----------
    for table in ("companies", "customers"):
        op.add_column(table, sa.Column("default_payment_status", sa.String(10), server_default="PENDENTE",
                                       nullable=False))
        op.create_check_constraint(op.f(f"ck_{table}_default_payment_status"), table,
                                   "default_payment_status IN ('PAGO','PENDENTE')")

    # ---------- buyer_prices ----------
    op.create_table(
        "buyer_prices",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("product_id", sa.BigInteger(),
                  sa.ForeignKey("products.id", ondelete="CASCADE", name="fk_buyer_prices_product_id_products"),
                  nullable=False),
        sa.Column("buyer_type", sa.String(10), nullable=False),
        sa.Column("company_id", sa.BigInteger(),
                  sa.ForeignKey("companies.id", ondelete="CASCADE", name="fk_buyer_prices_company_id_companies")),
        sa.Column("customer_id", sa.BigInteger(),
                  sa.ForeignKey("customers.id", ondelete="CASCADE", name="fk_buyer_prices_customer_id_customers")),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        *_author_fks("buyer_prices"),
        sa.CheckConstraint("buyer_type IN ('COMPANY','CUSTOMER')", name=op.f("ck_buyer_prices_buyer_type")),
        sa.CheckConstraint(SINGLE_BUYER, name=op.f("ck_buyer_prices_single_buyer")),
        sa.CheckConstraint("unit_price >= 0", name=op.f("ck_buyer_prices_unit_price_non_negative")),
    )
    op.create_index("uq_buyer_prices_company_product", "buyer_prices", ["company_id", "product_id"], unique=True,
                    postgresql_where=sa.text("company_id IS NOT NULL"))
    op.create_index("uq_buyer_prices_customer_product", "buyer_prices", ["customer_id", "product_id"], unique=True,
                    postgresql_where=sa.text("customer_id IS NOT NULL"))
    # Preço combinado inicial de Almoço/Janta = preço da venda mais recente de cada comprador.
    op.execute("""
        INSERT INTO buyer_prices (product_id, buyer_type, company_id, customer_id, unit_price)
        SELECT DISTINCT ON (s.buyer_type, COALESCE(s.company_id, s.customer_id))
               s.product_id, s.buyer_type, s.company_id, s.customer_id, s.unit_price
        FROM sales s
        WHERE s.deleted_at IS NULL AND s.product_kind = 'MARMITA'
        ORDER BY s.buyer_type, COALESCE(s.company_id, s.customer_id), s.sale_date DESC, s.id DESC
    """)

    # ---------- whatsapp_contacts ----------
    op.create_table(
        "whatsapp_contacts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("match_key", sa.String(120), nullable=False),
        sa.Column("buyer_type", sa.String(10), nullable=False),
        sa.Column("company_id", sa.BigInteger(),
                  sa.ForeignKey("companies.id", ondelete="CASCADE", name="fk_whatsapp_contacts_company_id_companies")),
        sa.Column("customer_id", sa.BigInteger(),
                  sa.ForeignKey("customers.id", ondelete="CASCADE", name="fk_whatsapp_contacts_customer_id_customers")),
        *_author_fks("whatsapp_contacts"),
        sa.CheckConstraint("buyer_type IN ('COMPANY','CUSTOMER')", name=op.f("ck_whatsapp_contacts_buyer_type")),
        sa.CheckConstraint(SINGLE_BUYER, name=op.f("ck_whatsapp_contacts_single_buyer")),
    )
    op.create_index("uq_whatsapp_contacts_key", "whatsapp_contacts", ["match_key"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_whatsapp_contacts_key", table_name="whatsapp_contacts")
    op.drop_table("whatsapp_contacts")
    op.drop_index("uq_buyer_prices_customer_product", table_name="buyer_prices")
    op.drop_index("uq_buyer_prices_company_product", table_name="buyer_prices")
    op.drop_table("buyer_prices")
    for table in ("customers", "companies"):
        op.drop_constraint(op.f(f"ck_{table}_default_payment_status"), table, type_="check")
        op.drop_column(table, "default_payment_status")
    # Brindes (preço 0) não cabem na regra antiga; viram R$ 0,01 para o downgrade ser possível.
    op.execute("UPDATE sales SET unit_price = 0.01, subtotal = 0.01 * quantity WHERE unit_price = 0")
    op.drop_constraint(op.f("ck_sales_unit_price_non_negative"), "sales", type_="check")
    op.create_check_constraint(op.f("ck_sales_unit_price_positive"), "sales", "unit_price > 0")
    op.drop_constraint("fk_sales_product_kind", "sales", type_="foreignkey")
    op.drop_constraint(op.f("ck_sales_product_kind"), "sales", type_="check")
    op.drop_column("sales", "product_kind")
    op.drop_column("sales", "product_id")
    op.drop_index("uq_products_name_lower", table_name="products")
    op.drop_table("products")
    for table, old, new in DOUBLED:
        _rename_constraint(table, new, old)
