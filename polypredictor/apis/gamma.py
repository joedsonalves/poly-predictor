"""Gamma API: catálogo de eventos e mercados (metadados, regras e preços de topo)."""
from __future__ import annotations

from collections.abc import Iterator

from polypredictor import http

GAMMA = "https://gamma-api.polymarket.com"
PAGE = 100  # a Gamma limita a 100 itens por página


def iter_markets(params: dict | None = None, max_pages: int | None = None) -> Iterator[dict]:
    """Percorro /markets/keyset seguindo o cursor (serve para varrer os ~60 mil abertos)."""
    cursor = None
    pages = 0
    while True:
        p = {"limit": PAGE, **(params or {})}
        if cursor:
            p["after_cursor"] = cursor
        page = http.get(f"{GAMMA}/markets/keyset", params=p)
        markets = page.get("markets") or []
        yield from markets
        pages += 1
        cursor = page.get("next_cursor")
        if not cursor or not markets or (max_pages and pages >= max_pages):
            return


def list_markets(params: dict, total: int) -> list[dict]:
    """Listagem ordenada por offset (a Gamma só aceita offset até ~2000)."""
    out: list[dict] = []
    offset = 0
    while len(out) < total and offset <= 2000:
        page = http.get(f"{GAMMA}/markets", params={"limit": PAGE, "offset": offset, **params})
        if not page:
            break
        out.extend(page)
        if len(page) < PAGE:
            break
        offset += PAGE
    return out[:total]


def get_markets(*, ids=None, condition_ids=None, slugs=None, closed: bool | None = None) -> list[dict]:
    """Busca em lote. Atenção: sem closed=true a API só devolve mercados abertos."""
    key, values = ("id", ids) if ids else ("condition_ids", condition_ids) if condition_ids else ("slug", slugs)
    values = [v for v in (values or []) if v]
    out: list[dict] = []
    for i in range(0, len(values), 50):
        params = [(key, v) for v in values[i : i + 50]] + [("limit", 100)]
        if closed is not None:
            params.append(("closed", "true" if closed else "false"))
        out.extend(http.get(f"{GAMMA}/markets", params=params) or [])
    return out


def get_market(ref: str) -> dict | None:
    """Aceito slug, id numérico da Gamma ou condition id (0x...), aberto ou fechado."""
    ref = ref.strip()
    if ref.startswith("0x"):
        kw = {"condition_ids": [ref]}
    elif ref.isdigit():
        kw = {"ids": [ref]}
    else:
        kw = {"slugs": [ref]}
    for closed in (None, True):
        found = get_markets(**kw, closed=closed)
        if found:
            return found[0]
    return None


def list_events(params: dict, total: int = 100) -> list[dict]:
    out: list[dict] = []
    offset = 0
    while len(out) < total and offset <= 2000:
        page = http.get(f"{GAMMA}/events", params={"limit": PAGE, "offset": offset, **params})
        if not page:
            break
        out.extend(page)
        if len(page) < PAGE:
            break
        offset += PAGE
    return out[:total]


def get_event(slug: str) -> dict | None:
    found = http.get(f"{GAMMA}/events", params={"slug": slug})
    return found[0] if found else None


def search(query: str, limit: int = 8, active_only: bool = True) -> list[dict]:
    params = {"q": query, "limit_per_type": limit}
    if active_only:
        params["events_status"] = "active"
    res = http.get(f"{GAMMA}/public-search", params=params)
    return (res or {}).get("events") or []
