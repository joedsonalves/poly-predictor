---
slug: KXAAAGASDFL-26SEP27-4.3750
mercado: "Will average **gas prices** be above $4.3750? — Above 4.3750"
evento: "Will average **gas prices** be above $4.3750?"
categoria: economics
condition_id: KXAAAGASDFL-26SEP27-4.3750
link: https://kalshi.com/markets/kxaaagasdfl
fim: 2026-09-27T03:59:00Z
criado: 2026-09-26T21:13:52Z
atualizado: 2026-09-27T02:19:00Z
preco_na_analise: 0.88
prob_estimada: 0.70
decisao: passar
revisar_apos: 2026-09-27T12:00:00Z
tags: [mercado, economics]
---

# Will average **gas prices** be above $4.3750? — Above 4.3750

> [!info] Regras de resolução (copiadas do Polymarket)
> If average regular gas prices for Florida are strictly greater than $4.3750 on Sep 27, 2026 according to AAA, then the market resolves to Yes.

## O que eu sei (com fontes)
- AAA Florida ([gasprices.aaa.com/?state=FL](https://gasprices.aaa.com/?state=FL), "as of 9/26/26"): hoje $4.3963, ontem $4.4229, semana passada $4.3171, mês passado $3.9245.
- A Flórida virou: caiu 2,66¢ em um dia depois de subir ~10¢ na semana, e está só 2,13¢ acima do strike. Se repetir a queda de hoje, 27/09 fecha em ~$4.3697, abaixo do strike.
- Book muito aberto: Yes 21¢/90¢, No 10¢/79¢.

## Probabilidade
- Visão de fora (taxa-base): depois do pico, a Flórida costuma cair 1-3¢/dia, com quedas autocorrelacionadas.
- Visão de dentro (o que muda neste caso): a queda acompanha o atacado mais barato desde o reinício do oleoduto saudita (22/09). Precisa cair mais de 2,13¢ amanhã para dar No; é quase cara ou coroa.
- Por que o mercado pode estar certo: não há consenso real, só spread largo num mercado criado há 11 h.
- Estimativa final: 45% de Yes.

## Decisão
- Passei. O Yes a 90¢ (sinal `endgame`) pagaria 90¢ por ~45%, e o No a 79¢ pagaria 79¢ por ~55%. Nenhum lado tem edge.

## Histórico
- 26/09 18:13: nota criada com o preço em 90.0¢
- 26/09 18:15 (tick 510): pesquisei a AAA e passei. O sinal endgame não vale aqui: a Flórida está a 2¢ do strike e caindo.
- 26/09 22:08 (tick 533): a AAA ainda mostra $4.3963 (as of 9/26), mas o book fechou em Yes 92¢/95¢ e No 5¢/8¢
  (antes era 21¢/90¢). Alguém entrou pesado no Yes, provavelmente com o GasBuddy ao vivo (a mim ele devolve 403).
  Movimento sem explicação que eu consiga checar: subi minha estimativa para ~70% Yes, e o No a 8¢ só teria edge
  se o mercado estivesse errado, o que não consigo provar. Passei de novo. Vou conferir o resultado em 27/09 para
  saber se a tendência da AAA ou o book acerta nesses mercados estaduais.
- 26/09 23:19 (tick 540): voltou como `endgame` (No a 88¢). A AAA segue em $4.3963 (as of 9/26). O book abriu de
  novo (Yes 12¢/90¢, No 10¢/88¢): os compradores de Yes a 92¢ saíram, mas o último negócio foi Yes a 90¢
  ([API do Kalshi](https://api.elections.kalshi.com/trade-api/v2/markets/KXAAAGASDFL-26SEP27-4.3750)). O "No a
  88¢" do sinal é só o outro lado de um bid de Yes a 12¢, não consenso. Mantive ~70% de Yes: o No a 88¢ precisaria
  de ≥91,8% de No e o Yes a 90¢ de ≥93,7% de Yes. Passei.
