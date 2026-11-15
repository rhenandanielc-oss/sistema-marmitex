/**
 * Lógica da folha "Pedidos do Dia" sem React (testável isoladamente).
 *
 * A folha guarda só o que o usuário digitou (`Edits`) por cima do que veio do servidor.
 * Nenhum cálculo financeiro é feito aqui: totais em R$ vêm sempre da API.
 * Somar quantidades (contagem de marmitas) não é cálculo financeiro.
 */

import type { BuyerType, DayRow, DaySheet, PaymentStatus, Product } from '../../api/types'
import { normalizeMoneyInput } from '../../lib/money'

export type RowKey = `${BuyerType}:${number}`

export interface RowEdit {
  quantities: Record<string, string>
  prices: Record<string, string>
  payment?: PaymentStatus
  notes?: string
}

export type Edits = Record<RowKey, RowEdit>

export function rowKey(type: BuyerType, id: number): RowKey {
  return `${type}:${id}`
}

export function keyOf(row: DayRow): RowKey {
  return rowKey(row.buyer.type, row.buyer.id)
}

/** Quantidade exibida: o que foi digitado, ou o que está salvo. */
export function shownQty(row: DayRow, edit: RowEdit | undefined, productId: number): string {
  const typed = edit?.quantities[productId]
  if (typed !== undefined) return typed
  const saved = row.quantities[productId]
  return saved ? String(saved) : ''
}

export function shownPrice(row: DayRow, edit: RowEdit | undefined, productId: number): string {
  const typed = edit?.prices[productId]
  if (typed !== undefined) return typed
  return (row.prices[productId] ?? '').replace('.', ',')
}

export function parseQty(value: string): number | null {
  const v = value.trim()
  if (v === '') return 0
  if (!/^\d{1,5}$/.test(v)) return null
  return Number(v)
}

const PRICE_RE = /^\d{1,7}([.,]\d{1,2})?$/

export function parsePrice(value: string): string | null {
  const v = normalizeMoneyInput(value)
  return PRICE_RE.test(v) ? v : null
}

/** Linha tem diferença em relação ao que está salvo? */
export function isDirty(row: DayRow, edit: RowEdit | undefined, products: Product[]): boolean {
  if (!edit) return false
  for (const p of products) {
    const typed = edit.quantities[p.id]
    if (typed !== undefined && parseQty(typed) !== (row.quantities[p.id] ?? 0)) return true
    const price = edit.prices[p.id]
    if (price !== undefined && parsePrice(price) !== row.prices[p.id]) return true
  }
  if (edit.payment && edit.payment !== (row.payment_status ?? row.default_payment_status)) return true
  return false
}

export interface RowProblem {
  key: RowKey
  name: string
  message: string
}

export interface SaveRow {
  buyer_type: BuyerType
  buyer_id: number
  quantities: Record<string, number>
  prices: Record<string, string>
  payment_status?: PaymentStatus
  notes?: string
}

/** Monta o envio (somente linhas alteradas) e lista os problemas de digitação. */
export function buildSave(sheet: DaySheet, edits: Edits): { rows: SaveRow[]; problems: RowProblem[] } {
  const rows: SaveRow[] = []
  const problems: RowProblem[] = []
  for (const row of sheet.rows) {
    const key = keyOf(row)
    const edit = edits[key]
    if (!isDirty(row, edit, sheet.products) || !edit) continue
    const out: SaveRow = { buyer_type: row.buyer.type, buyer_id: row.buyer.id, quantities: {}, prices: {} }
    for (const p of sheet.products) {
      const qty = parseQty(shownQty(row, edit, p.id))
      if (qty === null) {
        problems.push({ key, name: row.buyer.name, message: `quantidade inválida em ${p.name}` })
        continue
      }
      out.quantities[p.id] = qty
      const typedPrice = edit.prices[p.id]
      if (typedPrice !== undefined) {
        const price = parsePrice(typedPrice)
        if (price === null) problems.push({ key, name: row.buyer.name, message: `preço inválido em ${p.name}` })
        else if (price !== row.prices[p.id]) out.prices[p.id] = price
      }
    }
    if (edit.payment) out.payment_status = edit.payment
    if (edit.notes) out.notes = edit.notes
    rows.push(out)
  }
  return { rows, problems }
}

/** Envio que desfaz um salvamento: volta quantidades, preços e pagamento ao que estava antes. */
export function buildUndo(before: DaySheet, saved: SaveRow[]): SaveRow[] {
  const byKey = new Map(before.rows.map((r) => [keyOf(r), r]))
  return saved.flatMap((s) => {
    const row = byKey.get(rowKey(s.buyer_type, s.buyer_id))
    if (!row) return []
    const quantities: Record<string, number> = {}
    for (const p of before.products) quantities[p.id] = row.quantities[p.id] ?? 0
    const prices: Record<string, string> = {}
    for (const pid of Object.keys(s.prices)) if (row.prices[pid]) prices[pid] = row.prices[pid]
    const undo: SaveRow = { buyer_type: s.buyer_type, buyer_id: s.buyer_id, quantities, prices }
    if (s.payment_status && (row.payment_status === 'PAGO' || row.payment_status === 'PENDENTE')) {
      undo.payment_status = row.payment_status
    }
    return [undo]
  })
}

/** "Repetir último dia": preenche quem ainda não tem pedido hoje com as quantidades do último dia com pedidos. */
export function repeatPrevious(sheet: DaySheet, edits: Edits): { edits: Edits; filled: number } {
  if (!sheet.previous) return { edits, filled: 0 }
  const next: Edits = { ...edits }
  let filled = 0
  const rows = new Map(sheet.rows.map((r) => [keyOf(r), r]))
  for (const prev of sheet.previous.rows) {
    const key = rowKey(prev.buyer_type, prev.buyer_id)
    const row = rows.get(key)
    if (!row || !row.buyer.is_active) continue
    const hasSomething = sheet.products.some((p) => (parseQty(shownQty(row, next[key], p.id)) ?? 0) > 0)
    if (hasSomething) continue
    const quantities: Record<string, string> = { ...(next[key]?.quantities ?? {}) }
    for (const p of sheet.products) {
      const q = prev.quantities[p.id]
      if (q) quantities[p.id] = String(q)
    }
    next[key] = { ...(next[key] ?? { prices: {} }), quantities }
    filled += 1
  }
  return { edits: next, filled }
}

/** Soma das quantidades de cada item na tela (inclui o que ainda não foi salvo). */
export function screenTotals(sheet: DaySheet, edits: Edits): Record<string, number> {
  const totals: Record<string, number> = {}
  for (const p of sheet.products) {
    totals[p.id] = sheet.rows.reduce((acc, r) => acc + (parseQty(shownQty(r, edits[keyOf(r)], p.id)) ?? 0), 0)
  }
  return totals
}

function plural(qty: number, name: string): string {
  return `${qty} ${name}`
}

/** Texto para responder ao cliente no WhatsApp, a partir do que está SALVO. */
export function confirmationText(row: DayRow, products: Product[], date: string): string {
  const [y, m, d] = date.split('-')
  const items = products
    .filter((p) => (row.quantities[p.id] ?? 0) > 0)
    .map((p) => plural(row.quantities[p.id], p.name))
  const list = items.length ? items.join(', ') : 'nenhum item'
  return `Pedido confirmado - ${row.buyer.name} - ${d}/${m}/${y}: ${list}. Obrigado!`
}
