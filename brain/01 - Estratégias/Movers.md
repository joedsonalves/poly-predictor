---
tags: [estrategia, pesquisa]
estrategia: movers
status: pesquisa do agente
---
# Movers

Voltar: [[00 - Home]]

## Hipótese
Saltos grandes de preço (≥ 8 pp em 1 h ou ≥ 15 pp em 24 h) com volume costumam exagerar ou atrasar a notícia.
Entender a causa rápido permite seguir o movimento que ainda não terminou ou apostar na volta de um exagero.

## Como funciona
O motor lista os mercados com salto e volume mínimo (fora esporte, cripto e clima). O agente procura a notícia
que causou o movimento e decide: seguir, apostar na volta ou passar.

## Riscos
Informação privilegiada do outro lado (quem move o preço pode saber mais que eu); notícia falsa no X.

## Parâmetros (`[strategies.movers]`)
`min_move_1h`, `min_move_24h`, `min_volume_24h`, `top_n`.

## Resultados
_(atualizado na revisão diária)_
