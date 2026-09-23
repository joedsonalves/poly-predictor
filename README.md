# Poly-Predictor

Meu robô de predição para o Polymarket: varre os mercados, pesquisa na internet e no X, estima probabilidades e opera em modo paper até provar que tem edge.

## Como funciona

```
Agendador do Windows (a cada minuto)
  └─ pp tick --heartbeat ── venceu o intervalo? (schedule.tick_minutes)
       ├─ git pull da main (o tick sempre roda com o código mergeado)
       ├─ motor: catálogo → liquidação → estratégias → saídas → entradas automáticas → briefing
       ├─ agente Claude (claude -p) quando a cadência deixa: pesquisa na web/X, decide em paper, escreve no cérebro
       └─ ship: o que mudou (ledger, notas, diário) vira commit → PR → merge
```

- **Estratégias**: arbitragem negRisk e cripto (automáticas), clima (em avaliação), endgame, movers, mercados novos e smart money (fila de pesquisa do agente).
- **Execução paper** contra o book real, nível a nível, com a taxa de taker de cada mercado.
- **Cérebro Obsidian** em `brain/`: notas por mercado, diário, lições, revisões e playbooks.
- **Dashboard** em http://127.0.0.1:8787: patrimônio, posições, estratégias, agente, briefing, cérebro, logs e toda a configuração (inclusive o intervalo do tick).

## Instalação (clone do robô)

```
git clone https://github.com/joedsonalves/poly-predictor.git bot
cd bot
uv venv .venv --python 3.11 && uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
echo robô > runtime.local
.venv\Scripts\pp doctor
.venv\Scripts\pp schedule install
.venv\Scripts\pp schedule install --dashboard
```

Critério para uma estratégia sair do paper: ≥ 30 operações encerradas, ROI > 0, Brier do modelo < Brier do mercado e CLV > 0 (ver `pp report`).
