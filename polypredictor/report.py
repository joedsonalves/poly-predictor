"""Performance por estratégia e calibração: é daqui que sai a decisão de colocar dinheiro real ou não."""
from __future__ import annotations

from collections import defaultdict

from polypredictor.paper.ledger import LedgerState
from polypredictor.util import pct, table, usd

CRITERIA = {"min_closed": 30}


def performance_rows(state: LedgerState, marks: dict[str, tuple[float | None, float | None]]) -> list[dict]:
    """Uma linha por estratégia (o dashboard e o texto do cérebro usam a mesma conta)."""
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
        roi = d["pnl"] / d["invested"] if d["invested"] else None
        rows.append({
            "strategy": name,
            "closed": d["n"],
            "hit_rate": d["wins"] / d["n"] if d["n"] else None,
            "pnl": d["pnl"],
            "roi": roi,
            "brier_model": brier_m,
            "brier_market": brier_k,
            "clv": clv,
            "open": d["open"],
            "open_cost": d["open_cost"],
            "unrealized": d["unreal"],
            # Critério do Roadmap para sair do paper.
            "ready": bool(d["n"] >= CRITERIA["min_closed"] and (roi or 0) > 0 and clv is not None and clv > 0
                          and brier_m is not None and brier_k is not None and brier_m < brier_k),
        })
    return rows


def performance_view(state: LedgerState, marks: dict[str, tuple[float | None, float | None]]) -> str:
    rows = [
        [
            r["strategy"], r["closed"], pct(r["hit_rate"]) if r["hit_rate"] is not None else "-", usd(r["pnl"], sign=True),
            pct(r["roi"], sign=True) if r["roi"] is not None else "-",
            f"{r['brier_model']:.3f}" if r["brier_model"] is not None else "-",
            f"{r['brier_market']:.3f}" if r["brier_market"] is not None else "-",
            f"{r['clv'] * 100:+.1f}¢" if r["clv"] is not None else "-",
            r["open"], usd(r["open_cost"]), usd(r["unrealized"], sign=True), "SIM" if r["ready"] else "não",
        ]
        for r in performance_rows(state, marks)
    ]
    lines = ["# Performance por estratégia (PAPER)", ""]
    if rows:
        lines.append(table(rows, ["Estratégia", "Encerradas", "Acerto", "PnL", "ROI", "Brier modelo", "Brier mercado", "CLV médio", "Abertas", "Custo aberto", "Não realizado", "Pronta p/ real"]))
    else:
        lines.append("Ainda sem operações.")
    lines += [
        "",
        "- **Brier** (menor é melhor): compara minha probabilidade com o resultado. Se o Brier do modelo for menor que o do mercado (preço de entrada), eu tenho habilidade real.",
        "- **CLV médio**: quanto o preço andou a meu favor desde a entrada (saída/bid atual − entrada). CLV positivo e consistente é o melhor sinal precoce de edge.",
        f"- Critério para dinheiro real numa estratégia: ≥ {CRITERIA['min_closed']} operações encerradas, ROI > 0, Brier do modelo < Brier do mercado e CLV > 0.",
    ]
    return "\n".join(lines)
