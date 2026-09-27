---
slug: KXSOFRD-26SEP28-T3.88
mercado: "Will the Secured Overnight Financing Rate (SOFR) for September 25, 2026 be at least 3.88%? — 3.88% or Above"
evento: "Will the Secured Overnight Financing Rate (SOFR) for September 25, 2026 be at least 3.88%?"
categoria: economics
condition_id: KXSOFRD-26SEP28-T3.88
link: https://kalshi.com/markets/kxsofrd
fim: 2026-09-28T11:59:00Z
criado: 2026-09-27T02:14:05Z
atualizado: 2026-09-27T17:30:00Z
preco_na_analise: 0.94
prob_estimada: 0.90
decisao: passar
revisar_apos: 2026-09-28T13:00:00Z
tags: [mercado, economics]
---

# Will the Secured Overnight Financing Rate (SOFR) for September 25, 2026 be at least 3.88%? — 3.88% or Above

> [!info] Regras de resolução (copiadas do Polymarket)
> If the Secured Overnight Financing Rate (SOFR) for September 25, 2026 is at least 3.88%, then the market resolves to Yes.
> The Underlying is the initially reported SOFR for September 25, 2026 in the table named “Secured Overnight Financing Rate Data” in the column labeled “Rate (%)”. Later revisions will not be accounted for in determining the Expiration Value.

## O que eu sei (com fontes)
- Série do NY Fed ([API da SOFR](https://markets.newyorkfed.org/api/rates/secured/sofr/last/15.json)): 3,62-3,66% até 16/09; salto para 3,85% em 17/09 (alta de juros de 25 bp na reunião de 15-16/09); depois 3,85 (18/09), 3,85 (21/09), 3,87 (22/09), 3,87 (23/09) e **3,88 (24/09)**, com percentil 25 em 3,86 e 75 em 3,92.
- A SOFR de sexta 25/09 só sai na segunda 28/09 às 8h ET; o mercado fecha às 7h59 ET, então ninguém tem o número oficial ainda. "Initially reported": revisão posterior não conta.
- A favor do Yes: a taxa vem subindo para o fim do trimestre (30/09, quarta), quando os dealers encolhem balanço; e no dia 25 o caixa das GSEs (Fannie/Freddie) sai do repo para pagar os detentores de MBS, o que costuma apertar a taxa.
- A favor do No: sexta não tem liquidação de T-bills (a quinta 24/09 teve), e a SOFR ficou em 3,87 dois dias seguidos antes de encostar em 3,88; basta voltar 1 bp.
- Book: Yes 91¢/93¢, No 7¢/9¢.

## Probabilidade
- Visão de fora (taxa-base): a variação diária da SOFR fora de datas especiais é 0 ou ±1 bp; na última semana antes do fim do trimestre a deriva é para cima.
- Visão de dentro (o que muda neste caso): patamar de 3,88 recém-atingido, pressão de fim de trimestre e saída do caixa das GSEs no dia 25 somam a favor de ficar ≥ 3,88. O risco é um recuo de 1 bp numa sexta sem liquidação.
- Por que o mercado pode estar certo: quem opera repo vê a taxa do GC tri-party e do índice GCF da DTCC do próprio dia 25; o preço de 92¢ pode já refletir isso, e eu não consegui esses dados.
- Estimativa final: 88% de Yes.

## Decisão
- Passei. O Yes a 93¢ precisaria de ≥96,5% para fechar 3¢ de edge líquido de taxa; o No a 9¢ precisaria de ≥12,6% e eu estimo 12%. Preço justo.

## Histórico
- 26/09 23:14: nota criada com o preço em 93.0¢
- 26/09 23:18 (tick 540): li a série do NY Fed e passei (prob 88% de Yes contra 93¢).
- 27/09 14:30 (tick 630): o Yes subiu para 94¢ (No 6¢/7¢) sem dado oficial novo (a SOFR de 25/09 só sai segunda às 8h ET). Com o No a 7¢ + taxa (~7,5¢), 12% daria 4,5¢ de edge, mas a alta do Yes sugere que quem vê o repo do dia 25 (índice GCF da DTCC) está vendo taxa firme; ajusto para ~90% de Yes e passo de novo.
