---
tags: [estrategia, pesquisa]
estrategia: smart_money
status: pesquisa do agente
---
# Smart money

Voltar: [[00 - Home]]

## Hipótese
Quando várias carteiras do topo do ranking mensal de lucro compram o mesmo lado ao mesmo tempo, pode haver
informação ou análise melhor por trás. O sinal serve para apontar onde pesquisar, não para copiar.

## Como funciona
A cada `every_n_ticks` o motor lê as últimas compras das `leaderboard_size` carteiras mais lucrativas do mês e
levanta sinal quando pelo menos `min_wallets` compraram o mesmo lado nas últimas `lookback_hours`.

Filtros (23/09/2026): o topo do ranking é dominado por apostadores de tênis ao vivo, então excluo esporte, exijo
volume mínimo (`min_usd`) e ignoro quando o preço já andou mais de `max_drift` acima da entrada média delas.

## Parâmetros (`[strategies.smart_money]`)
`every_n_ticks`, `leaderboard_size`, `lookback_hours`, `min_wallets`, `min_usd`, `max_drift`,
`exclude_categories`, `top_n`.

## Resultados
_(atualizado na revisão diária)_
