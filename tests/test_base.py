import datetime as dt

import pytest

from polypredictor.fees import fee_for, fee_params, fee_per_share
from polypredictor.models import Market
from polypredictor.util import jloads, parse_ts, slugify


def test_parse_ts_formats():
    assert parse_ts("2026-09-23T16:00:00Z") == dt.datetime(2026, 9, 23, 16, tzinfo=dt.timezone.utc)
    assert parse_ts("2026-09-23 04:42:47.815411+00").hour == 4
    assert parse_ts(1790138156910).year == 2026
    assert parse_ts("2027-01-01") == dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
    assert parse_ts("") is None


def test_jloads_accepts_strings_and_lists():
    assert jloads('["Yes", "No"]') == ["Yes", "No"]
    assert jloads(["a"]) == ["a"]
    assert jloads("não é json", []) == []


def test_fee_formula_matches_docs():
    # Documentação: taxa simétrica em torno de 50%; 30¢ e 70¢ pagam o mesmo valor.
    assert fee_per_share(0.3, 0.04) == pytest.approx(fee_per_share(0.7, 0.04))
    assert fee_for(100, 0.5, 0.04) == pytest.approx(1.0)
    assert fee_per_share(0.0, 0.04) == 0.0
    assert fee_params({"feesEnabled": False}) == (0.0, 1.0, "none")
    assert fee_params({"feesEnabled": True, "feeType": "politics_fees",
                       "feeSchedule": {"rate": 0.04, "exponent": 1}})[0] == 0.04
    assert fee_params({"feesEnabled": True, "feeType": "crypto_fees_v2"})[0] == 0.07


def test_market_from_gamma():
    raw = {
        "id": "1", "conditionId": "0xabc", "slug": "x", "question": "Will X?",
        "outcomes": '["Yes", "No"]', "clobTokenIds": '["111", "222"]', "outcomePrices": '["0.4", "0.6"]',
        "bestBid": "0.39", "bestAsk": 0.41, "endDate": "2026-10-01T00:00:00Z",
        "events": [{"id": 9, "slug": "ev", "title": "Evento"}],
        "feesEnabled": True, "feeSchedule": {"rate": 0.05, "exponent": 1}, "groupItemTitle": "X",
    }
    m = Market.from_gamma(raw)
    assert m.token_for("No") == "222"
    assert m.token_for("sim") == "111"
    assert m.best_ask == 0.41 and m.fee_rate == 0.05
    assert m.url == "https://polymarket.com/event/ev/x"
    with pytest.raises(KeyError):
        m.outcome_index("Talvez")


def test_slugify():
    assert slugify("Adicionei o scanner de Cripto!") == "adicionei-o-scanner-de-cripto"


def test_cli_parser_builds_every_command():
    from polypredictor.cli import build_parser

    p = build_parser()
    for argv in (["tick", "--no-agent"], ["train", "--days", "3"], ["catalog", "--provider", "kalshi"], ["market", "KXBTCD-X"]):
        assert p.parse_args(argv).func
