"""Smart money: onde as carteiras mais lucrativas do mês estão comprando juntas.

Eu ignoro os mercados cripto de 5/15 minutos (a maioria do topo do ranking são bots de alta frequência)
e só levanto sinal quando pelo menos `min_wallets` carteiras diferentes compraram o mesmo lado.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict

from polypredictor.apis import data, gamma
from polypredictor.models import Market
from polypredictor.strategies.base import Context, Result, Signal, side_prices
from polypredictor.util import parse_ts, to_float


class SmartMoneyStrategy:
    name = "smart_money"
    providers = ("polymarket",)

    @staticmethod
    def _buy_price(m: Market, outcome: str) -> float | None:
        """Preço de compra do lado que as carteiras compraram (o outcome pode ser o 2º, ex.: nome de jogador)."""
        prices = dict(side_prices(m))
        for name, price in prices.items():
            if name.strip().lower() == (outcome or "").strip().lower():
                return price
        return None

    def run(self, ctx: Context) -> Result:
        s = ctx.scfg("smart_money")
        res = Result(self.name)
        every = int(s.get("every_n_ticks", 3))
        if ctx.tick % every != 0:
            res.stats["pulado"] = f"roda a cada {every} ticks"
            return res
        since = ctx.now - dt.timedelta(hours=s.lookback_hours)
        board = data.leaderboard(period="month", order_by="PNL", limit=s.leaderboard_size)
        agg: dict[tuple[str, str], dict] = defaultdict(lambda: {"wallets": set(), "usd": 0.0, "shares": 0.0, "slug": "", "title": ""})
        for w in board:
            wallet = w.get("proxyWallet")
            if not wallet:
                continue
            name = w.get("userName") or wallet[:10]
            try:
                trades = data.trades(user=wallet, limit=100)
            except Exception as exc:
                res.errors.append(f"trades de {name}: {exc}")
                continue
            for t in trades:
                slug = (t.get("slug") or "") + " " + (t.get("eventSlug") or "")
                if t.get("side") != "BUY" or "updown" in slug or "up-or-down" in slug:
                    continue
                when = parse_ts(t.get("timestamp"))
                if when is None or when < since:
                    continue
                key = (t.get("conditionId"), t.get("outcome"))
                a = agg[key]
                a["wallets"].add(name)
                size, price = to_float(t.get("size"), 0.0), to_float(t.get("price"), 0.0)
                a["usd"] += size * price
                a["shares"] += size
                a["slug"], a["title"] = t.get("slug") or "", t.get("title") or ""
        hits = {k: v for k, v in agg.items() if len(v["wallets"]) >= s.min_wallets}
        res.stats.update(carteiras=len(board), mercados_com_consenso=len(hits))
        if not hits:
            return res
        by_cid = {}
        for cid, _ in hits:
            m = ctx.catalog.get(cid)
            if m:
                by_cid[cid] = m
        missing = [cid for cid, _ in hits if cid not in by_cid]
        for raw in gamma.get_markets(condition_ids=missing) if missing else []:
            m = Market.from_gamma(raw)
            by_cid[m.condition_id] = m
        ctx.catalog.refresh_prices(list(by_cid.values()))
        skip = set(s.get("exclude_categories", []))
        min_usd = float(s.get("min_usd", 0.0))
        max_drift = float(s.get("max_drift", 1.0))
        filtered: dict[str, int] = defaultdict(int)
        for (cid, outcome), a in hits.items():
            m = by_cid.get(cid)
            if not m or m.closed or (m.end_date and m.end_date < ctx.now):
                filtered["fechado"] += 1
                continue
            if m.category in skip:
                filtered[m.category] += 1
                continue
            if a["usd"] < min_usd:
                filtered["pouco volume"] += 1
                continue
            avg = a["usd"] / a["shares"] if a["shares"] else None
            price = self._buy_price(m, outcome)
            # Se o preço já andou muito além da entrada delas, o movimento já aconteceu.
            if avg is not None and price is not None and price - avg > max_drift:
                filtered["preço já andou"] += 1
                continue
            res.signals.append(
                Signal(
                    strategy=self.name,
                    market=m,
                    outcome=outcome,
                    kind="research",
                    price=price,
                    score=len(a["wallets"]) * 10 + a["usd"] / 1000,
                    reason=f"{len(a['wallets'])} carteiras do top {s.leaderboard_size} compraram {outcome} (${a['usd']:,.0f}, preço médio {avg * 100 if avg else 0:.0f}¢): {', '.join(sorted(a['wallets']))}",
                    details={"wallets": sorted(a["wallets"]), "usd": a["usd"], "avg_price": avg},
                )
            )
        res.stats["filtrados"] = dict(filtered)
        res.signals.sort(key=lambda x: -x.score)
        res.signals = res.signals[: s.top_n]
        return res
