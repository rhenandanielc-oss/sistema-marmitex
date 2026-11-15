from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import AuthorMixin, Base, IdMixin, TimestampMixin
from app.models.buyer_price import SINGLE_BUYER_SQL


class WhatsappContact(IdMixin, TimestampMixin, AuthorMixin, Base):
    """Liga um contato do WhatsApp (nome salvo ou número) a uma empresa ou cliente.

    Uma empresa pode ter vários contatos (o dono e funcionários que também fazem pedidos).
    """

    __tablename__ = "whatsapp_contacts"
    __table_args__ = (
        CheckConstraint("buyer_type IN ('COMPANY','CUSTOMER')", name="buyer_type"),
        CheckConstraint(SINGLE_BUYER_SQL, name="single_buyer"),
        Index("uq_whatsapp_contacts_key", "match_key", unique=True),
    )

    label: Mapped[str] = mapped_column(String(120), nullable=False)       # como aparece no WhatsApp
    match_key: Mapped[str] = mapped_column(String(120), nullable=False)   # normalizado (dígitos ou nome sem acento)
    buyer_type: Mapped[str] = mapped_column(String(10), nullable=False)
    company_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("companies.id", ondelete="CASCADE"))
    customer_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("customers.id", ondelete="CASCADE"))
