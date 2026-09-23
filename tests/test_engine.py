import datetime as dt

from polypredictor.engine import TickReport, _research_queue
from polypredictor.models import Market
from polypredictor.strategies.base import Result, Signal


def mk(i: str) -> Market:
    return Market(id=i, condition_id=f"0x{i}", slug=f"s{i}", question=f"Q{i}", outcomes=["Yes", "No"], token_ids=[f"{i}a", f"{i}b"])


def test_research_queue_keeps_only_research_and_manual_arb():
    results = [
        Result("weather", signals=[Signal("weather", mk("1"), "Yes", kind="trade", auto=False, score=9)]),
        Result("arb", signals=[
            Signal("arb", mk("2"), "Yes", kind="arb", auto=False, score=5),
            Signal("arb", mk("3"), "No", kind="arb", auto=True, score=7),
        ]),
        Result("endgame", signals=[Signal("endgame", mk("4"), "Yes", kind="research", score=1)]),
    ]
    queue = _research_queue(results)
    # O sinal manual de clima fica fora da fila; a cesta automática também (o motor executa).
    assert [s.market.id for s in queue] == ["2", "4"]


def test_eventful_ignores_alert_only_ticks():
    rep = TickReport(tick=1, started=dt.datetime.now(dt.timezone.utc))
    rep.alerts.append("weather: timeout")
    assert not rep.eventful
    rep.entries.append("[crypto] COMPREI ...")
    assert rep.eventful


def test_queue_puts_likely_mispricing_first():
    past = Signal("endgame", mk("5"), "Yes", kind="research", score=1,
                  reason="Yes a 92¢ — passou do prazo técnico do mercado; confira se o evento já aconteceu")
    results = [
        Result("endgame", signals=[Signal("endgame", mk("6"), "Yes", kind="research", score=999, reason="Yes a 95¢"), past]),
        Result("movers", signals=[Signal("movers", mk("7"), "Yes", kind="research", score=2)]),
        Result("new_markets", signals=[Signal("new_markets", mk("8"), "Yes", kind="research", score=3)]),
    ]
    # Endgame comum (preço quase sempre justo) vai para o fim, mesmo com score alto.
    assert [s.market.id for s in _research_queue(results)] == ["5", "7", "8", "6"]


def test_strategy_room_caps_per_market_and_total(monkeypatch):
    from polypredictor import risk
    from polypredictor.config import Section
    from polypredictor.paper.ledger import LedgerState, Position

    cfg = Section({"strategies": {"weather": {"max_position_usd": 15.0, "max_exposure_pct": 0.25}}, "risk": {}})
    monkeypatch.setattr(risk.config, "load", lambda: cfg)
    st = LedgerState(cash=800.0)
    exp = risk.Exposure(equity=1000.0, cash=800.0, total=200.0)
    assert risk.strategy_room(st, exp, "weather") == 15.0
    st.positions = {f"t{i}": Position(token_id=f"t{i}", strategy="weather", cost=24.0) for i in range(10)}  # US$ 240 em clima
    assert risk.strategy_room(st, exp, "weather") == 10.0  # sobra 250 − 240
    assert risk.strategy_room(st, exp, "research") is None  # sem teto configurado


def test_auto_execute_respects_reentry_cooldown(tmp_path):
    from polypredictor import config
    from polypredictor.engine import _auto_execute
    from polypredictor.paper.ledger import Ledger
    from polypredictor.util import iso, utcnow

    led = Ledger(tmp_path / "l.jsonl")
    led.append({"type": "init", "bankroll": 100.0})
    led.append({"type": "fill", "side": "SELL", "token_id": "t", "market_id": "1", "shares": 1, "price": 0.5, "ts": iso(utcnow())})

    class FakeBroker:
        bought: list = []

        def buy(self, market, outcome, **kw):
            self.bought.append(market.id)

            class R:
                ok, message = True, "ok"
            return R()

    rep = TickReport(tick=1, started=dt.datetime.now(dt.timezone.utc))
    rep.results = [Result("crypto", signals=[Signal("crypto", mk("1"), "No", kind="trade", auto=True, edge=0.1, model_prob=0.6),
                                             Signal("crypto", mk("2"), "Yes", kind="trade", auto=True, edge=0.05, model_prob=0.6)])]
    broker = FakeBroker()
    _auto_execute(rep, broker, led, config.load())
    # O mercado 1 acabou de ser vendido: fica de fora mesmo com o edge maior.
    assert broker.bought == ["2"]
