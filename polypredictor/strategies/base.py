"""Peças comuns das estratégias: sinal, resultado e contexto do tick."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from polypredictor import config
from polypredictor.catalog import Catalog
from polypredictor.fees import fee_per_share
from polypredictor.models import Market
from polypredictor.paper.ledger import LedgerState


@dataclass
class Signal:
    strategy: str
    market: Market
    outcome: str
    kind: str = "trade"            # trade (executável) | research (fila do agente) | arb (cesta)
    model_prob: float | None = None
    price: float | None = None     # preço de compra do outcome (ask), antes da taxa
    edge: float | None = None      # prob do modelo - preço - taxa
    score: float = 0.0
    auto: bool = False
    reason: str = ""
    details: dict = field(default_factory=dict)
    legs: list[tuple[Market, str, float]] = field(default_factory=list)  # (mercado, outcome, shares) nas cestas

    @property
    def key(self) -> str:
        return f"{self.strategy}:{self.market.id}:{self.outcome}"


@dataclass
class Result:
    name: str
    signals: list[Signal] = field(default_factory=list)
    probs: dict[str, float] = field(default_factory=dict)  # token_id -> prob do modelo (uso nas saídas)
    preds: list = field(default_factory=list)  # (mercado, prob SIM do modelo, prob SIM misturada) para o laboratório
    variants: dict = field(default_factory=dict)  # "estratégia:variante" -> preds de versões alternativas do modelo
    stats: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


@dataclass
class Context:
    catalog: Catalog
    now: dt.datetime
    tick: int = 0
    state: LedgerState | None = None
    researched: dict[str, dict] = field(default_factory=dict)  # slug -> frontmatter da nota no cérebro

    def scfg(self, name: str):
        return config.load().strategies[name]

    def recently_researched(self, m: Market, price: float | None) -> bool:
        """Evito repetir pesquisa: nota recente e preço parado desde a análise."""
        meta = self.researched.get(m.slug)
        if not meta:
            return False
        from polypredictor.util import parse_ts, to_float

        when = parse_ts(meta.get("atualizado") or meta.get("criado"))
        hours = config.load().agent.research_cooldown_hours
        if when is None or (self.now - when).total_seconds() > hours * 3600:
            return False
        then = to_float(meta.get("preco_na_analise"))
        return then is None or price is None or abs(price - then) < 0.03


def side_prices(m: Market) -> list[tuple[str, float | None]]:
    """Preço de compra de cada lado de um mercado binário: SIM = ask; NÃO = 1 - bid do SIM."""
    yes, no = (m.outcomes + ["Yes", "No"])[:2]
    return [(yes, m.best_ask), (no, (1 - m.best_bid) if m.best_bid else None)]


def best_side(m: Market, p_yes: float) -> tuple[str, float, float, float] | None:
    """Devolvo (outcome, preço, prob do outcome, edge líquido) do lado com maior edge."""
    out = []
    for (outcome, price), prob in zip(side_prices(m), (p_yes, 1 - p_yes)):
        if price is None or not 0 < price < 1:
            continue
        edge = prob - price - fee_per_share(price, m.fee_rate, m.fee_exponent)
        out.append((outcome, price, prob, edge))
    return max(out, key=lambda x: x[3]) if out else None


def blend(p_model: float, m: Market, weight: float) -> float:
    """Misturo o modelo com o preço do mercado (meio do spread) até o modelo provar calibração.

    weight=1 confia só no modelo; weight=0 só no mercado. O edge efetivo vira weight × (modelo − mercado),
    o que encolhe as apostas quando o modelo discorda muito — quase sempre é o modelo que está errado.
    """
    if m.best_bid is None or m.best_ask is None or m.best_ask - m.best_bid > 0.15:
        return p_model
    mid = (m.best_bid + m.best_ask) / 2
    return weight * p_model + (1 - weight) * mid


def token_probs(m: Market, p_yes: float) -> dict[str, float]:
    if len(m.token_ids) < 2:
        return {}
    return {m.token_ids[0]: p_yes, m.token_ids[1]: 1 - p_yes}
