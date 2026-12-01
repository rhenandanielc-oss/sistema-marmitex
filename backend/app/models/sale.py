from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import AuthorMixin, Base, IdMixin, TimestampMixin, VersionMixin
from app.models.company import Company
from app.models.customer import Customer
from app.models.product import PRODUCT_KINDS_SQL, Product
from app.models.user import User


class Sale(IdMixin, TimestampMixin, VersionMixin, AuthorMixin, Base):
    __tablename__ = "sales"
    __table_args__ = (
        CheckConstraint("buyer_type IN ('COMPANY','CUSTOMER')", name="buyer_type"),
        CheckConstraint(
            "(buyer_type = 'COMPANY' AND company_id IS NOT NULL AND customer_id IS NULL) OR "
            "(buyer_type = 'CUSTOMER' AND customer_id IS NOT NULL AND company_id IS NULL)",
            name="single_buyer",
        ),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        CheckConstraint(f"product_kind IN {PRODUCT_KINDS_SQL}", name="product_kind"),
        ForeignKeyConstraint(["product_id", "product_kind"], ["products.id", "products.kind"],
                             name="fk_sales_product_kind", onupdate="RESTRICT", ondelete="RESTRICT"),
        CheckConstraint("delivery_type IN ('RETIRADA','ENTREGA','OBRA')", name="delivery_type"),
        CheckConstraint("payment_status IN ('PAGO','PENDENTE')", name="payment_status"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("subtotal = unit_price * quantity", name="subtotal_formula"),
        Index("ix_sales_sale_date", "sale_date", postgresql_where=text("deleted_at IS NULL")),
        Index("ix_sales_company_date", "company_id", "sale_date",
              postgresql_where=text("deleted_at IS NULL AND company_id IS NOT NULL")),
        Index("ix_sales_customer_date", "customer_id", "sale_date",
              postgresql_where=text("deleted_at IS NULL AND customer_id IS NOT NULL")),
        Index("ix_sales_buyer_type_date", "buyer_type", "sale_date", postgresql_where=text("deleted_at IS NULL")),
        Index("ix_sales_payment_status_date", "payment_status", "sale_date",
              postgresql_where=text("deleted_at IS NULL")),
        Index("ix_sales_integration_order", "integration_order_id",
              postgresql_where=text("integration_order_id IS NOT NULL")),
    )

    buyer_type: Mapped[str] = mapped_column(String(10), nullable=False)
    company_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("companies.id", ondelete="RESTRICT"))
    customer_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("customers.id", ondelete="RESTRICT"))
    sale_date: Mapped[date] = mapped_column(Date, nullable=False)
    product_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    product_kind: Mapped[str] = mapped_column(String(12), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    delivery_type: Mapped[str] = mapped_column(String(10), nullable=False, default="OBRA", server_default="OBRA")
    payment_status: Mapped[str] = mapped_column(String(10), nullable=False, default="PENDENTE",
                                                server_default="PENDENTE")
    notes: Mapped[str | None] = mapped_column(String(500))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    integration_order_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("integration_orders.id", ondelete="SET NULL"))
    deleted_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))

    company: Mapped[Company | None] = relationship(lazy="joined")
    customer: Mapped[Customer | None] = relationship(lazy="joined")
    product: Mapped[Product] = relationship(lazy="joined", primaryjoin="Sale.product_id == Product.id",
                                            foreign_keys=[product_id], viewonly=True)
    creator: Mapped[User | None] = relationship(lazy="joined", foreign_keys="Sale.created_by", viewonly=True)
