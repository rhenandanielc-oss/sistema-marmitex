from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Index, Integer, Numeric, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import AuthorMixin, Base, IdMixin, TimestampMixin, VersionMixin

PRODUCT_KINDS_SQL = "('MARMITA','CAFE_MANHA','CAFE_TARDE','BEBIDA','OUTRO')"


class Product(IdMixin, TimestampMixin, VersionMixin, AuthorMixin, Base):
    """Item vendido (Almoço/Janta, Café da manhã, Café da tarde, Refrigerante...). Cadastrável pelo ADMIN."""

    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(f"kind IN {PRODUCT_KINDS_SQL}", name="kind"),
        CheckConstraint("length(trim(name)) >= 2", name="name_min_length"),
        CheckConstraint("default_price >= 0", name="default_price_non_negative"),
        UniqueConstraint("id", "kind", name="uq_products_id_kind"),
        Index("uq_products_name_lower", func.lower(text("name")), unique=True),
    )

    name: Mapped[str] = mapped_column(String(60), nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    default_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=100, server_default="100")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
