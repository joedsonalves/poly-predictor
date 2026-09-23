---
tags: [estrategia, quantitativa, avaliacao]
estrategia: weather
status: em avaliação (v2 no laboratório, sem execução automática)
---
# Clima (temperatura)

Voltar: [[00 - Home]]

## Hipótese
Mercados de máxima/mínima diária por cidade resolvem pela estação METAR do aeroporto. Combinando previsão
numérica, erro histórico da estação e o que já foi observado no dia, dá para estimar a distribuição do extremo.

## Como funciona (v2, 23/09/2026)
- Fontes: cada modelo da Open-Meteo (ECMWF, GFS, ICON, UKMO; o `best_match` só entra se não for cópia de outro)
  e, nos EUA, a previsão horária oficial da NWS.
- Correção por fonte: viés de cada modelo nesta estação (máxima/mínima do METAR − prevista, mediana de ~14 dias).
- Ajuste intradiário: o erro que o modelo comete agora no METAR persiste e decai nas horas seguintes (`nowcast_tau_h`).
- Combinação ponderada pelo inverso da variância do erro; a incerteza junta erro histórico, antecedência e a
  divergência entre as fontes; só encolhe nas últimas ~4 h antes do pico.
- Observação: o extremo já registrado hoje limita a máxima por baixo e a mínima por cima.

## Por que ainda está sem execução automática
A v1 ficou sistematicamente fria em 23/09 (NYC: modelo 64,4°F; NWS 67°F; mercado 66–67°F). Causa: média das
séries antes do viés (achata o pico) e o `best_match` duplicando o GFS. A v2 baixou o viés médio contra o mercado
para −1,7 pp por faixa, mas quem decide se ela tem edge é o laboratório.

## O que o laboratório mede
- `weather`: a combinação v2 (é a que gera sinais).
- `weather:nws` e `weather:modelos` (só EUA): as duas metades separadas, para descobrir quanto peso a NWS merece.
  O mercado de clima americano segue a NWS de perto; se `weather:nws` tiver Brier melhor que a combinação, subo o
  peso dela (`nws_sd_f` menor).
- Religo a execução automática quando a habilidade for > 0 e o ROI simulado > 0 com ≥ 300 previsões resolvidas.

## Resultados
_(atualizado na revisão diária)_
