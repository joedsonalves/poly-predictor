import pytest

from polypredictor import exchange
from polypredictor.apis import kalshi
from polypredictor.models import Market
from polypredictor.paper.broker import Fill, kalshi_fee
from polypredictor.paper.ledger import Ledger
from polypredictor.paper.settle import settle_resolved
from polypredictor.strategies.crypto import parse_crypto

RAW = {
    "ticker": "KXBTCD-26SEP2313-T84499.99", "event_ticker": "KXBTCD-26SEP2313", "title": "Bitcoin price on Sep 23, 2026?",
    "yes_sub_title": "$84,500 or above", "strike_type": "greater", "floor_strike": 84499.99, "cap_strike": None,
    "close_time": "2026-09-23T17:00:00Z", "status": "active", "yes_bid_dollars": "0.2700", "yes_ask_dollars": "0.3000",
    "no_bid_dollars": "0.7000", "no_ask_dollars": "0.7300", "last_price_dollars": "0.2800", "previous_price_dollars": "0.2000",
    "volume_24h_fp": "11735.53", "rules_primary": "If the simple average of the sixty seconds of BRTI…",
}


def test_market_from_kalshi_maps_everything_the_strategies_use():
    m = Market.from_kalshi(RAW, {"category": "Crypto", "fee_multiplier": 1})
    assert m.id == "K:KXBTCD-26SEP2313-T84499.99" and m.provider == "kalshi" and m.series_slug == "KXBTCD"
    assert m.token_ids == ["K:KXBTCD-26SEP2313-T84499.99:yes", "K:KXBTCD-26SEP2313-T84499.99:no"]
    assert (m.best_bid, m.best_ask) == (0.27, 0.30)
    assert m.category == "crypto" and m.fee_rate == pytest.approx(0.07)
    assert m.change_24h == pytest.approx(0.08) and m.accepting_orders and not m.closed
    assert m.question == "Bitcoin price on Sep 23, 2026? — $84,500 or above"
    spec = parse_crypto(m)
    assert (spec.asset, spec.kind, spec.k1) == ("BTC", "above", 84499.99)
    rng = Market.from_kalshi({**RAW, "ticker": "KXBTC-26SEP2313-B84250", "event_ticker": "KXBTC-26SEP2313",
                              "strike_type": "between", "floor_strike": 84000, "cap_strike": 84499.99}, {"category": "Crypto"})
    assert (parse_crypto(rng).kind, parse_crypto(rng).k2) == ("range", 84499.99)


def test_tokens_and_tickers():
    assert kalshi.parse_token("K:KXBTCD-26SEP2313-T84499.99:no") == ("KXBTCD-26SEP2313-T84499.99", "no")
    assert kalshi.parse_token("12345") is None
    assert kalshi.looks_like_ticker("KXBTCD-26SEP2313-T84499.99")
    assert not kalshi.looks_like_ticker("will-bitcoin-reach-100k")


def test_book_inverts_the_other_side(monkeypatch):
    monkeypatch.setattr(kalshi, "orderbook", lambda t: ([(0.27, 100.0), (0.26, 50.0)], [(0.70, 80.0), (0.69, 10.0)]))
    yes = exchange.book("K:X-1:yes")
    assert yes.best_bid == 0.27 and yes.best_ask == pytest.approx(0.30) and yes.asks[0][1] == 80.0
    no = exchange.book("K:X-1:no")
    assert no.best_bid == 0.70 and no.best_ask == pytest.approx(0.73) and no.asks[1][0] == pytest.approx(0.74)


def test_kalshi_fee_rounds_up_to_the_cent():
    m = Market.from_kalshi(RAW, {"category": "Crypto"})
    f = kalshi_fee(Fill("BUY", 10, 0.5, 0.1751, 0.5, 0.5, 1), m)
    assert f.fee == pytest.approx(0.18)
    poly = Market(id="1", condition_id="0x1", slug="s", question="Q")
    assert kalshi_fee(Fill("BUY", 10, 0.5, 0.1751, 0.5, 0.5, 1), poly).fee == pytest.approx(0.1751)


def test_settles_kalshi_positions_on_both_sides(tmp_path, monkeypatch):
    led = Ledger(tmp_path / "l.jsonl")
    led.append({"type": "init", "bankroll": 100.0})
    base = {"type": "fill", "side": "BUY", "market_id": "K:X-1", "condition_id": "X-1", "slug": "X-1", "question": "Q", "strategy": "crypto", "fee": 0.0}
    led.append({**base, "token_id": "K:X-1:yes", "outcome": "Yes", "shares": 10, "price": 0.3})
    led.append({**base, "token_id": "K:X-1:no", "outcome": "No", "shares": 10, "price": 0.7})
    monkeypatch.setattr(exchange, "kalshi_payouts", lambda tickers: {"X-1": 1.0})
    out = settle_resolved(led)
    assert len(out) == 2
    st = led.state()
    assert not st.positions and st.cash == pytest.approx(100 - 3 - 7 + 10)
