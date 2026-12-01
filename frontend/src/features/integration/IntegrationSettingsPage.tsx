import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { api, errorMessage } from '../../api/client'
import type { IntegrationKey, SalesChannel } from '../../api/types'
import { useToast } from '../../components/Toast'
import { Badge, Button, Card, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Table, Td, Th }
  from '../../components/ui'
import { formatDateTime } from '../../lib/format'

const PCT = /^\d{1,3}([.,]\d{1,2})?$/

function ChannelRow({ channel }: { channel: SalesChannel }) {
  const notify = useToast()
  const qc = useQueryClient()
  const show = (v: string) => v.replace('.', ',')
  const [own, setOwn] = useState(show(channel.commission_own_pct))
  const [app, setApp] = useState(show(channel.commission_app_pct))
  const [pay, setPay] = useState(show(channel.payment_fee_pct))
  const save = useMutation({
    mutationFn: () => api.patch<SalesChannel>(`/integration/channels/${channel.code}`, {
      commission_own_pct: own.replace(',', '.'), commission_app_pct: app.replace(',', '.'),
      payment_fee_pct: pay.replace(',', '.'), version: channel.version,
    }),
    onSuccess: () => { notify(`Taxas do ${channel.name} salvas. Valem para os próximos pedidos.`); void qc.invalidateQueries({ queryKey: ['integration'] }) },
    onError: (e) => notify(errorMessage(e), 'error'),
  })
  const valid = [own, app, pay].every((v) => PCT.test(v.trim()) && Number(v.replace(',', '.')) <= 100)
  const input = (label: string, value: string, set: (v: string) => void) => (
    <Input aria-label={`${label} — ${channel.name}`} inputMode="decimal" className="w-20 text-right" value={value}
      onChange={(e) => set(e.target.value)} />
  )
  return (
    <tr>
      <Td className="font-medium text-slate-900">{channel.name}</Td>
      <Td>{input('Comissão entrega própria', own, setOwn)} %</Td>
      <Td>{input('Comissão entregador do app', app, setApp)} %</Td>
      <Td>{input('Taxa de pagamento pelo app', pay, setPay)} %</Td>
      <Td className="text-right"><Button variant="secondary" disabled={!valid || save.isPending} onClick={() => save.mutate()}>Salvar</Button></Td>
    </tr>
  )
}

export function IntegrationSettingsPage() {
  const notify = useToast()
  const qc = useQueryClient()
  const channels = useQuery({ queryKey: ['integration', 'channels'], queryFn: () => api.get<SalesChannel[]>('/integration/channels') })
  const keys = useQuery({ queryKey: ['integration', 'keys'], queryFn: () => api.get<IntegrationKey[]>('/integration/keys') })
  const [label, setLabel] = useState('Sistema de impressão')
  const [created, setCreated] = useState<string | null>(null)
  const create = useMutation({
    mutationFn: () => api.post<IntegrationKey>('/integration/keys', { label }),
    onSuccess: (k) => { setCreated(k.key ?? null); void qc.invalidateQueries({ queryKey: ['integration', 'keys'] }) },
    onError: (e) => notify(errorMessage(e), 'error'),
  })
  const revoke = useMutation({
    mutationFn: (id: number) => api.post<IntegrationKey>(`/integration/keys/${id}/revoke`),
    onSuccess: () => { notify('Chave revogada: o sistema de impressão que a usava não consegue mais enviar pedidos.'); void qc.invalidateQueries({ queryKey: ['integration', 'keys'] }) },
    onError: (e) => notify(errorMessage(e), 'error'),
  })

  return (
    <>
      <PageHeader title="Taxas e integração"
        subtitle="Taxas cobradas pelos aplicativos e a chave que o sistema de impressão usa para enviar os pedidos." />
      <Card title="Taxas dos aplicativos" className="mb-6">
        <p className="mb-3 text-sm text-slate-600">
          Cada pedido lança um custo <strong>Taxa de aplicativo</strong> = comissão (conforme quem entregou) + taxa de
          pagamento (só se foi pago pelo app) + frete cobrado pelo app, quando houver. Confira os valores no portal de
          cada aplicativo. Mensalidades: lance em <em>Custos</em> como custo fixo.
        </p>
        {channels.isLoading && <Loading />}
        {channels.isError && <ErrorBox message={errorMessage(channels.error)} />}
        {channels.data && (
          <Table>
            <thead><tr><Th>Canal</Th><Th>Comissão — nossa entrega</Th><Th>Comissão — entregador do app</Th>
              <Th>Pagamento pelo app</Th><Th /></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {channels.data.filter((c) => c.code !== 'WHATSAPP').map((c) => <ChannelRow key={`${c.code}-${c.version}`} channel={c} />)}
            </tbody>
          </Table>
        )}
      </Card>

      <Card title="Chave do sistema de impressão">
        <p className="mb-3 text-sm text-slate-600">
          Gere uma chave e cole nas configurações do sistema de impressão (nunca em mensagens ou no GitHub). Se ela vazar,
          revogue e gere outra.
        </p>
        {created && (
          <div role="status" className="mb-4 rounded-md border border-emerald-300 bg-emerald-50 p-3 text-sm">
            <div className="font-medium text-emerald-900">Chave criada — copie agora, ela não será mostrada de novo:</div>
            <code className="mt-1 block break-all rounded bg-white p-2 text-slate-900">{created}</code>
            <Button variant="secondary" className="mt-2" onClick={() => { void navigator.clipboard?.writeText(created); notify('Chave copiada.') }}>Copiar</Button>
          </div>
        )}
        <form className="mb-4 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
          <Field label="Nome (onde a chave será usada)" htmlFor="key-label">
            <Input id="key-label" value={label} onChange={(e) => setLabel(e.target.value)} className="w-72" />
          </Field>
          <Button type="submit" disabled={label.trim().length < 2 || create.isPending}>Gerar chave</Button>
        </form>
        {keys.data && keys.data.length === 0 && <EmptyState>Nenhuma chave gerada.</EmptyState>}
        {keys.data && keys.data.length > 0 && (
          <Table>
            <thead><tr><Th>Nome</Th><Th>Criada</Th><Th>Último uso</Th><Th>Situação</Th><Th /></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {keys.data.map((k) => (
                <tr key={k.id}>
                  <Td className="font-medium text-slate-900">{k.label}</Td>
                  <Td>{formatDateTime(k.created_at)}</Td>
                  <Td>{formatDateTime(k.last_used_at)}</Td>
                  <Td>{k.revoked_at ? <Badge tone="gray">Revogada</Badge> : <Badge tone="green">Ativa</Badge>}</Td>
                  <Td className="text-right">
                    {!k.revoked_at && <Button variant="ghost" className="text-red-600" onClick={() => revoke.mutate(k.id)}>Revogar</Button>}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
    </>
  )
}
