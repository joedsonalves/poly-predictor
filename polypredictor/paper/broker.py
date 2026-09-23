"""Execução simulada: eu caminho pelo book real, nível a nível e com taxa de taker, como uma ordem a mercado faria."""
from __future__ import annotations

import math
from dataclasses import dataclass

from polypredictor import config, risk
from polypredictor import exchange
from polypredictor.apis.clob import Book
from polypredictor.fees import fee_per_share
from polypredictor.models import Market
from polypredictor.paper.ledger import Ledger
from polypredictor.util import cents, iso, usd


@dataclass
class Fill:
    side: str
    shares: float
    avg_price: float
    fee: float
    best: float
    worst: float
    levels: int

    @property
    def notional(self) -> float:
        return self.shares * self.avg_price

    @property
    def cash(self) -> float:
        """Quanto sai (compra) ou entra (venda) do caixa, já com a taxa."""
        return self.notional + self.fee if self.side == "BUY" else self.notional - self.fee


def kalshi_fee(fill: "Fill | None", market: Market) -> "Fill | None":
    """No Kalshi a taxa da ordem é arredondada para cima no centavo."""
    if fill is not None and market.provider == "kalshi" and fill.fee > 0:
        fill.fee = math.ceil(fill.fee * 100 - 1e-9) / 100
    return fill


def _floor2(x: float) -> float:
    return math.floor(x * 100 + 1e-9) / 100


def simulate_buy(asks, *, usd_amount=None, shares=None, limit=None, rate=0.0, exponent=1.0) -> Fill | None:
    """Compro subindo pelo book de venda até gastar `usd_amount` (com taxa) ou juntar `shares`."""
    got = spent = fee = 0.0
    levels = 0
    best = worst = None
    for price, size in asks:
        if limit is not None and price > limit + 1e-9:
            break
        unit = price + fee_per_share(price, rate, exponent)
        take = size
        if shares is not None:
            take = min(take, shares - got)
        if usd_amount is not None:
            take = min(take, (usd_amount - spent - fee) / unit)
        take = _floor2(take)
        if take <= 0:
            break
        got += take
        spent += take * price
        fee += take * fee_per_share(price, rate, exponent)
        levels += 1
        best = price if best is None else best
        worst = price
    if got <= 0:
        return None
    return Fill("BUY", round(got, 2), spent / got, round(fee, 5), best, worst, levels)


def simulate_sell(bids, *, shares, limit=None, rate=0.0, exponent=1.0) -> Fill | None:
    """Vendo descendo pelo book de compra até zerar `shares` ou bater no preço mínimo."""
    sold = got = fee = 0.0
    levels = 0
    best = worst = None
    for price, size in bids:
        if limit is not None and price < limit - 1e-9:
            break
        take = _floor2(min(size, shares - sold))
        if take <= 0:
            break
        sold += take
        got += take * price
        fee += take * fee_per_share(price, rate, exponent)
        levels += 1
        best = price if best is None else best
        worst = price
    if sold <= 0:
        return None
    return Fill("SELL", round(sold, 2), got / sold, round(fee, 5), best, worst, levels)


@dataclass
class OrderResult:
    ok: bool
    message: str
    fill: Fill | None = None
    event: dict | None = None


class PaperBroker:
    def __init__(self, ledger: Ledger | None = None):
        self.ledger = ledger or Ledger()
        self.ledger.ensure_init()

    def buy(
        self,
        market: Market,
        outcome: str,
        *,
        prob: float | None,
        strategy: str,
        usd_amount: float | None = None,
        shares: float | None = None,
        auto: bool = False,
        max_price: float | None = None,
        min_edge: float = 0.0,
        thesis: str = "",
        book: Book | None = None,
        marks: dict[str, float] | None = None,
        extra: dict | None = None,
        ignore_limits: bool = False,
    ) -> OrderResult:
        r = config.load().risk
        if market.closed or not market.accepting_orders:
            return OrderResult(False, "mercado fechado ou sem aceitar ordens")
        if shares is not None:
            return self._buy_shares(market, outcome, shares, strategy=strategy, thesis=thesis, book=book, extra=extra, ignore_limits=ignore_limits)
        token = market.token_for(outcome)
        book = book or exchange.book(token)
        if not book.asks:
            return OrderResult(False, "book sem ofertas de venda")
        best = book.best_ask
        fps = fee_per_share(best, market.fee_rate, market.fee_exponent)
        edge = None
        if prob is not None:
            edge = prob - best - fps
            if edge < min_edge:
                return OrderResult(False, f"edge líquido {edge:+.3f} abaixo do mínimo {min_edge:.3f} (ask {cents(best)}, taxa {fps:.4f})")

        state = self.ledger.state()
        exp = risk.exposure(state, marks)
        if auto:
            if prob is None:
                return OrderResult(False, "--auto exige --prob")
            target = risk.size_usd(prob, best, fps, exp, market.id, market.event_id)
        else:
            target = min(usd_amount or 0.0, risk.room(exp, market.id, market.event_id))
        cap = risk.strategy_room(state, exp, strategy)
        if cap is not None and cap < target:
            target = cap
        if target < r.min_order_usd:
            return OrderResult(False, f"sem espaço de risco ou tamanho abaixo de {usd(r.min_order_usd)} (alvo {usd(target)})")

        limit = best + r.max_slippage
        if max_price is not None:
            limit = min(limit, max_price)
        if prob is not None:
            limit = min(limit, prob - min_edge - fps)  # nunca pago acima do preço em que o edge some
        fill = kalshi_fee(simulate_buy(book.asks, usd_amount=target, limit=limit, rate=market.fee_rate, exponent=market.fee_exponent), market)
        if fill is None or fill.shares < book.min_size:
            got = fill.shares if fill else 0
            return OrderResult(False, f"execução de {got:g} shares abaixo do mínimo de {book.min_size:g} dentro do limite {cents(limit)}")

        event = self.ledger.append(
            {
                "type": "fill",
                "side": "BUY",
                "token_id": token,
                "market_id": market.id,
                "condition_id": market.condition_id,
                "slug": market.slug,
                "question": market.label,
                "outcome": market.outcomes[market.outcome_index(outcome)],
                "event_id": market.event_id,
                "end_date": iso(market.end_date) if market.end_date else None,
                "strategy": strategy,
                "shares": fill.shares,
                "price": round(fill.avg_price, 5),
                "fee": fill.fee,
                "usd": round(fill.cash, 4),
                "best_bid": book.best_bid,
                "best_ask": best,
                "model_prob": prob,
                "edge": round(edge, 4) if edge is not None else None,
                "thesis": thesis,
                **(extra or {}),
            }
        )
        msg = (
            f"COMPREI {fill.shares:g} {event['outcome']} de '{market.label}' a {cents(fill.avg_price)} "
            f"({usd(fill.cash)} com taxa {usd(fill.fee)}; prob {prob:.1%}; edge {edge:+.3f})"
            if edge is not None
            else f"COMPREI {fill.shares:g} {event['outcome']} de '{market.label}' a {cents(fill.avg_price)} ({usd(fill.cash)})"
        )
        return OrderResult(True, msg, fill, event)

    def _buy_shares(self, market: Market, outcome: str, shares: float, *, strategy: str, thesis: str, book: Book | None, extra: dict | None, ignore_limits: bool) -> OrderResult:
        """Compra de quantidade exata (pernas de arbitragem): limite de slippage e caixa, sem Kelly."""
        r = config.load().risk
        token = market.token_for(outcome)
        book = book or exchange.book(token)
        if not book.asks:
            return OrderResult(False, "book sem ofertas de venda")
        fill = kalshi_fee(simulate_buy(book.asks, shares=shares, limit=book.best_ask + r.max_slippage, rate=market.fee_rate, exponent=market.fee_exponent), market)
        if fill is None or fill.shares < shares - 1e-6:
            return OrderResult(False, f"book não tem {shares:g} shares dentro do slippage")
        state = self.ledger.state()
        room = state.cash if ignore_limits else min(state.cash, risk.room(risk.exposure(state), market.id, market.event_id))
        if fill.cash > room + 1e-6:
            return OrderResult(False, f"custo {usd(fill.cash)} acima do espaço disponível {usd(room)}")
        event = self.ledger.append(
            {
                "type": "fill", "side": "BUY", "token_id": token, "market_id": market.id,
                "condition_id": market.condition_id, "slug": market.slug, "question": market.label,
                "outcome": market.outcomes[market.outcome_index(outcome)], "event_id": market.event_id,
                "end_date": iso(market.end_date) if market.end_date else None, "strategy": strategy,
                "shares": fill.shares, "price": round(fill.avg_price, 5), "fee": fill.fee, "usd": round(fill.cash, 4),
                "best_bid": book.best_bid, "best_ask": book.best_ask, "thesis": thesis, **(extra or {}),
            }
        )
        return OrderResult(True, f"COMPREI {fill.shares:g} {event['outcome']} de '{market.label}' a {cents(fill.avg_price)} ({usd(fill.cash)})", fill, event)

    def sell(
        self,
        market: Market,
        outcome: str,
        *,
        shares: float | None = None,
        reason: str = "",
        min_price: float | None = None,
        book: Book | None = None,
        extra: dict | None = None,
    ) -> OrderResult:
        r = config.load().risk
        token = market.token_for(outcome)
        pos = self.ledger.state().positions.get(token)
        if pos is None:
            return OrderResult(False, "não tenho posição nesse lado do mercado")
        qty = min(shares or pos.shares, pos.shares)
        book = book or exchange.book(token)
        if not book.bids:
            return OrderResult(False, "book sem ofertas de compra")
        limit = book.best_bid - r.max_slippage
        if min_price is not None:
            limit = max(limit, min_price)
        fill = kalshi_fee(simulate_sell(book.bids, shares=qty, limit=limit, rate=market.fee_rate, exponent=market.fee_exponent), market)
        if fill is None:
            return OrderResult(False, f"nenhuma oferta de compra acima de {cents(limit)}")
        event = self.ledger.append(
            {
                "type": "fill",
                "side": "SELL",
                "token_id": token,
                "market_id": market.id,
                "slug": market.slug,
                "question": market.label,
                "outcome": pos.outcome,
                "strategy": pos.strategy,
                "shares": fill.shares,
                "price": round(fill.avg_price, 5),
                "fee": fill.fee,
                "usd": round(fill.cash, 4),
                "best_bid": book.best_bid,
                "best_ask": book.best_ask,
                "reason": reason,
                **(extra or {}),
            }
        )
        pnl = fill.cash - pos.avg_cost * fill.shares
        msg = f"VENDI {fill.shares:g} {pos.outcome} de '{market.label}' a {cents(fill.avg_price)} ({usd(fill.cash)}; PnL {usd(pnl, sign=True)})"
        return OrderResult(True, msg, fill, event)
