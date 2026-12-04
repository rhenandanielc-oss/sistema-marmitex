# GUIA-DO-ADMIN.md

# Guia de uso — Sistema Marmitex B2B

Para quem usa o sistema no dia a dia. Para abrir: dois cliques em **`iniciar-marmitex.bat`** (ou no atalho "Marmitex" da área de trabalho), ou acesse **http://localhost:8080** no navegador.

---

## 1. Primeiros passos (uma vez)

1. **Tipos de custo** (menu *Cadastros → Tipos de custo*): já vêm cadastrados Ingredientes, Embalagens, Entregas, Equipamentos, Gasolina (diários) e Salários, Aluguel, Água, Energia elétrica, Gás (fixos). Crie outros se precisar (ex.: "Descartáveis").
2. **Empresas** (*Cadastros → Empresas*): cadastre cada empreiteira — nome, local/obra, **recebimento padrão** (normalmente *Obra*), ciclo (quinzenal/mensal), data de início e data de pagamento.
3. **Clientes avulsos** (*Cadastros → Clientes avulsos*): pessoas que compram por conta própria — nome, telefone, local, **recebimento padrão** (*Retirada*, *Entrega* ou *Obra*), ciclo e datas.
4. **Usuários** (*Administração → Usuários*): se outra pessoa for usar, crie um login para ela (não compartilhe o seu).

---

## 2. Rotina diária

### Pedidos do Dia (tela inicial — o jeito mais rápido)

Uma folha com **uma linha por comprador** e **uma coluna por item** (Almoço/Janta, Café da manhã, Café da tarde, Refrigerante…). Quem pede mais aparece primeiro.

1. Clique na quantidade do comprador, digite e aperte **Enter** — o cursor desce para a linha de baixo (setas ↑ ↓ também funcionam). **Tab** vai para o próximo item.
2. **Repetir último dia**: preenche quem ainda não pediu hoje com o pedido do último dia. Depois é só ajustar o que mudou.
3. Linhas amarelas = "não salvo". Clique **Salvar**: o sistema grava só o que mudou (salvar duas vezes não duplica nada).
4. Errou? **Desfazer último salvamento** volta tudo como estava.
5. **Copiar confirmação**: copia um texto como *"Pedido confirmado - Raimundo - 15/11/2026: 31 Almoço/Janta. Obrigado!"* para colar no WhatsApp do cliente — ele confere e avisa se algo estiver errado.
6. **Pagamento** por linha: Pendente ou Pago (o padrão vem do cadastro).
7. **Mostrar/alterar preços**: para cobrar um refrigerante que normalmente é brinde, ou mudar o preço daquele dia.

Use **Procurar** para achar um comprador e **Só quem pediu** para conferir o dia.

### Colar do WhatsApp

1. No WhatsApp Web, selecione as mensagens dos pedidos e copie (Ctrl+C). Em **Pedidos do Dia → Colar do WhatsApp**, cole (Ctrl+V) e clique **Ler mensagens**.
2. Cada pedido aparece num cartão: verde **Entendido** ou amarelo **Conferir** (com o motivo: número desconhecido, "café" sem dizer se é da manhã ou da tarde, áudio, quantidade fora do normal, "mais 3", mais de um contato da mesma empresa…).
3. Confira e marque **Conferido**. Corrija o comprador ou as quantidades ali mesmo. **Só entra na folha o que estiver conferido.**
4. **Número desconhecido**: aparece com o número. Verifique quem é, escolha o comprador e deixe marcado *Lembrar este contato* — da próxima vez ele é reconhecido sozinho.
5. Clique **Colocar na folha**, confira e **Salvar**. Nada é gravado antes disso.
6. **Áudios**: o sistema avisa, mas não ouve. Escute no WhatsApp e digite na folha.
7. Mensagens de outro dia e conversas sem pedido ("bom dia") são ignoradas e listadas em *Mensagens ignoradas*.

Para cadastrar quem pede por cada empresa (dono, encarregado, funcionários): **Empresas → WhatsApp**.

### Pedidos dos apps (iFood, 99Food, WhatsApp)

O sistema de impressão manda cada pedido para cá. Os pedidos claros já entram como venda (e a taxa do aplicativo entra como custo). O menu **Pedidos dos apps** mostra um número quando há pedidos **pendentes**:

1. Leia o motivo (ex.: "não informado quem entregou", "empresa não reconhecida", dúvida do Haiku).
2. Corrija o comprador, quem entregou (nosso entregador ou do app), "pago pelo app", itens, quantidades e preços.
3. **Conferido — lançar**. Ou **Descartar** se não for pedido de verdade.
4. Lançou errado? Na lista de baixo, **Desfazer** exclui a venda e a taxa.

**99Food (relatório):** a 99Food imprime pelo app dela, então os pedidos não chegam sozinhos. Uma vez por semana (depois do repasse de quarta), no portal da 99Food: *Baixar dados → Configuração do relatório → "Dados do pedido"*. Baixe, extraia o .zip e, em **Pedidos dos apps → Importar relatório da 99Food**, escolha o arquivo, confira a prévia e clique em *Importar*. As taxas e cupons entram com os valores reais. Os arquivos ficam só 30 dias no portal.

**Quanto os apps levam:** no Dashboard (e no topo de *Pedidos dos apps*, para o mês) o quadro *Taxas dos aplicativos* mostra, por app, o valor vendido, a taxa cobrada, a porcentagem perdida e quanto sobrou. A venda fica pelo valor cheio e a taxa entra como custo — o lucro já desconta.

As vendas aparecem no Dashboard nos clientes **iFood**, **99Food** e **WhatsApp (delivery)**. As porcentagens ficam em **Administração → Taxas e integração** — confira no portal de cada app. Lá também se gera a **chave** que o sistema de impressão usa (copie na hora; ela não aparece de novo).

### Itens e preços

* **Cadastros → Itens**: o que é vendido. Almoço e janta são o mesmo item (*Almoço/Janta*). Refrigerante tem preço 0 (brinde); preço zero só é aceito para bebidas e "outros".
* **Cadastro de empresa (rápido)**: nome, telefone, local/obra e os preços combinados de Almoço/Janta, Café da manhã e Café da tarde. Preço vazio = preço padrão do item. O resto (CNPJ, contato, ciclo, datas…) fica em *Mais opções*, se precisar.
* **Preço de outros itens** (ex.: refrigerante cobrado) e contatos do WhatsApp: **Empresas → WhatsApp**; clientes: **Preços e WhatsApp**.
* A compra de refrigerantes no mercado entra em **Custos → Ingredientes**.

### Lançar vendas avulsas (*Lançamentos → Vendas (avulsas)*)

Use para lançar ou corrigir uma venda individual. No dia a dia prefira **Pedidos do Dia**.

1. Escolha **Empresa (empreiteira)** ou **Cliente avulso**.
2. Selecione o comprador e o **item**. O **preço** é sugerido pelo preço combinado e o **recebimento** vem do cadastro — ambos podem ser alterados.
3. Informe a **quantidade** de marmitas.
4. **Data**: já vem com hoje. Esqueceu de lançar ontem? Troque a data (não aceita data futura).
5. **Pagamento**: *Pendente* (padrão) ou *Pago*.
6. Clique **Registrar venda**. O sistema calcula o subtotal e mostra uma confirmação.

Na lista abaixo do formulário:

* **Marcar pago** — quando o cliente pagar (ou *Desfazer pago*).
* **Editar** / **Excluir** — corrige ou remove um lançamento (fica registrado na auditoria).
* Filtros por período, tipo de comprador, pagamento e recebimento; os totais (marmitas, total e **a receber**) acompanham o filtro.

### Lançar custos (*Lançamentos → Custos*)

1. Escolha o **tipo de custo**, informe o **valor**, a **data** (padrão hoje; pode ser uma data passada) e uma descrição opcional.
2. **Registrar custo**.

No topo da tela ficam sempre os **custos do mês até agora** (diários, fixos e total), que aumentam a cada lançamento. A coluna **Acumulado** mostra a soma lançamento a lançamento.

---

## 3. Fechamento e cobrança (quinzenal/mensal)

*Banco de dados → Histórico*:

1. Em **Empresa** (ou **Cliente avulso**) escolha o comprador.
2. Ajuste **Data inicial** e **Data final** para a quinzena ou o mês.
3. O cartão **Total de vendas** é o valor do período; **A receber** mostra o que ainda está pendente.
4. Para ver só o que falta receber de todos: **Pagamento → Pendentes**.

Atalho: no Dashboard da empresa, clique em **"Fechamento do período no Histórico"**.

---

## 4. Dashboard (resultado)

*Visão geral → Dashboard*. Escolha o período: **Hoje, Semana, Mês, Mês anterior** ou **Personalizado**.

| Indicador | Significado |
|---|---|
| **Lucro líquido** | Receita − todos os custos (fixos + diários) do período. É o número principal do fim do mês. |
| Receita total | Soma de todas as vendas (empresas + clientes), pagas ou não. |
| Custos fixos / diários / totais | Soma dos custos lançados no período. |
| Quantidade de marmitas | Total vendido no período. |
| Custo médio por marmita | Custos totais ÷ marmitas. |
| **A receber** | Vendas ainda pendentes de pagamento (não altera o lucro). |
| Ticket médio | Receita ÷ número de vendas. |

Gráficos: acumulado do período (receita, custos e lucro somando dia a dia), receita e marmitas por dia, custos diários × fixos, lucro diário, receita por empresa e vendas por empresa ao longo dos dias. Todo gráfico tem **"Ver tabela"** com os números.

* **Mês anterior** mostra o mês fechado — o melhor para conferir o resultado final.
* Em dias de custo fixo alto (aluguel, salários) o lucro do dia fica negativo; isso é normal. O que importa é o acumulado do mês.

### Dashboard de uma empresa ou cliente

Use **Ver empresa…** / **Ver cliente avulso…** no topo, ou clique no nome na tabela de faturamento. Mostra **somente faturamento** (receita, marmitas, ticket, a receber, comparação com o período anterior e últimas vendas) — os custos são do restaurante como um todo e entram apenas no lucro geral.

---

## 5. Cadastros: ativar e desativar

* **Desativar** uma empresa/cliente/tipo de custo tira-o das listas de novos lançamentos, mas **mantém todo o histórico** e os valores no dashboard.
* Nada é apagado de verdade: vendas e custos excluídos saem dos cálculos, mas continuam registrados na auditoria.

---

## 6. Cuidados

* Confira a **data** antes de registrar vendas/custos esquecidos.
* Se aparecer "o registro foi alterado por outra pessoa", alguém editou o mesmo item no outro notebook: a tela recarrega — confira e faça a alteração de novo.
* Copie a pasta de **backups** para um pendrive ou para a nuvem toda semana (`OPERACAO.md`).
