---
tags: [estrategia, automatica, quantitativa]
estrategia: crypto
status: automática
---
# Cripto (opções digitais)

Voltar: [[00 - Home]]

## Hipótese
Mercados de preço de BTC/ETH/SOL/XRP ("acima de X", "entre X e Y", "vai tocar X") são opções digitais e de
barreira. Com preço à vista e volatilidade implícita dá para precificar; o mercado de predição às vezes erra nas
caudas (viés de longshot) e em mercados pouco negociados.

## Como funciona
- Preço à vista: Binance (a mesma fonte das regras). Volatilidade: DVOL da Deribit (BTC/ETH) ou realizada de 14
  dias × 1,15 (SOL/XRP), com piso.
- Mistura de volatilidades (80% × 0,85σ + 20% × 1,5σ) para imitar caudas gordas.
- Nos mercados de "tocar", a máxima/mínima desde o início da janela entra no cálculo (já tocou → 100%).
- Probabilidade final = `model_weight` × modelo + (1 − `model_weight`) × meio do spread.
- Ignoro os "Up or Down" de 5 min a 4 h (território de robôs de alta frequência, com taxa de 7%).
- O motor vende quando o bid líquido passa da probabilidade do modelo + `risk.exit_margin`.

## No Kalshi (desde 23/09/2026)
- Séries: acima/abaixo e faixa de BTC, ETH, SOL, XRP e DOGE (`kalshi.crypto_series`), com vencimentos de hora em
  hora e semanais. O strike vem estruturado (`strike_type`, `floor_strike`, `cap_strike`).
- Resolve pela média de 60 s do índice CF Benchmarks (BRTI/ERTI…) no fechamento: preço à vista da Coinbase (USD).
- Opero até 15 min antes do vencimento (`min_hours_kalshi`); taxa 0,07·P·(1−P) arredondada para cima no centavo.
- Foco do robô: até 60% do patrimônio, no máximo US$ 30 por mercado.

## Treino com o histórico do Kalshi (23/09/2026)
Ver [[01 - Estratégias/Treino cripto Kalshi 2026-09-23|Treino cripto Kalshi 2026-09-23]]: o modelo é calibrado contra a
realidade, mas na última hora dos mercados horários o Kalshi acerta mais que ele e a config antiga perderia ~8%. Por
isso só opero com 1 h ou mais até o vencimento e o teto de cripto voltou para 25%. `pp train` refaz o teste.

## Calibração
Em 23/09/2026, contra ~280 mercados: diferença média modelo − mercado ≈ 0 e desvio médio de 1 a 1,6 pp. O modelo
concorda com o mercado; os sinais aparecem só nas discrepâncias maiores (caudas de XRP/SOL).

## Parâmetros (`[strategies.crypto]`)
`min_edge`, `model_weight`, `min_price`/`max_price`, `max_days`, `min_hours`, `vol_floor`, `vol_mixture`.

## Resultados
_(atualizado na revisão diária)_

- 2026-09-24: 26 encerradas, 57,7% de acerto, PnL +$34,16, ROI +11,7%. Brier do modelo 0,106 vs mercado
  0,114 — parecido, sem edge claro. No laboratório, habilidade agregada -1,0% (levemente pior que o
  mercado); por prazo, só o corte "< 6h" mostra habilidade positiva (+1,4%), 6-24h e 1-3d negativos.
  Perda notável do dia: dois strikes de XRP ("$1.43991" e "$1.47991", No) bateram 100% de perda —
  ver [[05 - Lições/2026-09-24 - Ripple bateu acima dos dois strikes]].
- 2026-09-26: 50 encerradas, 50% de acerto, PnL **-$179,58**, ROI -23,7%, Brier do modelo 0,089 vs mercado 0,083,
  CLV -0,4¢. Deixou de cumprir o critério de dinheiro real. No laboratório (4.833 previsões), habilidade -2,2% e
  ROI simulado -18,3% em 66 trades, negativa em todas as antecedências. As 9 perdas do dia (-$232,47) eram as duas
  caudas do mesmo fixing: ver [[05 - Lições/2026-09-26 - Duas caudas no mesmo fixing são uma aposta só]]. As regras
  novas (17:00 UTC de 26/09) ainda não têm amostra própria.
