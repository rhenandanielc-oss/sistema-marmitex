"""integração com o sistema de impressão (iFood, 99Food, WhatsApp)

* sales_channels: um cliente por canal (iFood, 99Food, WhatsApp delivery) e as taxas de cada aplicativo.
* integration_keys: chave do sistema de impressão (só o hash).
* integration_orders: pedidos recebidos (pendentes, confirmados, descartados, cancelados).
* sales/costs.integration_order_id: venda e custo da taxa gerados por um pedido.
* Tipo de custo "Taxa de aplicativo" (diário).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-01
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHANNELS = "('IFOOD','99FOOD','WHATSAPP')"
# código, nome do cliente, comissão (loja entrega), comissão (app entrega), taxa de pagamento online
SEED = [
    ("IFOOD", "iFood", "12.00", "23.00", "3.20"),
    ("99FOOD", "99Food", "10.90", "8.90", "3.20"),
    ("WHATSAPP", "WhatsApp (delivery)", "0.00", "0.00", "0.00"),
]


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "sales_channels",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("code", sa.String(10), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("customer_id", sa.BigInteger, sa.ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("commission_own_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column("commission_app_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column("payment_fee_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        *_timestamps(),
        sa.Column("created_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("updated_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.CheckConstraint(f"code IN {CHANNELS}", name="code"),
        sa.CheckConstraint("commission_own_pct >= 0 AND commission_own_pct <= 100", name="commission_own_range"),
        sa.CheckConstraint("commission_app_pct >= 0 AND commission_app_pct <= 100", name="commission_app_range"),
        sa.CheckConstraint("payment_fee_pct >= 0 AND payment_fee_pct <= 100", name="payment_fee_range"),
        sa.UniqueConstraint("code", name="uq_sales_channels_code"),
    )
    for code, name, own, app, pay in SEED:
        op.execute(sa.text(
            "WITH c AS (INSERT INTO customers (name, default_delivery_type, default_payment_status, billing_cycle, "
            "notes) VALUES (:name, 'ENTREGA', 'PAGO', 'SEMANAL', 'Canal de venda — criado automaticamente') "
            "RETURNING id) INSERT INTO sales_channels (code, name, customer_id, commission_own_pct, "
            "commission_app_pct, payment_fee_pct) SELECT :code, :name, id, CAST(:own AS numeric), CAST(:app AS numeric), CAST(:pay AS numeric) FROM c"
        ).bindparams(code=code, name=name, own=own, app=app, pay=pay))

    op.create_table(
        "integration_keys",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("label", sa.String(60), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.Column("created_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("updated_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.UniqueConstraint("key_hash", name="uq_integration_keys_key_hash"),
    )

    op.create_table(
        "integration_orders",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("external_id", sa.String(80), nullable=False),
        sa.Column("order_date", sa.Date, nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("payload", postgresql.JSONB, nullable=False),
        sa.Column("reasons", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("delivered_by", sa.String(4)),
        sa.Column("total", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("fee_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("buyer_type", sa.String(10)),
        sa.Column("buyer_id", sa.BigInteger),
        sa.Column("decided_by", sa.BigInteger, sa.ForeignKey("users.id")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.CheckConstraint(f"source IN {CHANNELS}", name="source"),
        sa.CheckConstraint("status IN ('PENDENTE','CONFIRMADO','DESCARTADO','CANCELADO')", name="status"),
        sa.CheckConstraint("delivered_by IS NULL OR delivered_by IN ('LOJA','APP')", name="delivered_by"),
        sa.UniqueConstraint("source", "external_id", name="uq_integration_orders_source_external"),
    )
    op.create_index("ix_integration_orders_status", "integration_orders", ["status", "order_date"])

    for table in ("sales", "costs"):
        op.add_column(table, sa.Column("integration_order_id", sa.BigInteger,
                                       sa.ForeignKey("integration_orders.id", ondelete="SET NULL")))
        op.create_index(f"ix_{table}_integration_order", table, ["integration_order_id"],
                        postgresql_where=sa.text("integration_order_id IS NOT NULL"))

    op.execute("INSERT INTO cost_categories (name, cost_type) VALUES ('Taxa de aplicativo', 'CUSTO_DIARIO') "
               "ON CONFLICT DO NOTHING")


def downgrade() -> None:
    for table in ("sales", "costs"):
        op.drop_index(f"ix_{table}_integration_order", table_name=table)
        op.drop_column(table, "integration_order_id")
    op.drop_index("ix_integration_orders_status", table_name="integration_orders")
    op.drop_table("integration_orders")
    op.drop_table("integration_keys")
    op.execute("CREATE TEMP TABLE _channel_customers AS SELECT customer_id FROM sales_channels")
    op.drop_table("sales_channels")
    op.execute("DELETE FROM customers WHERE id IN (SELECT customer_id FROM _channel_customers) "
               "AND NOT EXISTS (SELECT 1 FROM sales s WHERE s.customer_id = customers.id)")
    op.execute("DROP TABLE _channel_customers")
    op.execute("DELETE FROM cost_categories WHERE name = 'Taxa de aplicativo' "
               "AND NOT EXISTS (SELECT 1 FROM costs c WHERE c.category_id = cost_categories.id)")
