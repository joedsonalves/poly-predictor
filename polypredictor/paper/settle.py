"""Liquidação: quando um mercado onde tenho posição resolve, eu registro o pagamento final."""
from __future__ import annotations

from polypredictor.apis import gamma
from polypredictor.models import Market
from polypredictor.paper.ledger import Ledger


def _final(prices: list[float]) -> bool:
    # Só considero resolvido quando os preços finais são 0, 0,5 ou 1 (resolução 50/50 existe).
    return bool(prices) and all(abs(p * 2 - round(p * 2)) < 1e-6 for p in prices)


def settle_resolved(ledger: Ledger) -> list[str]:
    state = ledger.state()
    if not state.positions:
        return []
    cids = sorted({p.condition_id for p in state.positions.values() if p.condition_id})
    resolved = {}
    for raw in gamma.get_markets(condition_ids=cids, closed=True):
        m = Market.from_gamma(raw)
        if m.closed and _final(m.outcome_prices):
            resolved[m.condition_id] = m
    out = []
    for pos in list(state.positions.values()):
        m = resolved.get(pos.condition_id)
        if not m or pos.token_id not in m.token_ids:
            continue
        payout = m.outcome_prices[m.token_ids.index(pos.token_id)]
        ledger.append({"type": "settle", "token_id": pos.token_id, "slug": pos.slug, "payout": payout, "shares": pos.shares})
        pnl = pos.shares * payout - pos.cost + pos.realized
        verdict = "GANHEI" if payout >= 0.99 else ("PERDI" if payout <= 0.01 else "EMPATE 50/50")
        out.append(f"{verdict}: {pos.outcome} em '{pos.question}' pagou {payout:g}/share → PnL {pnl:+.2f} ({pos.strategy})")
    return out
