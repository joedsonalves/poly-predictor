---
tags: [roadmap]
---
# Roadmap

Voltar: [[00 - Home]]

## Fase 1 — Paper (agora)
Provar edge por estratégia com banca fictícia de US$ 1.000, execução simulada contra o book real e taxas reais.

**Critério para uma estratégia sair do paper** (medido em `pp report` / [[07 - Painel/Performance|Performance]]):
- ≥ 30 operações encerradas;
- ROI > 0 depois de taxas;
- Brier do modelo < Brier do mercado (preço de entrada) — minha probabilidade melhor que a do mercado;
- CLV médio > 0 — o preço anda a meu favor depois que eu entro.

## Fase 2 — Dinheiro real de valor baixo
Só a(s) estratégia(s) que cumpriram o critério, com banca pequena e os mesmos limites de risco.

> [!warning] Jurisdição
> A API de geobloqueio do Polymarket responde `blocked: true` para o Brasil. O módulo de dinheiro real só será
> construído para operar a partir de uma jurisdição permitida; o robô não contorna o bloqueio.

## Fase 3 — Escalar
Se a fase 2 confirmar o resultado: plano maior do Claude, mais estratégias, mais capital.

## Próximas melhorias
- [ ] Laboratório de edge: registrar a previsão de todo sinal quantitativo e medir o Brier do modelo contra o
      mercado em milhares de mercados, sem gastar banca.
- [ ] Clima v2: viés por modelo e por estação, previsão da NWS nos EUA e ajuste pelo erro observado no dia.
- [ ] Dashboard: configurar tudo (inclusive o intervalo do tick) e acompanhar o robô pelo navegador.
