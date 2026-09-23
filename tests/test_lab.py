import datetime as dt

import pytest

from polypredictor import lab
from polypredictor.models import Market
from polypredictor.strategies.base import Result

UTC = dt.timezone.utc


def mk(i: str, bid: float, ask: float, end: dt.datetime, rate: float = 0.0) -> Market:
    return Market(id=i, condition_id=f"0x{i}", slug=f"s{i}", question=f"Q{i}", outcomes=["Yes", "No"],
                  token_ids=[f"{i}a", f"{i}b"], best_bid=bid, best_ask=ask, end_date=end, fee_rate=rate)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(lab.paths, "data", tmp_path)
    return lab.connect()


def test_record_resolve_and_score(db, monkeypatch):
    now = dt.datetime.now(UTC)
    past = now - dt.timedelta(hours=2)
    # Mercado 1: modelo diz 90%, mercado 50% e resolve SIM → modelo acerta e o trade simulado ganha.
    # Mercado 2: modelo diz 10%, mercado 50% e resolve SIM → modelo erra feio.
    r = Result("weather", preds=[(mk("1", 0.49, 0.51, past), 0.9, 0.9), (mk("2", 0.49, 0.51, past), 0.1, 0.1)])
    assert lab.record([r], now - dt.timedelta(hours=10), db=db) == 2

    finals = {"1": '["1", "0"]', "2": '["1", "0"]'}
    monkeypatch.setattr("polypredictor.apis.gamma.get_markets",
                        lambda ids, closed: [{"id": i, "closed": True, "outcomePrices": finals[i], "outcomes": '["Yes", "No"]'} for i in ids])
    assert lab.resolve(db=db) == {"conferidos": 2, "resolvidos": 2}
    assert lab.resolve(db=db)["conferidos"] == 0  # já resolvidos não são conferidos de novo

    rows = {(x["strategy"], x["bucket"]): x for x in lab.scores(db=db)}
    tot = rows[("weather", "todas")]
    assert tot["n"] == 2 and tot["markets"] == 2
    assert tot["brier_model"] == pytest.approx(((0.9 - 1) ** 2 + (0.1 - 1) ** 2) / 2)
    assert tot["brier_market"] == pytest.approx(0.25)
    # Dois trades simulados (min_edge de clima 0.08): SIM a 51¢ no mercado 1 (+0.49) e NÃO a 51¢ no mercado 2 (−0.51).
    assert tot["trades"] == 2
    assert tot["trade_pnl"] == pytest.approx(0.49 - 0.51)
    assert rows[("weather", "6–24 h")]["n"] == 2  # previsão feita 8 h antes do fim


def test_unresolved_markets_wait_for_recheck(db, monkeypatch):
    now = dt.datetime.now(UTC)
    r = Result("crypto", preds=[(mk("9", 0.3, 0.32, now - dt.timedelta(hours=1)), 0.4, 0.35)])
    lab.record([r], now - dt.timedelta(hours=3), db=db)
    monkeypatch.setattr("polypredictor.apis.gamma.get_markets", lambda ids, closed: [])
    assert lab.resolve(db=db) == {"conferidos": 1, "resolvidos": 0}
    assert lab.resolve(db=db)["conferidos"] == 0  # só confere de novo depois de 2 h
    assert lab.scores(db=db) == []


def test_side_trade_picks_best_side_after_fees():
    assert lab._side_trade(0.7, 0.48, 0.50, 0.0, 1.0, 0.05)[0] == "SIM"
    assert lab._side_trade(0.3, 0.48, 0.50, 0.0, 1.0, 0.05)[0] == "NÃO"
    assert lab._side_trade(0.52, 0.48, 0.50, 0.0, 1.0, 0.05) is None
    # Com taxa alta o edge de 5 pp some.
    assert lab._side_trade(0.56, 0.49, 0.50, 0.07, 1.0, 0.05) is None
