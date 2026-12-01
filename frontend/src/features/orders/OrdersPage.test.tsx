import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import type { DaySheet, ParseResult } from '../../api/types'
import { ADMIN, mockApi, renderApp } from '../../test/utils'
import { OrdersPage } from './OrdersPage'

const PRODUCTS = [
  { id: 1, name: 'Almoço/Janta', kind: 'MARMITA', default_price: '20.00', sort_order: 1, is_active: true, version: 1 },
  { id: 2, name: 'Café da manhã', kind: 'CAFE_MANHA', default_price: '10.00', sort_order: 2, is_active: true, version: 1 },
] as DaySheet['products']

function buyerRow(id: number, name: string, quantities: Record<string, number> = {}, type: 'COMPANY' | 'CUSTOMER' = 'COMPANY') {
  return {
    buyer: { type, id, name, location: null, is_active: true }, default_payment_status: 'PENDENTE' as const,
    payment_status: Object.keys(quantities).length ? 'PENDENTE' as const : null,
    prices: { 1: '20.00', 2: '10.00' }, quantities, total: Object.keys(quantities).length ? '400.00' : '0.00', pending: '0.00',
  }
}

function makeSheet(): DaySheet {
  return {
    date: '2026-11-15', products: PRODUCTS,
    rows: [buyerRow(1, 'Raimundo Construções', { 1: 20 }), buyerRow(2, 'Construtora Beta'), buyerRow(3, 'João', {}, 'CUSTOMER')],
    totals: { quantities: { 1: 20, 2: 0 }, revenue: '400.00', pending: '400.00' },
    previous: { date: '2026-11-14', rows: [{ buyer_type: 'COMPANY', buyer_id: 2, quantities: { 1: 12 } }] },
  }
}

function setup(parse?: ParseResult) {
  const sheet = makeSheet()
  return mockApi((url, init) => {
    const p = url.pathname
    if (p === '/api/v1/auth/me') return { body: ADMIN }
    if (p === '/api/v1/orders/day' && init.method === 'PUT') return { body: sheet }
    if (p === '/api/v1/orders/day') return { body: sheet }
    if (p === '/api/v1/orders/parse-whatsapp') return { body: parse }
    if (p === '/api/v1/whatsapp-contacts') return { status: 201, body: { id: 9, label: 'x', buyer_type: 'COMPANY', buyer_id: 2 } }
    return undefined
  })
}

describe('Pedidos do Dia', () => {
  it('Enter desce para a linha de baixo e salvar envia só quem mudou', async () => {
    const { calls } = setup()
    renderApp(<OrdersPage />)
    const first = await screen.findByLabelText('Almoço/Janta — Raimundo Construções')
    expect(first).toHaveValue('20')
    await userEvent.click(first)
    await userEvent.keyboard('{Enter}')
    const beta = screen.getByLabelText('Almoço/Janta — Construtora Beta')
    expect(beta).toHaveFocus()
    await userEvent.keyboard('13')
    expect(screen.getByTestId('total-1')).toHaveTextContent('33')
    await userEvent.click(screen.getByRole('button', { name: 'Salvar (1)' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    const put = calls.find((c) => c.method === 'PUT')!
    expect(put.body).toEqual({ date: expect.any(String), rows: [
      { buyer_type: 'COMPANY', buyer_id: 2, quantities: { 1: 13, 2: 0 }, prices: {} }] })
  })

  it('repetir último dia preenche quem não pediu ainda', async () => {
    setup()
    renderApp(<OrdersPage />)
    await screen.findByLabelText('Almoço/Janta — Construtora Beta')
    await userEvent.click(screen.getByRole('button', { name: /Repetir último dia/ }))
    expect(screen.getByLabelText('Almoço/Janta — Construtora Beta')).toHaveValue('12')
    expect(screen.getByLabelText('Almoço/Janta — Raimundo Construções')).toHaveValue('20')
    expect(screen.getByText('não salvo')).toBeInTheDocument()
  })

  it('colar do WhatsApp: desconhecido exige escolher comprador e só entra o que foi conferido', async () => {
    const { calls } = setup({
      date: '2026-11-15',
      entries: [
        { sender: '+55 21 99999-0000', phone: '21999990000', buyer: null, quantities: { 1: 3 }, notes: [],
          messages: [{ time: '08:00', text: '3 marmita' }],
          reasons: ['contato desconhecido — escolha o comprador (número 21999990000)'], status: 'review' },
        { sender: 'Raimundo', phone: null, buyer: { type: 'COMPANY', id: 1, name: 'Raimundo Construções' },
          quantities: { 1: 22, 2: 5 }, notes: [], messages: [{ time: '07:10', text: '22 almoço e 5 café da manhã' }],
          reasons: [], status: 'ok' },
      ],
      ignored: [{ sender: 'Raimundo', date: '2026-11-15', time: '08:05', text: 'bom dia', reason: 'sem pedido identificado' }],
    })
    renderApp(<OrdersPage />)
    await userEvent.click(await screen.findByRole('button', { name: 'Colar do WhatsApp' }))
    await userEvent.click(screen.getByLabelText('Mensagens copiadas'))
    await userEvent.paste('[07:10, 15/11/2026] Raimundo: 22 almoço')
    await userEvent.click(screen.getByRole('button', { name: 'Ler mensagens' }))
    const cards = await screen.findAllByTestId('wa-entry')
    expect(within(cards[0]).getByText(/número 21999990000/, { selector: 'li' })).toBeInTheDocument()

    // Marcou o desconhecido como conferido mas não escolheu o comprador: bloqueia.
    await userEvent.click(within(cards[0]).getByLabelText('Conferido'))
    await userEvent.click(screen.getByRole('button', { name: 'Colocar na folha' }))
    expect(await screen.findByText(/Escolha o comprador de "\+55 21 99999-0000"/)).toBeInTheDocument()

    await userEvent.selectOptions(within(cards[0]).getByLabelText('Comprador'), 'COMPANY:2')
    await userEvent.click(screen.getByRole('button', { name: 'Colocar na folha' }))
    await waitFor(() => expect(screen.queryByTestId('wa-entry')).not.toBeInTheDocument())

    // O contato novo é lembrado; nada foi salvo ainda.
    const contact = calls.find((c) => c.url.pathname === '/api/v1/whatsapp-contacts')!
    expect(contact.body).toEqual({ label: '+55 21 99999-0000', buyer_type: 'COMPANY', buyer_id: 2 })
    expect(calls.some((c) => c.method === 'PUT')).toBe(false)
    expect(screen.getByLabelText('Almoço/Janta — Construtora Beta')).toHaveValue('3')
    expect(screen.getByLabelText('Almoço/Janta — Raimundo Construções')).toHaveValue('22')
    expect(screen.getByLabelText('Café da manhã — Raimundo Construções')).toHaveValue('5')
  })
})
