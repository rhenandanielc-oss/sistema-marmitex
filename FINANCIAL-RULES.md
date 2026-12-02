# FINANCIAL-RULES.md

# Regras Financeiras Oficiais

Este documento é a **fonte oficial** das regras financeiras. Nenhuma regra pode ser alterada no código sem que este arquivo seja atualizado no mesmo commit, com registro em "Histórico de alterações".

Implementação: `backend/app/services/financial_engine.py` (funções puras) + agregações SQL em `backend/app/repositories/`. O frontend **não** recalcula nenhum valor desta lista.

---

## 0. Conceitos

| Termo | Significado |
|---|---|
| **Empresa** | empreiteira; principal compradora, maior volume, faturamento quinzenal/mensal |
| **Cliente avulso** | pessoa que compra por conta própria, independente das empresas (ex.: trabalhador da obra que paga mensalmente) |
| **Comprador** | quem recebe a venda: uma empresa **ou** um cliente avulso (nunca os dois) |
| **Custo** | despesa geral do restaurante (ingredientes, embalagens, aluguel...), **não** vinculada a comprador |
| **Faturamento** | receita (soma dos subtotais das vendas) |
| **Categoria de custo** | tipo de custo cadastrável pelo ADMIN (ex.: "Embalagens"), classificado como diário ou fixo |

---

## 1. Representação de valores

| Item | Regra |
|---|---|
| Moeda | Real (BRL), 2 casas decimais |
| Tipo no Python | `decimal.Decimal` — `float` é proibido em valores monetários |
| Tipo no banco | `NUMERIC(12,2)` (lançamentos) / `NUMERIC(14,2)` (subtotal) |
| Tipo no JSON | string decimal com ponto: `"1234.50"` |
| Entrada | aceita string ou número com no máximo 2 casas decimais; mais casas → erro `422` (não arredonda silenciosamente) |
| Arredondamento | `ROUND_HALF_UP` para 2 casas, **somente** no resultado final de divisões (médias, percentuais). Somas e multiplicações por inteiro são exatas |
| Quantidade | inteiro (marmitas) |

---

## 2. Período

* **R-PER-1** — Todo período é um intervalo **fechado** `[data_inicial, data_final]`: ambos os dias estão incluídos. Ex.: `01/09/2026` a `30/09/2026` inclui os dias 1 e 30.
* **R-PER-2** — `data_inicial ≤ data_final`; caso contrário, erro `422`.
* **R-PER-3** — "Hoje" é a data atual no fuso `APP_TIMEZONE` (padrão `America/Sao_Paulo`), determinada pelo servidor.
* **R-PER-4** — Períodos pré-definidos (resolvidos no backend):

| Período | Data inicial | Data final |
|---|---|---|
| `today` (hoje) | hoje | hoje |
| `week` (semana) | segunda-feira da semana corrente | hoje |
| `month` (mês) — **padrão** | dia 1 do mês corrente | hoje |
| `last_month` (mês anterior) | dia 1 do mês anterior | último dia do mês anterior |
| `custom` (personalizado) | informada | informada |

* **R-PER-5** — Período máximo para séries diárias: 366 dias (proteção de performance). Resumos sem série não têm esse limite.
* **R-PER-6** — Uma venda pertence ao dia de `sale_date`; um custo pertence ao dia de `cost_date`.

---

## 3. Venda

* **R-VEN-1** — `SUBTOTAL = PRECO_UNITARIO × QUANTIDADE`, calculado no backend. Valor enviado para `subtotal` é rejeitado.
* **R-VEN-2** — `0 < PRECO_UNITARIO ≤ 9999.99`, com no máximo 2 casas decimais. Exceção: **brinde** (R-VEN-12).
* **R-VEN-3** — `QUANTIDADE` inteira, `1 ≤ QUANTIDADE ≤ 10000`.
* **R-VEN-4** — Data: o ADMIN escolhe a data da venda (para lançar vendas esquecidas). Se omitida, o servidor usa hoje. Nunca pode ser futura. Toda alteração de data é auditada.
* **R-VEN-5** — Comprador: exatamente um entre empresa e cliente avulso. O comprador deve existir e estar ativo.
* **R-VEN-6** — Na edição, o subtotal é recalculado.
* **R-VEN-7** — Ao editar uma venda existente, é permitido manter um comprador que tenha sido desativado depois da venda; trocar para outro comprador exige que o novo esteja ativo.
* **R-VEN-8** — Vendas excluídas logicamente (`deleted_at` preenchido) não entram em nenhum cálculo.
* **R-VEN-9** — Tipo de recebimento: `RETIRADA`, `ENTREGA` ou `OBRA`. Se omitido, usa o recebimento padrão do cadastro do comprador. Informativo (separação/filtros); não altera valores.
* **R-VEN-10** — Situação de pagamento: `PENDENTE` (padrão) ou `PAGO`, alterável pelo ADMIN a qualquer momento (auditado).
* **R-VEN-11** — A **receita reconhece todas as vendas**, pagas ou pendentes (regime de competência): o pagamento **não** altera receita, custos, lucro nem médias.
* **R-VEN-12** — Cada venda é de um **item** (Almoço/Janta, Café da manhã, Café da tarde, Bebida, Outro). Preço `0` (brinde) só é aceito para itens do tipo Bebida ou Outro; o brinde entra na quantidade do item, com receita zero.
* **R-VEN-13** — Preço sugerido = preço combinado do comprador para o item, senão o preço padrão do item. O preço gravado na venda não muda se o combinado mudar depois.
* **R-VEN-14** — Pedidos do Dia gravam a quantidade **absoluta** por comprador × item × dia: o servidor compara com o que já existe e só cria, ajusta ou exclui a diferença (salvar de novo não duplica). Reduções desfazem primeiro as linhas mais recentes.
* **R-VEN-15** — Pedidos do sistema de impressão (INTEGRACAO.md): iFood, 99Food e WhatsApp delivery têm, cada um, um cliente de canal próprio; vendas de aplicativo entram como `PAGO` e `ENTREGA`. Pedido de empreiteira pelo WhatsApp vai para a empresa (preço combinado, pagamento padrão). O mesmo pedido (origem + número) nunca é lançado duas vezes; cancelado no app ou descartado → venda e taxa excluídas logicamente. Pedido com dúvida fica pendente e não entra em nenhum cálculo até ser conferido. A taxa de entrega paga pelo cliente vira venda no item "Taxa de entrega" (tipo Outro) quando a entrega é nossa; com entregador do app ela é do app e não entra.
* **F-20 — Taxa de aplicativo** (custo diário, categoria "Taxa de aplicativo", na data do pedido) = `arred(TOTAL × comissão%)` (comissão de entrega própria ou de entregador do app, conforme quem entregou) `+ arred(TOTAL × pagamento%)` (só pedido pago pelo app) `+ frete cobrado pelo app`. `TOTAL` = soma dos subtotais dos itens (sem a taxa de entrega). Arredondamento meio-para-cima no centavo. Percentuais editáveis por canal; valem para os pedidos seguintes.
* **F-22 — Cupom/desconto do restaurante** (custo diário "Desconto / cupom", na data do pedido) = `itens + taxa de entrega paga pelo cliente − total pago pelo cliente − parte bancada pelo app`, só quando o sistema de impressão informa o total pago. Resultado ≤ 0 (ex.: taxa de serviço cobrada pelo app) é ignorado; desconto ≥ valor do pedido deixa o pedido pendente. A venda continua pelo valor cheio.
* **F-21 — Taxas por aplicativo** (Dashboard e Pedidos dos apps): por app, `pedidos` (com venda válida no período), `bruto` = Σ subtotais das vendas geradas pela integração, `taxa` = Σ custos "Taxa de aplicativo" e `cupons` = Σ custos "Desconto / cupom" gerados pela integração, `sobrou = bruto − taxa − cupons`, `% perdido = (taxa + cupons) ÷ bruto × 100` (arredondado; `null` se bruto = 0). A venda fica pelo valor cheio e a taxa como custo, então o lucro (F-06) já desconta a taxa. Mensalidades não entram.
* **F-19 — A receber** = Σ subtotal das vendas `PENDENTE` no período/filtro. Indicador informativo, exibido no dashboard geral, por comprador e no histórico.

## 4. Custo

* **R-CUS-1** — `0 < VALOR ≤ 9999999.99`, com no máximo 2 casas decimais.
* **R-CUS-2** — A categoria deve existir e estar ativa (em edição, pode-se manter a categoria atual mesmo se desativada depois). Novas categorias são cadastradas pelo ADMIN.
* **R-CUS-3** — Tipo ∈ {`CUSTO_DIARIO`, `CUSTO_FIXO`} e deve ser igual ao tipo da categoria.
* **R-CUS-4** — Data: o ADMIN escolhe; se omitida, o servidor usa hoje. Nunca futura.
* **R-CUS-5** — Custos são reconhecidos **integralmente na data `cost_date`** (sem rateio entre dias). Ex.: aluguel de R$ 3.000,00 com data 05/09 aparece inteiro no dia 05/09, na semana e no mês que contêm esse dia. O lucro de um dia ou semana pode ficar negativo; a visão principal é o **mês fechado** (validado com o negócio em 2026-10-02).
* **R-CUS-6** — Custos excluídos logicamente não entram em nenhum cálculo.
* **R-CUS-7** — **Custos acumulados**: a cada novo custo registrado, o total é somado ao acumulado. Na listagem de custos, cada lançamento exibe o `ACUMULADO` = soma de todos os custos do período filtrado até ele, inclusive, em ordem cronológica (`cost_date`, depois `id`). O último acumulado é igual aos Custos Totais do período (F-05). Calculado no backend (função de janela `SUM() OVER`). Na série diária do dashboard, `cumulative_costs` do dia = soma de CT desde a data inicial até o dia, `cumulative_net_profit` = soma de LUCRO desde a data inicial até o dia e `cumulative_revenue` = soma de RECEITA desde a data inicial até o dia; o valor do último dia é igual ao total do período.
* **R-CUS-8** — A tela de custos mostra sempre os totais do **mês corrente até agora** (diários, fixos e totais), atualizados a cada novo registro, mesmo que a análise principal seja o fechamento do mês.

---

## 5. Indicadores gerais

Para um período `P`, considerando **todas** as vendas (empresas + clientes avulsos) e **todos** os custos do restaurante:

| Código | Indicador | Fórmula |
|---|---|---|
| **F-01** | Receita Total | `RECEITA = Σ subtotal` das vendas em `P` |
| **F-02** | Quantidade de Marmitas | `QTD = Σ quantity` das vendas do item **Almoço/Janta** em `P` (cafés e bebidas são contados à parte, por item) |
| **F-03** | Custos Diários | `CD = Σ amount` dos custos `CUSTO_DIARIO` em `P` |
| **F-04** | Custos Fixos | `CF = Σ amount` dos custos `CUSTO_FIXO` em `P` |
| **F-05** | Custos Totais | `CT = CF + CD` |
| **F-06** | **Lucro Líquido Geral** | `LUCRO = RECEITA − CT` (pode ser negativo) |
| **F-07** | Custo Médio por Marmita | `CMM = CT ÷ QTD`, arredondado; **`null` quando `QTD = 0`** |
| **F-08** | Número de Pedidos | `NV = nº de pares distintos (comprador, dia)` com vendas em `P` — um pedido com vários itens conta 1 |
| **F-09** | Ticket Médio | `TM = RECEITA ÷ NV`, arredondado; **`null` quando `NV = 0`** |
| **F-10** | Preço Médio por Marmita | `PM = receita de Almoço/Janta ÷ QTD`, arredondado; **`null` quando `QTD = 0`** |
| **F-11** | Margem Líquida (%) | `MARGEM = LUCRO ÷ RECEITA × 100`, arredondada; **`null` quando `RECEITA = 0`** |

Receita e quantidade também são apresentadas separadas por tipo de comprador (`Empresas` e `Clientes avulsos`), cuja soma é igual ao total.

Regras gerais:

* **R-IND-1** — Somas sem registros resultam em `0.00` (nunca `null`).
* **R-IND-2** — **Nunca dividir por zero.** Toda divisão verifica o divisor; se zero, o indicador é `null` e a interface exibe "—" com a dica "sem marmitas no período" / "sem vendas no período".
* **R-IND-3** — Arredondamento apenas no resultado final das divisões. Lucro e totais são exatos.
* **R-IND-4** — Séries diárias aplicam as mesmas fórmulas a cada dia isoladamente. Dias sem movimento aparecem com zeros (e `null` para médias).
* **R-IND-5** — A soma dos valores diários de receita, quantidade e custos é igual ao total do período (propriedade testada).

---

## 6. Faturamento por comprador (empresa e cliente avulso)

Os custos são **gerais do restaurante**: não são atribuídos nem rateados entre empresas ou clientes. Por isso:

* **R-FAT-1** — **Lucro líquido existe somente no nível geral** (F-06). Não há lucro por empresa nem por cliente.
* **R-FAT-2** — Por comprador (cada empresa e cada cliente avulso) são calculados apenas indicadores de **faturamento**:

| Código | Indicador | Fórmula |
|---|---|---|
| **F-12** | Faturamento do comprador | `RECEITA_i = Σ subtotal` das vendas do comprador em `P` |
| **F-13** | Marmitas do comprador | `QTD_i = Σ quantity` |
| **F-14** | Vendas do comprador | `NV_i` = número de lançamentos |
| **F-15** | Ticket médio do comprador | `RECEITA_i ÷ NV_i`; `null` se `NV_i = 0` |
| **F-16** | Preço médio por marmita do comprador | `RECEITA_i ÷ QTD_i`; `null` se `QTD_i = 0` |
| **F-17** | Participação no faturamento (%) | `RECEITA_i ÷ RECEITA × 100`; `null` se `RECEITA = 0` |
| **F-18** | Variação vs. período anterior (%) | `(RECEITA_i − RECEITA_i_anterior) ÷ RECEITA_i_anterior × 100`; `null` se o anterior for 0 |

* **R-FAT-3** — `Σ RECEITA_i = RECEITA` e `Σ QTD_i = QTD` (propriedade testada). Subtotais por tipo: "Empresas" e "Clientes avulsos".
* **R-FAT-4** — O período anterior de F-18 tem a mesma quantidade de dias e termina no dia anterior a `data_inicial`.

---

## 7. Exemplos de referência (usados nos testes)

Período 01/09/2026 a 30/09/2026.

Vendas:

| Data | Comprador | Tipo | Preço | Qtd | Subtotal |
|---|---|---|---|---|---|
| 01/09 | Empresa A (id 1) | COMPANY | 18.50 | 40 | 740.00 |
| 15/09 | Empresa B (id 2) | COMPANY | 20.00 | 25 | 500.00 |
| 20/09 | Cliente X (id 1) | CUSTOMER | 22.00 | 5 | 110.00 |
| 30/09 | Empresa A (id 1) | COMPANY | 18.50 | 10 | 185.00 |

Custos (com acumulado, R-CUS-7):

| Data | Categoria | Tipo | Valor | Acumulado |
|---|---|---|---|---|
| 01/09 | Ingredientes | CUSTO_DIARIO | 400.00 | 400.00 |
| 05/09 | Aluguel | CUSTO_FIXO | 300.00 | 700.00 |
| 30/09 | Embalagens | CUSTO_DIARIO | 33.33 | 733.33 |

Resultado geral:

* RECEITA = 740.00 + 500.00 + 110.00 + 185.00 = **1535.00** (Empresas 1425.00; Clientes avulsos 110.00)
* QTD = **80** (Empresas 75; Clientes avulsos 5)
* CD = 433.33; CF = 300.00; CT = **733.33**
* LUCRO LÍQUIDO = 1535.00 − 733.33 = **801.67**
* CMM = 733.33 ÷ 80 = 9.166625 → **9.17**
* NV = 4; TM = 1535.00 ÷ 4 = **383.75**
* PM = 1535.00 ÷ 80 = 19.1875 → **19.19**
* MARGEM = 801.67 ÷ 1535.00 × 100 = 52.226… → **52.23**

Faturamento por comprador:

| Comprador | Faturamento | Marmitas | Vendas | Ticket médio | Preço médio | Participação |
|---|---|---|---|---|---|---|
| Empresa A | 925.00 | 50 | 2 | 462.50 | 18.50 | 60.26 |
| Empresa B | 500.00 | 25 | 1 | 500.00 | 20.00 | 32.57 |
| Cliente X | 110.00 | 5 | 1 | 110.00 | 22.00 | 7.17 |
| **Total** | **1535.00** | **80** | **4** | | | |

Período inclusivo: 30/09 a 30/09 → RECEITA = 185.00, QTD = 10, CT = 33.33, LUCRO = 151.67, CMM = 3.33.

Sem vendas e sem custos (02/09 a 04/09): RECEITA = 0.00, CT = 0.00, LUCRO = 0.00, CMM = `null`, TM = `null`, MARGEM = `null`.

Custos sem vendas (05/09 a 05/09): RECEITA = 0.00, CT = 300.00, LUCRO = −300.00, CMM = `null`.

---

## 8. Histórico de alterações

| Data | Alteração | Autor |
|---|---|---|
| 2026-10-02 | Versão inicial das regras (Fase 0) | Claude Code |
| 2026-12-01 | Integração com o sistema de impressão: canais iFood/99Food/WhatsApp (R-VEN-15) e taxa de aplicativo (F-20) | Claude Code |
| 2026-11-15 | Itens (R-VEN-12), brinde, preço combinado (R-VEN-13), Pedidos do Dia (R-VEN-14); F-02 só Almoço/Janta; F-08 conta pedidos (comprador × dia); F-10 usa a receita de marmitas | Claude Code |
| 2026-10-02 | Tipo de recebimento (R-VEN-9), situação de pagamento (R-VEN-10/11) e indicador "A receber" (F-19) | Claude Code |
| 2026-10-02 | Correção do negócio: custos são gerais — removidos rateio e lucro por comprador; por comprador apenas faturamento (seção 6). Adicionados custos acumulados (R-CUS-7, R-CUS-8) | Claude Code |
| 2026-10-02 | Revisão com o negócio: clientes avulsos independentes das empresas; venda com comprador único; lucro líquido geral (empresas + clientes) e por comprador via rateio por marmita com maior resto (seção 6); data de venda/custo escolhida pelo ADMIN; período `last_month`; margem líquida; R-CUS-5 validada | Claude Code |
