"""Gestão de risco: Kelly fracionado e limites de exposição por mercado, evento e total."""
from __future__ import annotations

from dataclasses import dataclass, field

from polypredictor import config
from polypredictor.paper.ledger import LedgerState


@dataclass
class Exposure:
    equity: float
    cash: float
    total: float
    by_market: dict[str, float] = field(default_factory=dict)
    by_event: dict[str, float] = field(default_factory=dict)


def exposure(state: LedgerState, marks: dict[str, float] | None = None) -> Exposure:
    """Patrimônio = caixa + posições marcadas no bid atual (ou no custo, se eu não tiver preço)."""
    marks = marks or {}
    by_market: dict[str, float] = {}
    by_event: dict[str, float] = {}
    value = 0.0
    for p in state.positions.values():
        by_market[p.market_id] = by_market.get(p.market_id, 0.0) + p.cost
        if p.event_id:
            by_event[p.event_id] = by_event.get(p.event_id, 0.0) + p.cost
        mark = marks.get(p.token_id)
        value += p.shares * mark if mark is not None else p.cost
    return Exposure(
        equity=state.cash + value,
        cash=state.cash,
        total=state.open_cost,
        by_market=by_market,
        by_event=by_event,
    )


def kelly_fraction(prob: float, price: float, fee_per_share: float = 0.0) -> float:
    """Kelly para um contrato que paga 1: f* = (p - c) / (1 - c), com c = preço + taxa por share."""
    c = price + fee_per_share
    if not 0 < c < 1 or prob <= c:
        return 0.0
    return (prob - c) / (1 - c)


def room(exp: Exposure, market_id: str, event_id: str = "") -> float:
    """Quanto ainda cabe neste mercado sem estourar nenhum limite (em US$)."""
    r = config.load().risk
    caps = [
        r.max_position_pct * exp.equity - exp.by_market.get(market_id, 0.0),
        r.max_total_exposure_pct * exp.equity - exp.total,
        exp.cash,
    ]
    if event_id:
        caps.append(r.max_event_pct * exp.equity - exp.by_event.get(event_id, 0.0))
    return max(0.0, min(caps))


def strategy_room(state: LedgerState, exp: Exposure, strategy: str) -> float | None:
    """Teto da estratégia (strategies.<nome>.max_position_usd e max_exposure_pct); None se ela não tiver teto.

    Em paper eu quero muitas apostas pequenas e espalhadas: é assim que a estatística por estratégia chega rápido
    e um modelo ruim não consome a banca inteira das outras.
    """
    sc = (config.load().get("strategies") or {}).get(strategy) or {}
    caps = []
    if sc.get("max_position_usd"):
        caps.append(float(sc["max_position_usd"]))
    if sc.get("max_exposure_pct"):
        used = sum(p.cost for p in state.positions.values() if p.strategy == strategy)
        caps.append(float(sc["max_exposure_pct"]) * exp.equity - used)
    return max(0.0, min(caps)) if caps else None


def size_usd(prob: float, price: float, fee_per_share: float, exp: Exposure, market_id: str, event_id: str = "") -> float:
    """Tamanho sugerido: Kelly fracionado sobre o patrimônio, limitado pelo espaço de risco."""
    r = config.load().risk
    f = r.kelly_fraction * kelly_fraction(prob, price, fee_per_share)
    usd = min(f * exp.equity, room(exp, market_id, event_id))
    return usd if usd >= r.min_order_usd else 0.0
