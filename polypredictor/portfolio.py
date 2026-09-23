"""Visão do portfólio de paper trading: posições marcadas a mercado e resumo do patrimônio."""
from __future__ import annotations

from dataclasses import dataclass

from polypredictor.apis import clob, gamma
from polypredictor.models import Market
from polypredictor.paper.ledger import LedgerState
from polypredictor.util import cents, hours_until, parse_ts, pct, table, usd


def resolve_market(ref: str) -> Market:
    """Busco o mercado fresco na Gamma (estado de aceitar ordens, taxa e regras atualizados)."""
    raw = gamma.get_market(ref)
    if not raw:
        raise ValueError(f"mercado '{ref}' não encontrado (use pp search)")
    return Market.from_gamma(raw)


def position_marks(state: LedgerState) -> dict[str, tuple[float | None, float | None]]:
    tokens = list(state.positions)
    return clob.top_of_book(tokens) if tokens else {}


@dataclass
class Summary:
    equity: float
    cash: float
    positions_value: float
    unrealized: float
    realized: float
    deposits: float
    fees: float

    @property
    def roi(self) -> float:
        return (self.equity - self.deposits) / self.deposits if self.deposits else 0.0


def summarize(state: LedgerState, marks: dict[str, tuple[float | None, float | None]]) -> Summary:
    value = 0.0
    for p in state.positions.values():
        bid = (marks.get(p.token_id) or (None, None))[0]
        value += p.shares * bid if bid is not None else p.cost
    return Summary(
        equity=state.cash + value,
        cash=state.cash,
        positions_value=value,
        unrealized=value - state.open_cost,
        realized=state.realized,
        deposits=state.deposits,
        fees=state.fees,
    )


def bid_marks(marks: dict[str, tuple[float | None, float | None]]) -> dict[str, float]:
    return {t: b for t, (b, _a) in marks.items() if b is not None}


def portfolio_view(state: LedgerState, marks: dict[str, tuple[float | None, float | None]]) -> str:
    s = summarize(state, marks)
    lines = [
        "# Portfólio (PAPER)",
        f"Patrimônio {usd(s.equity)} ({pct(s.roi, sign=True)}) | caixa {usd(s.cash)} | posições {usd(s.positions_value)} | "
        f"PnL realizado {usd(s.realized, sign=True)} | não realizado {usd(s.unrealized, sign=True)} | taxas pagas {usd(s.fees)}",
    ]
    if not state.positions:
        lines.append("\nSem posições abertas.")
    else:
        rows = []
        for p in sorted(state.positions.values(), key=lambda x: x.end_date or ""):
            bid, ask = marks.get(p.token_id) or (None, None)
            val = p.shares * bid if bid is not None else None
            pnl = (val - p.cost) if val is not None else None
            h = hours_until(parse_ts(p.end_date))
            rows.append([
                p.question[:70], p.outcome, f"{p.shares:g}", cents(p.avg_cost), f"{cents(bid)}/{cents(ask)}",
                usd(pnl, sign=True) if pnl is not None else "-",
                f"{p.model_prob:.2f}" if p.model_prob is not None else "-", p.strategy,
                f"{h / 24:.1f}d" if h is not None else "-", p.slug,
            ])
        lines.append("")
        lines.append(table(rows, ["Mercado", "Lado", "Shares", "Custo médio", "Bid/Ask", "PnL", "Prob", "Estratégia", "Fim", "slug"]))
    if state.closed:
        lines.append("\n## Últimas operações encerradas")
        rows = [
            [t.closed_at[:16].replace("T", " "), t.question[:60], t.outcome, t.how, usd(t.pnl, sign=True), pct(t.roi, sign=True), t.strategy]
            for t in state.closed[-10:][::-1]
        ]
        lines.append(table(rows, ["Quando (UTC)", "Mercado", "Lado", "Como", "PnL", "ROI", "Estratégia"]))
    return "\n".join(lines)
