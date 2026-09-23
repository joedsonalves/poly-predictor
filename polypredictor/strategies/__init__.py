"""Estratégias: cada uma lê o catálogo e devolve sinais com probabilidade do modelo."""
from __future__ import annotations

import logging
import time

from polypredictor import config
from polypredictor.strategies.base import Context, Result

log = logging.getLogger(__name__)


def all_strategies():
    from polypredictor.strategies.arb import ArbStrategy
    from polypredictor.strategies.crypto import CryptoStrategy
    from polypredictor.strategies.discovery import EndgameStrategy, MoversStrategy, NewMarketsStrategy
    from polypredictor.strategies.smart_money import SmartMoneyStrategy
    from polypredictor.strategies.weather import WeatherStrategy

    return [ArbStrategy(), CryptoStrategy(), WeatherStrategy(), EndgameStrategy(), MoversStrategy(), NewMarketsStrategy(), SmartMoneyStrategy()]


def run_all(ctx: Context, only: list[str] | None = None) -> list[Result]:
    from polypredictor.exchange import active_provider

    cfg = config.load().strategies
    provider = active_provider()
    results = []
    for strat in all_strategies():
        if only and strat.name not in only:
            continue
        # Cada estratégia diz em quais provedores funciona (arbitragem negRisk e smart money só existem no Polymarket).
        if provider not in getattr(strat, "providers", ("polymarket",)):
            continue
        if not cfg.get(strat.name, {}).get("enabled", True):
            continue
        t0 = time.perf_counter()
        try:
            res = strat.run(ctx)
        except Exception as exc:  # uma estratégia quebrada não pode derrubar o tick
            log.exception("estratégia %s falhou", strat.name)
            res = Result(strat.name, errors=[f"{type(exc).__name__}: {exc}"])
        res.stats["segundos"] = round(time.perf_counter() - t0, 1)
        results.append(res)
    return results
