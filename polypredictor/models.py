"""Modelo normalizado de mercado, construído a partir do JSON cru da Gamma."""
from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass, field

from polypredictor.fees import fee_params
from polypredictor.util import jloads, parse_ts, to_float


@dataclass
class Market:
    id: str
    condition_id: str
    slug: str
    question: str
    outcomes: list[str] = field(default_factory=list)
    token_ids: list[str] = field(default_factory=list)
    outcome_prices: list[float] = field(default_factory=list)
    event_id: str = ""
    event_slug: str = ""
    event_title: str = ""
    series_slug: str = ""
    group_title: str = ""
    neg_risk: bool = False
    neg_risk_market_id: str = ""
    neg_risk_other: bool = False
    neg_risk_augmented: bool = False
    end_date: dt.datetime | None = None
    start_date: dt.datetime | None = None
    created_at: dt.datetime | None = None
    active: bool = True
    closed: bool = False
    accepting_orders: bool = True
    archived: bool = False
    restricted: bool = False
    tick_size: float = 0.01
    min_size: float = 5.0
    fee_rate: float = 0.0
    fee_exponent: float = 1.0
    fee_type: str = ""
    liquidity: float = 0.0
    volume: float = 0.0
    volume24h: float = 0.0
    best_bid: float | None = None
    best_ask: float | None = None
    last_price: float | None = None
    change_1h: float | None = None
    change_24h: float | None = None
    change_1w: float | None = None
    uma_status: str = ""
    description: str = ""
    resolution_source: str = ""
    sports_type: str = ""

    @classmethod
    def from_gamma(cls, m: dict) -> "Market":
        events = m.get("events") or [{}]
        ev = events[0] if events else {}
        rate, exponent, fee_type = fee_params(m)
        prices = [to_float(p, 0.0) for p in jloads(m.get("outcomePrices"), []) or []]
        return cls(
            id=str(m.get("id", "")),
            condition_id=m.get("conditionId") or "",
            slug=m.get("slug") or "",
            question=(m.get("question") or "").strip(),
            outcomes=list(jloads(m.get("outcomes"), []) or []),
            token_ids=[str(t) for t in (jloads(m.get("clobTokenIds"), []) or [])],
            outcome_prices=prices,
            event_id=str(ev.get("id", "") or ""),
            event_slug=ev.get("slug") or "",
            event_title=(ev.get("title") or "").strip(),
            series_slug=ev.get("seriesSlug") or "",
            group_title=(m.get("groupItemTitle") or "").strip(),
            neg_risk=bool(m.get("negRisk")),
            neg_risk_market_id=m.get("negRiskMarketID") or "",
            neg_risk_other=bool(m.get("negRiskOther")),
            neg_risk_augmented=bool(ev.get("negRiskAugmented")),
            end_date=parse_ts(m.get("endDate")),
            start_date=parse_ts(m.get("startDate")),
            created_at=parse_ts(m.get("createdAt")),
            active=bool(m.get("active", True)),
            closed=bool(m.get("closed", False)),
            accepting_orders=bool(m.get("acceptingOrders", True)),
            archived=bool(m.get("archived", False)),
            restricted=bool(m.get("restricted", False)),
            tick_size=to_float(m.get("orderPriceMinTickSize"), 0.01) or 0.01,
            min_size=to_float(m.get("orderMinSize"), 5.0) or 5.0,
            fee_rate=rate,
            fee_exponent=exponent,
            fee_type=fee_type,
            liquidity=to_float(m.get("liquidityNum"), to_float(m.get("liquidity"), 0.0)) or 0.0,
            volume=to_float(m.get("volumeNum"), to_float(m.get("volume"), 0.0)) or 0.0,
            volume24h=to_float(m.get("volume24hr"), 0.0) or 0.0,
            best_bid=to_float(m.get("bestBid")),
            best_ask=to_float(m.get("bestAsk")),
            last_price=to_float(m.get("lastTradePrice")),
            change_1h=to_float(m.get("oneHourPriceChange")),
            change_24h=to_float(m.get("oneDayPriceChange")),
            change_1w=to_float(m.get("oneWeekPriceChange")),
            uma_status=m.get("umaResolutionStatus") or "",
            description=(m.get("description") or "").strip(),
            resolution_source=m.get("resolutionSource") or "",
            # Jogos às vezes vêm com zero_fees; eu marco esporte pelos campos próprios de jogo.
            sports_type=m.get("sportsMarketType") or ("game" if m.get("gameStartTime") or m.get("gameId") else ""),
        )

    def outcome_index(self, outcome: str) -> int:
        wanted = outcome.strip().lower()
        for i, name in enumerate(self.outcomes):
            if name.strip().lower() == wanted:
                return i
        aliases = {"sim": "yes", "nao": "no", "não": "no", "y": "yes", "n": "no"}
        if wanted in aliases:
            return self.outcome_index(aliases[wanted])
        raise KeyError(f"outcome '{outcome}' não existe em {self.outcomes}")

    def token_for(self, outcome: str) -> str:
        return self.token_ids[self.outcome_index(outcome)]

    @property
    def yes_token(self) -> str:
        return self.token_ids[0] if self.token_ids else ""

    @property
    def url(self) -> str:
        if self.event_slug and self.event_slug != self.slug:
            return f"https://polymarket.com/event/{self.event_slug}/{self.slug}"
        return f"https://polymarket.com/event/{self.event_slug or self.slug}"

    @property
    def category(self) -> str:
        """Categoria pelo tipo de taxa (politics_fees → politics); sem taxa vira 'other'."""
        if self.sports_type:
            return "sports"
        t = (self.fee_type or "").split("_")[0]
        return t if t and t not in ("none", "zero", "general") else "other"

    @property
    def is_updown(self) -> bool:
        s = f"{self.slug} {self.question}".lower()
        return "updown" in s or "up-or-down" in s or "up or down" in s

    @property
    def label(self) -> str:
        """Nome curto: o título do grupo quando o mercado faz parte de um evento com várias opções."""
        if self.group_title and self.event_title:
            return f"{self.event_title} → {self.group_title}"
        return self.question

    def to_row(self) -> dict:
        d = asdict(self)
        for k, v in d.items():
            if isinstance(v, dt.datetime):
                d[k] = v.isoformat()
        return d
