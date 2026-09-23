import datetime as dt

import pytest

from polypredictor.models import Market
from polypredictor.pricing import mixture, p_above, p_touch_down, p_touch_up
from polypredictor.strategies.base import best_side, blend
from polypredictor.strategies.crypto import parse_crypto, parse_window
from polypredictor.strategies.weather import Bucket, bucket_prob, parse_bucket, parse_event, parse_station

UTC = dt.timezone.utc


def mk(**kw) -> Market:
    base = dict(id="1", condition_id="0x1", slug="s", question="Q", outcomes=["Yes", "No"], token_ids=["a", "b"])
    base.update(kw)
    return Market(**base)


# ---------- precificação ----------
def test_p_above_symmetry_and_limits():
    assert p_above(100, 100, 1e-9, 0.5) == pytest.approx(0.5, abs=1e-3)  # no dinheiro, prazo ínfimo: moeda
    assert p_above(101, 100, 0.0, 0.5) == 1.0 and p_above(99, 100, 0.0, 0.5) == 0.0
    assert 0.40 < p_above(100, 100, 0.1, 0.5) < 0.5  # mediana abaixo do spot (drift -σ²/2)
    assert p_above(100, 50, 0.1, 0.5) > 0.99


def test_touch_probabilities():
    # Martingale: P(tocar H acima, horizonte infinito) → S/H
    assert p_touch_up(100, 200, 1e6, 0.5) == pytest.approx(0.5, abs=1e-3)
    assert p_touch_down(100, 50, 1e6, 0.5) == pytest.approx(1.0, abs=1e-3)
    assert p_touch_up(100, 100, 0.1, 0.5) == 1.0
    # tocar é sempre mais provável que terminar acima
    assert p_touch_up(100, 110, 0.05, 0.6) > p_above(100, 110, 0.05, 0.6)


def test_mixture_weights():
    mix = [(0.8, 0.85), (0.2, 1.5)]
    p = mixture(p_above, 100, 130, 0.05, 0.5, mix)
    assert p > p_above(100, 130, 0.05, 0.5 * 0.85)  # a cauda gorda aumenta prob de movimento grande


# ---------- cripto ----------
def test_parse_crypto_templates():
    end = dt.datetime(2026, 9, 23, 16, tzinfo=UTC)
    a = parse_crypto(mk(question="Will the price of Bitcoin be above $68,000 on September 23?", event_title="Bitcoin above ___ on September 23?", end_date=end))
    assert (a.asset, a.kind, a.k1) == ("BTC", "above", 68000)
    r = parse_crypto(mk(question="Will the price of Bitcoin be between $66,000 and $68,000 on September 23?", event_title="Bitcoin price on September 23?", end_date=end))
    assert (r.kind, r.k1, r.k2) == ("range", 66000, 68000)
    b = parse_crypto(mk(question="Will the price of Ethereum be less than $1,900 on September 23?", event_title="Ethereum price on September 23?", end_date=end))
    assert (b.asset, b.kind, b.k1) == ("ETH", "below", 1900)
    x = parse_crypto(mk(question="Will the price of XRP be above $0.80 on September 23?", event_title="XRP above ___ on September 23?", end_date=end))
    assert x.k1 == pytest.approx(0.8)
    assert parse_crypto(mk(question="Bitcoin Up or Down - September 23, 12PM ET", slug="btc-updown", end_date=end)) is None


def test_touch_window_uses_creation_when_rules_say_so():
    created = dt.datetime(2026, 9, 16, 16, 17, tzinfo=UTC)
    m = mk(
        question="Will Bitcoin dip to $75,000 in September?",
        event_title="What price will Bitcoin hit in September?",
        end_date=dt.datetime(2026, 10, 1, 4, tzinfo=UTC),
        start_date=created,
        created_at=created,
        description="...any Binance 1 minute candle ... from the creation of this market through 11:59 PM ET...",
    )
    spec = parse_crypto(m)
    assert spec.kind == "touch_down" and spec.window_start == created
    weekly = mk(question="Will Bitcoin reach $96,000 September 21-27?", event_title="What price will Bitcoin hit September 21-27?", end_date=dt.datetime(2026, 9, 28, 4, tzinfo=UTC))
    start = parse_window(weekly)
    assert (start.month, start.day, start.hour) == (9, 21, 0)


# ---------- clima ----------
def test_parse_buckets():
    assert parse_bucket("79°F or below") == Bucket(float("-inf"), 79.5, "F")
    assert parse_bucket("80-81°F") == Bucket(79.5, 81.5, "F")
    assert parse_bucket("96°F or higher") == Bucket(95.5, float("inf"), "F")
    assert parse_bucket("18°C") == Bucket(17.5, 18.5, "C")
    assert parse_bucket("-2°C") == Bucket(-2.5, -1.5, "C")
    assert parse_bucket("qualquer coisa") is None


def test_parse_station_and_event():
    assert parse_station("... https://www.weather.gov/wrh/timeseries?site=katl ...") == "KATL"
    assert parse_station("https://www.wunderground.com/history/daily/tw/taipei/RCSS.") == "RCSS"
    m = mk(event_title="Highest temperature in NYC on September 24?", end_date=dt.datetime(2026, 9, 24, 12, tzinfo=UTC))
    assert parse_event(m) == ("high", "NYC", dt.date(2026, 9, 24))
    m2 = mk(event_title="Lowest temperature in Seoul (Incheon) on September 24?", end_date=dt.datetime(2026, 9, 24, 12, tzinfo=UTC))
    assert parse_event(m2)[0] == "low"


def test_bucket_prob_uses_observed_extreme():
    b24 = Bucket(23.5, 24.5, "C")
    b20 = Bucket(19.5, 20.5, "C")
    # Tóquio 23/09: já fez 24°C de madrugada e o resto do dia fica em ~20°C → o bucket 24°C é quase certo.
    assert bucket_prob(b24, [20.5, 21.0], obs=24.0, sd=0.7, kind="high") > 0.95
    assert bucket_prob(b20, [20.5, 21.0], obs=24.0, sd=0.7, kind="high") == 0.0
    # Mínima: se já fez 12°C, a mínima final não pode ficar no bucket de 15°C.
    assert bucket_prob(Bucket(14.5, 15.5, "C"), [16.0], obs=12.0, sd=1.0, kind="low") == 0.0
    # Buckets cobrindo tudo somam 1.
    edges = [Bucket(float("-inf"), 18.5, "C")] + [Bucket(x - 0.5, x + 0.5, "C") for x in range(19, 30)] + [Bucket(29.5, float("inf"), "C")]
    total = sum(bucket_prob(b, [22.0, 23.5, 21.0], obs=None, sd=1.5, kind="high") for b in edges)
    assert total == pytest.approx(1.0, abs=1e-9)


# ---------- base ----------
def test_best_side_and_blend():
    m = mk(best_bid=0.40, best_ask=0.42, fee_rate=0.0)
    side = best_side(m, 0.60)
    assert side[0] == "Yes" and side[3] == pytest.approx(0.18)
    side = best_side(m, 0.20)
    assert side[0] == "No" and side[1] == pytest.approx(0.60) and side[3] == pytest.approx(0.20)
    assert blend(0.9, m, 0.5) == pytest.approx(0.5 * 0.9 + 0.5 * 0.41)
    assert blend(0.9, mk(best_bid=None, best_ask=0.5), 0.5) == 0.9


# ---------- clima v2 ----------
def test_combine_weights_by_error_and_reports_spread():
    from polypredictor.strategies.weather import combine

    center, err, spread = combine({"a": (66.0, 1.0), "b": (64.0, 2.0)}, sd_floor=0.5)
    # Peso 1/1² contra 1/2²: o centro fica a 4/5 do caminho para "a".
    assert center == pytest.approx((66.0 * 1 + 64.0 * 0.25) / 1.25)
    assert 0 < spread < 1.0
    assert err == pytest.approx(0.85 * ((1 * 1 + 0.25 * 4) / 1.25) ** 0.5)
    # O piso impede uma fonte com erro minúsculo de dominar tudo.
    c2, _, _ = combine({"a": (66.0, 0.01), "b": (64.0, 0.8)}, sd_floor=0.8)
    assert c2 == pytest.approx(65.0)


def test_nws_duration_and_interpolation():
    from polypredictor.apis.external import iso_hours
    from polypredictor.strategies.weather import _at

    assert iso_hours("PT1H") == 1 and iso_hours("PT13H") == 13 and iso_hours("P1DT6H") == 30 and iso_hours("P7D") == 168
    t0 = dt.datetime(2026, 9, 24, 12, tzinfo=UTC)
    series = [(t0, 60.0), (t0 + dt.timedelta(hours=1), 62.0)]
    assert _at(series, t0 + dt.timedelta(minutes=30)) == pytest.approx(61.0)
    assert _at(series, t0 + dt.timedelta(hours=3)) is None
