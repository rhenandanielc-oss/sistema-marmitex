import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { api, errorMessage } from '../../api/client'
import type { BuyerPrice, BuyerType, WhatsappContact } from '../../api/types'
import { useToast } from '../../components/Toast'
import { Button, EmptyState, ErrorBox, Field, Input, Loading, Modal } from '../../components/ui'
import { GIFTABLE_KINDS, formatMoney } from '../../lib/format'
import { MONEY_PATTERN, normalizeMoneyInput } from '../../lib/money'

/**
 * Preço combinado por item e contatos do WhatsApp de um comprador.
 * Preço em branco = usa o preço padrão do item.
 */
export function BuyerExtras({ buyerType, buyerId, name, onClose }: {
  buyerType: BuyerType
  buyerId: number
  name: string
  onClose: () => void
}) {
  const notify = useToast()
  const queryClient = useQueryClient()
  const params = { buyer_type: buyerType, buyer_id: buyerId }
  const prices = useQuery({
    queryKey: ['buyer-prices', buyerType, buyerId],
    queryFn: () => api.get<BuyerPrice[]>('/buyer-prices', params),
  })
  const contacts = useQuery({
    queryKey: ['whatsapp-contacts', buyerType, buyerId],
    queryFn: () => api.get<WhatsappContact[]>('/whatsapp-contacts', params),
  })
  const [values, setValues] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [label, setLabel] = useState('')

  useEffect(() => {
    if (!prices.data) return
    const v: Record<string, string> = {}
    for (const p of prices.data) v[p.product.id] = p.custom_price ? p.custom_price.replace('.', ',') : ''
    setValues(v)
  }, [prices.data])

  const savePrices = useMutation({
    mutationFn: (body: unknown) => api.put<BuyerPrice[]>('/buyer-prices', body),
    onSuccess: (data) => {
      queryClient.setQueryData(['buyer-prices', buyerType, buyerId], data)
      void queryClient.invalidateQueries({ queryKey: ['orders'] })
      notify('Preços salvos. Valem para os próximos pedidos.')
    },
    onError: (e) => setError(errorMessage(e)),
  })

  const addContact = useMutation({
    mutationFn: () => api.post<WhatsappContact>('/whatsapp-contacts', { label, ...params }),
    onSuccess: () => {
      setLabel('')
      void queryClient.invalidateQueries({ queryKey: ['whatsapp-contacts', buyerType, buyerId] })
    },
    onError: (e) => notify(errorMessage(e), 'error'),
  })
  const removeContact = useMutation({
    mutationFn: (id: number) => api.delete(`/whatsapp-contacts/${id}`),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['whatsapp-contacts', buyerType, buyerId] }),
    onError: (e) => notify(errorMessage(e), 'error'),
  })

  function onSavePrices() {
    setError(null)
    if (!prices.data) return
    const out = []
    for (const p of prices.data) {
      const raw = (values[p.product.id] ?? '').trim()
      if (raw === '') {
        out.push({ product_id: p.product.id, unit_price: null })
        continue
      }
      const v = normalizeMoneyInput(raw)
      if (!MONEY_PATTERN.test(v)) {
        setError(`Preço inválido em ${p.product.name}.`)
        return
      }
      if (Number(v) === 0 && !GIFTABLE_KINDS.has(p.product.kind)) {
        setError(`${p.product.name} não pode ter preço zero.`)
        return
      }
      out.push({ product_id: p.product.id, unit_price: v })
    }
    savePrices.mutate({ ...params, prices: out })
  }

  return (
    <Modal open wide title={`Preços e WhatsApp — ${name}`} onClose={onClose} footer={
      <Button variant="secondary" onClick={onClose}>Fechar</Button>
    }>
      <section>
        <h3 className="text-sm font-semibold text-slate-800">Preço combinado</h3>
        <p className="mb-3 text-sm text-slate-500">Em branco = preço padrão do item. Bebida de brinde: 0.</p>
        {prices.isLoading && <Loading />}
        {prices.isError && <ErrorBox message={errorMessage(prices.error)} />}
        {prices.data && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {prices.data.map((p) => (
              <Field key={p.product.id} label={p.product.name} htmlFor={`price-${p.product.id}`}
                hint={`Padrão: ${p.default_price === '0.00' ? 'brinde' : formatMoney(p.default_price)}`}>
                <Input id={`price-${p.product.id}`} inputMode="decimal" placeholder="padrão"
                  value={values[p.product.id] ?? ''}
                  onChange={(e) => setValues((v) => ({ ...v, [p.product.id]: e.target.value }))} />
              </Field>
            ))}
          </div>
        )}
        {error && <div className="mt-3"><ErrorBox message={error} /></div>}
        <div className="mt-3">
          <Button onClick={onSavePrices} disabled={savePrices.isPending || !prices.data}>Salvar preços</Button>
        </div>
      </section>

      <section className="mt-6 border-t border-slate-100 pt-4">
        <h3 className="text-sm font-semibold text-slate-800">Contatos do WhatsApp</h3>
        <p className="mb-3 text-sm text-slate-500">
          Nome ou número de quem faz pedidos por este comprador (o dono, o encarregado, funcionários). Ao colar
          mensagens do WhatsApp, quem estiver aqui é reconhecido automaticamente.
        </p>
        {contacts.data && contacts.data.length === 0 && <EmptyState>Nenhum contato ligado.</EmptyState>}
        {contacts.data && contacts.data.length > 0 && (
          <ul className="mb-3 divide-y divide-slate-100 rounded-md border border-slate-200">
            {contacts.data.map((c) => (
              <li key={c.id} className="flex items-center justify-between px-3 py-2 text-sm">
                <span>{c.label}</span>
                <Button variant="ghost" onClick={() => removeContact.mutate(c.id)} disabled={removeContact.isPending}>
                  Remover
                </Button>
              </li>
            ))}
          </ul>
        )}
        <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (label.trim()) addContact.mutate() }}>
          <Field label="Nome no WhatsApp ou número" htmlFor="contact-label">
            <Input id="contact-label" value={label} onChange={(e) => setLabel(e.target.value)} className="w-72"
              placeholder="Ex.: Raimundo Obras ou +55 11 98888-7777" />
          </Field>
          <Button type="submit" disabled={!label.trim() || addContact.isPending}>Adicionar contato</Button>
        </form>
      </section>
    </Modal>
  )
}
