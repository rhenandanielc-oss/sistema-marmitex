import { describe, expect, it } from 'vitest'

import type { DayRow, DaySheet, Product } from '../../api/types'
import { buildSave, buildUndo, confirmationText, isDirty, repeatPrevious, screenTotals } from './sheet'

const P = (id: number, name: string, kind: Product['kind'], price: string): Product =>
  ({ id, name, kind, default_price: price, sort_order: id, is_active: true, version: 1 })
const MEAL = P(1, 'Almoço/Janta', 'MARMITA', '20.00')
const CAFE = P(2, 'Café da manhã', 'CAFE_MANHA', '10.00')
const SODA = P(4, 'Refrigerante', 'BEBIDA', '0.00')

function row(id: number, name: string, quantities: Record<string, number> = {}, extra: Partial<DayRow> = {}): DayRow {
  return {
    buyer: { type: 'COMPANY', id, name, location: null, is_active: true },
    default_payment_status: 'PENDENTE', payment_status: Object.keys(quantities).length ? 'PENDENTE' : null,
    prices: { 1: '20.00', 2: '10.00', 4: '0.00' }, quantities, total: '0.00', pending: '0.00', ...extra,
  }
}

function sheet(rows: DayRow[], previous: DaySheet['previous'] = null): DaySheet {
  return { date: '2026-11-15', products: [MEAL, CAFE, SODA], rows, previous,
    totals: { quantities: {}, revenue: '0.00', pending: '0.00' } }
}

describe('folha Pedidos do Dia', () => {
  it('envia só as linhas alteradas, com todas as quantidades da linha', () => {
    const s = sheet([row(1, 'Alfa', { 1: 20 }), row(2, 'Beta')])
    const { rows, problems } = buildSave(s, { 'COMPANY:2': { quantities: { 1: '13', 2: '4' }, prices: {} } })
    expect(problems).toEqual([])
    expect(rows).toEqual([{ buyer_type: 'COMPANY', buyer_id: 2, quantities: { 1: 13, 2: 4, 4: 0 }, prices: {} }])
  })

  it('digitar o mesmo valor salvo não conta como alteração', () => {
    const r = row(1, 'Alfa', { 1: 20 })
    expect(isDirty(r, { quantities: { 1: '20' }, prices: {} }, [MEAL])).toBe(false)
    expect(isDirty(r, { quantities: { 1: '21' }, prices: {} }, [MEAL])).toBe(true)
  })

  it('aponta quantidade e preço inválidos sem enviar', () => {
    const s = sheet([row(1, 'Alfa')])
    const { problems } = buildSave(s, { 'COMPANY:1': { quantities: { 1: '2a' }, prices: { 4: 'abc' } } })
    expect(problems.map((p) => p.message)).toEqual(['quantidade inválida em Almoço/Janta', 'preço inválido em Refrigerante'])
  })

  it('preço do refrigerante cobrado vai junto (vírgula vira ponto)', () => {
    const s = sheet([row(1, 'Alfa', { 1: 10 })])
    const { rows } = buildSave(s, { 'COMPANY:1': { quantities: { 4: '2' }, prices: { 4: '6,50' } } })
    expect(rows[0].prices).toEqual({ 4: '6.50' })
    expect(rows[0].quantities).toEqual({ 1: 10, 2: 0, 4: 2 })
  })

  it('repetir último dia preenche só quem ainda não tem pedido', () => {
    const s = sheet([row(1, 'Alfa', { 1: 5 }), row(2, 'Beta'), row(3, 'Gama', {}, {
      buyer: { type: 'COMPANY', id: 3, name: 'Gama', location: null, is_active: false } })],
    { date: '2026-11-14', rows: [
      { buyer_type: 'COMPANY', buyer_id: 1, quantities: { 1: 30 } },
      { buyer_type: 'COMPANY', buyer_id: 2, quantities: { 1: 12, 2: 3 } },
      { buyer_type: 'COMPANY', buyer_id: 3, quantities: { 1: 9 } },
    ] })
    const { edits, filled } = repeatPrevious(s, {})
    expect(filled).toBe(1)
    expect(edits).toEqual({ 'COMPANY:2': { prices: {}, quantities: { 1: '12', 2: '3' } } })
    expect(screenTotals(s, edits)).toEqual({ 1: 17, 2: 3, 4: 0 })
  })

  it('desfazer volta às quantidades de antes', () => {
    const before = sheet([row(1, 'Alfa', { 1: 20 })])
    const undo = buildUndo(before, [{ buyer_type: 'COMPANY', buyer_id: 1, quantities: { 1: 25, 2: 0, 4: 0 }, prices: {} }])
    expect(undo).toEqual([{ buyer_type: 'COMPANY', buyer_id: 1, quantities: { 1: 20, 2: 0, 4: 0 }, prices: {} }])
  })

  it('texto de confirmação para o WhatsApp', () => {
    const text = confirmationText(row(1, 'Raimundo', { 1: 20, 2: 5 }), [MEAL, CAFE, SODA], '2026-11-15')
    expect(text).toBe('Pedido confirmado - Raimundo - 15/11/2026: 20 Almoço/Janta, 5 Café da manhã. Obrigado!')
  })
})
