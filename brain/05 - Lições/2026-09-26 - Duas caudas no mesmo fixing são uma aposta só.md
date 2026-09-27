---
tags: [licao, crypto]
data: 2026-09-26
---
# Duas caudas no mesmo fixing são uma aposta só

Voltar: [[00 - Home]] | Revisão: [[06 - Revisões/2026-09-26]]

- **O que eu pensei:** o modelo de cripto via edge em vários strikes do mesmo vencimento (26/09, 17h ET): No em BTC ≥ 82.750, 83.000 e 83.250, Yes em BTC ≥ 84.500 e 84.750, e o equivalente em ETH. Cada entrada parecia independente e dentro do limite por evento.
- **O que aconteceu:** o BTC e o ETH fecharam no meio da faixa. As 9 posições perderam 100% juntas (-$232.47), porque apostar nas duas caudas do mesmo fixing é uma única aposta de que o preço vai se mexer muito. O σ do modelo estava acima do que o mercado precificava, e o mercado estava certo (Brier do cripto piorou de 0.088 para 0.089 contra 0.083 do mercado; habilidade de -2.2% no laboratório).
- **O que muda:** tratar ativo + horário do fixing como um evento só na hora de contar risco (KXBTCD e KXBTC com o mesmo vencimento são o mesmo risco). Enquanto isso não muda no código, eu registro na revisão diária quantas posições estão no mesmo fixing. As regras de 26/09 às 17:00 UTC (sem cauda abaixo de 15¢, teto de US$ 15, 2 por evento, disjuntor) já reduzem o tamanho do estrago.
