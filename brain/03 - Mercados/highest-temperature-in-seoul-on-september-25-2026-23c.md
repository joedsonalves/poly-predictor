---
slug: highest-temperature-in-seoul-on-september-25-2026-23c
mercado: "Will the highest temperature in Seoul (Incheon) be 23°C on September 25?"
evento: "Highest temperature in Seoul (Incheon) on September 25?"
categoria: sports
condition_id: 0xe20c23b347c9915bc7ad0a26f63e29a4eb1ba73dad59a14d2052c70cdeddeefd
link: https://polymarket.com/event/highest-temperature-in-seoul-on-september-25-2026/highest-temperature-in-seoul-on-september-25-2026-23c
fim: 2026-09-25T12:00:00Z
criado: 2026-09-23T11:22:58Z
atualizado: 2026-09-23T11:22:58Z
preco_na_analise: 0.33
prob_estimada: 0.036
decisao: monitorar
revisar_apos: 2026-09-24T12:00:00Z
tags: [mercado, sports]
---

# Will the highest temperature in Seoul (Incheon) be 23°C on September 25?

> [!info] Regras de resolução (copiadas do Polymarket)
> This market will resolve to the temperature range that contains the highest temperature recorded by NOAA at the Incheon Intl Airport Station in degrees Celsius on 25 Sep '26.
> The resolution source for this market will be information from NOAA, specifically the highest reading under the "Temp" column for all times on this day, available here: https://www.weather.gov/wrh/timeseries?site=rksi
> If NOAA data for the observation date is unavailable by 11:59 PM ET on the day following the observation date, the Weather Underground Daily Observations table will be used as the resolution source.
> In the event that there is no data for the observation date by 11:59 PM ET on the day following the observation date, this market will resolve to the lowest bracket.
> To toggle between Fahrenheit and Celsius, click the "Switch to Metric Units" button until the relevant table displays °C.
> This market will resolve once the first data point for the following date has been published on the resolution source, or by 11:59 PM ET on the day following the observation date, whichever comes first.
> The resolution source for this market measures temperatures to whole degrees Celsius (eg, 9°C). Thus, this is the level of precision that will be used when resolving the market.
> Revisions to temperatures recorded within this market's timeframe will be considered until the first datapoint for the following date has been published, after which any alterations will not be considered.

## O que eu sei (com fontes)
- O modelo do robô usa 5 fontes + 122 membros de ensemble, centro em 25,9°C, sd 1,3 — dá 3,6% para a máxima cair exatamente em 23°C (bracket comprado é o "não-23°C", ou seja, No).
- Busquei previsão externa para Incheon 25/09: um agregador genérico (weather25/timeanddate, não citam fonte primária) mostrou 73°F ≈ 22,8°C, mais perto do bracket 23°C do que o centro do modelo. Não é fonte oficial (a regra manda usar NOAA/weather.gov timeseries em rksi), então não pesa tanto quanto o ensemble de 5 fontes do robô.
- O bid de No caiu de 85¢ para 67¢ nas últimas horas (ask ainda em 84¢) — parece mais espalhamento de book/baixa liquidez do que mudança de tese: o próprio motor ainda mostrou este tick um sinal ativo de No com edge +0,117 no mesmo preço de 84¢.

## Probabilidade
- Visão de fora (taxa-base): brackets de 1°C em cidades com variabilidade de ~1,3°C de sd costumam ter uma chance baixa (~5-10%) de acertar o bracket exato quando o centro do modelo está a mais de 2 sd de distância.
- Visão de dentro (o que muda neste caso): centro do modelo (25,9°C) está a ~2,2 sd do bracket 23°C — favorece fortemente não-23°C. Um agregador solto sugeriu algo mais frio, mas sem fonte primária, então não troco a estimativa do ensemble por ele.
- Estimativa final: mantenho ~3,6% (modelo) para Yes=23°C, ou seja ~96,4% para o No que já tenho.

## Decisão
- Mantive a posição em No. A queda no bid parece ruído de liquidez, não quebra de tese — o próprio motor ainda enxerga edge positivo em No neste preço neste tick. Vou reavaliar se o forecast oficial (NOAA/weather.gov) mudar de verdade ou se o book continuar caindo.

## Histórico
- 23/09 08:22: nota criada com o preço em 33.0¢
- 23/09 08:26: revisei a posição que caiu de bid 85¢ para 67¢; decidi manter (tese de modelo não quebrou, busca externa não é fonte oficial)
