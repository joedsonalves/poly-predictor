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
