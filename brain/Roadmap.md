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
> - **Polymarket**: a API de geobloqueio responde `blocked: true` para o Brasil e os termos proíbem contornar;
>   o robô não opera dinheiro real lá a partir daqui.
> - **Kalshi**: o Brasil não está na lista de jurisdições restritas do Member Agreement. Mas a Resolução CMN
>   5.298 (24/04/2026) proíbe no Brasil contratos de esporte, jogos online e eventos políticos, eleitorais,
>   sociais, culturais e de entretenimento, e o governo bloqueou o acesso ao Kalshi e ao Polymarket.
>   Contratos de referência econômica/financeira (cripto, juros, inflação, índices) ficam fora da proibição.
> - Por isso, dinheiro real (quando chegar a hora) só em categorias econômicas/financeiras, com a conta do
>   Joedson verificada no Kalshi, sem nenhum contorno de bloqueio no código. Conferir com contador/advogado antes.

## Fase 3 — Escalar
Se a fase 2 confirmar o resultado: plano maior do Claude, mais estratégias, mais capital.

## Próximas melhorias
- [x] Laboratório de edge (23/09): previsões sombra de todo mercado de clima e cripto a cada 3 h, Brier do
      modelo × mercado e trades simulados (`pp lab`, painel e dashboard).
- [ ] Clima v2: viés por modelo e por estação, previsão da NWS nos EUA e ajuste pelo erro observado no dia.
- [x] Dashboard (23/09): http://127.0.0.1:8787 — configurar tudo, inclusive o intervalo do tick.
