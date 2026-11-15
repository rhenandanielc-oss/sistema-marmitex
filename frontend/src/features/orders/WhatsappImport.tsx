import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'

import { api, errorMessage } from '../../api/client'
import type { DaySheet, ParsedEntry, ParseResult, WhatsappContact } from '../../api/types'
import { useToast } from '../../components/Toast'
import { Badge, Button, ErrorBox, Field, Input, Modal, Select, Textarea, cx } from '../../components/ui'
import { formatDate } from '../../lib/format'
import { parseQty, rowKey, type RowKey } from './sheet'

export interface ImportedOrder {
  key: RowKey
  quantities: Record<string, number>
  mode: 'replace' | 'add'
  notes: string
}

interface EntryState {
  entry: ParsedEntry
  buyer: string // "COMPANY:7" ou ""
  quantities: Record<string, string>
  checked: boolean
  remember: boolean
  mode: 'replace' | 'add'
}

function initial(entry: ParsedEntry): EntryState {
  const quantities: Record<string, string> = {}
  for (const [pid, q] of Object.entries(entry.quantities)) quantities[pid] = String(q)
  return {
    entry,
    buyer: entry.buyer ? rowKey(entry.buyer.type, entry.buyer.id) : '',
    quantities,
    checked: entry.status === 'ok',
    remember: true,
    mode: 'replace',
  }
}

/**
 * "Colar do WhatsApp": o texto é lido no servidor (regras, sem IA), cada pedido aparece para conferência
 * e só vai para a folha o que o usuário marcar como conferido. Nada é salvo aqui: depois é preciso clicar
 * em "Salvar" na folha.
 */
export function WhatsappImport({ sheet, onClose, onApply }: {
  sheet: DaySheet
  onClose: () => void
  onApply: (orders: ImportedOrder[]) => void
}) {
  const notify = useToast()
  const [text, setText] = useState('')
  const [result, setResult] = useState<ParseResult | null>(null)
  const [states, setStates] = useState<EntryState[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const parse = useMutation({
    mutationFn: () => api.post<ParseResult>('/orders/parse-whatsapp', { date: sheet.date, text }),
    onSuccess: (data) => {
      setResult(data)
      setStates(data.entries.map(initial))
      setError(null)
    },
    onError: (e) => setError(errorMessage(e)),
  })

  const buyers = sheet.rows.filter((r) => r.buyer.is_active)
  const update = (i: number, patch: Partial<EntryState>) =>
    setStates((prev) => prev.map((s, j) => (j === i ? { ...s, ...patch } : s)))

  async function apply() {
    setError(null)
    const chosen = states.filter((s) => s.checked)
    if (!chosen.length) {
      setError('Marque ao menos um pedido como conferido.')
      return
    }
    for (const s of chosen) {
      if (!s.buyer) {
        setError(`Escolha o comprador de "${s.entry.sender ?? 'sem remetente'}".`)
        return
      }
      for (const [pid, v] of Object.entries(s.quantities)) {
        if (parseQty(v) === null) {
          const name = sheet.products.find((p) => String(p.id) === pid)?.name ?? 'item'
          setError(`Quantidade inválida em ${name} (${s.entry.sender ?? 'sem remetente'}).`)
          return
        }
      }
    }
    setBusy(true)
    try {
      // Lembra contatos novos: na próxima vez o pedido já vem com o comprador certo.
      for (const s of chosen) {
        const original = s.entry.buyer ? rowKey(s.entry.buyer.type, s.entry.buyer.id) : ''
        if (s.remember && s.entry.sender && s.buyer !== original) {
          const [type, id] = s.buyer.split(':')
          try {
            await api.post<WhatsappContact>('/whatsapp-contacts', { label: s.entry.sender, buyer_type: type,
              buyer_id: Number(id) })
          } catch (e) {
            notify(`Contato "${s.entry.sender}" não foi lembrado: ${errorMessage(e)}`, 'error')
          }
        }
      }
      onApply(chosen.map((s) => {
        const quantities: Record<string, number> = {}
        for (const [pid, v] of Object.entries(s.quantities)) quantities[pid] = parseQty(v) ?? 0
        return { key: s.buyer as RowKey, quantities, mode: s.mode, notes: s.entry.notes.join('; ') }
      }))
    } finally {
      setBusy(false)
    }
  }

  const pendingReview = states.filter((s) => !s.checked).length

  return (
    <Modal open wide title={`Colar pedidos do WhatsApp — ${formatDate(sheet.date)}`} onClose={onClose} footer={
      result ? (
        <>
          <Button variant="secondary" onClick={() => { setResult(null); setStates([]) }}>Colar outro texto</Button>
          <Button onClick={() => void apply()} disabled={busy}>Colocar na folha</Button>
        </>
      ) : (
        <>
          <Button variant="secondary" onClick={onClose}>Cancelar</Button>
          <Button onClick={() => parse.mutate()} disabled={!text.trim() || parse.isPending}>Ler mensagens</Button>
        </>
      )
    }>
      {!result && (
        <div className="flex flex-col gap-3">
          <ol className="list-decimal pl-5 text-sm text-slate-600">
            <li>No WhatsApp Web, selecione as mensagens dos pedidos (arraste com o mouse) e copie (Ctrl+C).</li>
            <li>Cole aqui (Ctrl+V). Pode colar de vários grupos e contatos de uma vez.</li>
            <li>Confira cada pedido na próxima tela. Áudios: ouça e digite direto na folha.</li>
          </ol>
          <Field label="Mensagens copiadas" htmlFor="wa-text">
            <Textarea id="wa-text" rows={10} value={text} onChange={(e) => setText(e.target.value)} autoFocus
              placeholder={'[11:02, 15/11/2026] Raimundo: 20 almoço\n[11:05, 15/11/2026] +55 11 98888-7777: 3 marmitas'} />
          </Field>
        </div>
      )}
      {error && <div className="mt-3"><ErrorBox message={error} /></div>}
      {result && (
        <div className="flex flex-col gap-3">
          {states.length === 0 && (
            <p className="text-sm text-slate-600">Nenhum pedido encontrado nas mensagens deste dia.</p>
          )}
          {states.length > 0 && (
            <p className="text-sm text-slate-600">
              {states.length} pedido(s) encontrado(s).{' '}
              {pendingReview > 0 && <strong className="text-amber-800">{pendingReview} precisa(m) de conferência.</strong>}
              {' '}Só entra na folha o que estiver marcado como <strong>Conferido</strong>.
            </p>
          )}
          {states.map((s, i) => (
            <EntryCard key={i} index={i} state={s} sheet={sheet} buyers={buyers} onChange={(patch) => update(i, patch)} />
          ))}
          {result.ignored.length > 0 && (
            <details className="rounded-md border border-slate-200 p-3 text-sm">
              <summary className="cursor-pointer text-slate-600">Mensagens ignoradas ({result.ignored.length})</summary>
              <ul className="mt-2 flex flex-col gap-1">
                {result.ignored.map((m, i) => (
                  <li key={i} className="text-slate-600">
                    <span className="font-medium">{m.sender ?? 'sem remetente'}</span>
                    {m.date && <> · {formatDate(m.date)}</>}{m.time && <> {m.time}</>}: “{m.text}” —{' '}
                    <em>{m.reason}</em>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </Modal>
  )
}

function EntryCard({ index, state, sheet, buyers, onChange }: {
  index: number
  state: EntryState
  sheet: DaySheet
  buyers: DaySheet['rows']
  onChange: (patch: Partial<EntryState>) => void
}) {
  const { entry } = state
  const id = `wa-${index}`
  const current = sheet.rows.find((r) => rowKey(r.buyer.type, r.buyer.id) === state.buyer)
  const alreadyHas = current && Object.values(current.quantities).some((q) => q > 0)
  const unknownChosen = !entry.buyer && state.buyer
  return (
    <div className={cx('rounded-md border p-3', state.checked ? 'border-emerald-300 bg-emerald-50/40'
      : entry.status === 'review' ? 'border-amber-300 bg-amber-50/40' : 'border-slate-200')}
      data-testid="wa-entry">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="font-medium text-slate-900">
            {entry.sender ?? 'Sem remetente'}
            {entry.phone && !entry.buyer && <span className="ml-2 text-sm font-normal text-slate-600">número {entry.phone}</span>}
          </div>
          {entry.messages.map((m, i) => (
            <div key={i} className="whitespace-pre-wrap text-sm text-slate-600">
              {m.time && <span className="text-slate-400">{m.time} </span>}“{m.text}”
            </div>
          ))}
        </div>
        {entry.status === 'ok' ? <Badge tone="green">Entendido</Badge> : <Badge tone="amber">Conferir</Badge>}
      </div>
      {entry.reasons.length > 0 && (
        <ul className="mt-2 list-disc pl-5 text-sm text-amber-900">
          {entry.reasons.map((r, i) => <li key={i}>{r}</li>)}
        </ul>
      )}
      {entry.notes.length > 0 && (
        <div className="mt-1 text-sm text-slate-600">Observações: {entry.notes.join('; ')}</div>
      )}
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <Field label="Comprador" htmlFor={`${id}-buyer`}>
          <Select id={`${id}-buyer`} value={state.buyer} onChange={(e) => onChange({ buyer: e.target.value })}
            className="w-64">
            <option value="">Escolha…</option>
            {buyers.map((r) => (
              <option key={rowKey(r.buyer.type, r.buyer.id)} value={rowKey(r.buyer.type, r.buyer.id)}>
                {r.buyer.name}{r.buyer.type === 'CUSTOMER' ? ' (cliente)' : ''}
              </option>
            ))}
          </Select>
        </Field>
        {sheet.products.map((p) => (
          <Field key={p.id} label={p.name} htmlFor={`${id}-q-${p.id}`}>
            <Input id={`${id}-q-${p.id}`} inputMode="numeric" className="w-20 text-right tabular"
              value={state.quantities[p.id] ?? ''}
              onChange={(e) => onChange({ quantities: { ...state.quantities, [p.id]: e.target.value } })} />
          </Field>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-4 text-sm">
        {alreadyHas && (
          <label className="flex items-center gap-2">
            Já tem pedido na folha:
            <Select aria-label="O que fazer com o pedido que já está na folha" value={state.mode}
              onChange={(e) => onChange({ mode: e.target.value as 'replace' | 'add' })}>
              <option value="replace">Substituir pelas quantidades acima</option>
              <option value="add">Somar ao que já está</option>
            </Select>
          </label>
        )}
        {unknownChosen && entry.sender && (
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={state.remember} onChange={(e) => onChange({ remember: e.target.checked })} />
            Lembrar “{entry.sender}” para este comprador
          </label>
        )}
        <label className="ml-auto flex items-center gap-2 font-medium">
          <input type="checkbox" checked={state.checked} onChange={(e) => onChange({ checked: e.target.checked })} />
          Conferido
        </label>
      </div>
    </div>
  )
}
