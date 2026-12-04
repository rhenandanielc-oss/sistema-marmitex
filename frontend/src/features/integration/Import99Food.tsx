import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { api, errorMessage } from '../../api/client'
import { ENTRY_KEYS } from '../../api/hooks'
import type { Money } from '../../api/types'
import { useToast } from '../../components/Toast'
import { Badge, Button, Card, ErrorBox, Table, Td, Th } from '../../components/ui'
import { formatDate, formatMoney } from '../../lib/format'

interface ImportItem {
  line: number
  order_id: string
  date: string | null
  action: 'lancar' | 'pendente' | 'cancelar' | 'ja_importado' | 'ignorar_cancelado' | 'erro'
  result: string | null
  gross: Money
  fee: Money
  discount: Money
  store_net: Money | null
  delivered_by: string | null
  quantity: number
  reasons: string[]
  error: string | null
}

interface ImportResult {
  confirmed: boolean
  summary: Record<string, number>
  items: ImportItem[]
}

const ACTIONS: Record<ImportItem['action'], { label: string; tone: 'green' | 'amber' | 'gray' | 'red' | 'blue' }> = {
  lancar: { label: 'Novo — será lançado', tone: 'green' },
  pendente: { label: 'Vai para conferência', tone: 'amber' },
  cancelar: { label: 'Cancelado — desfaz', tone: 'red' },
  ja_importado: { label: 'Já importado', tone: 'gray' },
  ignorar_cancelado: { label: 'Cancelado — ignorado', tone: 'gray' },
  erro: { label: 'Erro na linha', tone: 'red' },
}

/**
 * Importa o relatório "Dados do pedido" do portal da 99Food (.xlsx).
 * Primeiro mostra a prévia (nada é gravado); só grava ao confirmar.
 */
export function Import99Food() {
  const notify = useToast()
  const queryClient = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ImportResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [inputKey, setInputKey] = useState(0) // limpa o campo de arquivo (escolher o mesmo arquivo de novo funciona)

  const run = useMutation({
    mutationFn: ({ confirm }: { confirm: boolean }) =>
      api.upload<ImportResult>('/integration/import/99food', file as File, { confirm }),
    onSuccess: async (data) => {
      setError(null)
      if (!data.confirmed) {
        setPreview(data)
        return
      }
      const s = data.summary
      notify(`Importação concluída: ${s.lancar ?? 0} lançado(s), ${s.pendente ?? 0} para conferir, ` +
        `${s.cancelar ?? 0} desfeito(s), ${s.ja_importado ?? 0} já importado(s).`)
      setPreview(null)
      setFile(null)
      setInputKey((k) => k + 1)
      await Promise.all([queryClient.invalidateQueries({ queryKey: ['integration'] }),
        ...ENTRY_KEYS.map((k) => queryClient.invalidateQueries({ queryKey: [...k] }))])
    },
    onError: (e) => setError(errorMessage(e)),
  })

  const toApply = preview ? (preview.summary.lancar ?? 0) + (preview.summary.pendente ?? 0) + (preview.summary.cancelar ?? 0) : 0

  return (
    <Card title="Importar relatório da 99Food" className="mb-6">
      <p className="mb-3 text-sm text-slate-600">
        No portal da 99Food: <strong>Baixar dados → Configuração do relatório → “Dados do pedido”</strong>. Baixe, extraia o
        .zip e escolha o arquivo .xlsx aqui. As vendas entram no cliente 99Food e as taxas e cupons <strong>reais</strong>{' '}
        entram como custo. Importar o mesmo arquivo de novo não duplica nada.
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <input key={inputKey} type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          aria-label="Relatório da 99Food (.xlsx)" className="text-sm"
          onChange={(e) => { setFile(e.target.files?.[0] ?? null); setPreview(null); setError(null) }} />
        <Button variant="secondary" disabled={!file || run.isPending} onClick={() => run.mutate({ confirm: false })}>
          Ver prévia
        </Button>
        {preview && toApply > 0 && (
          <Button disabled={run.isPending} onClick={() => run.mutate({ confirm: true })}>
            Importar {toApply} pedido(s)
          </Button>
        )}
      </div>
      {error && <div className="mt-3"><ErrorBox message={error} /></div>}
      {preview && (
        <div className="mt-4">
          {preview.items.length === 0 ? (
            <p className="text-sm text-slate-600">O relatório não tem pedidos nesse período.</p>
          ) : (
            <>
              {toApply === 0 && <p className="mb-2 text-sm text-slate-600">Nada novo para importar.</p>}
              <Table>
                <thead><tr>
                  <Th>Pedido</Th><Th>Data</Th><Th>Entrega</Th><Th className="text-right">Venda</Th>
                  <Th className="text-right">Taxa 99</Th><Th className="text-right">Cupom</Th>
                  <Th className="text-right">Receita real (99)</Th><Th>O que acontece</Th>
                </tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {preview.items.map((i) => (
                    <tr key={`${i.line}-${i.order_id}`}>
                      <Td className="tabular">{i.order_id || `linha ${i.line}`}</Td>
                      <Td className="tabular">{formatDate(i.date)}</Td>
                      <Td>{i.delivered_by === 'APP' ? 'Entregador 99' : i.delivered_by === 'LOJA' ? 'Nossa' : '—'}</Td>
                      <Td className="tabular text-right">{formatMoney(i.gross)}</Td>
                      <Td className="tabular text-right">{Number(i.fee) ? formatMoney(i.fee) : '—'}</Td>
                      <Td className="tabular text-right">{Number(i.discount) ? formatMoney(i.discount) : '—'}</Td>
                      <Td className="tabular text-right">{formatMoney(i.store_net)}</Td>
                      <Td>
                        <Badge tone={ACTIONS[i.action].tone}>{ACTIONS[i.action].label}</Badge>
                        {(i.error || i.reasons.length > 0) && (
                          <div className="mt-1 text-xs text-amber-900">{i.error ?? i.reasons.join('; ')}</div>
                        )}
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </>
          )}
        </div>
      )}
    </Card>
  )
}
