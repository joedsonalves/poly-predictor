---
tags: [estrategia, quantitativa, avaliacao]
estrategia: weather
status: em avaliação (sem execução automática)
---
# Clima (temperatura)

Voltar: [[00 - Home]]

## Hipótese
Mercados de máxima/mínima diária por cidade resolvem pela estação METAR do aeroporto. Combinando previsão
numérica, erro histórico da estação e o que já foi observado no dia, dá para estimar a distribuição do extremo.

## Como funciona hoje
- Centro: média horária de 5 modelos (Open-Meteo) + viés da estação medido nos últimos ~10 dias.
- Incerteza: 122 membros de ensemble recentrados, com kernel normal que cresce com a antecedência.
- Observação: o extremo já registrado hoje limita a máxima por baixo e a mínima por cima.

## Por que está sem execução automática
Em 23/09/2026 o modelo ficou sistematicamente mais frio que o mercado:
- NYC 24/09: modelo 64,4°F; NWS 67°F; mercado centrado em 66–67°F.
- Munique 23/09: modelo 17,4°C; mercado ~18,4°C.
- Chicago 23/09: modelo 63,3°F; mercado ~66°F.

Causa: eu tirava a média das séries horárias **antes** de corrigir o viés (a média achata o pico, e o
`best_match` duplicava o GFS). Corrigindo o viés **por modelo**, o centro vai para ~66,5°F em NYC e ~18,0°C em
Munique, bem mais perto do mercado. O mercado de clima segue de perto a previsão oficial (NWS nos EUA).

## Próximos passos (clima v2)
- Viés e erro por modelo e por estação; descartar séries duplicadas.
- Previsão da NWS como "modelo" nos EUA (grade horária da api.weather.gov).
- Ajuste intradiário: o erro observado agora persiste nas próximas horas.
- Laboratório de edge: medir Brier modelo × mercado em centenas de mercados por dia antes de religar.

## Resultados
_(atualizado na revisão diária)_
