import { Link } from 'react-router-dom'

import type { AppFee } from '../api/types'
import { formatInt, formatMoney, formatPercent } from '../lib/format'
import { Card, Table, Td, Th } from './ui'

/** Quanto cada aplicativo cobrou no período e quanto sobrou (FINANCIAL-RULES.md F-21). */
export function AppFeesCard({ apps, total, className, title = 'Taxas e cupons dos aplicativos no período' }: {
  apps: AppFee[]
  total: string
  className?: string
  title?: string
}) {
  const used = apps.filter((a) => a.orders > 0)
  if (!used.length) return null
  return (
    <Card title={title} className={className}
      actions={<Link to="/configuracoes/integracao" className="text-sm text-brand-700 hover:underline">Ver porcentagens</Link>}>
      <Table>
        <thead><tr>
          <Th>App</Th><Th className="text-right">Pedidos</Th><Th className="text-right">Vendido (bruto)</Th>
          <Th className="text-right">Taxa cobrada</Th><Th className="text-right">Cupons (nossos)</Th>
          <Th className="text-right">% perdido</Th><Th className="text-right">Sobrou</Th>
        </tr></thead>
        <tbody className="divide-y divide-slate-100">
          {used.map((a) => (
            <tr key={a.source}>
              <Td className="font-medium text-slate-900">{a.name}</Td>
              <Td className="tabular text-right">{formatInt(a.orders)}</Td>
              <Td className="tabular text-right">{formatMoney(a.gross)}</Td>
              <Td className="tabular text-right font-medium text-red-700">− {formatMoney(a.fees)}</Td>
              <Td className="tabular text-right text-red-700">{Number(a.coupons) > 0 ? `− ${formatMoney(a.coupons)}` : '—'}</Td>
              <Td className="tabular text-right text-red-700">{formatPercent(a.fee_percent)}</Td>
              <Td className="tabular text-right font-medium">{formatMoney(a.net)}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
      {used.length > 1 && (
        <p className="mt-2 text-sm text-slate-600">
          Total perdido com aplicativos (taxas + cupons): <strong className="tabular text-red-700">{formatMoney(total)}</strong>
        </p>
      )}
      <p className="mt-1 text-xs text-slate-500">
        A venda entra pelo valor cheio; a taxa ("Taxa de aplicativo") e o cupom pago por nós ("Desconto / cupom") entram como
        custo, e o lucro já desconta. Cupom bancado pelo app não conta. Mensalidades não estão aqui (lance em Custos).
      </p>
    </Card>
  )
}
