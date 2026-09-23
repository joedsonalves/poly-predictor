"""Ledger de paper trading: log de eventos JSONL (só acrescento linhas) que eu reproduzo para obter o estado.

Eventos:
- init:   {"type": "init", "bankroll": 1000}
- fill:   {"type": "fill", "side": "BUY"|"SELL", "token_id", "shares", "price", "fee", ...metadados}
- settle: {"type": "settle", "token_id", "payout", "shares"}
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from polypredictor import config
from polypredictor.config import paths
from polypredictor.util import iso

EPS = 1e-6


@dataclass
class Position:
    token_id: str
    market_id: str = ""
    condition_id: str = ""
    slug: str = ""
    question: str = ""
    outcome: str = ""
    event_id: str = ""
    end_date: str | None = None
    strategy: str = ""
    opened_at: str = ""
    shares: float = 0.0
    cost: float = 0.0          # custo ainda aberto (inclui taxas)
    invested: float = 0.0      # tudo que já comprei nesta posição
    fees: float = 0.0
    realized: float = 0.0      # PnL de vendas parciais
    model_prob: float | None = None
    entry_price: float | None = None
    thesis: str = ""

    @property
    def avg_cost(self) -> float:
        return self.cost / self.shares if self.shares > EPS else 0.0


@dataclass
class ClosedTrade:
    token_id: str
    slug: str
    question: str
    outcome: str
    strategy: str
    opened_at: str
    closed_at: str
    how: str                   # settle | sell
    invested: float
    pnl: float
    exit_price: float
    model_prob: float | None
    entry_price: float | None

    @property
    def roi(self) -> float:
        return self.pnl / self.invested if self.invested > EPS else 0.0


@dataclass
class LedgerState:
    cash: float = 0.0
    deposits: float = 0.0
    fees: float = 0.0
    positions: dict[str, Position] = field(default_factory=dict)
    closed: list[ClosedTrade] = field(default_factory=list)
    fills: int = 0

    @property
    def realized(self) -> float:
        return sum(t.pnl for t in self.closed) + sum(p.realized for p in self.positions.values())

    @property
    def open_cost(self) -> float:
        return sum(p.cost for p in self.positions.values())


class Ledger:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or paths.ledger)

    def events(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        with open(self.path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out

    def append(self, event: dict) -> dict:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        event = {"ts": iso(), "mode": "paper", **event}
        with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def ensure_init(self) -> None:
        if not any(e.get("type") == "init" for e in self.events()):
            self.append({"type": "init", "bankroll": float(config.load().paper.starting_bankroll)})

    def state(self) -> LedgerState:
        return replay(self.events())


def replay(events: list[dict]) -> LedgerState:
    st = LedgerState()
    for e in events:
        kind = e.get("type")
        if kind == "init":
            st.cash += e["bankroll"]
            st.deposits += e["bankroll"]
        elif kind == "fill":
            _apply_fill(st, e)
        elif kind == "settle":
            _apply_settle(st, e)
    return st


def _apply_fill(st: LedgerState, e: dict) -> None:
    st.fills += 1
    token = e["token_id"]
    shares, price, fee = float(e["shares"]), float(e["price"]), float(e.get("fee", 0.0))
    st.fees += fee
    if e["side"] == "BUY":
        cost = shares * price + fee
        st.cash -= cost
        pos = st.positions.get(token)
        if pos is None:
            pos = Position(
                token_id=token,
                market_id=e.get("market_id", ""),
                condition_id=e.get("condition_id", ""),
                slug=e.get("slug", ""),
                question=e.get("question", ""),
                outcome=e.get("outcome", ""),
                event_id=e.get("event_id", ""),
                end_date=e.get("end_date"),
                strategy=e.get("strategy", ""),
                opened_at=e.get("ts", ""),
                thesis=e.get("thesis", ""),
            )
            st.positions[token] = pos
        prev_shares = pos.shares
        pos.shares += shares
        pos.cost += cost
        pos.invested += cost
        pos.fees += fee
        pos.entry_price = ((pos.entry_price or 0.0) * prev_shares + price * shares) / pos.shares
        if e.get("model_prob") is not None:
            pos.model_prob = float(e["model_prob"])
        if e.get("thesis"):
            pos.thesis = e["thesis"]
    else:
        pos = st.positions.get(token)
        if pos is None or pos.shares < EPS:
            return
        shares = min(shares, pos.shares)
        proceeds = shares * price - fee
        basis = pos.cost * (shares / pos.shares)
        st.cash += proceeds
        pos.shares -= shares
        pos.cost -= basis
        pos.fees += fee
        pos.realized += proceeds - basis
        if pos.shares < 0.01:
            _close(st, pos, e.get("ts", ""), "sell", price)


def _apply_settle(st: LedgerState, e: dict) -> None:
    pos = st.positions.get(e["token_id"])
    if pos is None:
        return
    payout = float(e["payout"])
    proceeds = pos.shares * payout
    st.cash += proceeds
    pos.realized += proceeds - pos.cost
    pos.cost = 0.0
    _close(st, pos, e.get("ts", ""), "settle", payout)


def _close(st: LedgerState, pos: Position, ts: str, how: str, exit_price: float) -> None:
    st.closed.append(
        ClosedTrade(
            token_id=pos.token_id,
            slug=pos.slug,
            question=pos.question,
            outcome=pos.outcome,
            strategy=pos.strategy,
            opened_at=pos.opened_at,
            closed_at=ts,
            how=how,
            invested=pos.invested,
            pnl=pos.realized,
            exit_price=exit_price,
            model_prob=pos.model_prob,
            entry_price=pos.entry_price,
        )
    )
    st.positions.pop(pos.token_id, None)
