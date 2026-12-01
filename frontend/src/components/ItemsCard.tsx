import type { ItemTotal } from '../api/types'
import { formatInt, formatMoney } from '../lib/format'
import { Card, Table, Td, Th } from './ui'

/** Quantidade e receita por item no período (cafés, refrigerantes e brindes à parte das marmitas). */
export function ItemsCard({ items, className }: { items: ItemTotal[]; className?: string }) {
  if (!items.length) return null
  return (
    <Card title="Itens vendidos no período" className={className}>
      <Table>
        <thead><tr>
          <Th>Item</Th><Th className="text-right">Quantidade</Th><Th className="text-right">Brindes</Th>
          <Th className="text-right">Receita</Th>
        </tr></thead>
        <tbody className="divide-y divide-slate-100">
          {items.map((i) => (
            <tr key={i.product_id}>
              <Td className="font-medium text-slate-900">{i.name}</Td>
              <Td className="tabular text-right">{formatInt(i.quantity)}</Td>
              <Td className="tabular text-right">{i.gift_quantity ? formatInt(i.gift_quantity) : '—'}</Td>
              <Td className="tabular text-right">{formatMoney(i.revenue)}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </Card>
  )
}
