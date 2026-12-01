import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { ADMIN, mockApi, page, renderApp } from '../../test/utils'
import { AppOrdersPage } from './AppOrdersPage'

const MEAL = { id: 1, name: 'Almoço/Janta', kind: 'MARMITA', default_price: '20.00', sort_order: 1, is_active: true, version: 1 }
const PENDING = {
  id: 5, source: 'IFOOD', external_id: 'A-2', order_date: '2026-12-01', status: 'PENDENTE',
  reasons: ['não informado quem entregou (loja ou entregador do app)'], delivered_by: null, total: '44.00',
  fee_amount: '0.00', buyer_type: 'CUSTOMER', buyer_id: 9, buyer_name: 'iFood',
  payload: { customer_name: 'Maria', paid_online: true, items: [{ kind: 'MARMITA', name: 'Marmitex G', quantity: 2, unit_price: '22.00' }] },
  created_at: '2026-12-01T15:00:00Z', decided_at: null,
}

describe('Pedidos dos apps', () => {
  it('pendente: exige quem entregou e envia as correções', async () => {
    const { calls } = mockApi((url, init) => {
      const p = url.pathname
      if (p === '/api/v1/auth/me') return { body: ADMIN }
      if (p === '/api/v1/products') return { body: page([MEAL]) }
      if (p === '/api/v1/companies') return { body: page([]) }
      if (p === '/api/v1/customers') return { body: page([{ id: 9, name: 'iFood', is_active: true }]) }
      if (p === '/api/v1/integration/orders/5/confirm') return { body: { ...PENDING, status: 'CONFIRMADO', fee_amount: '13.10' } }
      if (p === '/api/v1/integration/orders' && url.searchParams.get('status') === 'PENDENTE') {
        return { body: { ...page([PENDING]), pending: 1 } }
      }
      if (p === '/api/v1/integration/orders') return { body: { ...page([]), pending: 1 } }
      void init
      return undefined
    })
    renderApp(<AppOrdersPage />)
    const card = await screen.findByTestId('pending-order')
    expect(within(card).getByText(/quem entregou/, { selector: 'li' })).toBeInTheDocument()
    await waitFor(() => expect(within(card).getByLabelText(/^Item/)).toHaveValue('1'))
    await userEvent.click(within(card).getByRole('button', { name: 'Conferido — lançar' }))
    expect(await within(card).findByText('Informe quem entregou.')).toBeInTheDocument()

    await userEvent.selectOptions(within(card).getByLabelText('Quem entregou'), 'APP')
    await userEvent.click(within(card).getByRole('button', { name: 'Conferido — lançar' }))
    await waitFor(() => expect(calls.some((c) => c.url.pathname.endsWith('/confirm'))).toBe(true))
    const body = calls.find((c) => c.url.pathname.endsWith('/confirm'))!.body
    expect(body).toEqual({ buyer_type: 'CUSTOMER', buyer_id: 9, delivered_by: 'APP', paid_online: true,
      items: [{ product_id: 1, quantity: 2, unit_price: '22.00', name: 'Marmitex G' }] })
    expect(await screen.findByText(/lançado: R\$\s44,00 \(taxa R\$\s13,10\)/)).toBeInTheDocument()
  })
})
