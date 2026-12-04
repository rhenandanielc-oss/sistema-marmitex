/** Tipos das respostas da API (API.md). Dinheiro sempre como string decimal. */

export type Money = string
export type BuyerType = 'COMPANY' | 'CUSTOMER'
export type CostType = 'CUSTO_DIARIO' | 'CUSTO_FIXO'
export type PeriodPreset = 'today' | 'week' | 'month' | 'last_month' | 'custom'
export type DeliveryType = 'RETIRADA' | 'ENTREGA' | 'OBRA'
export type PaymentStatus = 'PAGO' | 'PENDENTE'
export type ProductKind = 'MARMITA' | 'CAFE_MANHA' | 'CAFE_TARDE' | 'BEBIDA' | 'OUTRO'

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  pages: number
}

export interface Ref {
  id: number
  name: string
}

export interface User {
  id: number
  name: string
  email: string
  role: string
  is_active?: boolean
  last_login_at?: string | null
  version?: number
}

export interface LoginResponse {
  access_token: string
  token_type: string
  expires_at: string
  user: User
}

export interface Company {
  id: number
  name: string
  trade_name: string | null
  cnpj: string | null
  contact_name: string | null
  phone: string | null
  email: string | null
  location: string | null
  default_delivery_type: DeliveryType
  default_payment_status: PaymentStatus
  billing_cycle: 'QUINZENAL' | 'MENSAL'
  start_date: string | null
  payment_date: string | null
  notes: string | null
  is_active: boolean
  version: number
  prices?: Record<string, Money | null>
}

export interface Customer {
  id: number
  name: string
  phone: string | null
  document: string | null
  location: string | null
  default_delivery_type: DeliveryType
  default_payment_status: PaymentStatus
  billing_cycle: 'A_VISTA' | 'SEMANAL' | 'QUINZENAL' | 'MENSAL'
  start_date: string | null
  payment_date: string | null
  notes: string | null
  is_active: boolean
  version: number
}

export interface Category {
  id: number
  name: string
  cost_type: CostType
  is_active: boolean
  version: number
}

export interface BuyerRef {
  type: BuyerType
  id: number
  name: string
}

export interface Sale {
  id: number
  sale_date: string
  buyer_type: BuyerType
  buyer: BuyerRef
  product: { id: number; name: string; kind: ProductKind }
  is_gift: boolean
  unit_price: Money
  quantity: number
  subtotal: Money
  delivery_type: DeliveryType
  payment_status: PaymentStatus
  notes: string | null
  version: number
  created_at: string
  created_by: Ref | null
}

export interface Cost {
  id: number
  cost_date: string
  category: Ref
  cost_type: CostType
  amount: Money
  description: string | null
  version: number
  created_at: string
  created_by: Ref | null
  running_total?: Money
}

export interface CostTotals {
  daily_costs: Money
  fixed_costs: Money
  total_costs: Money
  count: number
}

export interface CostPage extends Page<Cost> {
  totals: CostTotals
}

export interface PeriodInfo {
  preset: string
  start_date: string
  end_date: string
  days: number
}

export interface CostSummary extends CostTotals {
  period: PeriodInfo
}

export interface HistoryItem {
  kind: 'SALE' | 'COST'
  id: number
  date: string
  amount: Money
  sale: { buyer: BuyerRef; product: { id: number; name: string; kind: ProductKind }; is_gift: boolean; quantity: number; unit_price: Money; subtotal: Money; delivery_type: DeliveryType;
    payment_status: PaymentStatus } | null
  cost: { category: Ref; cost_type: CostType; amount: Money; description: string | null } | null
}

export interface HistoryPage extends Page<HistoryItem> {
  totals: {
    sales_total: Money
    sales_quantity: number
    sales_count: number
    sales_pending_total: Money
    costs_total: Money
    costs_count: number
  }
}

export interface Summary {
  period: PeriodInfo
  revenue: Money
  revenue_by_buyer_type: Record<BuyerType, Money>
  quantity: number
  quantity_by_buyer_type: Record<BuyerType, number>
  sales_count: number
  daily_costs: Money
  fixed_costs: Money
  total_costs: Money
  net_profit: Money
  net_margin_percent: Money | null
  average_cost_per_meal: Money | null
  average_ticket: Money | null
  average_price_per_meal: Money | null
  pending_revenue: Money
  items: ItemTotal[]
  apps: AppFee[]
  apps_fees_total: Money
}

export interface AppFee {
  source: 'IFOOD' | '99FOOD'
  name: string
  orders: number
  gross: Money
  fees: Money
  coupons: Money
  net: Money
  fee_percent: Money | null
}

export interface ItemTotal {
  product_id: number
  name: string
  kind: ProductKind
  quantity: number
  revenue: Money
  gift_quantity: number
}

export interface DailyItem {
  date: string
  revenue: Money
  quantity: number
  sales_count: number
  daily_costs: Money
  fixed_costs: Money
  total_costs: Money
  cumulative_costs: Money
  net_profit: Money
  cumulative_net_profit: Money
  average_cost_per_meal: Money | null
}

export interface Daily {
  period: PeriodInfo
  items: DailyItem[]
}

export interface BuyerRevenue {
  buyer: BuyerRef
  revenue: Money
  quantity: number
  sales_count: number
  average_ticket: Money | null
  average_price_per_meal: Money | null
  revenue_share_percent: Money | null
  pending_revenue: Money
}

export interface ByBuyer {
  period: PeriodInfo
  revenue: Money
  items: BuyerRevenue[]
  subtotals: Record<BuyerType, { revenue: Money; quantity: number; sales_count: number }>
}

export interface SalesByCompanyDaily {
  period: PeriodInfo
  companies: Ref[]
  has_other_companies: boolean
  items: { date: string; values: Record<string, Money>; other_companies: Money; customers: Money }[]
}

export interface BuyerDashboard {
  period: PeriodInfo
  buyer: {
    type: BuyerType
    id: number
    name: string
    is_active: boolean
    billing_cycle: string
    start_date: string | null
    payment_date: string | null
  }
  revenue: Money
  quantity: number
  sales_count: number
  average_ticket: Money | null
  average_price_per_meal: Money | null
  revenue_share_percent: Money | null
  pending_revenue: Money
  items: ItemTotal[]
  daily: { date: string; revenue: Money; quantity: number; sales_count: number }[]
  recent_sales: Sale[]
  comparison: {
    previous_period: PeriodInfo
    revenue: Money
    quantity: number
    sales_count: number
    revenue_change_percent: Money | null
  }
}

export interface Product {
  id: number
  name: string
  kind: ProductKind
  default_price: Money
  sort_order: number
  is_active: boolean
  version: number
}

export interface BuyerPrice {
  product: Product
  default_price: Money
  custom_price: Money | null
  effective_price: Money
}

export interface WhatsappContact {
  id: number
  label: string
  buyer_type: BuyerType
  buyer_id: number
}

/** Quantidades/preços por item: chave = id do item (string no JSON). */
export type ByProduct<T> = Record<string, T>

export interface DayRow {
  buyer: { type: BuyerType; id: number; name: string; location: string | null; is_active: boolean }
  default_payment_status: PaymentStatus
  payment_status: PaymentStatus | 'MISTO' | null
  prices: ByProduct<Money>
  quantities: ByProduct<number>
  total: Money
  pending: Money
}

export interface DaySheet {
  date: string
  products: Product[]
  rows: DayRow[]
  totals: { quantities: ByProduct<number>; revenue: Money; pending: Money }
  previous: { date: string; rows: { buyer_type: BuyerType; buyer_id: number; quantities: ByProduct<number> }[] } | null
}

export interface ParsedEntry {
  sender: string | null
  phone: string | null
  buyer: BuyerRef | null
  quantities: ByProduct<number>
  notes: string[]
  messages: { time: string | null; text: string }[]
  reasons: string[]
  status: 'ok' | 'review'
}

export interface ParseResult {
  date: string
  entries: ParsedEntry[]
  ignored: { sender: string | null; date: string | null; time: string | null; text: string; reason: string }[]
}

export type Channel = 'IFOOD' | '99FOOD' | 'WHATSAPP'

export interface IncomingItem {
  kind?: ProductKind | null
  product_id?: number | null
  name?: string | null
  quantity: number
  unit_price?: Money | null
}

export interface IntegrationOrder {
  id: number
  source: Channel
  external_id: string
  order_date: string
  status: 'PENDENTE' | 'CONFIRMADO' | 'DESCARTADO' | 'CANCELADO'
  reasons: string[]
  delivered_by: 'LOJA' | 'APP' | null
  total: Money
  fee_amount: Money
  discount_amount: Money
  buyer_type: BuyerType | null
  buyer_id: number | null
  buyer_name: string | null
  payload: {
    customer_name?: string | null
    customer_phone?: string | null
    sender?: string | null
    company_hint?: string | null
    paid_online?: boolean
    paid?: boolean
    app_delivery_fee?: Money
    items?: IncomingItem[]
    notes?: string | null
    raw_text?: string | null
  }
  created_at: string
  decided_at: string | null
}

export interface IntegrationOrdersPage extends Page<IntegrationOrder> {
  pending: number
}

export interface SalesChannel {
  code: Channel
  name: string
  customer_id: number
  commission_own_pct: Money
  commission_app_pct: Money
  payment_fee_pct: Money
  version: number
}

export interface IntegrationKey {
  id: number
  label: string
  created_at: string
  last_used_at: string | null
  revoked_at: string | null
  key?: string
}
