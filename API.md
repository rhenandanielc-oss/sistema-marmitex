# API.md

# Contrato da API — REST/JSON

* Base: `/api/v1`
* Documentação OpenAPI gerada pelo FastAPI: `/api/docs` (Swagger UI), `/api/redoc`, `/api/openapi.json`.
* Formato: JSON UTF-8. Datas `YYYY-MM-DD`; carimbos de data/hora ISO 8601 em UTC; dinheiro como string decimal (`"18.50"`).
* Autenticação: header `Authorization: Bearer <token>` em todas as rotas, exceto `POST /auth/login` e `/health/*`.

---

## 1. Convenções

### 1.1 Paginação

Parâmetros: `page` (≥ 1, padrão 1) e `page_size` (1–100, padrão 20).

```json
{
  "items": [ ... ],
  "total": 134,
  "page": 2,
  "page_size": 20,
  "pages": 7
}
```

### 1.2 Ordenação

Parâmetros: `sort` (campo permitido na rota) e `order` (`asc` | `desc`). Campo fora da lista permitida → `422`. Ordenação sempre recebe `id` como desempate para paginação estável.

### 1.3 Filtros comuns

| Parâmetro | Uso |
|---|---|
| `q` | busca textual (case-insensitive, `ILIKE`) em nome/nome fantasia/CNPJ/telefone/local conforme a rota |
| `active` | `true` / `false` / omitido (todos) |
| `start_date`, `end_date` | intervalo fechado (ver `FINANCIAL-RULES.md`, R-PER-1) |
| `buyer_type` | `COMPANY` (empresas) / `CUSTOMER` (clientes avulsos) / omitido (todos) |
| `company_id`, `customer_id` | filtro por comprador; podem ser repetidos (`company_id=1&company_id=2`) onde indicado |

### 1.4 Erros padronizados

Todas as respostas de erro seguem o formato:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Dados inválidos.",
    "details": [
      { "field": "quantity", "message": "Deve ser maior que zero." }
    ],
    "request_id": "c0a8012e-..."
  }
}
```

| HTTP | `code` | Quando |
|---|---|---|
| 400 | `BAD_REQUEST` | requisição malformada |
| 401 | `UNAUTHENTICATED` | sem token, token inválido/expirado, sessão revogada |
| 401 | `INVALID_CREDENTIALS` | login inválido (mensagem genérica) |
| 403 | `FORBIDDEN` | usuário sem o papel exigido |
| 404 | `NOT_FOUND` | recurso inexistente (ou excluído logicamente) |
| 409 | `CONFLICT` | duplicidade (nome, CNPJ, e-mail) ou regra de integridade |
| 409 | `VERSION_CONFLICT` | `version` divergente (edição concorrente) |
| 422 | `VALIDATION_ERROR` | validação de campos e regras de negócio (ex.: empresa inativa, data futura) |
| 429 | `TOO_MANY_REQUESTS` | limite de tentativas de login |
| 500 | `INTERNAL_ERROR` | erro inesperado (sem detalhes internos na resposta) |

Mensagens em português.

### 1.5 Concorrência

`PATCH` de entidades editáveis exige o campo `version` no corpo. Se a versão no banco for diferente → `409 VERSION_CONFLICT`. A resposta de sucesso devolve a nova `version`.

---

## 2. Autorização

Papel único: **`ADMIN`**. Todo usuário ativo e autenticado é ADMIN e tem acesso a todas as rotas protegidas (cadastros, lançamentos com escolha de data, edição/exclusão, histórico, dashboard, usuários e auditoria).

* Implementação: dependência `require_admin` (`backend/app/core/permissions.py`) em todos os routers protegidos. Ela verifica sessão válida, usuário ativo e `role = 'ADMIN'`.
* O `403 FORBIDDEN` existe para quando outros papéis forem criados no futuro; hoje, na prática, a resposta para acesso indevido é `401`.
* `GET /auth/me` retorna `role` para o frontend.

---

## 3. Endpoints

### 3.1 Saúde

| Método | Rota | Descrição |
|---|---|---|
| GET | `/health/live` | `200 {"status":"ok"}` se o processo responde |
| GET | `/health/ready` | `200` se o banco responde a `SELECT 1`; senão `503` |

### 3.2 Autenticação

| Método | Rota | Descrição |
|---|---|---|
| POST | `/auth/login` | `{email, password}` → `{access_token, token_type:"bearer", expires_at, user}` |
| POST | `/auth/logout` | revoga a sessão atual → `204` |
| GET | `/auth/me` | usuário atual (`id`, `name`, `email`, `role`) |
| POST | `/auth/change-password` | `{current_password, new_password}` → `204`; revoga as outras sessões |

Login: auditado (`LOGIN_SUCCESS` / `LOGIN_FAILED`), limitado a 5 falhas por e-mail+IP em 15 min (`429`).

### 3.3 Usuários (ADMIN)

| Método | Rota | Descrição |
|---|---|---|
| GET | `/users` | lista paginada; filtros `q`, `active`; ordenação `name`, `email`, `created_at` |
| POST | `/users` | `{name, email, password}` (papel sempre `ADMIN`) |
| GET | `/users/{id}` | detalhe |
| PATCH | `/users/{id}` | `{name?, email?, version}` |
| POST | `/users/{id}/activate` · `/users/{id}/deactivate` | desativar revoga sessões; o usuário não pode desativar a si mesmo nem o último ADMIN ativo |
| POST | `/users/{id}/reset-password` | `{new_password}` |

### 3.4 Empresas (empreiteiras)

| Método | Rota | Descrição |
|---|---|---|
| GET | `/companies` | paginada; filtros `q` (nome, nome fantasia, CNPJ, local/obra), `active`, `billing_cycle`, `delivery_type` (recebimento padrão); ordenação `name`, `created_at` |
| POST | `/companies` | `{name, trade_name?, cnpj?, contact_name?, phone?, email?, location?, default_delivery_type? (RETIRADA\|ENTREGA\|OBRA, padrão OBRA), billing_cycle (QUINZENAL\|MENSAL), start_date?, payment_date?, notes?}` → `201` |
| GET | `/companies/{id}` | detalhe |
| PATCH | `/companies/{id}` | campos parciais + `version` |

**Preços no cadastro (rápido):** `POST`/`PATCH` aceitam `prices: {"MARMITA": "18.50", "CAFE_MANHA": "8.00", "CAFE_TARDE": null}` — preço combinado do item principal de cada tipo (`null` = volta ao padrão; no `PATCH` só os tipos enviados mudam). Gravado na mesma transação do cadastro (erro em um preço → nada é gravado). As respostas trazem `prices` (combinado por tipo, `null` = padrão).

| POST | `/companies/{id}/activate` · `/companies/{id}/deactivate` | `{version}` → entidade atualizada |

Validações: nome obrigatório (2–150), único (case-insensitive); CNPJ com 14 dígitos e dígitos verificadores válidos, único; e-mail válido; `start_date` (data de início do fornecimento) e `payment_date` (data de pagamento combinada) opcionais, informadas pelo ADMIN.

### 3.5 Clientes avulsos

Independentes das empresas.

| Método | Rota | Descrição |
|---|---|---|
| GET | `/customers` | paginada; filtros `q` (nome, telefone, local), `active`, `billing_cycle`, `delivery_type`; ordenação `name`, `created_at` |
| POST | `/customers` | `{name, phone?, document?, location?, default_delivery_type? (padrão RETIRADA), billing_cycle (A_VISTA\|SEMANAL\|QUINZENAL\|MENSAL), start_date?, payment_date?, notes?}` → `201` |
| GET | `/customers/{id}` | detalhe |
| PATCH | `/customers/{id}` | campos parciais + `version` |
| POST | `/customers/{id}/activate` · `/customers/{id}/deactivate` | `{version}` |

Validações: nome obrigatório (2–150); CPF com dígitos verificadores válidos e único, se informado; `start_date` e `payment_date` opcionais.

### 3.6 Categorias de custo (tipos de custo)

Aba onde o ADMIN cadastra novos tipos de custo (ex.: "Embalagens", "Ingredientes").

| Método | Rota | Descrição |
|---|---|---|
| GET | `/cost-categories` | paginada; filtros `q`, `active`, `cost_type`; ordenação `name`, `cost_type` |
| POST | `/cost-categories` | `{name, cost_type}` |
| PATCH | `/cost-categories/{id}` | `{name?, cost_type?, version}` — alterar `cost_type` com custos existentes → `409` |
| POST | `/cost-categories/{id}/activate` · `/cost-categories/{id}/deactivate` | `{version}` |

### 3.7 Vendas

| Método | Rota | Descrição |
|---|---|---|
| GET | `/sales` | paginada; filtros `start_date`, `end_date`, `buyer_type`, `company_id`, `customer_id`, `payment_status`, `delivery_type`; ordenação `sale_date`, `subtotal`, `quantity`, `buyer` (padrão `sale_date desc`) |
| POST | `/sales` | `{buyer_type, company_id?, customer_id?, unit_price, quantity, sale_date?, delivery_type?, payment_status? (padrão PENDENTE), notes?}` → `201` |
| GET | `/sales/{id}` | detalhe |
| PATCH | `/sales/{id}` | `{buyer_type?, company_id?, customer_id?, unit_price?, quantity?, sale_date?, delivery_type?, payment_status?, notes?, version}` — "marcar como pago" = `{payment_status: "PAGO", version}` |
| DELETE | `/sales/{id}` | exclusão lógica → `204` |

Regras (`FINANCIAL-RULES.md` seção 3):

* `buyer_type = COMPANY` exige `company_id` e proíbe `customer_id`; `CUSTOMER` o inverso → senão `422`.
* `sale_date` opcional: omitida = hoje do servidor; futura → `422`.
* `subtotal` enviado → `422` (é sempre calculado pelo servidor).

Resposta `SaleRead`:

```json
{
  "id": 10,
  "sale_date": "2026-09-01",
  "buyer_type": "COMPANY",
  "buyer": { "type": "COMPANY", "id": 1, "name": "Empresa A" },
  "unit_price": "18.50",
  "quantity": 40,
  "subtotal": "740.00",
  "delivery_type": "OBRA",
  "payment_status": "PENDENTE",
  "notes": null,
  "version": 1,
  "created_at": "2026-09-01T14:03:11Z",
  "created_by": { "id": 2, "name": "Maria" }
}
```

### 3.8 Custos

| Método | Rota | Descrição |
|---|---|---|
| GET | `/costs` | paginada; filtros `start_date`, `end_date`, `cost_type`, `category_id`; ordenação `cost_date`, `amount`, `category` (padrão `cost_date desc`). Cada item traz `running_total` (acumulado, R-CUS-7) e a resposta traz `totals` |
| GET | `/costs/summary` | totais do período (padrão: mês corrente até hoje): `{period, daily_costs, fixed_costs, total_costs, count}` — exibido na tela de custos e atualizado a cada novo registro (R-CUS-8) |
| POST | `/costs` | `{category_id, cost_type, amount, cost_date?, description?}` → `201` |
| GET | `/costs/{id}` | detalhe |
| PATCH | `/costs/{id}` | campos parciais + `version` |
| DELETE | `/costs/{id}` | exclusão lógica → `204` |

Regras: `FINANCIAL-RULES.md` seção 4.

Resposta de `GET /costs`:

```json
{
  "items": [
    { "id": 3, "cost_date": "2026-09-30", "category": { "id": 2, "name": "Embalagens" }, "cost_type": "CUSTO_DIARIO",
      "amount": "33.33", "running_total": "733.33", "description": null, "version": 1 }
  ],
  "total": 3, "page": 1, "page_size": 20, "pages": 1,
  "totals": { "daily_costs": "433.33", "fixed_costs": "300.00", "total_costs": "733.33", "count": 3 }
}
```

`running_total` é sempre calculado em ordem cronológica crescente (`cost_date`, `id`) sobre todo o filtro aplicado, independentemente da ordenação/paginação exibida.

### 3.9 Histórico

| Método | Rota | Descrição |
|---|---|---|
| GET | `/history` | consulta unificada de lançamentos |

Parâmetros: `type` (`SALE` \| `COST` \| `ALL`, padrão `ALL`), `start_date`, `end_date`, `buyer_type`, `company_id`, `customer_id`, `payment_status`, `delivery_type`, `cost_type`, `category_id`, `page`, `page_size`, `sort` (`date`, `amount`), `order`.

* Com `buyer_type`, `company_id`, `customer_id`, `payment_status` ou `delivery_type`, custos não se aplicam (não são vinculados a comprador) e o resultado contém somente vendas.
* Item:

```json
{
  "kind": "SALE",
  "id": 10,
  "date": "2026-09-01",
  "amount": "740.00",
  "sale": { "buyer": { "type": "COMPANY", "id": 1, "name": "Empresa A" }, "quantity": 40, "unit_price": "18.50", "subtotal": "740.00" },
  "cost": null
}
```

```json
{
  "kind": "COST",
  "id": 3,
  "date": "2026-09-05",
  "amount": "300.00",
  "sale": null,
  "cost": { "category": { "id": 7, "name": "Aluguel" }, "cost_type": "CUSTO_FIXO", "amount": "300.00", "description": null }
}
```

* Ordenação: `date` (padrão, desc) ou `amount`; no mesmo dia, custos antes de vendas e desempate por `id`.
* Com `cost_type` ou `category_id` e `type=ALL`, o resultado contém somente custos.
* A resposta inclui também `totals` do filtro aplicado (`sales_total`, `sales_quantity`, `sales_count`, `sales_pending_total` (a receber), `costs_total`, `costs_count`), calculados no backend. Filtrando um comprador e um período (ex.: quinzena), `totals.sales_total` é o valor a cobrar no fechamento.
* Também disponíveis `/sales` e `/costs` para listagens específicas.

### 3.10 Dashboard

Parâmetros comuns de período: `period` (`today` \| `week` \| `month` \| `last_month` \| `custom`, padrão `month`); com `custom`, `start_date` e `end_date` são obrigatórios. A resposta sempre ecoa o período resolvido:

```json
"period": { "preset": "month", "start_date": "2026-09-01", "end_date": "2026-09-30", "days": 30 }
```

| Método | Rota | Descrição |
|---|---|---|
| GET | `/dashboard/summary` | indicadores gerais (empresas + clientes avulsos + todos os custos) |
| GET | `/dashboard/daily` | série diária geral (receita, quantidade, custos diários, fixos, totais, custos acumulados, lucro) |
| GET | `/dashboard/by-buyer` | **faturamento por comprador** (ranking de empresas e clientes) |
| GET | `/dashboard/sales-by-company-daily` | série diária de receita por empresa (histórico de vendas por empresa) |
| GET | `/dashboard/companies/{id}` | dashboard detalhado de uma empresa |
| GET | `/dashboard/customers/{id}` | dashboard detalhado de um cliente avulso (mesma estrutura) |

`GET /dashboard/summary`:

```json
{
  "period": { ... },
  "revenue": "1535.00",
  "revenue_by_buyer_type": { "COMPANY": "1425.00", "CUSTOMER": "110.00" },
  "quantity": 80,
  "quantity_by_buyer_type": { "COMPANY": 75, "CUSTOMER": 5 },
  "sales_count": 4,
  "daily_costs": "433.33",
  "fixed_costs": "300.00",
  "total_costs": "733.33",
  "net_profit": "801.67",
  "net_margin_percent": "52.23",
  "average_cost_per_meal": "9.17",
  "average_ticket": "383.75",
  "average_price_per_meal": "19.19",
  "pending_revenue": "0.00"
}
```

`GET /dashboard/daily`:

```json
{
  "period": { ... },
  "items": [
    { "date": "2026-09-01", "revenue": "740.00", "cumulative_revenue": "740.00", "quantity": 40, "daily_costs": "400.00",
      "fixed_costs": "0.00", "total_costs": "400.00", "cumulative_costs": "400.00", "net_profit": "340.00",
      "cumulative_net_profit": "340.00", "average_cost_per_meal": "10.00" }
  ]
}
```

`GET /dashboard/by-buyer` — parâmetros extras: `buyer_type` (filtra a lista), `sort` (`revenue`, `quantity`, `sales_count`, `name`; padrão `revenue desc`). Somente faturamento: custos são gerais e não são atribuídos a compradores (`FINANCIAL-RULES.md` seção 6). Cada item traz também `pending_revenue` (a receber do comprador no período).

```json
{
  "period": { ... },
  "revenue": "1535.00",
  "items": [
    { "buyer": { "type": "COMPANY", "id": 1, "name": "Empresa A" }, "revenue": "925.00", "quantity": 50, "sales_count": 2,
      "average_ticket": "462.50", "average_price_per_meal": "18.50", "revenue_share_percent": "60.26" },
    { "buyer": { "type": "COMPANY", "id": 2, "name": "Empresa B" }, "revenue": "500.00", "quantity": 25, "sales_count": 1,
      "average_ticket": "500.00", "average_price_per_meal": "20.00", "revenue_share_percent": "32.57" },
    { "buyer": { "type": "CUSTOMER", "id": 1, "name": "Cliente X" }, "revenue": "110.00", "quantity": 5, "sales_count": 1,
      "average_ticket": "110.00", "average_price_per_meal": "22.00", "revenue_share_percent": "7.17" }
  ],
  "subtotals": {
    "COMPANY":  { "revenue": "1425.00", "quantity": 75, "sales_count": 3 },
    "CUSTOMER": { "revenue": "110.00",  "quantity": 5,  "sales_count": 1 }
  }
}
```

`revenue_share_percent` = receita do comprador ÷ receita total × 100, arredondado; `null` se a receita total for zero.

`GET /dashboard/sales-by-company-daily` — parâmetro `top` (1–10, padrão 10): as N empresas de maior receita no período, mais "Outras empresas" e "Clientes avulsos", com todos os dias do período:

```json
{
  "period": { ... },
  "companies": [ { "id": 1, "name": "Empresa A" }, { "id": 2, "name": "Empresa B" } ],
  "has_other_companies": false,
  "items": [
    { "date": "2026-09-01", "values": { "1": "740.00", "2": "0.00" }, "other_companies": "0.00", "customers": "0.00" }
  ]
}
```

`GET /dashboard/companies/{id}` (e `/dashboard/customers/{id}`):

```json
{
  "period": { ... },
  "buyer": { "type": "COMPANY", "id": 1, "name": "Empresa A", "is_active": true, "billing_cycle": "MENSAL",
             "start_date": "2026-03-01", "payment_date": "2026-10-05" },
  "revenue": "925.00",
  "quantity": 50,
  "sales_count": 2,
  "average_ticket": "462.50",
  "average_price_per_meal": "18.50",
  "revenue_share_percent": "60.26",
  "daily": [ { "date": "...", "revenue": "...", "quantity": 0, "sales_count": 0 } ],
  "recent_sales": [ /* últimas 20 vendas no período, SaleRead */ ],
  "comparison": { "previous_period": { "preset": "custom", "start_date": "...", "end_date": "...", "days": 30 },
                  "revenue": "...", "quantity": 0, "sales_count": 0, "revenue_change_percent": "12.50" }
}
```

`comparison` compara com o período imediatamente anterior de mesma duração (evolução no período). `revenue_change_percent` é `null` se a receita anterior for zero.

### 3.12 Itens, preço combinado, contatos e Pedidos do Dia

| Método | Rota | Descrição |
|---|---|---|
| GET/POST | `/products` | Lista (filtros `q`, `active`; ordem padrão `sort_order`) / cria item `{name, kind, default_price, sort_order}`. `kind`: `MARMITA`, `CAFE_MANHA`, `CAFE_TARDE`, `BEBIDA`, `OUTRO`. Preço 0 só para `BEBIDA`/`OUTRO` |
| PATCH | `/products/{id}` | Edita (com `version`) |
| POST | `/products/{id}/activate` · `/deactivate` | Ativa/desativa (com `version`) |
| GET | `/buyer-prices?buyer_type&buyer_id` | Por item: `default_price`, `custom_price` (ou `null`), `effective_price` |
| PUT | `/buyer-prices` | `{buyer_type, buyer_id, prices: [{product_id, unit_price \| null}]}` — `null` volta ao padrão |
| GET/POST | `/whatsapp-contacts` | Lista (filtro por comprador) / liga `{label, buyer_type, buyer_id}`; `label` é nome do WhatsApp ou telefone (normalizado; duplicado → 409) |
| DELETE | `/whatsapp-contacts/{id}` | Remove o vínculo (204) |
| GET | `/orders/day?date=` | Folha do dia (padrão hoje; futura → 422): `products`, `rows[{buyer, default_payment_status, payment_status (PAGO/PENDENTE/MISTO/null), prices, quantities, total, pending}]`, `totals`, `previous` (último dia anterior com pedidos) |
| PUT | `/orders/day` | `{date, rows: [{buyer_type, buyer_id, quantities: {product_id: qtd}, prices?: {product_id: preço}, payment_status?, notes?}]}` — quantidades absolutas; grava só diferenças, em uma transação, auditado. Devolve a folha atualizada |
| POST | `/orders/parse-whatsapp` | `{date, text}` → `{entries[{sender, phone, buyer \| null, quantities, notes, messages, reasons, status ok/review}], ignored[]}`. **Não grava nada** |

Vendas (`/sales`) aceitam `product_id` (padrão Almoço/Janta) e `unit_price`/`payment_status` opcionais (preço combinado e pagamento padrão do comprador). `SaleRead` e o histórico trazem `product` e `is_gift`. Dashboard geral e por comprador trazem `items[{product_id, name, kind, quantity, revenue, gift_quantity}]`. Empresas e clientes têm `default_payment_status`.

### 3.13 Integração com o sistema de impressão

Contrato completo em [`INTEGRACAO.md`](INTEGRACAO.md).

| Método | Rota | Descrição |
|---|---|---|
| POST | `/integration/orders` | **Sem login; header `X-Integration-Key`.** Recebe um pedido; responde `{id, status, result: lancado/pendente/duplicado/cancelado/sem_alteracao, reasons}` |
| GET | `/integration/orders?status&start_date&end_date&page&page_size` | Pedidos recebidos + `pending` (quantos pendentes) |
| POST | `/integration/orders/{id}/confirm` | Lança um pendente com correções opcionais `{buyer_type, buyer_id, delivered_by, paid_online, items}` (422 se ainda faltar algo; 409 se já resolvido) |
| POST | `/integration/orders/{id}/discard` | Descarta um pendente ou desfaz um lançado (venda e taxa excluídas logicamente) |
| GET / PATCH | `/integration/channels` · `/integration/channels/{code}` | Taxas por canal (`commission_own_pct`, `commission_app_pct`, `payment_fee_pct`, `version`) |
| GET / POST | `/integration/keys` | Lista / gera chave (texto da chave só na resposta da criação; guardada como SHA-256) |
| POST | `/integration/keys/{id}/revoke` | Revoga a chave |
| POST | `/integration/import/99food?confirm=false\|true` | Corpo = arquivo .xlsx "Dados do pedido" da 99Food (`application/octet-stream`, até 5 MB). `confirm=false`: prévia sem gravar; `true`: importa. Resposta `{confirmed, summary, items[{order_id, date, action: lancar/pendente/cancelar/ja_importado/ignorar_cancelado/erro, result, gross, fee, discount, store_net, delivered_by, quantity, reasons, error}]}` |

### 3.11 Auditoria (ADMIN)

| Método | Rota | Descrição |
|---|---|---|
| GET | `/audit-logs` | paginada; filtros `user_id`, `entity_type`, `entity_id`, `action`, `start_date`, `end_date`; ordenação `occurred_at` |

---

## 4. Testes de integração

Cada rota possui testes cobrindo: sucesso, validação (`422`), não autenticado (`401`), não encontrado (`404`) e, quando aplicável, conflito (`409`). Ver `TEST-PLAN.md`.
