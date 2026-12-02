# Integração com o sistema de impressão — comece aqui

Esta pasta tem tudo para o **sistema de impressão** (iFood, 99Food e WhatsApp, com Claude Haiku 5.5) mandar os
pedidos para o **Sistema Marmitex B2B**, que lança as vendas e as taxas dos aplicativos.

| Arquivo | Para quê |
|---|---|
| [`../INTEGRACAO.md`](../INTEGRACAO.md) | **Contrato completo**: endereço, chave, campos, respostas, regras e taxas |
| [`marmitex.js`](marmitex.js) | **Cliente pronto para o sistema de impressão (Node.js 20+, sem dependências)**, com fila local se o B2B estiver fora do ar |
| [`enviar_pedido.py`](enviar_pedido.py) | O mesmo cliente em Python |
| [`exemplos/`](exemplos) | Pedidos de exemplo em JSON: iFood, 99Food, WhatsApp de empreiteira, dúvida do Haiku e cancelamento |

## Passo a passo (para o dono)

1. **No B2B**: *Administração → Taxas e integração → Gerar chave*. Copie a chave (aparece uma vez só).
2. **Se o sistema de impressão estiver em outro notebook**: no `.env` do B2B troque `ACESSO_IP=127.0.0.1` por
   `ACESSO_IP=0.0.0.0` e reinicie (`iniciar-marmitex.bat`). Os dois notebooks precisam estar na mesma rede.
   Anote o IP do notebook do B2B (no Windows: `ipconfig` → "Endereço IPv4").
3. **No chat do sistema de impressão**, cole a mensagem da seção abaixo.
4. Coloque no `.env` do sistema de impressão (nunca no GitHub):
   `MARMITEX_URL=http://IP-DO-NOTEBOOK-DO-B2B:8080` e `MARMITEX_KEY=a chave do passo 1`.
5. Faça um pedido de teste e confira em **Pedidos dos apps** no B2B. Depois clique em *Desfazer* nele.
6. Acompanhe no B2B: **Pedidos dos apps** (pendentes para conferir) e o quadro **Taxas dos aplicativos**.

## Mensagem para colar no chat do sistema de impressão

> Quero integrar este sistema de impressão com o meu Sistema Marmitex B2B. As instruções estão no repositório
> público https://github.com/rhenandanielc-oss/sistema-marmitex — leia `INTEGRACAO.md` (contrato) e a pasta
> `integracao/` (cliente de exemplo `enviar_pedido.py` e exemplos em JSON).
>
> O que preciso:
> 1. A cada pedido do iFood, da 99Food e do WhatsApp, enviar um `POST /api/v1/integration/orders` para o B2B,
>    no formato do `INTEGRACAO.md`, com o `external_id` do pedido (no WhatsApp, gere um id único e estável).
> 2. Informar sempre `delivered_by` (`LOJA` = nosso entregador ou retirada; `APP` = entregador do iFood/99),
>    `paid_online` e o frete cobrado pelo app (`app_delivery_fee`), se houver — pegue isso dos dados do pedido do app.
> 3. Classificar cada item com `kind`: `MARMITA` (almoço/janta/marmitex de qualquer tamanho), `CAFE_MANHA`,
>    `CAFE_TARDE`, `BEBIDA`, `OUTRO`, mantendo o nome original em `name`.
> 4. No WhatsApp, usar o Haiku para separar o pedido por empresa (`company_hint`, `is_company`) e mandar
>    `sender` com o nome/número de quem mandou.
> 5. **Sempre que o Haiku tiver qualquer dúvida**, mandar `"status": "PENDENTE"` com os motivos em `reasons`
>    (em português). Eu confiro no B2B.
> 6. Pedido cancelado no app: reenviar com `"status": "CANCELADO"`.
> 7. Use o cliente pronto `integracao/marmitex.js` (copie para `src/marmitex.js`): chame `enviarPedido()` quando o
>    pedido for impresso (Pix: só depois do comprovante conferido) e `reenviarFila()` a cada 5 minutos.
>    Mande também `customer_delivery_fee` (taxa de entrega paga pelo cliente) e `payment_method`.
> 8. Ler `MARMITEX_URL` e `MARMITEX_KEY` de um `.env` que esteja no `.gitignore`. Nunca subir chaves para o
>    GitHub (nem a do B2B, nem a da Anthropic).
>
> Antes de implementar, me diga de onde vêm os dados de cada pedido (API do app, impressora, notificação) e se
> eles trazem quem fez a entrega e se foi pago pelo app. Quando terminar, envie o código para o GitHub
> (repositório `sistema-de-impress-o`) e me diga o nome do branch, para o Claude do B2B conferir o encaixe.

## Teste rápido com o exemplo

```bash
export MARMITEX_URL=http://localhost:8080
export MARMITEX_KEY=mx_...            # a chave gerada no B2B
node marmitex.js exemplos/ifood-entrega-propria.json    # ou: python enviar_pedido.py ...
node marmitex.js exemplos/cancelamento.json             # desfaz o teste
```

Respostas possíveis: `lancado`, `pendente`, `duplicado`, `cancelado`, `sem_alteracao` (ver `INTEGRACAO.md` seção 4).
