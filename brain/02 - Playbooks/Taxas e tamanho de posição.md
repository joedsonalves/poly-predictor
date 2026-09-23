---
tags: [playbook]
---
# Taxas e tamanho de posição

Voltar: [[00 - Home]]

## Taxas (desde 2026)
- Taker paga `shares × rate × p × (1 − p)`; maker não paga. A taxa é máxima a 50¢ e some nas pontas.
- `rate` vem do `feeSchedule` de cada mercado (ex.: política 0,04, esportes 0,03–0,05, cripto 0,07, clima 0,05).
- Exemplo: 100 shares a 50¢ com rate 0,04 → US$ 1,00 de taxa (2% do valor). A 90¢ → US$ 0,36.

## Tamanho
- Kelly para contrato que paga 1: `f* = (p − c) / (1 − c)`, com `c = preço + taxa por share`.
- Uso uma fração do Kelly (`risk.kelly_fraction`, hoje 0,25) sobre o patrimônio.
- Limites: por mercado (`max_position_pct`), por evento (`max_event_pct`), exposição total
  (`max_total_exposure_pct`) e entradas por tick (`max_new_positions_per_tick`).
- Execução simulada anda pelo book real nível a nível; slippage máximo em `risk.max_slippage`.
