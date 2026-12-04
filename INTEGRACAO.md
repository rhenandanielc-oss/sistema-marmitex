# Integração: sistema de impressão → Sistema Marmitex B2B

Este documento é o **contrato** entre o sistema de impressão (que recebe os pedidos do iFood, 99Food e WhatsApp,
imprime e interpreta com o Claude Haiku 5.5) e o Sistema Marmitex B2B (vendas e financeiro).

> **Para o Claude do sistema de impressão:** implemente o envio descrito abaixo. A cada pedido impresso (ou
> interpretado), faça um `POST` para o B2B. Não guarde a chave no código nem no GitHub: leia de variável de
> ambiente (`MARMITEX_URL`, `MARMITEX_KEY`) num `.env` que esteja no `.gitignore`.

> **Passo a passo, mensagem pronta para o chat do sistema de impressão, cliente de exemplo e pedidos de teste:**
> pasta [`integracao/`](integracao/README.md).

## 1. Como funciona

1. O sistema de impressão envia cada pedido para o B2B.
2. Se o pedido está claro, o B2B **lança a venda sozinho** e, no iFood/99Food, **lança o custo da taxa do app**.
3. Se houver qualquer dúvida — do Haiku ou das checagens do B2B — o pedido fica **Pendente** na tela
   *Pedidos dos apps* até o dono conferir e lançar (ou descartar).
4. O mesmo pedido nunca é lançado duas vezes (chave: `source` + `external_id`). Reenviar é seguro.
5. Pedido cancelado no app: reenviar com `"status": "CANCELADO"` desfaz a venda e a taxa.

## 2. Endereço e chave

```
POST {MARMITEX_URL}/api/v1/integration/orders
Content-Type: application/json
X-Integration-Key: {MARMITEX_KEY}
```

* `MARMITEX_URL`: no mesmo notebook, `http://localhost:8080`. Em outro notebook da mesma rede,
  `http://IP-DO-NOTEBOOK-DO-B2B:8080` (ver `INSTALL.md`, segundo notebook).
  Se o sistema de impressão estiver **em outro notebook**, no `.env` do B2B troque `ACESSO_IP=127.0.0.1` por
  `ACESSO_IP=0.0.0.0` (INSTALL.md seção 7) e use uma chave de integração; os dois precisam estar na mesma rede.
* `MARMITEX_KEY`: gerada no B2B em **Administração → Taxas e integração → Gerar chave** (aparece uma vez só).
  Pode ser revogada lá a qualquer momento.

## 3. Corpo do pedido

```json
{
  "source": "IFOOD",
  "external_id": "8241-ABCD",
  "status": "CONFIRMADO",
  "reasons": [],
  "order_date": "2026-12-01",
  "customer_name": "Maria Souza",
  "customer_phone": "11988887777",
  "delivered_by": "LOJA",
  "paid_online": true,
  "app_delivery_fee": "0.00",
  "items": [
    {"kind": "MARMITA", "name": "Marmitex G frango", "quantity": 2, "unit_price": "22.00"},
    {"kind": "BEBIDA", "name": "Coca lata", "quantity": 1, "unit_price": "6.00"}
  ],
  "notes": "sem cebola",
  "raw_text": "texto original do pedido (opcional)"
}
```

| Campo | Obrigatório | O que é |
|---|---|---|
| `source` | sim | `IFOOD`, `99FOOD` ou `WHATSAPP` |
| `external_id` | sim | Número do pedido no app (WhatsApp: um id único gerado pelo sistema de impressão) |
| `status` | não | `CONFIRMADO` (padrão), `PENDENTE` (o Haiku ficou em dúvida) ou `CANCELADO` |
| `reasons` | não | Motivos da dúvida, em português, para o dono ler (ex.: `"não sei se são 2 ou 12 marmitas"`) |
| `order_date` | não | Data do pedido `AAAA-MM-DD` (padrão: hoje). Nunca futura |
| `customer_name`, `customer_phone` | não | Quem pediu (vai na observação da venda) |
| `delivered_by` | **sim no iFood/99Food** | `LOJA` (nosso entregador ou retirada) ou `APP` (entregador do iFood/99). Sem isso o pedido fica pendente |
| `paid_online` | não | `true` se foi pago pelo app (cobra a taxa de pagamento) |
| `app_delivery_fee` | não | Frete cobrado pelo app do restaurante (ex.: 99Food logística por km) |
| `customer_delivery_fee` | não | Taxa de entrega paga pelo cliente. Vira venda no item "Taxa de entrega" quando a entrega é nossa (`delivered_by` ≠ `APP`, e sempre no WhatsApp). Não entra na base da comissão |
| `order_total` | recomendado | **Total que o cliente pagou** (com entrega e descontos). Com ele o B2B descobre o cupom: `itens + customer_delivery_fee − order_total − app_funded_discount` |
| `app_funded_discount` | não | Parte do desconto **bancada pelo app** (iFood: `benefits[].sponsorshipValues` com `IFOOD`). Sem informar, o B2B considera o desconto todo do restaurante |
| `payment_method` | não | `PIX`, `DINHEIRO`, `CARTAO` ou `APP` (vai na observação; no WhatsApp marca a venda como paga) |
| `items[].kind` | sim* | `MARMITA` (almoço/janta, marmitex de qualquer tamanho), `CAFE_MANHA`, `CAFE_TARDE`, `BEBIDA`, `OUTRO` |
| `items[].quantity` | sim | Inteiro ≥ 1 |
| `items[].unit_price` | sim nos apps | Preço unitário cobrado do cliente. No WhatsApp de empreiteira pode omitir: usa o preço combinado |
| `items[].name` | não | Nome como aparece no app (só para conferência) |
| `notes`, `raw_text` | não | Observações e texto original |

\* Se o Haiku não souber o tipo do item, mande sem `kind` (ou com `status: "PENDENTE"`): o pedido fica pendente
para o dono escolher.

### WhatsApp

| Campo | O que é |
|---|---|
| `sender` | Nome ou número de quem mandou a mensagem (como aparece no WhatsApp) |
| `company_hint` | Empresa que o Haiku identificou na mensagem (ex.: `"Raimundo"`) |
| `is_company` | `true` se o Haiku acha que é pedido de empreiteira |
| `paid` | `true` se o cliente já pagou (delivery comum). Com `payment_method` informado não é preciso |
| `delivery` | `false` se o cliente vai retirar |

Regras no B2B:

* `sender`/`company_hint` são comparados com os **contatos do WhatsApp** cadastrados em cada empresa
  (*Empresas → WhatsApp*) e com os nomes das empresas.
* Reconheceu a empresa → venda para a empresa, com o preço combinado e o pagamento padrão dela. Sem taxa.
* `is_company: true` e empresa não reconhecida → **pendente** ("empresa não reconhecida — escolha o comprador").
* Pedido comum (não é empreiteira) → cliente **WhatsApp (delivery)**.
* A confirmação do nome da pessoa é feita pelo dono na tela de pendentes.

### Quando enviar

Envie quando o pedido **for para a cozinha (impresso)**. Pix: só depois do comprovante conferido (enquanto
estiver "aguardando comprovante", não envie). Dinheiro e cartão: no momento da impressão (cobrados na entrega).

### Quando mandar `PENDENTE`

O Haiku deve mandar `"status": "PENDENTE"` com `reasons` sempre que não tiver certeza: quantidade ambígua,
"o mesmo de ontem", "mais 3", café sem dizer manhã/tarde, empresa ou pessoa incerta, áudio não transcrito,
item que não sabe classificar. Na dúvida, pendente: o dono confere em segundos.

## 4. Respostas

`200 OK`:

```json
{"id": 42, "status": "CONFIRMADO", "result": "lancado", "reasons": []}
```

| `result` | Significado |
|---|---|
| `lancado` | Venda (e taxa) lançadas |
| `pendente` | Aguardando o dono — `reasons` diz o porquê |
| `duplicado` | Esse pedido já tinha sido lançado; nada mudou |
| `cancelado` | Venda e taxa desfeitas (ou cancelamento registrado) |
| `sem_alteracao` | Cancelamento de um pedido já descartado/cancelado |

Reenviar um pedido **pendente** com o mesmo `external_id` substitui o conteúdo e reavalia (útil quando o Haiku
reprocessa).

Erros: `401` chave ausente/inválida/revogada; `422` campos inválidos (o corpo traz `error.details`).
Em erro de rede ou `5xx`, guarde o pedido numa fila local e tente de novo depois — o envio é idempotente.

## 5. Taxas (custo lançado automaticamente)

`taxa = comissão × total` (comissão de **entrega própria** ou de **entregador do app**, conforme `delivered_by`)
`+ taxa de pagamento × total` (só se `paid_online`) `+ app_delivery_fee`, arredondada ao centavo.

Valores iniciais (editáveis em *Taxas e integração*): iFood 12% (própria) / 23% (app) / 3,2% pagamento;
99Food 10,9% (própria) / 8,9% (app) / 3,2% pagamento. As mensalidades dos apps são lançadas pelo dono como custo
fixo.

## 6. Cliente pronto

* **Node.js** (o sistema de impressão): [`integracao/marmitex.js`](integracao/marmitex.js) — copie para `src/` e chame
  `await enviarPedido(pedido)` depois de imprimir; `reenviarFila()` a cada 5 minutos.
* Python: [`integracao/enviar_pedido.py`](integracao/enviar_pedido.py).

## 7. Teste rápido

```bash
curl -X POST http://localhost:8080/api/v1/integration/orders \
  -H "Content-Type: application/json" -H "X-Integration-Key: $MARMITEX_KEY" \
  -d '{"source":"IFOOD","external_id":"TESTE-1","delivered_by":"LOJA","paid_online":true,
       "items":[{"kind":"MARMITA","quantity":1,"unit_price":"20.00"}]}'
```

Depois, no B2B, descarte o pedido `TESTE-1` em *Pedidos dos apps* (botão *Desfazer*).


## 8. Importação do relatório da 99Food

A 99Food tem impressão própria e não manda os pedidos para o sistema de impressão. As vendas dela entram pelo
relatório do portal: **Baixar dados → Configuração do relatório → "Dados do pedido"** (.xlsx dentro de um .zip).
No B2B: **Pedidos dos apps → Importar relatório da 99Food** → *Ver prévia* → *Importar*.

| Coluna do relatório | No B2B |
|---|---|
| ID do pedido, Data | Pedido único `99FOOD` + ID (reimportar não duplica) |
| Preço original do item (ou Receita de vendas), Contagem do item | Venda no cliente 99Food (Almoço/Janta, preço dividido sem perder centavos) |
| Taxa de entrega original da loja + Método de entrega | Taxa de entrega como venda quando a entrega é nossa |
| Despesas de comissão + Taxas de processamento de pagamento + Custos logísticos | Custo "Taxa de aplicativo" (valor real) |
| Despesas de marketing + Custo líquido da entrega grátis + Valor do reembolso | Custo "Desconto / cupom" (valor real) |
| Horário do cancelamento / Parte responsável pelo cancelamento | Não lança; se já estava lançado, desfaz |
| Receita real da loja | Conferência: venda − taxa − cupom deve bater (±R$ 0,05); senão o pedido fica pendente |

Despesas podem vir negativas no relatório: o custo usa o valor absoluto. Método de entrega não reconhecido → pendente.
**A conferência foi feita com o cabeçalho real do portal, mas o primeiro relatório com vendas deve ser conferido**
(prévia) antes de importar, para confirmar o sentido de cada coluna.
