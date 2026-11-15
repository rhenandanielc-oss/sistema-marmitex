from enum import StrEnum


class Role(StrEnum):
    ADMIN = "ADMIN"


class CostType(StrEnum):
    CUSTO_DIARIO = "CUSTO_DIARIO"
    CUSTO_FIXO = "CUSTO_FIXO"


class BuyerType(StrEnum):
    COMPANY = "COMPANY"
    CUSTOMER = "CUSTOMER"


class DeliveryType(StrEnum):
    RETIRADA = "RETIRADA"
    ENTREGA = "ENTREGA"
    OBRA = "OBRA"


class ProductKind(StrEnum):
    """Classe do item vendido. Só MARMITA conta como marmita nos indicadores."""

    MARMITA = "MARMITA"          # almoço / janta
    CAFE_MANHA = "CAFE_MANHA"    # café da manhã
    CAFE_TARDE = "CAFE_TARDE"    # café da tarde
    BEBIDA = "BEBIDA"            # refrigerante etc. (pode ser brinde: preço 0)
    OUTRO = "OUTRO"


# Itens que podem sair com preço 0 (brinde).
GIFTABLE_KINDS = frozenset({ProductKind.BEBIDA, ProductKind.OUTRO})


class PaymentStatus(StrEnum):
    PAGO = "PAGO"
    PENDENTE = "PENDENTE"


class CompanyBillingCycle(StrEnum):
    QUINZENAL = "QUINZENAL"
    MENSAL = "MENSAL"


class CustomerBillingCycle(StrEnum):
    A_VISTA = "A_VISTA"
    SEMANAL = "SEMANAL"
    QUINZENAL = "QUINZENAL"
    MENSAL = "MENSAL"


class AuditAction(StrEnum):
    LOGIN_SUCCESS = "LOGIN_SUCCESS"
    LOGIN_FAILED = "LOGIN_FAILED"
    LOGOUT = "LOGOUT"
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    ACTIVATE = "ACTIVATE"
    DEACTIVATE = "DEACTIVATE"
    DELETE = "DELETE"
    PASSWORD_CHANGE = "PASSWORD_CHANGE"
