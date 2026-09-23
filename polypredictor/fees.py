"""Taxas de taker do Polymarket: fee = shares x rate x (p x (1 - p))^exponent, em USDC. Maker não paga."""
from __future__ import annotations

from polypredictor.util import to_float

# Taxas padrão por categoria (docs, set/2026), usadas só quando o mercado não traz feeSchedule.
CATEGORY_RATES = {
    "crypto": 0.07,
    "sports": 0.05,
    "finance": 0.04,
    "politics": 0.04,
    "economics": 0.05,
    "culture": 0.05,
    "weather": 0.05,
    "tech": 0.04,
    "mentions": 0.05,
    "general": 0.05,
    "geopolitics": 0.0,
    "zero": 0.0,
}


def fee_params(market: dict) -> tuple[float, float, str]:
    """Extraio (rate, exponent, tipo) de um mercado cru da Gamma."""
    fee_type = market.get("feeType") or ""
    if not market.get("feesEnabled"):
        return 0.0, 1.0, fee_type or "none"
    sched = market.get("feeSchedule") or {}
    rate = to_float(sched.get("rate"))
    exponent = to_float(sched.get("exponent"), 1.0) or 1.0
    if rate is None:
        category = fee_type.split("_")[0] if fee_type else "general"
        rate = CATEGORY_RATES.get(category, 0.05)
    return rate, exponent, fee_type


def fee_per_share(price: float, rate: float, exponent: float = 1.0) -> float:
    if rate <= 0 or price <= 0 or price >= 1:
        return 0.0
    return rate * (price * (1.0 - price)) ** exponent


def fee_for(shares: float, price: float, rate: float, exponent: float = 1.0) -> float:
    return round(shares * fee_per_share(price, rate, exponent), 5)
