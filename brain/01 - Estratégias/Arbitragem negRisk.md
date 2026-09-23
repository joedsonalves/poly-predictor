---
tags: [estrategia, automatica]
estrategia: arb
status: automática (cesta de NÃO) · manual (cesta de SIM)
---
# Arbitragem negRisk

Voltar: [[00 - Home]]

## Hipótese
Em eventos com outcomes mutuamente exclusivos (negRisk), os preços às vezes somam errado por alguns instantes.
Quando a soma permite montar uma cesta que paga mais do que custa **depois das taxas**, o lucro é garantido.

## Como funciona
- **Cesta de NÃO**: comprar NÃO em um subconjunto S custa Σ(1 − bid_i) e paga pelo menos |S| − 1 (só um vence).
  Vale mesmo se a lista de outcomes não for exaustiva, então o motor executa sozinho.
- **Cesta de SIM**: comprar SIM em todos custa Σ ask_i e paga 1 se exatamente um vencer. Só é arbitragem se os
  outcomes forem exaustivos (sem "Other", sem chance de nenhum vencer) → vai para conferência do agente.
- Tudo é conferido no book real (profundidade de cada perna) antes de virar sinal.

## Parâmetros (`[strategies.arb]`)
`min_profit_pct` (lucro líquido mínimo), `max_usd` (tamanho máximo da cesta), `min_event_liquidity`.

## Riscos
- Execução parcial: se uma perna falha, a cesta fica incompleta (o motor alerta).
- Em eventos aumentáveis podem surgir outcomes novos depois da compra.

## Resultados
_(atualizado na revisão diária)_
