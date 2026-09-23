"""Ponte entre os provedores (Polymarket e Kalshi): livro, preços, mercado por referência e liquidação.

O resto do robô fala em tokens e Market; aqui eu decido para qual API cada pedido vai. Tokens do Kalshi têm o
formato "K:<ticker>:yes|no"; os do Polymarket são os ids numéricos do CLOB.
"""
from __future__ import annotations

from polypredictor import config
from polypredictor.apis import clob, gamma, kalshi
from polypredictor.apis.clob import Book
from polypredictor.models import Market
from polypredictor.util import utcnow

PROVIDERS = ("kalshi", "polymarket")


def active_provider() -> str:
    p = str(config.load().general.get("provider", "polymarket")).strip().lower()
    return p if p in PROVIDERS else "polymarket"


def is_kalshi(token_or_id: str) -> bool:
    return str(token_or_id).startswith(kalshi.PREFIX)


def book(token_id: str) -> Book:
    parsed = kalshi.parse_token(token_id)
    if not parsed:
        return clob.book(token_id)
    ticker, side = parsed
    yes_bids, no_bids = kalshi.orderbook(ticker)
    # Comprar SIM = casar com quem compra NÃO (preço 1 − p), e vice-versa.
    if side == "yes":
        bids, asks = yes_bids, sorted((round(1 - p, 4), q) for p, q in no_bids)
    else:
        bids, asks = no_bids, sorted((round(1 - p, 4), q) for p, q in yes_bids)
    return Book(token_id=token_id, bids=bids, asks=asks, tick_size=0.01, min_size=1.0, ts=utcnow())


def _kalshi_side_prices(raw: dict) -> dict[str, tuple[float | None, float | None]]:
    def clean(bid, ask):
        bid, ask = kalshi.num(bid), kalshi.num(ask)
        return (bid if bid else None, ask if ask and ask < 1 else None)

    return {
        kalshi.token(raw["ticker"], "yes"): clean(raw.get("yes_bid_dollars"), raw.get("yes_ask_dollars")),
        kalshi.token(raw["ticker"], "no"): clean(raw.get("no_bid_dollars"), raw.get("no_ask_dollars")),
    }


def top_of_book(token_ids: list[str]) -> dict[str, tuple[float | None, float | None]]:
    poly = [t for t in token_ids if t and not is_kalshi(t)]
    out = clob.top_of_book(poly) if poly else {}
    wanted = {t for t in token_ids if t and is_kalshi(t)}
    if wanted:
        tickers = sorted({kalshi.parse_token(t)[0] for t in wanted if kalshi.parse_token(t)})
        for raw in kalshi.markets_by_tickers(tickers):
            for tok, prices in _kalshi_side_prices(raw).items():
                if tok in wanted:
                    out[tok] = prices
    return out


def kalshi_market(ticker: str) -> Market | None:
    ticker = ticker[len(kalshi.PREFIX):] if ticker.startswith(kalshi.PREFIX) else ticker
    raw = kalshi.market(ticker)
    if not raw:
        return None
    return Market.from_kalshi(raw, kalshi.series(raw["event_ticker"].split("-")[0]))


def resolve_market(ref: str) -> Market:
    """Busco o mercado fresco no provedor certo (slug do Polymarket ou ticker do Kalshi)."""
    ref = ref.strip()
    if kalshi.looks_like_ticker(ref):
        m = kalshi_market(ref)
        if m is None:
            raise ValueError(f"mercado '{ref}' não encontrado no Kalshi")
        return m
    raw = gamma.get_market(ref)
    if not raw:
        raise ValueError(f"mercado '{ref}' não encontrado (use pp search)")
    return Market.from_gamma(raw)


def kalshi_payouts(tickers: list[str]) -> dict[str, float]:
    """Pagamento final do SIM dos mercados do Kalshi já liquidados (1, 0 ou fração); os abertos ficam de fora."""
    out: dict[str, float] = {}
    for raw in kalshi.markets_by_tickers(tickers):
        if (raw.get("status") or "").lower() not in ("settled", "finalized"):
            continue
        value = kalshi.num(raw.get("settlement_value_dollars"))
        if value is None:
            result = (raw.get("result") or "").lower()
            value = 1.0 if result == "yes" else 0.0 if result == "no" else None
        if value is not None:
            out[raw["ticker"]] = value
    return out
