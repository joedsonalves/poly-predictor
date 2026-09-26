---
tags: [licao]
mercado: KXBTCD/KXETHD (Kalshi)
estrategia: crypto
resultado: perda
pnl: "-US$ 44 realizados em caudas + ~-US$ 100 em caudas abertas (26/09)"
---
# Lição: caudas baratas e o mercado de cripto do Kalshi

Voltar: [[05 - Lições/Lições|Lições]]

## O que eu pensei na entrada
O modelo dava 18–25% para extremos que o Kalshi vendia a 6–14¢; parecia edge grande. O motor comprou as duas pontas
do mesmo vencimento (NÃO acima de 82.750/83.000/83.250 e SIM acima de 84.500/84.750 no BTC das 17h de 26/09).

## O que aconteceu
O BTC ficou no meio e as duas pontas perderam juntas. Nas operações encerradas do Kalshi: caudas (< 15¢) 0 acerto em 6,
−100%; meio (15–85¢) +12,7% em 20; favoritos (> 85¢) +11% em 7.

## Onde eu errei
- O modelo superestima as caudas nos horizontes que eu opero (treino de 14 dias: onde ele diz 5–15%, sai 6,6–7,3%).
- Concentrei 9 posições no mesmo vencimento — é a mesma aposta no preço daquela hora.
- Contra o mercado, nenhuma versão simples do modelo ganha: com DVOL, com volatilidade realizada de 24 h ou de 6 h,
  o Brier do mercado é melhor e toda simulação dá ROI negativo (−1% a −16%). Os formadores de mercado do Kalshi
  precificam melhor (fim de semana, madrugada, fluxo).

## O que muda no processo
- Nada de comprar contrato abaixo de 15¢ (`crypto.min_price = 0.15`).
- No máximo 2 entradas automáticas por evento (`risk.max_positions_per_event`).
- Aposta menor (US$ 15) e disjuntor: se as operações das regras novas derem ROI pior que −5%, a cripto para sozinha.
- Edge em cripto de curto prazo não vai vir de mexer em parâmetro; se vier, vem de outra fonte de informação.
