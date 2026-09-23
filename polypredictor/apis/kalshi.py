"""Kalshi: API pública (sem autenticação) para catálogo, livro de ofertas, histórico e liquidação.

Preços chegam em dólares como texto ("0.4200"). O livro só lista ofertas de COMPRA dos dois lados: o ask do SIM é
1 − melhor bid do NÃO (e vice-versa). Taxa de taker: 0,07 × multiplicador da série × C × P × (1 − P), arredondada
para cima no centavo por ordem.
"""
from __future__ import annotations

import time
from collections.abc import Iterator
from urllib.parse import quote

from polypredictor import http

BASE = "https://api.elections.kalshi.com/trade-api/v2"
PREFIX = "K:"  # prefixo dos ids no catálogo e no ledger (os do Polymarket são numéricos/hex)


def num(x) -> float | None:
    try:
        return None if x is None or x == "" else float(x)
    except (TypeError, ValueError):
        return None


def _get(path: str, params: dict | None = None, retries: int = 3):
    return http.get(f"{BASE}{path}", params=params, retries=retries)


def iter_markets(**params) -> Iterator[dict]:
    """Percorro /markets seguindo o cursor. Os combos multivariados (parlays) ficam de fora."""
    p = {"limit": 1000, "mve_filter": "exclude", **{k: v for k, v in params.items() if v is not None}}
    cursor = None
    while True:
        if cursor:
            p["cursor"] = cursor
        page = _get("/markets", p) or {}
        markets = page.get("markets") or []
        yield from markets
        cursor = page.get("cursor")
        if not cursor or not markets:
            return


def market(ticker: str) -> dict | None:
    try:
        return (_get(f"/markets/{quote(ticker)}") or {}).get("market")
    except http.HttpError as exc:
        if exc.status == 404:
            return None
        raise


def markets_by_tickers(tickers: list[str]) -> list[dict]:
    out: list[dict] = []
    ids = list(dict.fromkeys(t for t in tickers if t))
    for i in range(0, len(ids), 50):  # URL curta o bastante
        out += list(iter_markets(tickers=",".join(ids[i : i + 50])))
    return out


def orderbook(ticker: str) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """(bids do SIM, bids do NÃO), cada um do melhor para o pior preço."""
    raw = _get(f"/markets/{quote(ticker)}/orderbook") or {}
    ob = raw.get("orderbook_fp") or {}
    if ob:
        yes = [(float(p), float(q)) for p, q in ob.get("yes_dollars") or []]
        no = [(float(p), float(q)) for p, q in ob.get("no_dollars") or []]
    else:  # formato antigo, em centavos
        ob = raw.get("orderbook") or {}
        yes = [(p / 100, float(q)) for p, q in ob.get("yes") or []]
        no = [(p / 100, float(q)) for p, q in ob.get("no") or []]
    return sorted(yes, key=lambda x: -x[0]), sorted(no, key=lambda x: -x[0])


_SERIES: dict[str, dict] = {}


def series(ticker: str) -> dict:
    """Metadados da série (categoria, multiplicador de taxa); guardo em memória, mudam muito pouco."""
    if ticker not in _SERIES:
        try:
            _SERIES[ticker] = (_get(f"/series/{quote(ticker)}") or {}).get("series") or {}
        except http.HttpError:
            _SERIES[ticker] = {}
    return _SERIES[ticker]


def series_list(category: str | None = None) -> list[dict]:
    return (_get("/series", {"category": category, "limit": 1000} if category else {"limit": 1000}) or {}).get("series") or []


def candlesticks(series_ticker: str, ticker: str, start_ts: int, end_ts: int, period: int = 60) -> list[dict]:
    """Candles do mercado (bid/ask do SIM por período de `period` minutos: 1, 60 ou 1440)."""
    raw = _get(f"/series/{quote(series_ticker)}/markets/{quote(ticker)}/candlesticks",
               {"start_ts": start_ts, "end_ts": end_ts, "period_interval": period}) or {}
    return raw.get("candlesticks") or []


def settled(series_ticker: str, min_close_ts: int | None = None, max_close_ts: int | None = None) -> list[dict]:
    return list(iter_markets(series_ticker=series_ticker, status="settled", min_close_ts=min_close_ts, max_close_ts=max_close_ts))


def token(ticker: str, side: str) -> str:
    return f"{PREFIX}{ticker}:{side.lower()}"


def parse_token(token_id: str) -> tuple[str, str] | None:
    """'K:KXBTCD-26SEP2313-T84299.99:yes' → ('KXBTCD-26SEP2313-T84299.99', 'yes')."""
    if not token_id.startswith(PREFIX):
        return None
    body = token_id[len(PREFIX):]
    ticker, _, side = body.rpartition(":")
    return (ticker, side) if ticker and side in ("yes", "no") else None


def looks_like_ticker(ref: str) -> bool:
    """Tickers do Kalshi são MAIÚSCULOS com hífens (slug do Polymarket é minúsculo)."""
    ref = ref.strip()
    if ref.startswith(PREFIX):
        return True
    return bool(ref) and ref == ref.upper() and any(c.isalpha() for c in ref) and ref[:2].isalpha()


def throttle() -> None:
    # Nível básico da API: ~10 leituras/s. Nas varreduras longas eu seguro o ritmo.
    time.sleep(0.12)
