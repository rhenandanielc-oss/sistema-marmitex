"""cupom/desconto dos pedidos dos aplicativos

* integration_orders.discount_amount: cupom bancado pelo restaurante (descoberto pelo total pago).
* Tipo de custo "Desconto / cupom" (diário).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-02
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("integration_orders", sa.Column("discount_amount", sa.Numeric(12, 2), nullable=False,
                                                  server_default="0"))
    op.execute("INSERT INTO cost_categories (name, cost_type) SELECT 'Desconto / cupom', 'CUSTO_DIARIO' "
               "WHERE NOT EXISTS (SELECT 1 FROM cost_categories WHERE lower(name) = 'desconto / cupom')")


def downgrade() -> None:
    op.drop_column("integration_orders", "discount_amount")
    op.execute("DELETE FROM cost_categories WHERE lower(name) = 'desconto / cupom' "
               "AND NOT EXISTS (SELECT 1 FROM costs c WHERE c.category_id = cost_categories.id)")
