"""Contatos do WhatsApp ligados a empresas/clientes (vários por comprador)."""

import re
import unicodedata
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.permissions import CurrentUser
from app.models import Company, Customer, WhatsappContact
from app.models.enums import AuditAction, BuyerType
from app.services import audit
from app.services.catalog_service import get_buyer
from app.services.common import commit, flush

_NON_DIGITS = re.compile(r"\D")
_SPACES = re.compile(r"\s+")


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def normalize_name(text: str) -> str:
    return _SPACES.sub(" ", strip_accents(text).lower().replace("‎", "").replace("‏", "")).strip()


def phone_digits(text: str) -> str | None:
    """Dígitos de um telefone ("+55 11 98765-4321" → "11987654321"), ou None se não parecer telefone."""
    digits = _NON_DIGITS.sub("", text)
    letters = re.sub(r"[\d\s()+\-.]", "", text)
    if letters or len(digits) < 8:
        return None
    if len(digits) in (12, 13) and digits.startswith("55"):
        digits = digits[2:]
    return digits


def match_key(label: str) -> str:
    digits = phone_digits(label)
    return f"tel:{digits}" if digits else f"nome:{normalize_name(label)}"


def list_contacts(db: Session, buyer_type: str | None = None, buyer_id: int | None = None) -> list[WhatsappContact]:
    stmt = select(WhatsappContact).order_by(func.lower(WhatsappContact.label))
    if buyer_type and buyer_id is not None:
        col = WhatsappContact.company_id if buyer_type == BuyerType.COMPANY else WhatsappContact.customer_id
        stmt = stmt.where(WhatsappContact.buyer_type == buyer_type, col == buyer_id)
    return list(db.scalars(stmt))


def create_contact(db: Session, label: str, buyer_type: str, buyer_id: int, actor: CurrentUser) -> WhatsappContact:
    label = label.strip()
    if len(label) < 2:
        raise ValidationFailed("Informe o nome ou o número do contato.", field="label")
    get_buyer(db, buyer_type, buyer_id)
    key = match_key(label)
    existing = db.scalar(select(WhatsappContact).where(WhatsappContact.match_key == key))
    if existing is not None:
        raise Conflict("Este contato já está ligado a um comprador.")
    contact = WhatsappContact(label=label, match_key=key, buyer_type=buyer_type,
                              company_id=buyer_id if buyer_type == BuyerType.COMPANY else None,
                              customer_id=buyer_id if buyer_type == BuyerType.CUSTOMER else None,
                              created_by=actor.id, updated_by=actor.id)
    db.add(contact)
    flush(db, "Este contato já está ligado a um comprador.")
    audit.record(db, action=AuditAction.CREATE, entity_type="whatsapp_contact", entity_id=contact.id,
                 user_id=actor.id, after=audit.snapshot(contact))
    commit(db, "Este contato já está ligado a um comprador.")
    return contact


def delete_contact(db: Session, contact_id: int, actor: CurrentUser) -> None:
    contact = db.get(WhatsappContact, contact_id)
    if contact is None:
        raise NotFound("Contato não encontrado.")
    audit.record(db, action=AuditAction.DELETE, entity_type="whatsapp_contact", entity_id=contact.id,
                 user_id=actor.id, before=audit.snapshot(contact))
    db.delete(contact)
    commit(db)


class ContactMatcher:
    """Descobre o comprador de um remetente do WhatsApp.

    Ordem: contato cadastrado (nome ou número) → mesmo número pelos 8 últimos dígitos →
    nome salvo no padrão "EMPRESA - Pessoa" → nome igual ao do cadastro.
    """

    def __init__(self, db: Session):
        contacts = list(db.scalars(select(WhatsappContact)))
        self.by_key: dict[str, tuple[str, int]] = {}
        self.by_suffix: dict[str, tuple[str, int]] = {}
        for c in contacts:
            buyer = (c.buyer_type, int(c.company_id or c.customer_id or 0))
            self.by_key[c.match_key] = buyer
            if c.match_key.startswith("tel:"):
                self.by_suffix[c.match_key[-8:]] = buyer
        self.names: dict[str, tuple[str, int]] = {}
        for company in db.scalars(select(Company).where(Company.is_active.is_(True))):
            self._add_name(company.name, (BuyerType.COMPANY, company.id))
            if company.trade_name:
                self._add_name(company.trade_name, (BuyerType.COMPANY, company.id))
        for customer in db.scalars(select(Customer).where(Customer.is_active.is_(True))):
            self._add_name(customer.name, (BuyerType.CUSTOMER, customer.id))

    def _add_name(self, name: str, buyer: tuple[str, int]) -> None:
        self.names.setdefault(normalize_name(name), buyer)

    def match(self, sender: str | None) -> tuple[str, int] | None:
        if not sender:
            return None
        key = match_key(sender)
        if key in self.by_key:
            return self.by_key[key]
        if key.startswith("tel:") and key[-8:] in self.by_suffix:
            return self.by_suffix[key[-8:]]
        if key.startswith("nome:"):
            name = key[5:]
            prefix = re.split(r"\s+[-–—]\s+", name, maxsplit=1)[0]
            for candidate in (prefix, name):
                if candidate in self.names:
                    return self.names[candidate]
        return None


def contact_out(contact: WhatsappContact) -> dict[str, Any]:
    return {"id": contact.id, "label": contact.label, "buyer_type": contact.buyer_type,
            "buyer_id": contact.company_id or contact.customer_id}
