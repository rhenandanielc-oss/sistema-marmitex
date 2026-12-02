"""item "Taxa de entrega" (taxa cobrada do cliente nos pedidos de delivery)

Item do tipo OUTRO, inativo (não vira coluna na folha de Pedidos do Dia), usado pela integração para lançar
a taxa de entrega que o cliente pagou como receita.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-02
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("INSERT INTO products (name, kind, default_price, sort_order, is_active) "
               "SELECT 'Taxa de entrega', 'OUTRO', 0, 900, false "
               "WHERE NOT EXISTS (SELECT 1 FROM products WHERE lower(name) = 'taxa de entrega')")


def downgrade() -> None:
    op.execute("DELETE FROM products WHERE lower(name) = 'taxa de entrega' "
               "AND NOT EXISTS (SELECT 1 FROM sales s WHERE s.product_id = products.id)")
