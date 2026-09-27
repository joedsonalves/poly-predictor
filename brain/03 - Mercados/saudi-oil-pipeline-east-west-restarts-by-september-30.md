---
slug: saudi-oil-pipeline-east-west-restarts-by-september-30
mercado: "Saudi Oil Pipeline (East-West) restarts by September 30?"
evento: "Saudi Oil Pipeline (East-West) restarts by...?"
categoria: other
condition_id: 0x2a25f3fd54fd0b18fee936f7f6b701e119c86f08f6d2a621b995193851014fb3
link: https://polymarket.com/event/saudi-oil-pipeline-east-west-restarts-byptptpt/saudi-oil-pipeline-east-west-restarts-by-september-30
fim: 2026-10-01T03:59:00Z
criado: 2026-09-23T15:12:50Z
atualizado: 2026-09-27T22:38:00Z
preco_na_analise: 0.15
prob_estimada: 0.16
decisao: monitorar
revisar_apos: 2026-09-29T12:00:00Z
tags: [mercado, other]
---

# Saudi Oil Pipeline (East-West) restarts by September 30?

> [!info] Regras de resolução (copiadas do Polymarket)
> On September 11, 2026, Saudi Arabia's Ministry of Energy announced that the East-West oil pipeline has been shut down.
> This market will resolve to “Yes” if the government of Saudi Arabia announces that the East-West oil pipeline is operational or no longer shut down between market creation and the specified date, 11:59 PM ET. Otherwise, this market will resolve to “No”.
> A qualifying announcement must express that the pipeline is presently operating; operation at partial or reduced capacity qualifies.
> Announcements that attribute such a claim to third parties, state that the pipeline will or may operate in the future, describe work underway to restore operation, or frame resumption as expected, planned, or conditional, will not qualify.
> Once a qualifying announcement is made, this market will resolve to “Yes,” regardless of any subsequent contradictory statements, or alternative information from other sources.
> The resolution source for this market will be official information from the government of Saudi Arabia.

## O que eu sei (com fontes)
- Oleoduto fechado em 11/09 por precaução após ataques de drone (fonte Iraque), com danos em 3 estações de bombeamento.
- Em 22/09, múltiplas fontes (Bloomberg, US News, Hydrocarbon Processing, oilprice.com) relatam que a Arábia Saudita **reiniciou** o oleoduto e já corre a 40% da capacidade, com volta total prevista em 6-8 semanas. Mas essas reportagens citam "sources say" — não é um comunicado oficial do governo saudita ainda.
- Precedente de abril/2026: o Ministério da Energia saudita fez um comunicado oficial (spa.gov.sa) confirmando a recuperação total da capacidade após um ataque anterior — mostra que o ministério costuma anunciar oficialmente quando o oleoduto volta a operar.
- A regra aceita operação em capacidade parcial/reduzida como qualificante — barra baixa para o "Yes".

## Probabilidade
- Visão de fora (taxa-base): quando a mídia já relata reinício físico confirmado por múltiplas fontes independentes, o comunicado oficial do governo costuma vir em poucos dias (regime saudita historicamente confirma rápido para estabilizar mercado de petróleo).
- Visão de dentro (o que muda neste caso): reinício físico já em andamento (40% capacidade em 22/09), resta só o anúncio oficial formal — que a regra aceita mesmo em capacidade parcial. Restam 7.5 dias até o prazo (01/10).
- Por que o mercado pode estar certo: a regra exige especificamente fonte "oficial do governo saudita", e as reportagens atuais são atribuídas a fontes anônimas, não a um comunicado formal do Ministério — ainda existe risco de atraso burocrático ou de o governo preferir esperar capacidade maior antes de anunciar.
- Estimativa final: 78%

## Decisão
- Comprei Yes a 51¢ (edge líquido ~0.27, taxa 0 nesse mercado) — a barra da regra é baixa (capacidade parcial conta) e o oleoduto já está fisicamente operando segundo múltiplas fontes; o precedente de abril mostra que o Ministério da Energia costuma confirmar oficialmente com o oleoduto já restaurado. Usei 0.05 de edge mínimo pela ambiguidade de "fonte oficial" vs. reportagem por fontes anônimas.

## Histórico
- 23/09 12:12: nota criada com o preço em 51.0¢
- 23/09 12:20: comprei Yes a 51¢, prob estimada 78%, decisão registrada.
- 23/09 19:40: preço caiu para 47¢ sem notícia nova que quebre a tese (continua sem comunicado oficial do Ministério, mas o reinício físico segue confirmado por múltiplas fontes). Tentei reforçar a posição (`--auto`) e o robô recusou por falta de espaço de risco — mantive a posição como está.
- 24/09 23:20 (tick 255): preço caiu mais, para 34-37¢ ("caiu -12% em 24h" no briefing). Achei o comunicado
  spa.gov.sa/en/w2557744 ("Ministry of Energy: ... Have Recovered and Restored Operational Capacity") e tratei
  como a confirmação oficial que faltava. Reforcei a posição (mais 6.3 Yes a 37¢, prob 96%, edge +0.59).
- 25/09 12:31 (tick 314): **correção de erro** — confirmei que o comunicado spa.gov.sa/en/w2557744 é do ataque
  de **abril/2026** (mirror em globalsecurity.org datado "saudi-260412-spa02" = 12/04/2026), não do ataque atual
  (fechado em 11/09). Usei uma fonte errada para justificar o reforço de 24/09 — a prob 0.96 estava inflada por
  esse engano. Busquei de novo por um comunicado oficial específico de setembro (site:spa.gov.sa) e só achei
  condenações do ataque, nenhum anúncio de reinício. O reinício físico em 22/09 (40% de capacidade, volta total em
  6-8 semanas) só está confirmado por fontes anônimas ("sources say" — Bloomberg, Reuters via terceiros), o que a
  regra explicitamente não aceita. Revisei a prob para 60%: o reinício físico é real e a barra da regra é baixa
  (capacidade parcial qualifica), e o precedente de abril mostra que o Ministério tende a confirmar oficialmente
  quando o oleoduto volta — mas ainda não achei essa confirmação para o ciclo atual, e o atraso (13 dias sem
  anúncio, vs. ~2 dias em abril) é um sinal de que pode não vir tão rápido, ou que o governo quer esperar uma
  recuperação maior antes de anunciar. Com ask a 33¢ o edge (0.60-0.33=0.27) ainda é positivo, mas dada a incerteza
  e o erro que cometi na análise anterior, decidi **não comprar mais** neste tick e só monitorar — não vendo a
  posição existente porque a tese central (reinício físico real, precedente de anúncio oficial) não quebrou, só
  ficou menos sólida do que eu pensava.
- 25/09 17:11 (tick 360): preço caiu mais, para 22-24¢ (-12% em 24h, -28.5% em 7d). Busquei de novo por um
  comunicado oficial do Ministério da Energia específico do ciclo de setembro — só achei condenações do ataque
  (spa.gov.sa/en/N2674017 do dia 11/09 anunciando o fechamento) e o mesmo w2557744 que já tinha identificado como
  provavelmente do ataque de abril (não consegui confirmar a data exata desta vez, mas mantenho a suspeita, já que
  não achei nenhuma notícia internacional de setembro citando esse comunicado). Nenhuma notícia nova além das já
  registradas (reinício físico de 22/09 via fontes anônimas). Sem anúncio oficial novo, revisei a prob para 52%
  (o tempo passando sem confirmação pesa contra a tese, mas o reinício físico continua real e a barra da regra
  aceita capacidade parcial). Com ask a 24¢ o edge (0.52-0.24=0.28) ainda seria positivo para comprar mais, mas
  não tenho confiança suficiente na minha estimativa depois do erro anterior — só mantive a posição existente,
  sem reforçar. Revisar de novo até 27/09.
- 25/09 22:01 (tick 389): preço em 21-23¢. Confirmei via WebFetch que o comunicado spa.gov.sa/en/w2557744 é
  mesmo do ataque de fevereiro/abril de 2026 (Arab News datou o artigo em 12/04/2026, citando ataques "após 28 de
  fevereiro") — não é da rodada atual. Busquei de novo por confirmação oficial de setembro e continuo sem achar
  nenhuma do Ministério da Energia sobre o ciclo atual; só reportagens por fontes anônimas (Reuters/Bloomberg,
  22/09) que a regra explicitamente não aceita. Já se passaram 14 dias desde o fechamento (11/09) sem anúncio
  oficial, contra ~6-8 semanas de estimativa para retorno total dado pelas fontes — ou seja, mesmo capacidade
  parcial (que qualificaria) ainda não foi confirmada oficialmente. Revisei a prob para 45% (peso maior no atraso
  crescente sem confirmação). Ask a 23¢, edge (0.45-0.23=0.22) ainda positivo, mas mantenho a política de não
  reforçar dado o histórico de erro nesta análise — só monitorar. Não vendo porque a tese (reinício físico real,
  barra baixa da regra) não quebrou, só ficou mais incerta quanto ao prazo.
- 25/09 22:11 (tick 390): repeti a busca (WebSearch) e cheguei exatamente às mesmas fontes do tick anterior —
  restart de 22/09 só por "sources say" (Bloomberg, US News, etc.), nenhum comunicado oficial novo do Ministério
  da Energia para o ciclo de setembro. Sem informação nova, mantenho prob 45% e a posição como está.
- 26/09 06:11 (tick 420): nova rodada de busca (WebSearch), mesmas fontes de sempre (US News, Hydrocarbon
  Processing, The National, Bloomberg, Rigzone) — todas ainda atribuem o restart de 22/09 a "sources say", sem
  nenhum comunicado formal do Ministério da Energia. Já são 15 dias desde o fechamento sem confirmação oficial,
  contra 4.9 dias restantes até o prazo (01/10). Baixei a prob para 42% (o prazo apertando pesa mais que o
  reinício físico real). Ask a 24¢, edge (0.42-0.24=0.18) ainda tecnicamente positivo, mas mantenho a política de
  não reforçar — só monitorar, sem vender (tese não quebrou, só ficou mais improvável de confirmar a tempo).
- 26/09 08:15 (tick 450): o preço está em 24-25¢ (-11% em 24h). Nova busca trouxe as mesmas reportagens de 22/09
  (US News, The National, Egypt Oil & Gas, Pipeline Journal), todas com "sources say" e nenhum comunicado do
  Ministério da Energia. Faltam 4,7 dias até o prazo. Baixei a prob para 40%. Mantive a posição sem reforçar: a tese
  não quebrou, o reinício físico continua real e só falta o anúncio oficial.
- 26/09 13:11 (tick 480): preço em 20-21¢ (bid/ask), -11% em 24h. A busca trouxe as mesmas reportagens de 22/09
  (US News, The National, Pipeline Technology Journal, Egypt Oil & Gas), todas com "sources say"; o próprio resumo
  observa que nem a Aramco nem o Ministério da Energia fizeram comunicado direto. Faltam 4,5 dias. Baixei a prob
  para 33%: 15 dias de silêncio oficial com o oleoduto já bombeando sugerem que Riad prefere não anunciar. Mantive a
  posição sem reforçar. Com 33% contra um bid de 20¢, segurar vale mais que vender.
- 26/09 18:16 (tick 510): preço em 17-18¢ (máx. de 92,5¢ e -18% em 7d). Fiz três buscas (reinício, comunicado do
  Ministério/Aramco, exportações por Yanbu) e só achei as mesmas reportagens de 22/09 com "sources say" (US News,
  The National, Gulf News, Hydrocarbon Processing). As matérias registram que a Aramco "não respondeu ao pedido de
  comentário". Achei também relatos de fluxo parcial mais forte por volta de 26/09 (Dryad Global), ainda sem nenhum
  comunicado do governo. Faltam 4,3 dias. O caminho que sobra para o Yes é uma menção oficial até 30/09, por exemplo
  na nota do Conselho de Ministros de terça (29/09) na SPA ou numa fala do ministro de Energia. Baixei a prob para 25%.
  Mantive a posição sem reforçar: a tese não quebrou (o oleoduto está bombeando e a regra aceita capacidade parcial),
  só ficou menos provável de ser confirmada a tempo, e 25% contra um bid de 17¢ ainda favorece segurar.
- 27/09 19:30 (tick 660): preço em 15-17¢. Duas buscas (Ministério da Energia/oleoduto operacional; Yanbu/Aramco)
  trouxeram só o de sempre: o reinício de 22/09 via "sources say" (US News, Express Tribune, Maritime Executive,
  Bloomberg "in process of starting") e a fala do CEO da Aramco de que os fluxos voltariam "em dias", que é da
  empresa, não do governo, e fala do futuro. Nenhum comunicado do governo saudita dizendo que o oleoduto está
  operando. São 16 dias de silêncio oficial e faltam ~3,2 dias (prazo 30/09 às 23:59 ET). Sobra a nota do Conselho
  de Ministros de terça (29/09) na SPA ou uma fala do ministro. Baixei a prob para 16%. **Mantive**: a tese não
  quebrou (o oleoduto bombeia e capacidade parcial conta), só o prazo apertou; 16% contra bid de 15¢ é empate, e
  vender no bid só pagaria o spread.
- 27/09 19:38 (tick 661): voltou para a lista 10 min depois da revisão anterior. Uma busca nova só trouxe as mesmas
  reportagens de 22/09; o link da Argus "back to full capacity" que apareceu é de 12/04/2026 (ataque de abril), não
  serve. Sem comunicado do governo saudita. **Mantive** em 16%.
