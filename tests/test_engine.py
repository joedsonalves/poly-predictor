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
            Signal("arb", mk("2"), "Yes", kind="arb", auto=False, score=5, price=0.5),
            Signal("arb", mk("3"), "No", kind="arb", auto=True, score=7),
        ]),
        Result("endgame", signals=[Signal("endgame", mk("4"), "Yes", kind="research", score=1, price=0.9)]),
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
    past = Signal("endgame", mk("5"), "Yes", kind="research", score=1, price=0.92,
                  reason="Yes a 92¢ — passou do prazo técnico do mercado; confira se o evento já aconteceu")
    results = [
        Result("endgame", signals=[Signal("endgame", mk("6"), "Yes", kind="research", score=999, reason="Yes a 95¢", price=0.95), past]),
        Result("movers", signals=[Signal("movers", mk("7"), "Yes", kind="research", score=2, price=0.5)]),
        Result("new_markets", signals=[Signal("new_markets", mk("8"), "Yes", kind="research", score=3, price=0.5)]),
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


def test_attention_skips_quant_and_recently_reviewed(monkeypatch):
    from polypredictor import engine
    from polypredictor.paper.ledger import LedgerState, Position
    from polypredictor.util import iso

    now = dt.datetime.now(dt.timezone.utc)
    st = LedgerState(positions={
        "q": Position(token_id="q", slug="btc", question="BTC", outcome="No", strategy="crypto", entry_price=0.40, shares=10),
        "a": Position(token_id="a", slug="oleo", question="Oleoduto", outcome="Yes", strategy="movers", entry_price=0.50, shares=10),
    })
    marks = {"q": (0.10, 0.12), "a": (0.20, 0.21)}
    state = {}
    monkeypatch.setattr(engine, "load_state", lambda: state)
    out = engine._attention(st, marks, now)
    assert len(out) == 1 and "[movers]" in out[0]  # a posição de cripto é do motor
    # Revisada há pouco e o preço parado: não volta.
    state["reviewed_attention"] = {"a": {"bid": 0.21, "at": iso(now - dt.timedelta(hours=2))}}
    assert engine._attention(st, marks, now) == []
    # O preço andou 8¢ desde a revisão: volta.
    marks["a"] = (0.12, 0.13)
    assert len(engine._attention(st, marks, now)) == 1


def test_auto_execute_caps_positions_per_event(tmp_path):
    from polypredictor import config
    from polypredictor.engine import _auto_execute
    from polypredictor.paper.ledger import Ledger

    led = Ledger(tmp_path / "l.jsonl")
    led.append({"type": "init", "bankroll": 100.0})

    class FakeBroker:
        bought: list = []

        def buy(self, market, outcome, **kw):
            self.bought.append(market.id)

            class R:
                ok, message = True, "ok"
            return R()

    ms = [mk(str(i)) for i in range(4)]
    for m in ms:
        m.event_id = "K:KXBTCD-26SEP2617"
    rep = TickReport(tick=1, started=dt.datetime.now(dt.timezone.utc))
    rep.results = [Result("crypto", signals=[Signal("crypto", m, "Yes", kind="trade", auto=True, edge=0.1 - i / 100, model_prob=0.6)
                                             for i, m in enumerate(ms)])]
    broker = FakeBroker()
    _auto_execute(rep, broker, led, config.load())
    assert broker.bought == ["0", "1"]  # max_positions_per_event = 2


def test_discovery_category_filter():
    from polypredictor.config import Section
    from polypredictor.strategies.discovery import allowed

    s = Section({"include_categories": ["economics", "finance", "commodities"], "exclude_categories": ["sports"]})
    m = mk("9")
    m.fee_type = "economics_kalshi"
    assert allowed(m, s)
    m.fee_type = "culture_kalshi"
    assert not allowed(m, s)
    assert allowed(m, Section({"exclude_categories": ["sports"]}))  # sem include: vale tudo que não foi excluído


def test_breaker_counts_only_trades_since_rule_change():
    from polypredictor.config import Section
    from polypredictor.engine import breaker_tripped
    from polypredictor.paper.ledger import ClosedTrade, LedgerState

    def trade(pnl, opened):
        return ClosedTrade("t", "s", "q", "Yes", "crypto", opened, opened, "settle", 10.0, pnl, 1.0, 0.5, 0.5)

    cfg = Section({"risk": {"breaker_window": 30, "breaker_min_trades": 3, "breaker_roi": -0.05},
                   "strategies": {"crypto": {"breaker_since": "2026-09-26T17:00:00Z"}}})
    st = LedgerState(closed=[trade(-10, "2026-09-25T10:00:00Z")] * 5)
    assert breaker_tripped(st, "crypto", cfg) is None  # perdas antigas (regra antiga) não contam
    st.closed += [trade(-2, "2026-09-26T18:00:00Z")] * 3
    assert "ROI -20.0%" in breaker_tripped(st, "crypto", cfg)
    st.closed += [trade(+3, "2026-09-26T19:00:00Z")] * 3
    assert breaker_tripped(st, "crypto", cfg) is None


def test_queue_one_item_per_event_and_no_decided_markets():
    a, b, c = mk("1"), mk("2"), mk("3")
    a.event_id = b.event_id = "K:GAS"
    results = [Result("new_markets", signals=[
        Signal("new_markets", a, "Yes", kind="research", score=3, price=0.40),
        Signal("new_markets", b, "Yes", kind="research", score=2, price=0.45),   # mesmo evento: fora
        Signal("new_markets", c, "Yes", kind="research", score=1, price=0.99),   # já decidido: fora
    ])]
    assert [s.market.id for s in _research_queue(results)] == ["1"]
