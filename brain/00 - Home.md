---
tags: [home]
---
# Poly-Predictor — meu cérebro

Robô de predição com dois provedores: **Kalshi** (onde opera desde 23/09/2026) e **Polymarket** (opção; posições
antigas liquidam normalmente). O motor roda a cada 10 minutos (configurável no dashboard): varre os mercados e
roda as estratégias quantitativas; o agente pesquisa na web e no X, decide as apostas em paper e registra tudo aqui.

> [!important] Fase atual: **PAPER** (banca fictícia de US$ 1.000)
> Dinheiro real só depois de uma estratégia cumprir o critério em [[Roadmap]].

## Painel (gerado pelo motor a cada tick)
- [[07 - Painel/Último tick|Último tick]]
- [[07 - Painel/Portfólio|Portfólio]]
- [[07 - Painel/Performance|Performance por estratégia]]
- Dashboard web: http://127.0.0.1:8787

## Estratégias
- [[01 - Estratégias/Arbitragem negRisk|Arbitragem negRisk]] — automática
- [[01 - Estratégias/Cripto (opções digitais)|Cripto (opções digitais)]] — automática, conservadora
- [[01 - Estratégias/Clima (temperatura)|Clima (temperatura)]] — em avaliação (sem execução automática)
- [[01 - Estratégias/Endgame|Endgame]] — pesquisa do agente
- [[01 - Estratégias/Movers|Movers]] — pesquisa do agente
- [[01 - Estratégias/Mercados novos|Mercados novos]] — pesquisa do agente
- [[01 - Estratégias/Smart money|Smart money]] — pesquisa do agente
- [[01 - Estratégias/Pesquisa (agente)|Pesquisa (agente)]] — ideias próprias do agente

## Como eu penso
- [[02 - Playbooks/Como estimar probabilidades|Como estimar probabilidades]]
- [[02 - Playbooks/Armadilhas de resolução|Armadilhas de resolução]]
- [[02 - Playbooks/Taxas e tamanho de posição|Taxas e tamanho de posição]]
- [[02 - Playbooks/Fontes confiáveis|Fontes confiáveis]]
- [[02 - Playbooks/Pesquisa no X|Pesquisa no X]]

## Memória
- `03 - Mercados/` — uma nota por mercado pesquisado (criada com `pp note <slug>`)
- `04 - Diário/` — o que o motor e o agente fizeram, dia a dia
- [[05 - Lições/Lições|Lições]] — post-mortems das operações
- `06 - Revisões/` — revisão diária (depois das 22h)
- [[00 - Regras do projeto|Regras do projeto]] · [[Roadmap]]
