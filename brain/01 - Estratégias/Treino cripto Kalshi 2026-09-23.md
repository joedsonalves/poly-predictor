---
tags: [estrategia, treino, cripto, kalshi]
data: 2026-09-23
---
# Treino do modelo de cripto no Kalshi — 23/09/2026

Voltar: [[01 - Estratégias/Cripto (opções digitais)|Cripto (opções digitais)]]

## Conclusão
- **O modelo é bem calibrado contra a realidade**: com o preço e a volatilidade de cada instante, a probabilidade
  bate com a frequência real (escala da volatilidade ótima ≈ 1,0; só na última hora 0,8, ganho de 0,35%). O preço da
  Coinbase fica a −0,2 bps do índice de liquidação do Kalshi.
- **Mas na última hora dos mercados horários de BTC/ETH o mercado do Kalshi acerta mais que o modelo** (Brier 0,1913 x
  0,1955 em 7.701 amostras perto do strike). O peso ótimo do modelo na mistura é 0.
- **A configuração que estava rodando perderia dinheiro ali**: 740 trades com ROI −7,8% (acerto 33%) no treino e 235
  com −0,9% na validação. Nenhum edge mínimo dá ROI positivo consistente.
- O lucro de cripto no Polymarket até 23/09 (+US$ 35 em 4 operações) veio quase todo de uma só (ETH tocou 2.650: +US$ 56);
  duas das outras três foram vaivém no mesmo mercado. Amostra pequena demais para concluir que existe edge.

## O que mudou na config
- `min_hours_kalshi` 0,25 → 1,0: não opero mais a última hora (a zona perdedora).
- `max_exposure_pct` de cripto 60% → 25%: sem concentrar num modelo que o treino não confirmou.
- `vol_scale_by_hours`: 0,8 na última hora (melhora de calibração fora da amostra).

## Próximos passos
- Medir no laboratório os vencimentos mais longos (diário 17h ET e semanal), que este treino não cobriu contra o mercado.
- Testar mercados de "tocar" (máxima/mínima do mês), onde o Polymarket deu o maior ganho.
- Candidatos a edge fora do modelo de preço: velocidade (loop de segundos), outras categorias econômicas do Kalshi.

## Relatório completo
181,396 amostras de 329 vencimentos (KXBTCD, KXETHD, últimos 14 dias). Treino antes de 2026-09-19 14:00 UTC, validação depois.
Diferença mediana entre o preço da Coinbase e o índice de liquidação do Kalshi no vencimento: -0.2 bps.

## 1. Escala da volatilidade (calibração contra o resultado real)
| Antecedência | Amostras treino | Amostras validação | Escala ajustada | Log loss validação (escala 1,0) | Log loss validação (ajustada) | Ganho | Melhorou ≥ 0.3%? |
|---|---|---|---|---|---|---|---|
| ≤ 1 h | 20215 | 9275 | 0.80 | 0.3177 | 0.3166 | +0.35% | sim |
| 1–3 h | 20695 | 9479 | 0.80 | 0.3237 | 0.3241 | -0.11% | não |
| 3–8 h | 29264 | 13380 | 0.90 | 0.3405 | 0.3408 | -0.11% | não |
| 8–24 h | 54632 | 24456 | 1.00 | 0.4000 | 0.4000 | +0.00% | não |

## 2. Modelo x mercado (bid/ask de minuto do Kalshi a 55, 45, 30, 15 min do vencimento)
| Amostras treino | Amostras validação | Brier modelo | Brier mercado | Peso do modelo ajustado | Brier mistura |
|---|---|---|---|---|---|
| 5390 | 2311 | 0.1955 | 0.1913 | 0.0 | 0.1913 |

## 3. O que a configuração atual teria feito (peso do modelo 0.7, 1 trade por mercado, no ask, com taxa)
| Edge mínimo | Trades treino | PnL treino (US$/contrato) | ROI treino | Acerto treino | Trades validação | PnL validação | ROI validação |
|---|---|---|---|---|---|---|---|
| 0.02 | 869 | -29.18 | -8.9% | 34% | 305 | -7.86 | -5.2% |
| 0.03 ← em uso | 740 | -20.62 | -7.8% | 33% | 235 | -1.03 | -0.9% |
| 0.04 | 589 | -14.70 | -7.0% | 33% | 178 | +1.91 | +2.1% |
| 0.05 | 469 | -10.00 | -6.3% | 32% | 137 | -5.33 | -7.4% |
| 0.07 | 317 | -15.29 | -16.7% | 24% | 62 | -1.25 | -3.7% |
| 0.1 | 168 | -9.88 | -23.6% | 19% | 12 | -1.10 | -15.5% |

## 4. Edge mínimo com o peso ajustado (0.0)
| Edge mínimo | Trades treino | PnL treino (US$/contrato) | ROI treino | Trades validação | PnL validação | ROI validação |
|---|---|---|---|---|---|---|
| 0.02 | 0 | +0.00 | - | 0 | +0.00 | - |
| 0.03 | 0 | +0.00 | - | 0 | +0.00 | - |
| 0.04 | 0 | +0.00 | - | 0 | +0.00 | - |
| 0.05 | 0 | +0.00 | - | 0 | +0.00 | - |
| 0.07 | 0 | +0.00 | - | 0 | +0.00 | - |
| 0.1 | 0 | +0.00 | - | 0 | +0.00 | - |
Melhor no treino: nenhum com ROI > 0.

## Recomendação
- `strategies.crypto.vol_scale_by_hours` = [[1, 0.8], [3, 1.0], [8, 1.0], [24, 1.0]]
