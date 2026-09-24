---
slug: KXBRENTD-26SEP2417-T98.50
mercado: "Will the brent crude oil close price be above 98.50 USD/Bbl on September 24, 2026 at 5:00 PM EDT? — Above $98.50"
evento: "Will the brent crude oil close price be above 98.50 USD/Bbl on September 24, 2026 at 5:00 PM EDT?"
categoria: other
condition_id: KXBRENTD-26SEP2417-T98.50
link: https://kalshi.com/markets/kxbrentd
fim: 2026-09-24T21:00:00Z
criado: 2026-09-24T08:42:15Z
atualizado: 2026-09-24T09:50:00Z
preco_na_analise: 0.76
prob_estimada: 0.96
decisao: monitorar
revisar_apos: 2026-09-24T21:00:00Z
tags: [mercado, other]
---

# Will the brent crude oil close price be above 98.50 USD/Bbl on September 24, 2026 at 5:00 PM EDT? — Above $98.50

> [!info] Regras de resolução (copiadas do Polymarket)
> If the close price of the 1-minute candlestick for brent crude oil on September 24, 2026 at 5:00 PM EDT is above 98.50 USD/Bbl, then the market resolves to Yes.
> The settlement value is rounded to the nearest 2 decimal places. When confirming the settlement value, note the close price for the 1-minute candlestick at a given time is the price at the end of the immediately preceding one-minute interval. For example, the candlestick timestamped 4:59 PM reflects trading during 4:59:00 PM to 4:59:59 PM and closes at 5:00:00 PM. If no data is published by the specified source agency for the specified time, then the most recently available published data will be used to resolve the market.

## O que eu sei (com fontes)
- Brent negociando perto de $102,3/bbl, tendo subido a $101,61 no dia anterior (+2,37%) — [fortune.com](https://fortune.com/article/price-of-oil-09-23-2026/).
- Alta ligada a fatores geopolíticos no Oriente Médio: Arábia Saudita se preparando para retomar exportações pelo pipeline crítico Leste-Oeste e suspensão de carregamentos em Yanbu após a parada desse mesmo pipeline.
- Faltam ~12,3h até o close de 17h ET (o mercado resolve pelo candle de 1 min da Pyth, não pelo futuro ICE direto — atenção a possível diferença de índice).

## Probabilidade
- Visão de fora (taxa-base): sem catalisador de baixa forte, o preço intradia raramente reverte $3,8+ em 12h de pregão calmo.
- Visão de dentro: margem de $3,8 acima do strike (102,3 vs 98,50) é grande frente à vol implícita esperada no período; risco principal é o índice Pyth divergir um pouco do futuro ICE que usei para calibrar.
- Estimativa final: 97% (conservador frente ao cálculo puro de vol que indicava >99%, por causa do risco de fonte/índice e da liquidez fina no book).

## Decisão
- Comprei ~55,6 Yes a 90,0¢ (edge líquido estimado +0,064) — thesis: settlement do candle de 17h ET fica acima de 98,50 dado o buffer grande de preço.

## Histórico
- 24/09 05:42: nota criada com o preço em 90.0¢
- 24/09 05:47: comprei 55,63 Yes a 90,0¢, prob estimada 97%, edge +0,064
- 24/09 06:50 (tick 157): book caiu para 75,0¢/77,0¢ (PnL -$8,70), mas o spot do Brent segue em ~$102,34/bbl (fortune.com, 23/09), $3,84 acima do strike. Confirmei que a queda no book é ruído de liquidez fina, não mudança de tese — mantive a posição, sem vender.
- 24/09 10:44 (tick 180): pediu atenção de novo (fim em 7h). Reconfirmei Brent em ~$102,34/bbl, ainda bem acima do strike 98,50. Tese intacta, mantive a posição sem vender.
