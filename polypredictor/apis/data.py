"""Data API: leaderboard, trades e posições de carteiras (base do smart money)."""
from __future__ import annotations

from polypredictor import http

DATA = "https://data-api.polymarket.com"


def leaderboard(period: str = "month", order_by: str = "PNL", limit: int = 25, category: str = "overall") -> list[dict]:
    return http.get(
        f"{DATA}/v1/leaderboard",
        params={"timePeriod": period, "orderBy": order_by, "limit": limit, "category": category},
    ) or []


def trades(user: str | None = None, market: str | None = None, limit: int = 100) -> list[dict]:
    params = {"limit": limit}
    if user:
        params["user"] = user
    if market:
        params["market"] = market
    return http.get(f"{DATA}/trades", params=params) or []


def positions(user: str, limit: int = 100) -> list[dict]:
    return http.get(f"{DATA}/positions", params={"user": user, "limit": limit, "sortBy": "CURRENT"}) or []


def holders(condition_id: str, limit: int = 20) -> list[dict]:
    return http.get(f"{DATA}/holders", params={"market": condition_id, "limit": limit}) or []
