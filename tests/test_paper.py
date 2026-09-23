import pytest

from polypredictor.paper.broker import simulate_buy, simulate_sell
from polypredictor.paper.ledger import Ledger, replay
from polypredictor.risk import kelly_fraction

ASKS = [(0.40, 10.0), (0.42, 20.0), (0.50, 100.0)]
BIDS = [(0.38, 10.0), (0.35, 50.0)]


def test_buy_walks_the_book_with_fees():
    f = simulate_buy(ASKS, usd_amount=8.4, rate=0.0)
    # 10 shares a 0.40 (4.00) + 10.47 a 0.42 (4.40) = 8.40
    assert f.shares == pytest.approx(20.47, abs=0.01)
    assert f.best == 0.40 and f.worst == 0.42 and f.levels == 2
    g = simulate_buy(ASKS, usd_amount=8.4, rate=0.05)
    assert g.shares < f.shares and g.fee > 0
    assert g.cash == pytest.approx(8.4, abs=0.01)


def test_buy_respects_limit_and_shares():
    f = simulate_buy(ASKS, shares=100, limit=0.42)
    assert f.shares == 30 and f.worst == 0.42
    assert simulate_buy(ASKS, shares=5, limit=0.30) is None


def test_sell_walks_bids():
    f = simulate_sell(BIDS, shares=30, rate=0.0)
    assert f.shares == 30
    assert f.avg_price == pytest.approx((10 * 0.38 + 20 * 0.35) / 30)
    assert simulate_sell(BIDS, shares=30, limit=0.37).shares == 10


def test_kelly():
    assert kelly_fraction(0.6, 0.5) == pytest.approx(0.2)
    assert kelly_fraction(0.5, 0.5) == 0.0
    assert kelly_fraction(0.9, 0.95) == 0.0


def test_ledger_replay_buy_partial_sell_settle(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    led.append({"type": "init", "bankroll": 100.0})
    base = {"type": "fill", "token_id": "t1", "market_id": "m1", "condition_id": "0x1", "slug": "s", "question": "Q", "outcome": "Yes", "strategy": "research"}
    led.append({**base, "side": "BUY", "shares": 20, "price": 0.5, "fee": 0.2})     # custo 10.2
    led.append({**base, "side": "SELL", "shares": 10, "price": 0.6, "fee": 0.1})     # recebe 5.9, base 5.1 → +0.8
    st = led.state()
    assert st.cash == pytest.approx(100 - 10.2 + 5.9)
    pos = st.positions["t1"]
    assert pos.shares == 10 and pos.cost == pytest.approx(5.1) and pos.realized == pytest.approx(0.8)
    led.append({"type": "settle", "token_id": "t1", "payout": 1.0, "shares": 10})
    st = led.state()
    assert not st.positions
    assert st.cash == pytest.approx(100 - 10.2 + 5.9 + 10)
    assert st.closed[0].pnl == pytest.approx(0.8 + 10 - 5.1)
    assert st.realized == pytest.approx(5.7)


def test_replay_ignores_sell_without_position():
    st = replay([{"type": "init", "bankroll": 50}, {"type": "fill", "side": "SELL", "token_id": "x", "shares": 5, "price": 0.5}])
    assert st.cash == 50 and not st.closed
