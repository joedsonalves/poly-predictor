"""Estratégias de descoberta: geram a fila de pesquisa do agente (ele decide com web/X).

- endgame: outcomes a 88-98,5¢ perto do fim; o agente confirma se o resultado já está praticamente definido.
- movers: saltos grandes de preço (1h/24h) com volume; o agente checa se a notícia justifica (seguir ou reverter).
- new_markets: mercados recém-criados, onde o preço inicial costuma ser mal calibrado.
"""
from __future__ import annotations

import datetime as dt
import math

from polypredictor.fees import fee_per_share
from polypredictor.strategies.base import Context, Result, Signal, side_prices
from polypredictor.util import hours_until, iso

SKIP_CATEGORIES = {"sports", "crypto", "weather"}  # esportes ao vivo e as quantitativas têm tratamento próprio


def allowed(m, s) -> bool:
    """Filtro de categoria da estratégia: `include_categories` (se houver) e `exclude_categories`."""
    include = set(s.get("include_categories") or [])
    exclude = set(s.get("exclude_categories", SKIP_CATEGORIES))
    return (not include or m.category in include) and m.category not in exclude


class EndgameStrategy:
    name = "endgame"
    providers = ("polymarket", "kalshi")

    def run(self, ctx: Context) -> Result:
        s = ctx.scfg("endgame")
        res = Result(self.name)
        lo, hi = iso(ctx.now - dt.timedelta(days=7)), iso(ctx.now + dt.timedelta(days=s.max_days))
        ms = ctx.catalog.open_markets(
            "end_date BETWEEN ? AND ? AND accepting_orders=1 AND (liquidity>=? OR volume24h>=?)", (lo, hi, s.min_liquidity, s.min_liquidity)
        )
        ms = [m for m in ms if allowed(m, s) and not m.is_updown]
        ctx.catalog.refresh_prices(ms)
        res.stats["universo"] = len(ms)
        for m in ms:
            for outcome, price in side_prices(m):
                if price is None or not s.min_price <= price <= s.max_price:
                    continue
                fee = fee_per_share(price, m.fee_rate, m.fee_exponent)
                ret = (1 - price - fee) / (price + fee)
                h = hours_until(m.end_date, ctx.now)
                days = max((h or 24) / 24, 0.5) if (h or 0) > 0 else 1.0  # já passou do fim: espera resolução
                annual = ret * 365 / days
                if ctx.recently_researched(m, price):
                    continue
                res.signals.append(
                    Signal(
                        strategy=self.name,
                        market=m,
                        outcome=outcome,
                        kind="research",
                        price=price,
                        score=annual * math.log10(max(m.liquidity, 10)),
                        reason=(
                            f"{outcome} a {price * 100:.1f}¢, retorno {ret:.1%} em {days:.1f}d (≈{annual:.0%} a.a.)"
                            # O "fim" do mercado é só o prazo técnico de negociação: o evento pode nem ter acontecido
                            # ainda (ex.: eleição do Marrocos em 23/09, fim técnico às 05:00 UTC do mesmo dia).
                            + (" — passou do prazo técnico do mercado; confira se o evento já aconteceu e qual foi o resultado" if (h or 0) <= 0 else "")
                        ),
                        details={"days": round(days, 2), "ret": ret, "annual": annual, "liquidity": m.liquidity},
                    )
                )
        res.signals.sort(key=lambda x: -x.score)
        res.signals = res.signals[: s.top_n]
        return res


class MoversStrategy:
    name = "movers"
    providers = ("polymarket", "kalshi")

    def run(self, ctx: Context) -> Result:
        s = ctx.scfg("movers")
        res = Result(self.name)
        ms = ctx.catalog.open_markets(
            "volume24h>=? AND (ABS(COALESCE(change_1h,0))>=? OR ABS(COALESCE(change_24h,0))>=?)",
            (s.min_volume_24h, s.min_move_1h, s.min_move_24h),
        )
        ms = [m for m in ms if allowed(m, s) and not m.is_updown and (m.end_date is None or m.end_date > ctx.now)]
        res.stats["universo"] = len(ms)
        for m in ms:
            move = m.change_1h if abs(m.change_1h or 0) >= s.min_move_1h else m.change_24h
            window = "1h" if abs(m.change_1h or 0) >= s.min_move_1h else "24h"
            if ctx.recently_researched(m, m.best_ask):
                continue
            res.signals.append(
                Signal(
                    strategy=self.name,
                    market=m,
                    outcome=m.outcomes[0] if m.outcomes else "Yes",
                    kind="research",
                    price=m.best_ask,
                    score=abs(move or 0) * math.log10(max(m.volume24h, 10)),
                    reason=f"{m.outcomes[0] if m.outcomes else 'Yes'} mexeu {(move or 0) * 100:+.0f}pp em {window} (agora {((m.best_ask or 0) * 100):.0f}¢), vol 24h ${m.volume24h:,.0f}",
                    details={"move": move, "window": window},
                )
            )
        res.signals.sort(key=lambda x: -x.score)
        res.signals = res.signals[: s.top_n]
        return res


class NewMarketsStrategy:
    name = "new_markets"
    providers = ("polymarket", "kalshi")

    def run(self, ctx: Context) -> Result:
        s = ctx.scfg("new_markets")
        res = Result(self.name)
        since = iso(ctx.now - dt.timedelta(hours=s.max_age_hours))
        ms = ctx.catalog.open_markets("created_at>=? AND (liquidity>=? OR volume24h>=?) AND accepting_orders=1", (since, s.min_liquidity, s.min_liquidity))
        ms = [
            m for m in ms
            if allowed(m, s) and not m.is_updown and (m.provider == "kalshi" or not m.series_slug) and (m.end_date is None or m.end_date > ctx.now)
        ]
        res.stats["universo"] = len(ms)
        for m in ms:
            if ctx.recently_researched(m, m.best_ask):
                continue
            if m.best_ask is None or not 0.05 <= m.best_ask <= 0.95:
                continue  # sem incerteza não há o que pesquisar
            age_h = (ctx.now - m.created_at).total_seconds() / 3600 if m.created_at else 0
            res.signals.append(
                Signal(
                    strategy=self.name,
                    market=m,
                    outcome=m.outcomes[0] if m.outcomes else "Yes",
                    kind="research",
                    price=m.best_ask,
                    score=math.log10(max(m.liquidity, 10)) / (1 + age_h / 6),
                    reason=f"criado há {age_h:.1f}h, liquidez ${m.liquidity:,.0f}, SIM a {((m.best_ask or 0) * 100):.0f}¢",
                )
            )
        res.signals.sort(key=lambda x: -x.score)
        res.signals = res.signals[: s.top_n]
        return res
