"""Performance por estratégia e calibração: é daqui que sai a decisão de colocar dinheiro real ou não."""
from __future__ import annotations

from collections import defaultdict

from polypredictor.paper.ledger import LedgerState
from polypredictor.util import pct, table, usd


def performance_view(state: LedgerState, marks: dict[str, tuple[float | None, float | None]]) -> str:
    by = defaultdict(lambda: {"n": 0, "wins": 0, "pnl": 0.0, "invested": 0.0, "bm": [], "bk": [], "open": 0, "open_cost": 0.0, "unreal": 0.0, "clv": []})
    for t in state.closed:
        d = by[t.strategy or "?"]
        d["n"] += 1
        d["wins"] += t.pnl > 0
        d["pnl"] += t.pnl
        d["invested"] += t.invested
        if t.how == "settle" and t.exit_price in (0.0, 1.0):
            y = t.exit_price
            if t.model_prob is not None:
                d["bm"].append((t.model_prob - y) ** 2)
            if t.entry_price is not None:
                d["bk"].append((t.entry_price - y) ** 2)
        if t.entry_price is not None:
            d["clv"].append(t.exit_price - t.entry_price)
    for p in state.positions.values():
        d = by[p.strategy or "?"]
        d["open"] += 1
        d["open_cost"] += p.cost
        bid = (marks.get(p.token_id) or (None, None))[0]
        if bid is not None:
            d["unreal"] += p.shares * bid - p.cost
            if p.entry_price is not None:
                d["clv"].append(bid - p.entry_price)

    rows = []
    for name, d in sorted(by.items(), key=lambda kv: -kv[1]["pnl"]):
        brier_m = sum(d["bm"]) / len(d["bm"]) if d["bm"] else None
        brier_k = sum(d["bk"]) / len(d["bk"]) if d["bk"] else None
        clv = sum(d["clv"]) / len(d["clv"]) if d["clv"] else None
        rows.append([
            name, d["n"], pct(d["wins"] / d["n"]) if d["n"] else "-", usd(d["pnl"], sign=True),
            pct(d["pnl"] / d["invested"], sign=True) if d["invested"] else "-",
            f"{brier_m:.3f}" if brier_m is not None else "-", f"{brier_k:.3f}" if brier_k is not None else "-",
            f"{clv * 100:+.1f}¢" if clv is not None else "-",
            d["open"], usd(d["open_cost"]), usd(d["unreal"], sign=True),
        ])
    lines = ["# Performance por estratégia (PAPER)", ""]
    if rows:
        lines.append(table(rows, ["Estratégia", "Encerradas", "Acerto", "PnL", "ROI", "Brier modelo", "Brier mercado", "CLV médio", "Abertas", "Custo aberto", "Não realizado"]))
    else:
        lines.append("Ainda sem operações.")
    lines += [
        "",
        "- **Brier** (menor é melhor): compara minha probabilidade com o resultado. Se o Brier do modelo for menor que o do mercado (preço de entrada), eu tenho habilidade real.",
        "- **CLV médio**: quanto o preço andou a meu favor desde a entrada (saída/bid atual − entrada). CLV positivo e consistente é o melhor sinal precoce de edge.",
        "- Critério para dinheiro real numa estratégia: ≥ 30 operações encerradas, ROI > 0, Brier do modelo < Brier do mercado e CLV > 0.",
    ]
    return "\n".join(lines)
