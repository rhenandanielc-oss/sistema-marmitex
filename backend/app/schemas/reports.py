"""Schemas de histórico e dashboard (API.md seções 3.9 e 3.10)."""

from datetime import date
from decimal import Decimal
from typing import Literal

from app.schemas.common import MoneyOut, OptionalMoneyOut, OutputModel, Ref
from app.schemas.entries import BuyerRef, PeriodOut, ProductRef, SaleRead

# ---------- Histórico ----------

class HistorySale(OutputModel):
    buyer: BuyerRef
    product: ProductRef
    is_gift: bool
    quantity: int
    unit_price: MoneyOut
    subtotal: MoneyOut
    delivery_type: str
    payment_status: str


class HistoryCost(OutputModel):
    category: Ref
    cost_type: str
    amount: MoneyOut
    description: str | None


class HistoryItem(OutputModel):
    kind: Literal["SALE", "COST"]
    id: int
    date: date
    amount: MoneyOut
    sale: HistorySale | None
    cost: HistoryCost | None


class HistoryTotals(OutputModel):
    sales_total: MoneyOut
    sales_quantity: int
    sales_count: int
    sales_pending_total: MoneyOut
    costs_total: MoneyOut
    costs_count: int


class HistoryPage(OutputModel):
    items: list[HistoryItem]
    total: int
    page: int
    page_size: int
    pages: int
    totals: HistoryTotals


# ---------- Dashboard ----------

class ItemTotal(OutputModel):
    product_id: int
    name: str
    kind: str
    quantity: int
    revenue: MoneyOut
    gift_quantity: int


class AppFee(OutputModel):
    source: str
    name: str
    orders: int
    gross: MoneyOut
    fees: MoneyOut
    coupons: MoneyOut
    net: MoneyOut
    fee_percent: OptionalMoneyOut


class SummaryOut(OutputModel):
    period: PeriodOut
    revenue: MoneyOut
    revenue_by_buyer_type: dict[str, MoneyOut]
    quantity: int
    quantity_by_buyer_type: dict[str, int]
    sales_count: int
    daily_costs: MoneyOut
    fixed_costs: MoneyOut
    total_costs: MoneyOut
    net_profit: MoneyOut
    net_margin_percent: OptionalMoneyOut
    average_cost_per_meal: OptionalMoneyOut
    average_ticket: OptionalMoneyOut
    average_price_per_meal: OptionalMoneyOut
    pending_revenue: MoneyOut
    items: list[ItemTotal] = []
    apps: list[AppFee] = []
    apps_fees_total: MoneyOut = Decimal("0")  # taxas + cupons pagos pelo restaurante


class DailyItem(OutputModel):
    date: date
    revenue: MoneyOut
    cumulative_revenue: MoneyOut
    quantity: int
    sales_count: int
    daily_costs: MoneyOut
    fixed_costs: MoneyOut
    total_costs: MoneyOut
    cumulative_costs: MoneyOut
    net_profit: MoneyOut
    cumulative_net_profit: MoneyOut
    average_cost_per_meal: OptionalMoneyOut


class DailyOut(OutputModel):
    period: PeriodOut
    items: list[DailyItem]


class BuyerRevenueItem(OutputModel):
    buyer: BuyerRef
    revenue: MoneyOut
    quantity: int
    sales_count: int
    average_ticket: OptionalMoneyOut
    average_price_per_meal: OptionalMoneyOut
    revenue_share_percent: OptionalMoneyOut
    pending_revenue: MoneyOut


class Subtotal(OutputModel):
    revenue: MoneyOut
    quantity: int
    sales_count: int


class ByBuyerOut(OutputModel):
    period: PeriodOut
    revenue: MoneyOut
    items: list[BuyerRevenueItem]
    subtotals: dict[str, Subtotal]


class CompanySeriesItem(OutputModel):
    date: date
    values: dict[str, MoneyOut]
    other_companies: MoneyOut
    customers: MoneyOut


class SalesByCompanyDailyOut(OutputModel):
    period: PeriodOut
    companies: list[Ref]
    has_other_companies: bool
    items: list[CompanySeriesItem]


class BuyerInfo(OutputModel):
    type: str
    id: int
    name: str
    is_active: bool
    billing_cycle: str
    start_date: date | None
    payment_date: date | None


class BuyerDailyItem(OutputModel):
    date: date
    revenue: MoneyOut
    quantity: int
    sales_count: int


class ComparisonOut(OutputModel):
    previous_period: PeriodOut
    revenue: MoneyOut
    quantity: int
    sales_count: int
    revenue_change_percent: OptionalMoneyOut


class BuyerDashboardOut(OutputModel):
    period: PeriodOut
    buyer: BuyerInfo
    revenue: MoneyOut
    quantity: int
    sales_count: int
    average_ticket: OptionalMoneyOut
    average_price_per_meal: OptionalMoneyOut
    revenue_share_percent: OptionalMoneyOut
    pending_revenue: MoneyOut
    items: list[ItemTotal] = []
    daily: list[BuyerDailyItem]
    recent_sales: list[SaleRead]
    comparison: ComparisonOut
