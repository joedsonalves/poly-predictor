"""Arbitragem em eventos negRisk (outcomes mutuamente exclusivos).

- Cesta de NÃO: comprar NÃO num subconjunto S de outcomes custa Σ(1 - bid_i) e paga pelo menos |S| - 1
  (só um outcome vence). Lucro garantido quando Σ bid_i - 1 - taxas > 0. Vale mesmo que a lista não seja
  exaustiva, então pode rodar sozinha.
- Cesta de SIM: comprar SIM em todos custa Σ ask_i e paga 1 se exatamente um vencer. Só é arbitragem se os
  outcomes forem exaustivos, então vai para verificação do agente.
"""
from __future__ import annotations

from collections import defaultdict

from polypredictor.apis import clob, gamma
from polypredictor.fees import fee_per_share
from polypredictor.models import Market
from polypredictor.paper.broker import simulate_buy
from polypredictor.strategies.base import Context, Result, Signal


class ArbStrategy:
    name = "arb"
    providers = ("polymarket",)

    def run(self, ctx: Context) -> Result:
        s = ctx.scfg("arb")
        res = Result(self.name)
        groups: dict[str, list[Market]] = defaultdict(list)
        for m in ctx.catalog.open_markets("neg_risk=1 AND accepting_orders=1"):
            if m.end_date is None or m.end_date > ctx.now:
                groups[m.neg_risk_market_id or m.event_id].append(m)
        min_vol = float(s.get("min_event_volume_24h", 500.0))
        groups = {
            k: v for k, v in groups.items()
            if len(v) >= 2 and sum(x.liquidity for x in v) >= s.min_event_liquidity and sum(x.volume24h for x in v) >= min_vol
        }
        universe = [m for v in groups.values() for m in v]
        res.stats.update(eventos=len(groups), mercados=len(universe))
        ctx.catalog.refresh_prices(universe)

        for ms in groups.values():
            sig = self._no_basket(ms, s) or self._yes_basket(ms, s)
            if sig:
                res.signals.append(sig)
        res.signals.sort(key=lambda x: -x.score)
        return res

    def _no_basket(self, ms: list[Market], s) -> Signal | None:
        legs = []
        margin = -1.0
        for m in ms:
            b = m.best_bid or 0.0
            fee = fee_per_share(1 - b, m.fee_rate, m.fee_exponent) if b else 0.0
            if b > fee:  # a perna só entra se melhora a margem
                legs.append(m)
                margin += b - fee
        if len(legs) < 2 or margin <= 0:
            return None
        cost = sum(1 - (m.best_bid or 0) for m in legs)
        if margin / cost < s.min_profit_pct:
            return None
        return self._verify(legs, "No", len(legs) - 1, s, "cesta de NÃO")

    def _yes_basket(self, ms: list[Market], s) -> Signal | None:
        if any(m.neg_risk_augmented for m in ms) or any(m.best_ask is None for m in ms):
            return None
        cost = sum(m.best_ask + fee_per_share(m.best_ask, m.fee_rate, m.fee_exponent) for m in ms)
        # Soma muito abaixo de 1 quase sempre é outcome faltando no catálogo (filtro de liquidez), não arbitragem.
        if cost < 0.85 or (1 - cost) / cost < s.min_profit_pct:
            return None
        event = gamma.get_event(ms[0].event_slug) if ms[0].event_slug else None
        listed = [x for x in (event or {}).get("markets") or [] if not x.get("closed")]
        if not event or len(listed) != len(ms):
            return None
        sig = self._verify(ms, "Yes", 1, s, "cesta de SIM")
        if sig:
            sig.auto = False  # preciso confirmar que a lista de outcomes é exaustiva (existe 'Other'?)
            sig.reason += " — CONFIRMAR que os outcomes são exaustivos antes de executar"
        return sig

    def _verify(self, legs: list[Market], outcome: str, payout: float, s, label: str) -> Signal | None:
        """Confiro no book real quantas cestas cabem mantendo o lucro mínimo."""
        tokens = [m.token_for(outcome) for m in legs]
        books = clob.books(tokens)
        if any(t not in books or not books[t].asks for t in tokens):
            return None
        best_cost = sum(books[t].best_ask for t in tokens)
        sets = min(books[t].asks[0][1] for t in tokens)
        sets = min(sets, s.max_usd / max(best_cost, 0.01))
        sets = float(int(sets * 100) / 100)
        if sets < max(books[t].min_size for t in tokens):
            return None
        total = 0.0
        for m, t in zip(legs, tokens):
            f = simulate_buy(books[t].asks, shares=sets, rate=m.fee_rate, exponent=m.fee_exponent)
            if f is None or f.shares < sets - 1e-6:
                return None
            total += f.cash
        profit = sets * payout - total
        pct = profit / total if total else 0.0
        if pct < s.min_profit_pct:
            return None
        head = legs[0]
        return Signal(
            strategy=self.name,
            market=head,
            outcome=outcome,
            kind="arb",
            price=total / sets,
            edge=pct,
            score=profit,
            auto=bool(s.auto_execute),
            reason=f"{label} em '{head.event_title}': {len(legs)} pernas, {sets:g} cestas, custo ${total:.2f}, lucro garantido ${profit:.2f} ({pct:.1%})",
            details={"sets": sets, "cost": total, "profit": profit, "payout_per_set": payout},
            legs=[(m, outcome, sets) for m in legs],
        )
