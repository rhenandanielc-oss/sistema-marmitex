/**
 * Envio de pedidos do sistema de impressão para o Sistema Marmitex B2B (Node.js 20+, sem dependências).
 *
 * Copie este arquivo para o sistema de impressão (ex.: src/marmitex.js) e chame `enviarPedido(pedido)`
 * quando o pedido for IMPRESSO para a cozinha (Pix: só depois do comprovante conferido).
 * Contrato completo: INTEGRACAO.md (https://github.com/rhenandanielc-oss/sistema-marmitex).
 *
 * Configuração no .env (que NÃO vai para o GitHub):
 *   MARMITEX_URL=http://localhost:8080      (ou http://IP-DO-NOTEBOOK-DO-B2B:8080)
 *   MARMITEX_KEY=mx_...                     (Administração → Taxas e integração → Gerar chave)
 *   MARMITEX_FILA=data/fila-marmitex.jsonl  (opcional: pedidos guardados quando o B2B está fora do ar)
 *
 * Teste pela linha de comando:
 *   node marmitex.js exemplos/ifood-entrega-propria.json
 *   node marmitex.js --reenviar-fila
 */
'use strict'

const fs = require('node:fs')
const path = require('node:path')

const URL_PEDIDOS = (process.env.MARMITEX_URL || 'http://localhost:8080').replace(/\/+$/, '') +
  '/api/v1/integration/orders'
const FILA = process.env.MARMITEX_FILA || 'fila-marmitex.jsonl'

class ErroDefinitivo extends Error {} // chave errada ou dados inválidos: reenviar igual não adianta

function guardar (pedido) {
  fs.mkdirSync(path.dirname(path.resolve(FILA)), { recursive: true })
  fs.appendFileSync(FILA, JSON.stringify(pedido) + '\n', 'utf8')
}

/**
 * Envia um pedido. Resolve com a resposta do B2B, ex.: { result: 'lancado' | 'pendente' | 'duplicado' | ... }.
 * Falha de rede / erro 5xx: guarda na fila e rejeita com Error (code = 'FILA').
 * O envio é idempotente (source + external_id): reenviar nunca duplica a venda.
 */
async function enviarPedido (pedido) {
  const chave = process.env.MARMITEX_KEY
  if (!chave) throw new ErroDefinitivo('Defina MARMITEX_KEY (chave gerada no B2B).')
  let resp
  try {
    resp = await fetch(URL_PEDIDOS, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Integration-Key': chave },
      body: JSON.stringify(pedido),
      signal: AbortSignal.timeout(15000)
    })
  } catch (e) {
    guardar(pedido)
    throw Object.assign(new Error(`B2B fora do ar (${e.message}); pedido guardado na fila`), { code: 'FILA' })
  }
  const texto = await resp.text()
  if (resp.ok) return JSON.parse(texto)
  if (resp.status === 401 || resp.status === 422) throw new ErroDefinitivo(`B2B recusou (${resp.status}): ${texto}`)
  guardar(pedido)
  throw Object.assign(new Error(`B2B respondeu ${resp.status}; pedido guardado na fila`), { code: 'FILA' })
}

/** Reenvia os pedidos guardados. Chame a cada poucos minutos (ex.: setInterval de 5 min). */
async function reenviarFila (log = console.log) {
  if (!fs.existsSync(FILA)) return
  const pedidos = fs.readFileSync(FILA, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l))
  fs.unlinkSync(FILA)
  for (const p of pedidos) {
    try {
      log(p.external_id, await enviarPedido(p))
    } catch (e) {
      log(p.external_id, e.message) // FILA: voltou para a fila; definitivo: precisa de correção
    }
  }
}

module.exports = { enviarPedido, reenviarFila, ErroDefinitivo }

if (require.main === module) {
  (async () => {
    const args = process.argv.slice(2)
    if (args[0] === '--reenviar-fila') return reenviarFila()
    for (const arquivo of args) {
      try {
        console.log(arquivo, await enviarPedido(JSON.parse(fs.readFileSync(arquivo, 'utf8'))))
      } catch (e) {
        console.log(arquivo, `${e.constructor.name}: ${e.message}`)
      }
    }
  })()
}
