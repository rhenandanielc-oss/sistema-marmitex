import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { api, errorMessage } from '../../api/client'
import { ENTRY_KEYS, useCompanyOptions, useCustomerOptions, useProducts } from '../../api/hooks'
import type { IntegrationOrder, IntegrationOrdersPage, Summary } from '../../api/types'
import { AppFeesCard } from '../../components/AppFeesCard'
import { Import99Food } from './Import99Food'
import { useToast } from '../../components/Toast'
import { Badge, Button, Card, ConfirmDialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Pagination,
  Select, Table, Td, Th } from '../../components/ui'
import { CHANNEL_LABELS, formatDate, formatDateTime, formatMoney } from '../../lib/format'
import { MONEY_PATTERN, normalizeMoneyInput } from '../../lib/money'

const STATUS: Record<string, { label: string; tone: 'green' | 'amber' | 'gray' | 'red' }> = {
  PENDENTE: { label: 'Pendente', tone: 'amber' },
  CONFIRMADO: { label: 'Lançado', tone: 'green' },
  DESCARTADO: { label: 'Descartado', tone: 'gray' },
  CANCELADO: { label: 'Cancelado no app', tone: 'red' },
}

interface ItemEdit { product_id: string; quantity: string; unit_price: string; name: string }

function useInvalidate() {
  const qc = useQueryClient()
  return () => Promise.all([qc.invalidateQueries({ queryKey: ['integration'] }),
    ...ENTRY_KEYS.map((k) => qc.invalidateQueries({ queryKey: [...k] }))])
}

/** Cartão de um pedido pendente: o ADMIN corrige o que faltar e lança (ou descarta). */
function PendingCard({ order }: { order: IntegrationOrder }) {
  const notify = useToast()
  const invalidate = useInvalidate()
  const products = useProducts(true)
  const companies = useCompanyOptions(true)
  const customers = useCustomerOptions(true)
  const isApp = order.source !== 'WHATSAPP'
  const byKind = new Map((products.data?.items ?? []).map((p) => [p.kind, p]))
  const [buyer, setBuyer] = useState(order.buyer_type && order.buyer_id ? `${order.buyer_type}:${order.buyer_id}` : '')
  const [deliveredBy, setDeliveredBy] = useState(order.delivered_by ?? '')
  const [paidOnline, setPaidOnline] = useState(!!order.payload.paid_online)
  const [items, setItems] = useState<ItemEdit[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [discarding, setDiscarding] = useState(false)

  const shownItems: ItemEdit[] = items ?? (order.payload.items ?? []).map((i) => ({
    product_id: String(i.product_id ?? (i.kind ? byKind.get(i.kind)?.id ?? '' : '')),
    quantity: String(i.quantity), unit_price: i.unit_price ? i.unit_price.replace('.', ',') : '', name: i.name ?? '',
  }))
  const setItem = (idx: number, patch: Partial<ItemEdit>) =>
    setItems(shownItems.map((it, j) => (j === idx ? { ...it, ...patch } : it)))

  const confirm = useMutation({
    mutationFn: (body: unknown) => api.post<IntegrationOrder>(`/integration/orders/${order.id}/confirm`, body),
    onSuccess: async (o) => {
      notify(`Pedido ${CHANNEL_LABELS[o.source]} #${o.external_id} lançado: ${formatMoney(o.total)}` +
        (Number(o.fee_amount) > 0 ? ` (taxa ${formatMoney(o.fee_amount)})` : '') + '.')
      await invalidate()
    },
    onError: (e) => setError(errorMessage(e)),
  })
  const discard = useMutation({
    mutationFn: () => api.post<IntegrationOrder>(`/integration/orders/${order.id}/discard`),
    onSuccess: async () => { notify('Pedido descartado.'); setDiscarding(false); await invalidate() },
    onError: (e) => notify(errorMessage(e), 'error'),
  })

  function onConfirm() {
    setError(null)
    const body: Record<string, unknown> = {}
    if (buyer) {
      const [type, id] = buyer.split(':')
      body.buyer_type = type
      body.buyer_id = Number(id)
    }
    if (isApp) {
      if (!deliveredBy) return setError('Informe quem entregou.')
      body.delivered_by = deliveredBy
      body.paid_online = paidOnline
    }
    const out = []
    for (const it of shownItems) {
      if (!it.product_id) return setError(`Escolha o item para "${it.name || 'sem nome'}".`)
      if (!/^\d+$/.test(it.quantity) || Number(it.quantity) < 1) return setError('Quantidade inválida.')
      const price = it.unit_price.trim() ? normalizeMoneyInput(it.unit_price) : null
      if (price !== null && !MONEY_PATTERN.test(price)) return setError(`Preço inválido em "${it.name || 'item'}".`)
      out.push({ product_id: Number(it.product_id), quantity: Number(it.quantity), unit_price: price, name: it.name || null })
    }
    if (!out.length) return setError('O pedido não tem itens.')
    body.items = out
    confirm.mutate(body)
  }

  return (
    <div className="rounded-md border border-amber-300 bg-amber-50/40 p-4" data-testid="pending-order">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="font-medium text-slate-900">
            <Badge tone="blue">{CHANNEL_LABELS[order.source]}</Badge>{' '}#{order.external_id} · {formatDate(order.order_date)}
          </div>
          <div className="text-sm text-slate-600">
            {[order.payload.customer_name, order.payload.sender, order.payload.customer_phone].filter(Boolean).join(' · ')}
            {order.payload.company_hint && <> · empresa citada: <strong>{order.payload.company_hint}</strong></>}
          </div>
          {order.payload.raw_text && (
            <div className="mt-1 whitespace-pre-wrap text-sm text-slate-600">“{order.payload.raw_text}”</div>
          )}
        </div>
        <span className="text-xs text-slate-500">recebido {formatDateTime(order.created_at)}</span>
      </div>
      <ul className="mt-2 list-disc pl-5 text-sm text-amber-900">
        {order.reasons.map((r, i) => <li key={i}>{r}</li>)}
      </ul>

      <div className="mt-3 flex flex-wrap items-end gap-3">
        <Field label="Comprador" htmlFor={`b-${order.id}`}>
          <Select id={`b-${order.id}`} value={buyer} onChange={(e) => setBuyer(e.target.value)} className="w-64">
            <option value="">Escolha…</option>
            <optgroup label="Empresas">
              {(companies.data?.items ?? []).map((c) => <option key={c.id} value={`COMPANY:${c.id}`}>{c.name}</option>)}
            </optgroup>
            <optgroup label="Clientes e canais">
              {(customers.data?.items ?? []).map((c) => <option key={c.id} value={`CUSTOMER:${c.id}`}>{c.name}</option>)}
            </optgroup>
          </Select>
        </Field>
        {isApp && (
          <>
            <Field label="Quem entregou" htmlFor={`d-${order.id}`}>
              <Select id={`d-${order.id}`} value={deliveredBy} onChange={(e) => setDeliveredBy(e.target.value)}>
                <option value="">Escolha…</option>
                <option value="LOJA">Nosso entregador / retirada</option>
                <option value="APP">Entregador do {CHANNEL_LABELS[order.source]}</option>
              </Select>
            </Field>
            <label className="flex items-center gap-2 pb-2 text-sm">
              <input type="checkbox" checked={paidOnline} onChange={(e) => setPaidOnline(e.target.checked)} />
              Pago pelo app
            </label>
          </>
        )}
      </div>

      <div className="mt-3 flex flex-col gap-2">
        {shownItems.map((it, idx) => (
          <div key={idx} className="flex flex-wrap items-end gap-3">
            <Field label={`Item${it.name ? ` (${it.name})` : ''}`} htmlFor={`p-${order.id}-${idx}`}>
              <Select id={`p-${order.id}-${idx}`} value={it.product_id} onChange={(e) => setItem(idx, { product_id: e.target.value })}
                className="w-56">
                <option value="">Escolha…</option>
                {(products.data?.items ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </Select>
            </Field>
            <Field label="Qtd" htmlFor={`q-${order.id}-${idx}`}>
              <Input id={`q-${order.id}-${idx}`} inputMode="numeric" className="w-20 text-right" value={it.quantity}
                onChange={(e) => setItem(idx, { quantity: e.target.value })} />
            </Field>
            <Field label="Preço (R$)" htmlFor={`v-${order.id}-${idx}`}>
              <Input id={`v-${order.id}-${idx}`} inputMode="decimal" className="w-24 text-right" value={it.unit_price}
                placeholder="combinado" onChange={(e) => setItem(idx, { unit_price: e.target.value })} />
            </Field>
          </div>
        ))}
      </div>

      {error && <div className="mt-3"><ErrorBox message={error} /></div>}
      <div className="mt-3 flex justify-end gap-2">
        <Button variant="secondary" onClick={() => setDiscarding(true)}>Descartar</Button>
        <Button onClick={onConfirm} disabled={confirm.isPending}>Conferido — lançar</Button>
      </div>
      <ConfirmDialog open={discarding} title="Descartar pedido" danger confirmLabel="Descartar" busy={discard.isPending}
        message={`O pedido ${CHANNEL_LABELS[order.source]} #${order.external_id} não será lançado.`}
        onCancel={() => setDiscarding(false)} onConfirm={() => discard.mutate()} />
    </div>
  )
}

export function AppOrdersPage() {
  const notify = useToast()
  const invalidate = useInvalidate()
  const [page, setPage] = useState(1)
  const [status, setStatus] = useState('')
  const [undoing, setUndoing] = useState<IntegrationOrder | null>(null)
  const pending = useQuery({
    queryKey: ['integration', 'orders', 'PENDENTE'],
    queryFn: () => api.get<IntegrationOrdersPage>('/integration/orders', { status: 'PENDENTE', page_size: 50 }),
    refetchInterval: 30_000,
  })
  const recent = useQuery({
    queryKey: ['integration', 'orders', 'list', status, page],
    queryFn: () => api.get<IntegrationOrdersPage>('/integration/orders', { status, page, page_size: 20 }),
    refetchInterval: 30_000,
    placeholderData: (prev) => prev,
  })
  const month = useQuery({
    queryKey: ['dashboard', 'summary', 'month'],
    queryFn: () => api.get<Summary>('/dashboard/summary', { period: 'month' }),
  })
  const undo = useMutation({
    mutationFn: (o: IntegrationOrder) => api.post<IntegrationOrder>(`/integration/orders/${o.id}/discard`),
    onSuccess: async () => { notify('Lançamento desfeito (venda e taxa excluídas).'); setUndoing(null); await invalidate() },
    onError: (e) => notify(errorMessage(e), 'error'),
  })

  return (
    <>
      <PageHeader title="Pedidos dos apps"
        subtitle="Pedidos do iFood, 99Food e WhatsApp enviados pelo sistema de impressão. Os claros são lançados sozinhos; os com dúvida esperam você aqui."
        actions={<Link to="/configuracoes/integracao" className="text-sm text-brand-700 hover:underline">Taxas e chave de integração</Link>} />

      {month.data && <AppFeesCard apps={month.data.apps ?? []} total={month.data.apps_fees_total} className="mb-6" title="Quanto os apps levaram este mês" />}

      <Import99Food />

      <Card title={`Pendentes de conferência${pending.data ? ` (${pending.data.pending})` : ''}`} className="mb-6">
        {pending.isLoading && <Loading />}
        {pending.isError && <ErrorBox message={errorMessage(pending.error)} />}
        {pending.data && pending.data.items.length === 0 && <EmptyState>Nenhum pedido esperando conferência.</EmptyState>}
        <div className="flex flex-col gap-4">
          {pending.data?.items.map((o) => <PendingCard key={o.id} order={o} />)}
        </div>
      </Card>

      <Card title="Todos os pedidos recebidos" actions={
        <Select aria-label="Situação" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }}>
          <option value="">Todas as situações</option>
          {Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </Select>
      }>
        {recent.data && recent.data.items.length === 0 && <EmptyState>Nenhum pedido recebido ainda.</EmptyState>}
        {recent.data && recent.data.items.length > 0 && (
          <>
            <Table>
              <thead><tr>
                <Th>Data</Th><Th>Origem</Th><Th>Nº</Th><Th>Comprador</Th><Th>Entrega</Th><Th className="text-right">Total</Th>
                <Th className="text-right">Taxa do app</Th><Th className="text-right">Cupom</Th><Th>Situação</Th><Th className="text-right">Ações</Th>
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {recent.data.items.map((o) => (
                  <tr key={o.id}>
                    <Td className="tabular">{formatDate(o.order_date)}</Td>
                    <Td>{CHANNEL_LABELS[o.source]}</Td>
                    <Td className="tabular">{o.external_id}</Td>
                    <Td>{o.buyer_name ?? '—'}{o.payload.customer_name && <div className="text-xs text-slate-500">{o.payload.customer_name}</div>}</Td>
                    <Td>{o.delivered_by === 'APP' ? 'Entregador do app' : o.delivered_by === 'LOJA' ? 'Nossa' : '—'}</Td>
                    <Td className="tabular text-right">{formatMoney(o.total)}</Td>
                    <Td className="tabular text-right">{o.status === 'CONFIRMADO' && Number(o.fee_amount) > 0 ? formatMoney(o.fee_amount) : '—'}</Td>
                    <Td className="tabular text-right">{o.status === 'CONFIRMADO' && Number(o.discount_amount) > 0 ? formatMoney(o.discount_amount) : '—'}</Td>
                    <Td><Badge tone={STATUS[o.status].tone}>{STATUS[o.status].label}</Badge></Td>
                    <Td className="text-right">
                      {o.status === 'CONFIRMADO' && (
                        <Button variant="ghost" className="text-red-600" onClick={() => setUndoing(o)}>Desfazer</Button>
                      )}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pagination page={recent.data.page} pages={recent.data.pages} total={recent.data.total} onChange={setPage} />
          </>
        )}
      </Card>
      <ConfirmDialog open={!!undoing} title="Desfazer lançamento" danger confirmLabel="Desfazer" busy={undo.isPending}
        message={undoing && `Excluir a venda e a taxa do pedido ${CHANNEL_LABELS[undoing.source]} #${undoing.external_id}?`}
        onCancel={() => setUndoing(null)} onConfirm={() => undoing && undo.mutate(undoing)} />
    </>
  )
}
