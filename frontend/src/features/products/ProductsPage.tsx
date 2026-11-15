import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import { ApiError, errorMessage } from '../../api/client'
import type { Product } from '../../api/types'
import { useToast } from '../../components/Toast'
import { ActiveBadge, Badge, Button, Card, EmptyState, ErrorBox, Field, Input, Loading, Modal, PageHeader,
  Pagination, Select, Table, Td, Th } from '../../components/ui'
import { applyServerErrors } from '../../lib/forms'
import { GIFTABLE_KINDS, PRODUCT_KIND_LABELS, formatMoney } from '../../lib/format'
import { MONEY_PATTERN, normalizeMoneyInput } from '../../lib/money'
import { useRegistry, useSaveRegistry } from '../registry'

const KINDS = ['MARMITA', 'CAFE_MANHA', 'CAFE_TARDE', 'BEBIDA', 'OUTRO'] as const

const schema = z.object({
  name: z.string().trim().min(2, 'Informe o nome (mínimo 2 caracteres).').max(60),
  kind: z.enum(KINDS),
  default_price: z.string().trim().regex(MONEY_PATTERN, 'Informe o preço (ex.: 20,00 ou 0 para brinde).'),
  sort_order: z.string().trim().regex(/^\d{1,5}$/, 'Número inteiro.'),
}).refine((v) => GIFTABLE_KINDS.has(v.kind) || Number(normalizeMoneyInput(v.default_price)) > 0, {
  path: ['default_price'], message: 'Preço zero (brinde) só para bebidas e outros.',
})
type FormValues = z.infer<typeof schema>

function ProductForm({ product, onClose }: { product?: Product; onClose: () => void }) {
  const notify = useToast()
  const save = useSaveRegistry<Product>('products')
  const [formError, setFormError] = useState<string | null>(null)
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: product?.name ?? '', kind: product?.kind ?? 'BEBIDA',
      default_price: product ? product.default_price.replace('.', ',') : '',
      sort_order: String(product?.sort_order ?? 100),
    },
  })

  async function onSubmit(values: FormValues) {
    setFormError(null)
    const body: Record<string, unknown> = { ...values, default_price: normalizeMoneyInput(values.default_price),
      sort_order: Number(values.sort_order) }
    if (product) body.version = product.version
    try {
      await save.mutateAsync({ id: product?.id, body })
      notify(product ? 'Item atualizado.' : 'Item cadastrado.')
      onClose()
    } catch (error) {
      if (!applyServerErrors(error, setError, ['name', 'kind', 'default_price', 'sort_order'])) setFormError(errorMessage(error))
      if (error instanceof ApiError && error.code === 'VERSION_CONFLICT') onClose()
    }
  }

  return (
    <Modal open title={product ? 'Editar item' : 'Novo item'} onClose={onClose} footer={
      <>
        <Button variant="secondary" onClick={onClose}>Cancelar</Button>
        <Button type="submit" form="product-form" disabled={isSubmitting}>Salvar</Button>
      </>
    }>
      <form id="product-form" onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
        <Field label="Nome" htmlFor="name" error={errors.name?.message} required hint="Ex.: Refrigerante 2L, Suco.">
          <Input id="name" {...register('name')} autoFocus />
        </Field>
        <Field label="Tipo" htmlFor="kind" error={errors.kind?.message} required
          hint="Almoço/Janta conta como marmita nos indicadores. Cafés e bebidas são contados à parte.">
          <Select id="kind" {...register('kind')}>
            {KINDS.map((k) => <option key={k} value={k}>{PRODUCT_KIND_LABELS[k]}</option>)}
          </Select>
        </Field>
        <Field label="Preço padrão (R$)" htmlFor="default_price" error={errors.default_price?.message} required
          hint="Bebida de brinde: 0. O preço combinado com cada empresa fica no cadastro dela.">
          <Input id="default_price" inputMode="decimal" {...register('default_price')} />
        </Field>
        <Field label="Ordem na folha" htmlFor="sort_order" error={errors.sort_order?.message}
          hint="Colunas com número menor aparecem primeiro.">
          <Input id="sort_order" inputMode="numeric" {...register('sort_order')} />
        </Field>
        {formError && <ErrorBox message={formError} />}
      </form>
    </Modal>
  )
}

export function ProductsPage() {
  const r = useRegistry<Product>('products', 'Item', { sort: 'sort_order' })
  const [editing, setEditing] = useState<Product | 'new' | null>(null)
  const data = r.list.data
  return (
    <>
      <PageHeader title="Itens" subtitle="O que é vendido: Almoço/Janta, cafés, refrigerantes… Cada item vira uma coluna em Pedidos do Dia."
        actions={<Button onClick={() => setEditing('new')}>Novo item</Button>} />
      <Card>
        <div className="mb-4 flex flex-wrap gap-3">
          <Input aria-label="Pesquisar" placeholder="Pesquisar…" value={r.q} onChange={(e) => r.setQ(e.target.value)} className="w-64" />
          <Select aria-label="Situação" value={r.active} onChange={(e) => r.setActive(e.target.value as '' | 'true' | 'false')}>
            <option value="">Todos</option>
            <option value="true">Ativos</option>
            <option value="false">Inativos</option>
          </Select>
        </div>
        {r.list.isLoading && <Loading />}
        {r.list.isError && <ErrorBox message={errorMessage(r.list.error)} />}
        {data && data.items.length === 0 && <EmptyState>Nenhum item encontrado.</EmptyState>}
        {data && data.items.length > 0 && (
          <>
            <Table>
              <thead><tr><Th>Nome</Th><Th>Tipo</Th><Th className="text-right">Preço padrão</Th><Th className="text-right">Ordem</Th>
                <Th>Situação</Th><Th className="text-right">Ações</Th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((p) => (
                  <tr key={p.id}>
                    <Td className="font-medium text-slate-900">{p.name}</Td>
                    <Td><Badge tone={p.kind === 'MARMITA' ? 'blue' : 'gray'}>{PRODUCT_KIND_LABELS[p.kind]}</Badge></Td>
                    <Td className="tabular text-right">{p.default_price === '0.00' ? 'Brinde' : formatMoney(p.default_price)}</Td>
                    <Td className="tabular text-right">{p.sort_order}</Td>
                    <Td><ActiveBadge active={p.is_active} /></Td>
                    <Td className="whitespace-nowrap text-right">
                      <Button variant="ghost" onClick={() => setEditing(p)}>Editar</Button>
                      <Button variant="ghost" onClick={() => r.toggle.mutate(p)} disabled={r.toggle.isPending}>
                        {p.is_active ? 'Desativar' : 'Ativar'}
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
      {editing && <ProductForm product={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)} />}
    </>
  )
}
