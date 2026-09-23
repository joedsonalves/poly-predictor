"""Matemática de precificação: opções digitais e de barreira sob movimento browniano geométrico sem drift.

Uso uma mistura de volatilidades (ex.: 80% com 0,85σ e 20% com 1,5σ) para imitar as caudas gordas do cripto
sem perder as fórmulas fechadas.
"""
from __future__ import annotations

import math


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def p_above(S: float, K: float, T: float, sigma: float) -> float:
    """P(S_T > K)."""
    if T <= 0 or sigma <= 0:
        return 1.0 if S > K else 0.0
    v = sigma * math.sqrt(T)
    return norm_cdf((math.log(S / K) - 0.5 * v * v) / v)


def p_touch_up(S: float, H: float, T: float, sigma: float) -> float:
    """P(máximo até T >= H), princípio da reflexão com drift -σ²/2 no log."""
    if S >= H:
        return 1.0
    if T <= 0 or sigma <= 0:
        return 0.0
    v = sigma * math.sqrt(T)
    b = math.log(H / S)
    return norm_cdf((-b - 0.5 * v * v) / v) + (S / H) * norm_cdf((-b + 0.5 * v * v) / v)


def p_touch_down(S: float, H: float, T: float, sigma: float) -> float:
    """P(mínimo até T <= H)."""
    if S <= H:
        return 1.0
    if T <= 0 or sigma <= 0:
        return 0.0
    v = sigma * math.sqrt(T)
    b = math.log(S / H)
    return norm_cdf((-b + 0.5 * v * v) / v) + (S / H) * norm_cdf((-b - 0.5 * v * v) / v)


def mixture(fn, S: float, K: float, T: float, sigma: float, mix) -> float:
    total = sum(w for w, _ in mix)
    return sum(w * fn(S, K, T, sigma * m) for w, m in mix) / total
