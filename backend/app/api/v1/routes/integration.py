"""Integração com o sistema de impressão (INTEGRACAO.md)."""

from datetime import date
from math import ceil
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Request

from app.core.permissions import AdminUser, DbSession
from app.schemas.integration import (
    ChannelRead,
    ChannelUpdate,
    ConfirmIn,
    ImportResult,
    IncomingOrder,
    IncomingResult,
    KeyCreate,
    KeyCreated,
    KeyRead,
    OrderRead,
    OrdersPage,
)
from app.services import import_99food as import_99food_svc
from app.services import integration_service as svc

router = APIRouter(prefix="/integration", tags=["Integração (sistema de impressão)"])


def _json(data: IncomingOrder | ConfirmIn) -> dict[str, Any]:
    return data.model_dump(mode="json", exclude_unset=isinstance(data, ConfirmIn))


def _out(db: DbSession, order: Any) -> OrderRead:
    out = OrderRead.model_validate(order)
    out.buyer_name = svc.buyer_name(db, order)
    return out


def integration_key(db: DbSession, x_integration_key: Annotated[str | None, Header()] = None) -> None:
    """A chave é conferida antes de olhar o corpo do pedido."""
    svc.authenticate(db, x_integration_key)


@router.post("/orders", response_model=IncomingResult, summary="Recebe um pedido do sistema de impressão",
             dependencies=[Depends(integration_key)])
def receive(data: IncomingOrder, db: DbSession) -> IncomingResult:
    payload = _json(data)  # só tipos JSON (a data vai como "AAAA-MM-DD"): o pedido é guardado em JSONB
    if payload.get("order_date") is None:
        payload.pop("order_date", None)
    order, result = svc.receive(db, payload)
    return IncomingResult(id=order.id, status=order.status, result=result, reasons=order.reasons)


@router.get("/orders", response_model=OrdersPage, summary="Pedidos recebidos (pendentes, lançados…)")
def list_orders(admin: AdminUser, db: DbSession, status: str | None = None, start_date: date | None = None,
                end_date: date | None = None, page: Annotated[int, Query(ge=1)] = 1,
                page_size: Annotated[int, Query(ge=1, le=100)] = 30) -> OrdersPage:
    items, total = svc.list_orders(db, status, start_date, end_date, page, page_size)
    return OrdersPage(items=[_out(db, o) for o in items], total=total, page=page, page_size=page_size,
                      pages=ceil(total / page_size) if total else 0, pending=svc.pending_count(db))


@router.post("/orders/{order_id}/confirm", response_model=OrderRead, summary="Confere e lança um pedido pendente")
def confirm(order_id: int, data: ConfirmIn, admin: AdminUser, db: DbSession) -> OrderRead:
    return _out(db, svc.confirm(db, order_id, _json(data), admin))


@router.post("/orders/{order_id}/discard", response_model=OrderRead,
             summary="Descarta um pedido (desfaz venda e taxa se já lançado)")
def discard(order_id: int, admin: AdminUser, db: DbSession) -> OrderRead:
    return _out(db, svc.discard(db, order_id, admin))


@router.post("/import/99food", response_model=ImportResult,
             summary="Importa o relatório \"Dados do pedido\" da 99Food (.xlsx no corpo da requisição)")
async def import_99food(request: Request, admin: AdminUser, db: DbSession,
                        confirm: Annotated[bool, Query()] = False) -> ImportResult:
    content = await request.body()
    return ImportResult.model_validate(import_99food_svc.import_report(db, content, confirm))


@router.get("/channels", response_model=list[ChannelRead], summary="Canais e taxas dos aplicativos")
def channels(admin: AdminUser, db: DbSession) -> list[ChannelRead]:
    return [ChannelRead.model_validate(c) for c in svc.list_channels(db)]


@router.patch("/channels/{code}", response_model=ChannelRead, summary="Altera as taxas de um aplicativo")
def update_channel(code: str, data: ChannelUpdate, admin: AdminUser, db: DbSession) -> ChannelRead:
    return ChannelRead.model_validate(svc.update_channel(db, code, data.model_dump(), data.version, admin))


@router.get("/keys", response_model=list[KeyRead], summary="Chaves do sistema de impressão")
def keys(admin: AdminUser, db: DbSession) -> list[KeyRead]:
    return [KeyRead.model_validate(k) for k in svc.list_keys(db)]


@router.post("/keys", response_model=KeyCreated, status_code=201, summary="Gera chave (mostrada uma vez)")
def create_key(data: KeyCreate, admin: AdminUser, db: DbSession) -> KeyCreated:
    key, plain = svc.create_key(db, data.label, admin)
    return KeyCreated(**KeyRead.model_validate(key).model_dump(), key=plain)


@router.post("/keys/{key_id}/revoke", response_model=KeyRead, summary="Revoga uma chave")
def revoke_key(key_id: int, admin: AdminUser, db: DbSession) -> KeyRead:
    return KeyRead.model_validate(svc.revoke_key(db, key_id, admin))
