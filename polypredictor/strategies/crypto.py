"""Cripto: precifico cada mercado de preço (acima de X, faixa, vai tocar X) como opção digital/barreira.

- Polymarket: interpreto o texto do mercado; preço à vista da Binance (a fonte das regras).
- Kalshi: o strike vem estruturado (strike_type, floor/cap); resolve pela média de 60 s do índice CF Benchmarks
  (BRTI etc.) no fechamento, então uso o preço à vista da Coinbase em dólar, com a Binance de reserva.
- Volatilidade: DVOL da Deribit para BTC/ETH; para SOL/XRP, volatilidade realizada de 14 dias x 1,15.
- Nos mercados de "tocar" eu olho a máxima/mínima desde o início da janela: se já tocou, a prob é 1.
- Ignoro os "Up or Down" de 5 min a 4 h (território de robôs de alta frequência, com taxa alta).
"""
from __future__ import annotations

import calendar
import datetime as dt
import math
import re
from dataclasses import dataclass

from polypredictor.apis import external
from polypredictor.models import Market
from polypredictor.pricing import mixture, p_above, p_touch_down, p_touch_up
from polypredictor.strategies.base import Context, Result, Signal, best_side, blend, token_probs
from polypredictor.util import ET

ASSETS = {"bitcoin": "BTC", "ethereum": "ETH", "solana": "SOL", "xrp": "XRP"}
SYMBOLS = {"BTC": "BTCUSDT", "ETH": "ETHUSDT", "SOL": "SOLUSDT", "XRP": "XRPUSDT", "DOGE": "DOGEUSDT"}
COINBASE = {"BTC": "BTC-USD", "ETH": "ETH-USD", "SOL": "SOL-USD", "XRP": "XRP-USD", "DOGE": "DOGE-USD"}
# Séries do Kalshi que o modelo sabe precificar (acima/abaixo e faixa no fechamento).
KALSHI_ASSETS = {
    "KXBTCD": "BTC", "KXBTC": "BTC", "KXETHD": "ETH", "KXETH": "ETH", "KXSOLD": "SOL", "KXSOLE": "SOL",
    "KXXRPD": "XRP", "KXXRP": "XRP", "KXDOGED": "DOGE", "KXDOGE": "DOGE",
}
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
MONTH_RE = "(" + "|".join(name for name in calendar.month_name if name) + ")"
YEAR = 365.25 * 24 * 3600


@dataclass
class CryptoSpec:
    asset: str
    kind: str                      # above | below | range | touch_up | touch_down
    k1: float
    k2: float | None = None
    window_start: dt.datetime | None = None


def _num(s: str) -> float:
    return float(s.replace(",", "").rstrip("."))


def parse_window(m: Market) -> dt.datetime | None:
    """Início da janela dos mercados de 'tocar' a partir do título do evento (horário de Nova York)."""
    t = m.event_title
    end = (m.end_date or dt.datetime.now(dt.timezone.utc)).astimezone(ET)
    year = end.year
    if mm := re.search(MONTH_RE + r" (\d{1,2})\s*[-–]\s*(?:" + MONTH_RE + r" )?(\d{1,2})", t, re.I):
        start = dt.datetime(year, MONTHS[mm[1].lower()], int(mm[2]), tzinfo=ET)
    elif mm := re.search(r"\bin " + MONTH_RE + r"\b", t, re.I):
        start = dt.datetime(year, MONTHS[mm[1].lower()], 1, tzinfo=ET)
    elif mm := re.search(r"\bin (20\d\d)\b", t):
        start = dt.datetime(int(mm[1]), 1, 1, tzinfo=ET)
    elif mm := re.search(MONTH_RE + r" (\d{1,2})\b", t, re.I):
        start = dt.datetime(year, MONTHS[mm[1].lower()], int(mm[2]), tzinfo=ET)
    else:
        start = None
    if start and m.end_date and start > m.end_date:
        start = start.replace(year=start.year - 1)
    # Vários mercados dizem "from the creation of this market": o que aconteceu antes da criação não conta.
    if "creation of this market" in (m.description or "").lower():
        created = max([d for d in (m.created_at, m.start_date) if d], default=None)
        if created:
            start = max(start, created) if start else created
    return start


def parse_kalshi(m: Market) -> CryptoSpec | None:
    asset = KALSHI_ASSETS.get(m.series_slug)
    st = (m.strike_type or "").lower()
    if not asset:
        return None
    if st in ("greater", "greater_or_equal") and m.floor_strike is not None:
        return CryptoSpec(asset, "above", m.floor_strike)
    if st in ("less", "less_or_equal") and m.cap_strike is not None:
        return CryptoSpec(asset, "below", m.cap_strike)
    if st == "between" and m.floor_strike is not None and m.cap_strike is not None:
        return CryptoSpec(asset, "range", m.floor_strike, m.cap_strike)
    return None


def parse_crypto(m: Market) -> CryptoSpec | None:
    if m.provider == "kalshi":
        return parse_kalshi(m)
    if m.is_updown:
        return None
    text = f"{m.event_title} {m.question}".lower()
    asset = next((sym for name, sym in ASSETS.items() if re.search(rf"\b{name}\b", text)), None)
    if not asset:
        return None
    q = m.question
    if mm := re.search(r"between \$?([\d,\.]+) and \$?([\d,\.]+)", q, re.I):
        return CryptoSpec(asset, "range", _num(mm[1]), _num(mm[2]))
    if mm := re.search(r"(?:less than|below|under) \$?([\d,\.]+)", q, re.I):
        return CryptoSpec(asset, "below", _num(mm[1]))
    if mm := re.search(r"(?:above|greater than|more than|over) \$?([\d,\.]+)", q, re.I):
        return CryptoSpec(asset, "above", _num(mm[1]))
    if mm := re.search(r"\breach \$?([\d,\.]+)", q, re.I):
        return CryptoSpec(asset, "touch_up", _num(mm[1]), window_start=parse_window(m))
    if mm := re.search(r"\bdip to \$?([\d,\.]+)", q, re.I):
        return CryptoSpec(asset, "touch_down", _num(mm[1]), window_start=parse_window(m))
    return None


def vol_scale(T_years: float, table) -> float:
    """Escala da volatilidade pela antecedência (treinada com o histórico do Kalshi: `pp train`).

    `table` é uma lista [[até_horas, escala], …] em ordem crescente; fora dela a escala é 1.
    """
    hours = T_years * YEAR / 3600
    for limit, scale in table or []:
        if hours <= float(limit):
            return float(scale)
    return 1.0


def model_prob(spec: CryptoSpec, S: float, T: float, sigma: float, mix, hi: float | None = None, lo: float | None = None) -> float:
    if spec.kind == "above":
        return mixture(p_above, S, spec.k1, T, sigma, mix)
    if spec.kind == "below":
        return 1.0 - mixture(p_above, S, spec.k1, T, sigma, mix)
    if spec.kind == "range":
        return max(0.0, mixture(p_above, S, spec.k1, T, sigma, mix) - mixture(p_above, S, spec.k2, T, sigma, mix))
    if spec.kind == "touch_up":
        if hi is not None and hi >= spec.k1:
            return 1.0
        return mixture(p_touch_up, S, spec.k1, T, sigma, mix)
    if spec.kind == "touch_down":
        if lo is not None and lo <= spec.k1:
            return 1.0
        return mixture(p_touch_down, S, spec.k1, T, sigma, mix)
    raise ValueError(spec.kind)


class CryptoStrategy:
    name = "crypto"
    providers = ("polymarket", "kalshi")

    def __init__(self):
        self._spot: dict[str, float] = {}
        self._vol: dict[str, float] = {}
        self._extremes: dict[tuple[str, int], tuple[float, float]] = {}

    def spot(self, asset: str, provider: str = "polymarket") -> float:
        key = f"{provider}:{asset}"
        if key not in self._spot:
            price = None
            if provider == "kalshi" and asset in COINBASE:
                try:
                    price = external.coinbase_price(COINBASE[asset])
                except Exception:  # Coinbase fora: a Binance em USDT fica a centésimos de % do índice
                    price = None
            self._spot[key] = price or external.binance_price(SYMBOLS[asset])
        return self._spot[key]

    def vol(self, asset: str, floor: float) -> float:
        if asset not in self._vol:
            v = None
            if asset in ("BTC", "ETH"):
                try:
                    v = external.deribit_dvol(asset)
                except Exception:
                    v = None
            if not v:
                kl = external.binance_klines(SYMBOLS[asset], "1h", limit=24 * 14)
                closes = [float(k[4]) for k in kl]
                rets = [math.log(b / a) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]
                mean = sum(rets) / len(rets)
                var = sum((r - mean) ** 2 for r in rets) / max(len(rets) - 1, 1)
                v = math.sqrt(var * 24 * 365) * 1.15
            self._vol[asset] = max(v, floor)
        return self._vol[asset]

    def extremes(self, asset: str, start: dt.datetime, now: dt.datetime) -> tuple[float, float]:
        """Máxima e mínima desde o início da janela (candles da Binance cobrem o pavio de 1 minuto)."""
        start_ms = int(start.timestamp() * 1000)
        key = (asset, start_ms)
        if key not in self._extremes:
            long_window = (now - start).days > 40
            kl = external.binance_klines(SYMBOLS[asset], "1d" if long_window else "1h", start_ms=start_ms)
            highs = [float(k[2]) for k in kl] or [self.spot(asset)]
            lows = [float(k[3]) for k in kl] or [self.spot(asset)]  # (só o Polymarket tem mercados de "tocar")
            self._extremes[key] = (max(highs), min(lows))
        return self._extremes[key]

    def run(self, ctx: Context) -> Result:
        s = ctx.scfg("crypto")
        res = Result(self.name)
        mix = [tuple(x) for x in s.vol_mixture]
        horizon = ctx.now + dt.timedelta(days=s.max_days)
        from polypredictor.exchange import active_provider

        provider = active_provider()
        # No Kalshi os vencimentos são de hora em hora; opero até 15 min antes (config: min_hours_kalshi).
        min_hours = float(s.get("min_hours_kalshi", 0.25) if provider == "kalshi" else s.get("min_hours", 1.0))
        markets = [
            m for m in ctx.catalog.open_markets("fee_type LIKE 'crypto%' AND accepting_orders=1")
            if m.end_date and ctx.now + dt.timedelta(hours=min_hours) < m.end_date <= horizon
        ]
        parsed = [(m, parse_crypto(m)) for m in markets]
        parsed = [(m, sp) for m, sp in parsed if sp and sp.asset in SYMBOLS]
        res.stats["mercados"] = len(parsed)
        if not parsed:
            return res
        # No Kalshi o motor acabou de puxar as séries de cripto com preço fresco; no Polymarket eu atualizo aqui.
        ctx.catalog.refresh_prices([m for m, _ in parsed if m.provider != "kalshi"])
        best_edge = None
        for m, spec in parsed:
            try:
                S = self.spot(spec.asset, m.provider)
                sigma = self.vol(spec.asset, s.vol_floor)
                T = (m.end_date - ctx.now).total_seconds() / YEAR
                hi = lo = None
                if spec.kind in ("touch_up", "touch_down"):
                    # Janela desconhecida ou que ainda não começou: a fórmula a partir de agora superestimaria.
                    if spec.window_start is None or spec.window_start > ctx.now:
                        continue
                    hi, lo = self.extremes(spec.asset, spec.window_start, ctx.now)
                sigma *= vol_scale(T, s.get("vol_scale_by_hours"))
                p_model = model_prob(spec, S, T, sigma, mix, hi, lo)
            except Exception as exc:
                res.errors.append(f"{m.slug}: {exc}")
                continue
            p = blend(p_model, m, float(s.get("model_weight", 0.7)))
            res.probs.update(token_probs(m, p))
            res.preds.append((m, p_model, p))
            side = best_side(m, p)
            if not side:
                continue
            outcome, price, prob, edge = side
            best_edge = edge if best_edge is None else max(best_edge, edge)
            if edge < s.min_edge or not s.min_price <= price <= s.max_price:
                continue
            res.signals.append(
                Signal(
                    strategy=self.name,
                    market=m,
                    outcome=outcome,
                    kind="trade",
                    model_prob=prob,
                    price=price,
                    edge=edge,
                    score=edge,
                    auto=bool(s.auto_execute),
                    reason=(
                        f"{spec.asset} {spec.kind} {spec.k1:g}{'-' + format(spec.k2, 'g') if spec.k2 else ''}: "
                        f"spot {S:,.2f}, σ {sigma:.0%}, {T * 365:.1f}d → modelo {p_model:.1%} / misturado {p:.1%} (SIM) vs {outcome} a {price * 100:.1f}¢"
                    ),
                    details={"spot": S, "sigma": sigma, "T_days": T * 365, "p_yes": p, "p_model": p_model, "hi": hi, "lo": lo},
                )
            )
        res.stats["melhor_edge"] = round(best_edge, 3) if best_edge is not None else None
        res.stats["spots"] = {a: round(v, 2) for a, v in self._spot.items()}
        res.stats["vols"] = {a: round(v, 3) for a, v in self._vol.items()}
        res.signals.sort(key=lambda x: -(x.edge or 0))
        return res
