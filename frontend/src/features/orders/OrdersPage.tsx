import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState, type KeyboardEvent } from 'react'
import { Link } from 'react-router-dom'

import { api, errorMessage } from '../../api/client'
import { ENTRY_KEYS } from '../../api/hooks'
import type { DayRow, DaySheet, PaymentStatus } from '../../api/types'
import { useToast } from '../../components/Toast'
import { Badge, Button, Card, ConfirmDialog, EmptyState, ErrorBox, Input, Loading, PageHeader, Select, cx }
  from '../../components/ui'
import { GIFTABLE_KINDS, formatDate, formatInt, formatMoney, todayIso } from '../../lib/format'
import { buildSave, buildUndo, confirmationText, isDirty, keyOf, parsePrice, parseQty, repeatPrevious,
  screenTotals, shownPrice, shownQty, type Edits, type RowEdit, type RowKey, type SaveRow } from './sheet'
import { WhatsappImport, type ImportedOrder } from './WhatsappImport'

function focusCell(row: number, col: number) {
  const el = document.querySelector<HTMLInputElement>(`input[data-row="${row}"][data-col="${col}"]`)
  if (el) {
    el.focus()
    el.select()
  }
}

/** Enter / setas: desce ou sobe na mesma coluna (como numa planilha). */
function onCellKey(e: KeyboardEvent<HTMLInputElement>, row: number, col: number) {
  if (e.key === 'Enter' || e.key === 'ArrowDown') {
    e.preventDefault()
    focusCell(row + 1, col)
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    focusCell(row - 1, col)
  }
}

function blank(edit: RowEdit | undefined): RowEdit {
  return { quantities: {}, prices: {}, ...edit }
}

async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

export function OrdersPage() {
  const notify = useToast()
  const queryClient = useQueryClient()
  const [date, setDate] = useState(todayIso())
  const [edits, setEdits] = useState<Edits>({})
  const [search, setSearch] = useState('')
  const [onlyWithOrder, setOnlyWithOrder] = useState(false)
  const [showPrices, setShowPrices] = useState(false)
  const [importing, setImporting] = useState(false)
  const [pendingDate, setPendingDate] = useState<string | null>(null)
  const [problems, setProblems] = useState<string[]>([])
  const [undo, setUndo] = useState<{ date: string; rows: SaveRow[] } | null>(null)

  const sheetQuery = useQuery({
    queryKey: ['orders', 'day', date],
    queryFn: () => api.get<DaySheet>('/orders/day', { date }),
    refetchOnMount: 'always', // outro notebook pode ter lançado pedidos
  })
  const sheet = sheetQuery.data

  const dirtyKeys = useMemo(() => {
    if (!sheet) return new Set<RowKey>()
    return new Set(sheet.rows.filter((r) => isDirty(r, edits[keyOf(r)], sheet.products)).map(keyOf))
  }, [sheet, edits])
  const dirty = dirtyKeys.size > 0

  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const afterSave = (data: DaySheet) => {
    queryClient.setQueryData(['orders', 'day', data.date], data)
    for (const key of ENTRY_KEYS) if (key[0] !== 'orders') void queryClient.invalidateQueries({ queryKey: [...key] })
  }

  const save = useMutation({
    mutationFn: (rows: SaveRow[]) => api.put<DaySheet>('/orders/day', { date, rows }),
    onSuccess: (data, rows) => {
      if (sheet) setUndo({ date, rows: buildUndo(sheet, rows) })
      setEdits({})
      setProblems([])
      afterSave(data)
      notify(`Pedidos salvos: ${rows.length} comprador(es) atualizado(s).`)
    },
    onError: (e) => notify(errorMessage(e), 'error'),
  })

  const revert = useMutation({
    mutationFn: (u: { date: string; rows: SaveRow[] }) => api.put<DaySheet>('/orders/day', u),
    onSuccess: (data) => {
      setUndo(null)
      setEdits({})
      afterSave(data)
      notify('Último salvamento desfeito.')
    },
    onError: (e) => notify(errorMessage(e), 'error'),
  })

  const rows = useMemo(() => {
    if (!sheet) return []
    const q = search.trim().toLowerCase()
    return sheet.rows.filter((r) => {
      if (q && !r.buyer.name.toLowerCase().includes(q) && !(r.buyer.location ?? '').toLowerCase().includes(q)) {
        return false
      }
      if (onlyWithOrder) {
        const has = sheet.products.some((p) => (parseQty(shownQty(r, edits[keyOf(r)], p.id)) ?? 0) > 0)
        if (!has) return false
      }
      return true
    })
  }, [sheet, search, onlyWithOrder, edits])

  if (sheetQuery.isLoading) return <Loading />
  if (sheetQuery.isError || !sheet) return <ErrorBox message={errorMessage(sheetQuery.error)} />

  const totals = screenTotals(sheet, edits)
  const products = sheet.products

  function setQty(key: RowKey, pid: number, value: string) {
    setEdits((prev) => { const e = blank(prev[key]); return { ...prev, [key]: { ...e, quantities: { ...e.quantities, [pid]: value } } } })
  }
  function setPrice(key: RowKey, pid: number, value: string) {
    setEdits((prev) => { const e = blank(prev[key]); return { ...prev, [key]: { ...e, prices: { ...e.prices, [pid]: value } } } })
  }
  function setPayment(key: RowKey, value: PaymentStatus) {
    setEdits((prev) => ({ ...prev, [key]: { ...blank(prev[key]), payment: value } }))
  }

  function onSave() {
    if (!sheet) return
    const { rows: out, problems: found } = buildSave(sheet, edits)
    if (found.length) {
      setProblems(found.map((p) => `${p.name}: ${p.message}`))
      return
    }
    if (!out.length) {
      notify('Nada para salvar.', 'info')
      return
    }
    save.mutate(out)
  }

  function onRepeat() {
    if (!sheet) return
    const { edits: next, filled } = repeatPrevious(sheet, edits)
    setEdits(next)
    if (filled && sheet.previous) {
      notify(`${filled} comprador(es) preenchido(s) com o pedido de ${formatDate(sheet.previous.date)}. Ajuste e salve.`, 'info')
    } else {
      notify('Nenhum comprador para preencher (todos já têm pedido hoje).', 'info')
    }
  }

  function onImport(orders: ImportedOrder[]) {
    if (!sheet) return
    setEdits((prev) => {
      const next = { ...prev }
      for (const o of orders) {
        const row = sheet.rows.find((r) => keyOf(r) === o.key)
        if (!row) continue
        const quantities = { ...(next[o.key]?.quantities ?? {}) }
        for (const p of products) {
          const incoming = o.quantities[p.id]
          if (incoming === undefined) continue
          const now = parseQty(shownQty(row, next[o.key], p.id)) ?? 0
          quantities[p.id] = String(o.mode === 'add' ? now + incoming : incoming)
        }
        next[o.key] = { ...blank(next[o.key]), quantities, notes: o.notes || next[o.key]?.notes }
      }
      return next
    })
    setImporting(false)
    notify(`${orders.length} pedido(s) colocado(s) na folha. Confira e clique em Salvar.`, 'info')
  }

  function changeDate(value: string) {
    if (!value) return
    if (dirty) setPendingDate(value)
    else {
      setDate(value)
      setUndo(null)
    }
  }

  async function copyConfirmation(row: DayRow) {
    if (!sheet) return
    const ok = await copy(confirmationText(row, products, sheet.date))
    notify(ok ? `Confirmação de ${row.buyer.name} copiada. Cole no WhatsApp.` : 'Não foi possível copiar.', ok ? 'success' : 'error')
  }

  return (
    <>
      <PageHeader title="Pedidos do Dia"
        subtitle="Digite as quantidades de cada comprador. Enter desce para a linha de baixo. Só as diferenças são gravadas."
        actions={
          <>
            <Button variant="secondary" onClick={() => setImporting(true)}>Colar do WhatsApp</Button>
            <Button variant="secondary" onClick={onRepeat} disabled={!sheet.previous}
              title={sheet.previous ? `Copiar pedidos de ${formatDate(sheet.previous.date)}` : 'Sem pedidos anteriores'}>
              Repetir último dia{sheet.previous ? ` (${formatDate(sheet.previous.date).slice(0, 5)})` : ''}
            </Button>
            <Button onClick={onSave} disabled={!dirty || save.isPending}>
              Salvar{dirty ? ` (${dirtyKeys.size})` : ''}
            </Button>
          </>
        } />

      <Card>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm text-slate-700">
            Data
            <Input type="date" aria-label="Data dos pedidos" value={date} max={todayIso()}
              onChange={(e) => changeDate(e.target.value)} />
          </label>
          <Input aria-label="Procurar comprador" placeholder="Procurar comprador ou obra…" value={search}
            onChange={(e) => setSearch(e.target.value)} className="w-64" />
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={onlyWithOrder} onChange={(e) => setOnlyWithOrder(e.target.checked)} />
            Só quem pediu
          </label>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={showPrices} onChange={(e) => setShowPrices(e.target.checked)} />
            Mostrar/alterar preços
          </label>
          {undo && undo.date === date && !dirty && (
            <Button variant="ghost" onClick={() => revert.mutate(undo)} disabled={revert.isPending}>
              Desfazer último salvamento
            </Button>
          )}
        </div>

        {problems.length > 0 && (
          <div className="mb-3"><ErrorBox message={`Corrija antes de salvar: ${problems.join('; ')}.`} /></div>
        )}

        {sheet.rows.length === 0 && (
          <EmptyState>
            Nenhum comprador ativo. Cadastre em <Link className="text-brand-600 underline" to="/cadastros/empresas">Empresas</Link>{' '}
            ou <Link className="text-brand-600 underline" to="/cadastros/clientes">Clientes avulsos</Link>.
          </EmptyState>
        )}

        {sheet.rows.length > 0 && (
          <div className="overflow-x-auto">
            <table className="min-w-full border-separate border-spacing-0 text-sm">
              <thead>
                <tr>
                  <th scope="col" className="sticky left-0 bg-white px-3 py-2 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Comprador
                  </th>
                  {products.map((p) => (
                    <th key={p.id} scope="col" className="px-2 py-2 text-right text-xs font-semibold uppercase tracking-wide text-slate-500">
                      {p.name}
                      {!p.is_active && <span className="ml-1 font-normal normal-case">(inativo)</span>}
                    </th>
                  ))}
                  <th scope="col" className="px-3 py-2 text-right text-xs font-semibold uppercase tracking-wide text-slate-500">Total salvo</th>
                  <th scope="col" className="px-3 py-2 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">Pagamento</th>
                  <th scope="col" className="px-3 py-2"><span className="sr-only">Ações</span></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row, ri) => {
                  const key = keyOf(row)
                  const edit = edits[key]
                  const rowDirty = dirtyKeys.has(key)
                  const hasSaved = Object.values(row.quantities).some((q) => q > 0)
                  return (
                    <tr key={key} className={cx(rowDirty ? 'bg-amber-50' : ri % 2 ? 'bg-slate-50/60' : 'bg-white')}>
                      <td className={cx('sticky left-0 border-b border-slate-100 px-3 py-1.5', rowDirty ? 'bg-amber-50' : 'bg-inherit')}>
                        <div className="font-medium text-slate-900">
                          {row.buyer.name}
                          {row.buyer.type === 'CUSTOMER' && <span className="ml-1 text-xs font-normal text-slate-500">(cliente)</span>}
                          {!row.buyer.is_active && <span className="ml-1"><Badge>Inativo</Badge></span>}
                        </div>
                        {row.buyer.location && <div className="text-xs text-slate-500">{row.buyer.location}</div>}
                      </td>
                      {products.map((p, ci) => {
                        const value = shownQty(row, edit, p.id)
                        const invalid = parseQty(value) === null
                        const price = shownPrice(row, edit, p.id)
                        const priceInvalid = showPrices && parsePrice(price) === null
                        return (
                          <td key={p.id} className="border-b border-slate-100 px-2 py-1.5 text-right align-top">
                            <Input aria-label={`${p.name} — ${row.buyer.name}`} inputMode="numeric" autoComplete="off"
                              data-row={ri} data-col={ci} value={value}
                              disabled={!row.buyer.is_active && !hasSaved}
                              onChange={(e) => setQty(key, p.id, e.target.value)}
                              onFocus={(e) => e.target.select()}
                              onKeyDown={(e) => onCellKey(e, ri, ci)}
                              className={cx('w-20 text-right tabular', invalid && 'border-red-500 ring-1 ring-red-500')} />
                            {showPrices && (
                              <div className="mt-1 flex items-center justify-end gap-1 text-xs text-slate-500">
                                R$
                                <Input aria-label={`Preço ${p.name} — ${row.buyer.name}`} inputMode="decimal"
                                  value={price} onChange={(e) => setPrice(key, p.id, e.target.value)}
                                  className={cx('w-20 px-2 py-1 text-right text-xs tabular', priceInvalid && 'border-red-500')} />
                              </div>
                            )}
                            {!showPrices && GIFTABLE_KINDS.has(p.kind) && row.prices[p.id] === '0.00' && Number(value) > 0 && (
                              <div className="mt-0.5 text-xs text-slate-500">brinde</div>
                            )}
                          </td>
                        )
                      })}
                      <td className="border-b border-slate-100 px-3 py-1.5 text-right tabular">
                        {hasSaved ? formatMoney(row.total) : '—'}
                        {rowDirty && <div className="text-xs font-medium text-amber-800">não salvo</div>}
                      </td>
                      <td className="border-b border-slate-100 px-3 py-1.5">
                        <Select aria-label={`Pagamento — ${row.buyer.name}`} className="py-1"
                          value={edit?.payment ?? (row.payment_status === 'MISTO' ? 'MISTO'
                            : row.payment_status ?? row.default_payment_status)}
                          onChange={(e) => setPayment(key, e.target.value as PaymentStatus)}>
                          {row.payment_status === 'MISTO' && !edit?.payment && <option value="MISTO" disabled>Parcial</option>}
                          <option value="PENDENTE">Pendente</option>
                          <option value="PAGO">Pago</option>
                        </Select>
                      </td>
                      <td className="border-b border-slate-100 px-3 py-1.5 text-right">
                        {hasSaved && !rowDirty && (
                          <Button variant="ghost" className="px-2 py-1 text-xs" onClick={() => void copyConfirmation(row)}
                            title="Copia um texto de confirmação para colar no WhatsApp do cliente">
                            Copiar confirmação
                          </Button>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
              <tfoot>
                <tr className="font-semibold text-slate-900">
                  <td className="sticky left-0 bg-white px-3 py-2">Total do dia</td>
                  {products.map((p) => (
                    <td key={p.id} className="px-2 py-2 text-right tabular" data-testid={`total-${p.id}`}>
                      {formatInt(totals[p.id] ?? 0)}
                    </td>
                  ))}
                  <td className="px-3 py-2 text-right tabular">{formatMoney(sheet.totals.revenue)}</td>
                  <td className="px-3 py-2 text-xs font-normal text-slate-600" colSpan={2}>
                    A receber: {formatMoney(sheet.totals.pending)}
                    {dirty && <span className="ml-2 text-amber-800">(totais em R$ após salvar)</span>}
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        )}
        {rows.length === 0 && sheet.rows.length > 0 && (
          <p className="mt-3 text-sm text-slate-500">Nenhum comprador encontrado com esse filtro.</p>
        )}
      </Card>

      {importing && <WhatsappImport sheet={sheet} onClose={() => setImporting(false)} onApply={onImport} />}
      <ConfirmDialog open={pendingDate !== null} title="Trocar de dia?" confirmLabel="Descartar e trocar" danger
        message="Há quantidades digitadas e não salvas. Se trocar de dia, elas serão descartadas."
        onCancel={() => setPendingDate(null)}
        onConfirm={() => {
          if (pendingDate) setDate(pendingDate)
          setEdits({})
          setUndo(null)
          setPendingDate(null)
        }} />
    </>
  )
}
