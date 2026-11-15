from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import AuthorMixin, Base, IdMixin, TimestampMixin, VersionMixin

SINGLE_BUYER_SQL = (
    "(buyer_type = 'COMPANY' AND company_id IS NOT NULL AND customer_id IS NULL) OR "
    "(buyer_type = 'CUSTOMER' AND customer_id IS NOT NULL AND company_id IS NULL)"
)


class BuyerPrice(IdMixin, TimestampMixin, VersionMixin, AuthorMixin, Base):
    """Preço combinado de um item para uma empresa ou cliente (substitui o preço padrão do item)."""

    __tablename__ = "buyer_prices"
    __table_args__ = (
        CheckConstraint("buyer_type IN ('COMPANY','CUSTOMER')", name="buyer_type"),
        CheckConstraint(SINGLE_BUYER_SQL, name="single_buyer"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        Index("uq_buyer_prices_company_product", "company_id", "product_id", unique=True,
              postgresql_where=text("company_id IS NOT NULL")),
        Index("uq_buyer_prices_customer_product", "customer_id", "product_id", unique=True,
              postgresql_where=text("customer_id IS NOT NULL")),
    )

    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    buyer_type: Mapped[str] = mapped_column(String(10), nullable=False)
    company_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("companies.id", ondelete="CASCADE"))
    customer_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("customers.id", ondelete="CASCADE"))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
