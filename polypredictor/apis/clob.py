"""CLOB API: livro de ofertas, preços em lote e histórico.

O book do NÃO é o espelho exato do SIM (bid do NÃO = 1 - ask do SIM), então para varrer
preços eu só preciso do topo do book do token SIM.
"""
from __future__ import annotations

import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from polypredictor import http
from polypredictor.util import parse_ts, to_float, utcnow

CLOB = "https://clob.polymarket.com"


@dataclass
class Book:
    token_id: str
    bids: list[tuple[float, float]] = field(default_factory=list)  # (preço, tamanho), melhor primeiro
    asks: list[tuple[float, float]] = field(default_factory=list)
    tick_size: float = 0.01
    min_size: float = 5.0
    neg_risk: bool = False
    last_trade: float | None = None
    ts: dt.datetime | None = None

    @property
    def best_bid(self) -> float | None:
        return self.bids[0][0] if self.bids else None

    @property
    def best_ask(self) -> float | None:
        return self.asks[0][0] if self.asks else None

    @property
    def mid(self) -> float | None:
        if self.best_bid is None or self.best_ask is None:
            return self.best_bid or self.best_ask
        return (self.best_bid + self.best_ask) / 2

    @property
    def spread(self) -> float | None:
        if self.best_bid is None or self.best_ask is None:
            return None
        return self.best_ask - self.best_bid

    def depth_usd(self, side: str, within: float = 0.02) -> float:
        """Quanto em US$ dá para executar até `within` de distância do melhor preço."""
        levels = self.asks if side == "BUY" else self.bids
        if not levels:
            return 0.0
        best = levels[0][0]
        total = 0.0
        for price, size in levels:
            if abs(price - best) > within + 1e-9:
                break
            total += price * size
        return total


def _parse_book(raw: dict) -> Book:
    bids = sorted(((float(x["price"]), float(x["size"])) for x in raw.get("bids") or []), key=lambda t: -t[0])
    asks = sorted(((float(x["price"]), float(x["size"])) for x in raw.get("asks") or []), key=lambda t: t[0])
    return Book(
        token_id=str(raw.get("asset_id")),
        bids=bids,
        asks=asks,
        tick_size=to_float(raw.get("tick_size"), 0.01),
        min_size=to_float(raw.get("min_order_size"), 5.0),
        neg_risk=bool(raw.get("neg_risk")),
        last_trade=to_float(raw.get("last_trade_price")),
        ts=parse_ts(raw.get("timestamp")) or utcnow(),
    )


def book(token_id: str) -> Book:
    return _parse_book(http.get(f"{CLOB}/book", params={"token_id": token_id}))


def books(token_ids: list[str]) -> dict[str, Book]:
    out: dict[str, Book] = {}
    ids = list(dict.fromkeys(t for t in token_ids if t))
    for i in range(0, len(ids), 100):
        for raw in http.post(f"{CLOB}/books", json=[{"token_id": t} for t in ids[i : i + 100]]) or []:
            b = _parse_book(raw)
            out[b.token_id] = b
    return out


def top_of_book(token_ids: list[str], workers: int = 6) -> dict[str, tuple[float | None, float | None]]:
    """Melhor bid e melhor ask em lote via /prices (BUY = melhor bid, SELL = melhor ask), em paralelo."""
    ids = list(dict.fromkeys(t for t in token_ids if t))
    chunks = [ids[i : i + 250] for i in range(0, len(ids), 250)]  # 250 tokens x 2 lados = limite de 500 entradas

    def fetch(chunk: list[str]) -> dict[str, tuple[float | None, float | None]]:
        body = [{"token_id": t, "side": s} for t in chunk for s in ("BUY", "SELL")]
        res = http.post(f"{CLOB}/prices", json=body) or {}
        part = {}
        for t in chunk:
            sides = res.get(t) or {}
            bid = to_float(sides.get("BUY"))
            ask = to_float(sides.get("SELL"))
            part[t] = (bid if bid else None, ask if ask else None)
        return part

    out: dict[str, tuple[float | None, float | None]] = {}
    if len(chunks) <= 1:
        for c in chunks:
            out.update(fetch(c))
        return out
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for part in pool.map(fetch, chunks):
            out.update(part)
    return out


def price_history(token_id: str, interval: str = "1w", fidelity: int = 60) -> list[tuple[dt.datetime, float]]:
    res = http.get(f"{CLOB}/prices-history", params={"market": token_id, "interval": interval, "fidelity": fidelity})
    return [(parse_ts(p["t"]), float(p["p"])) for p in (res or {}).get("history", [])]
