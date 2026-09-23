---
tags: [estrategia, pesquisa]
estrategia: new_markets
status: pesquisa do agente
---
# Mercados novos

Voltar: [[00 - Home]]

## Hipótese
Nas primeiras horas o preço vem do market maker inicial e de pouca gente; costuma estar mal calibrado. A taxa-base
de eventos parecidos resolve boa parte do trabalho.

## Como funciona
O motor lista mercados criados nas últimas `max_age_hours` com liquidez mínima (fora séries recorrentes,
esporte, cripto e clima). O agente estima pela taxa-base e pelo que é específico do caso.

## Parâmetros (`[strategies.new_markets]`)
`max_age_hours`, `min_liquidity`, `top_n`.

## Resultados
_(atualizado na revisão diária)_
