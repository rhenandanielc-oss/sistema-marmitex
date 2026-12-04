import { zodResolver } from '@hookform/resolvers/zod'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router-dom'
import { z } from 'zod'

import { ApiError, errorMessage } from '../../api/client'
import type { Company } from '../../api/types'
import { useProducts } from '../../api/hooks'
import { DELIVERY_OPTIONS } from '../../components/badges'
import { useToast } from '../../components/Toast'
import { ActiveBadge, Button, Card, EmptyState, ErrorBox, Field, Input, Loading, Modal, PageHeader, Pagination,
  Select, Table, Td, Textarea, Th } from '../../components/ui'
import { applyServerErrors, blankToNull } from '../../lib/forms'
import { formatMoney } from '../../lib/format'
import { MONEY_PATTERN, normalizeMoneyInput } from '../../lib/money'
import { BuyerExtras } from '../buyers/BuyerExtras'
import { useRegistry, useSaveRegistry } from '../registry'

const PRICE = z.string().trim().refine((v) => v === '' || (MONEY_PATTERN.test(v) && Number(normalizeMoneyInput(v)) > 0),
  'Preço inválido (ex.: 18,50). Deixe vazio para usar o padrão.')

const schema = z.object({
  name: z.string().trim().min(2, 'Informe o nome (mínimo 2 caracteres).').max(150),
  phone: z.string().max(20),
  location: z.string().max(150),
  price_meal: PRICE,
  price_cafe_manha: PRICE,
  price_cafe_tarde: PRICE,
  // Mais opções
  trade_name: z.string().max(150),
  cnpj: z.string().max(18),
  default_delivery_type: z.enum(['RETIRADA', 'ENTREGA', 'OBRA']),
  default_payment_status: z.enum(['PAGO', 'PENDENTE']),
  contact_name: z.string().max(120),
  email: z.string().max(254).refine((v) => v === '' || /^\S+@\S+\.\S+$/.test(v), 'E-mail inválido.'),
  billing_cycle: z.enum(['QUINZENAL', 'MENSAL']),
  start_date: z.string(),
  payment_date: z.string(),
  notes: z.string().max(2000),
})
type FormValues = z.infer<typeof schema>
const PRICE_FIELDS = { price_meal: 'MARMITA', price_cafe_manha: 'CAFE_MANHA', price_cafe_tarde: 'CAFE_TARDE' } as const
const MORE_FIELDS = ['trade_name', 'cnpj', 'default_delivery_type', 'default_payment_status', 'contact_name', 'email',
  'billing_cycle', 'start_date', 'payment_date', 'notes'] as const
const FIELDS = Object.keys(schema.shape)

const showPrice = (v: string | null | undefined) => (v ? v.replace('.', ',') : '')

function toForm(c?: Company): FormValues {
  return {
    name: c?.name ?? '', phone: c?.phone ?? '', location: c?.location ?? '',
    price_meal: showPrice(c?.prices?.MARMITA), price_cafe_manha: showPrice(c?.prices?.CAFE_MANHA),
    price_cafe_tarde: showPrice(c?.prices?.CAFE_TARDE),
    trade_name: c?.trade_name ?? '', cnpj: c?.cnpj ?? '',
    default_delivery_type: c?.default_delivery_type ?? 'OBRA',
    default_payment_status: c?.default_payment_status ?? 'PENDENTE',
    contact_name: c?.contact_name ?? '', email: c?.email ?? '',
    billing_cycle: c?.billing_cycle ?? 'MENSAL', start_date: c?.start_date ?? '', payment_date: c?.payment_date ?? '',
    notes: c?.notes ?? '',
  }
}

function CompanyForm({ company, onClose }: { company?: Company; onClose: () => void }) {
  const notify = useToast()
  const save = useSaveRegistry<Company>('companies')
  const queryClient = useQueryClient()
  const products = useProducts(true)
  const [formError, setFormError] = useState<string | null>(null)
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm<FormValues>({
    resolver: zodResolver(schema), defaultValues: toForm(company),
  })
  const defaultOf = (kind: string) => products.data?.items.find((p) => p.kind === kind)?.default_price
  const moreHasError = MORE_FIELDS.some((f) => errors[f])

  async function onSubmit(values: FormValues) {
    setFormError(null)
    const { price_meal, price_cafe_manha, price_cafe_tarde, ...rest } = values
    const body: Record<string, unknown> = blankToNull(rest)
    const prices: Record<string, string | null> = {}
    for (const [field, kind] of Object.entries(PRICE_FIELDS)) {
      if (!defaultOf(kind)) continue // item desativado: não mexe
      const v = { price_meal, price_cafe_manha, price_cafe_tarde }[field as keyof typeof PRICE_FIELDS]
      prices[kind] = v.trim() ? normalizeMoneyInput(v) : null
    }
    body.prices = prices
    if (company) body.version = company.version
    try {
      await save.mutateAsync({ id: company?.id, body })
      void queryClient.invalidateQueries({ queryKey: ['buyer-prices'] })
      notify(company ? 'Empresa atualizada.' : 'Empresa cadastrada.')
      onClose()
    } catch (error) {
      if (error instanceof ApiError) {
        for (const d of error.details) {
          const field = Object.entries(PRICE_FIELDS).find(([, kind]) => d.field === `prices.${kind}`)?.[0]
          if (field) setError(field as keyof FormValues, { type: 'server', message: d.message })
        }
      }
      if (!applyServerErrors(error, setError, FIELDS)) setFormError(errorMessage(error))
      if (error instanceof ApiError && error.code === 'VERSION_CONFLICT') onClose()
    }
  }
  const priceField = (field: keyof typeof PRICE_FIELDS, label: string) => {
    const def = defaultOf(PRICE_FIELDS[field])
    if (!def) return null
    return (
      <Field label={label} htmlFor={field} error={errors[field]?.message}>
        <Input id={field} inputMode="decimal" placeholder={`padrão ${formatMoney(def)}`} {...register(field)} />
      </Field>
    )
  }

  return (
    <Modal open title={company ? 'Editar empresa' : 'Nova empresa'} onClose={onClose} wide footer={
      <>
        <Button variant="secondary" onClick={onClose}>Cancelar</Button>
        <Button type="submit" form="company-form" disabled={isSubmitting}>Salvar</Button>
      </>
    }>
      <form id="company-form" onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
        <Field label="Nome da empresa" htmlFor="name" error={errors.name?.message} required>
          <Input id="name" {...register('name')} autoFocus />
        </Field>
        <div className="grid grid-cols-2 gap-4">
          <Field label="Telefone" htmlFor="phone" error={errors.phone?.message}>
            <Input id="phone" inputMode="tel" {...register('phone')} />
          </Field>
          <Field label="Local / obra" htmlFor="location" error={errors.location?.message}>
            <Input id="location" {...register('location')} placeholder="Ex.: Obra Jardim das Flores" />
          </Field>
        </div>
        <fieldset className="rounded-md border border-slate-200 p-3">
          <legend className="px-1 text-sm font-medium text-slate-700">Preços combinados</legend>
          <p className="mb-3 text-xs text-slate-500">Deixe vazio o que não tiver ou o que for o preço padrão.</p>
          <div className="grid grid-cols-3 gap-4">
            {priceField('price_meal', 'Almoço / Janta (R$)')}
            {priceField('price_cafe_manha', 'Café da manhã (R$)')}
            {priceField('price_cafe_tarde', 'Café da tarde (R$)')}
          </div>
        </fieldset>

        <details className="rounded-md border border-slate-200 p-3" open={moreHasError || undefined}>
          <summary className="cursor-pointer text-sm font-medium text-slate-700">Mais opções (opcional)</summary>
          <div className="mt-3 grid grid-cols-2 gap-4">
            <Field label="Nome fantasia" htmlFor="trade_name" error={errors.trade_name?.message}>
              <Input id="trade_name" {...register('trade_name')} />
            </Field>
            <Field label="CNPJ" htmlFor="cnpj" error={errors.cnpj?.message} hint="Com ou sem pontuação.">
              <Input id="cnpj" {...register('cnpj')} placeholder="00.000.000/0000-00" />
            </Field>
            <Field label="Nome do contato" htmlFor="contact_name" error={errors.contact_name?.message}>
              <Input id="contact_name" {...register('contact_name')} />
            </Field>
            <Field label="E-mail" htmlFor="email" error={errors.email?.message}>
              <Input id="email" type="email" {...register('email')} />
            </Field>
            <Field label="Recebimento padrão" htmlFor="default_delivery_type" error={errors.default_delivery_type?.message}>
              <Select id="default_delivery_type" {...register('default_delivery_type')}>
                {DELIVERY_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </Select>
            </Field>
            <Field label="Pagamento padrão" htmlFor="default_payment_status" error={errors.default_payment_status?.message}>
              <Select id="default_payment_status" {...register('default_payment_status')}>
                <option value="PENDENTE">Pendente (paga depois)</option>
                <option value="PAGO">Pago (paga na hora)</option>
              </Select>
            </Field>
            <Field label="Ciclo de faturamento" htmlFor="billing_cycle" error={errors.billing_cycle?.message}>
              <Select id="billing_cycle" {...register('billing_cycle')}>
                <option value="QUINZENAL">Quinzenal</option>
                <option value="MENSAL">Mensal</option>
              </Select>
            </Field>
            <Field label="Data de início" htmlFor="start_date" error={errors.start_date?.message}>
              <Input id="start_date" type="date" {...register('start_date')} />
            </Field>
            <Field label="Data de pagamento" htmlFor="payment_date" error={errors.payment_date?.message}>
              <Input id="payment_date" type="date" {...register('payment_date')} />
            </Field>
            <div className="col-span-2">
              <Field label="Observações" htmlFor="notes" error={errors.notes?.message}>
                <Textarea id="notes" {...register('notes')} />
              </Field>
            </div>
          </div>
        </details>
        {formError && <ErrorBox message={formError} />}
      </form>
    </Modal>
  )
}

export function CompaniesPage() {
  const r = useRegistry<Company>('companies', 'Empresa')
  const [editing, setEditing] = useState<Company | 'new' | null>(null)
  const [extras, setExtras] = useState<Company | null>(null)
  const products = useProducts(true)
  const data = r.list.data
  const priceCell = (c: Company, kind: string) => {
    const custom = c.prices?.[kind]
    if (custom) return <span className="font-medium text-slate-900">{formatMoney(custom)}</span>
    const def = products.data?.items.find((p) => p.kind === kind)?.default_price
    return <span className="text-slate-400">{def ? `padrão ${formatMoney(def)}` : '—'}</span>
  }

  return (
    <>
      <PageHeader title="Empresas" subtitle="Empreiteiras: nome, telefone, local e preços combinados."
        actions={<Button onClick={() => setEditing('new')}>Nova empresa</Button>} />
      <Card>
        <div className="mb-4 flex flex-wrap gap-3">
          <Input aria-label="Pesquisar" placeholder="Pesquisar por nome ou obra…" value={r.q}
            onChange={(e) => r.setQ(e.target.value)} className="w-80" />
          <Select aria-label="Situação" value={r.active} onChange={(e) => r.setActive(e.target.value as '' | 'true' | 'false')}>
            <option value="">Todas</option>
            <option value="true">Ativas</option>
            <option value="false">Inativas</option>
          </Select>
        </div>
        {r.list.isLoading && <Loading />}
        {r.list.isError && <ErrorBox message={errorMessage(r.list.error)} />}
        {data && data.items.length === 0 && <EmptyState>Nenhuma empresa encontrada.</EmptyState>}
        {data && data.items.length > 0 && (
          <>
            <Table>
              <thead><tr>
                <Th>Empresa</Th><Th>Telefone</Th><Th className="text-right">Almoço / Janta</Th>
                <Th className="text-right">Café da manhã</Th><Th className="text-right">Café da tarde</Th>
                <Th>Situação</Th><Th className="text-right">Ações</Th>
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((c) => (
                  <tr key={c.id}>
                    <Td><div className="font-medium text-slate-900">{c.name}</div>
                      {c.location && <div className="text-xs text-slate-500">{c.location}</div>}</Td>
                    <Td className="tabular">{c.phone ?? '—'}</Td>
                    <Td className="tabular text-right">{priceCell(c, 'MARMITA')}</Td>
                    <Td className="tabular text-right">{priceCell(c, 'CAFE_MANHA')}</Td>
                    <Td className="tabular text-right">{priceCell(c, 'CAFE_TARDE')}</Td>
                    <Td><ActiveBadge active={c.is_active} /></Td>
                    <Td className="whitespace-nowrap text-right">
                      <Button variant="ghost" onClick={() => setEditing(c)}>Editar</Button>
                      <Button variant="ghost" onClick={() => setExtras(c)} title="Contatos do WhatsApp e preço de outros itens">WhatsApp</Button>
                      <Link to={`/dashboard?empresa=${c.id}`} className="mx-2 text-sm text-brand-600 hover:underline">Dashboard</Link>
                      <Button variant="ghost" onClick={() => r.toggle.mutate(c)} disabled={r.toggle.isPending}>
                        {c.is_active ? 'Desativar' : 'Ativar'}
                      </Button>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pagination page={data.page} pages={data.pages} total={data.total} onChange={r.setPage} />
          </>
        )}
      </Card>
      {editing && <CompanyForm company={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)} />}
      {extras && <BuyerExtras buyerType="COMPANY" buyerId={extras.id} name={extras.name} onClose={() => setExtras(null)} />}
    </>
  )
}
