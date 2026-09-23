---
tags: [estrategia, pesquisa]
estrategia: endgame
status: pesquisa do agente
---
# Endgame

Voltar: [[00 - Home]]

## Hipótese
Outcomes entre 88¢ e 98,5¢ perto do fim pagam um retorno anualizado enorme **se** o resultado já estiver
praticamente definido. O desconto existe porque capital parado custa caro e quase ninguém confere a fonte oficial.
O melhor caso: mercado que já passou do fim e espera a resolução, com o resultado público.

## Como funciona
O motor lista os outcomes na faixa de preço com até `max_days` para o fim (fora esporte, cripto e clima) e
ordena por retorno anualizado × liquidez. O agente confirma o resultado real na fonte que a regra manda usar.

## Riscos
- Evento de cauda (a surpresa que o mercado precificou nos 5–10¢ que faltam).
- Regra de resolução diferente da notícia; disputa na UMA; adiamento.

## Parâmetros (`[strategies.endgame]`)
`min_price`, `max_price`, `max_days`, `min_liquidity`, `top_n`, `exclude_categories`.

## Resultados
_(atualizado na revisão diária)_
