"""Catálogo local (SQLite) dos mercados abertos dos dois provedores (Polymarket e Kalshi).

A varredura completa é pesada (Polymarket: ~40 mil mercados com liquidez em ~2 min; Kalshi: 60 mil+ em ~2 min),
então ela roda de tempos em tempos (catalog.full_sweep_hours) em segundo plano e, a cada tick, eu só atualizo o
que importa: no Polymarket os mais negociados e os recém-criados; no Kalshi as séries de cripto que o robô opera.
As estratégias só enxergam os mercados do provedor ativo (general.provider).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import sqlite3
import time
from collections.abc import Iterable

from polypredictor import config
from polypredictor.apis import clob, gamma, kalshi
from polypredictor.config import paths
from polypredictor.models import Market
from polypredictor.util import iso, parse_ts, utcnow

log = logging.getLogger(__name__)

FIELDS = [
    "id", "condition_id", "slug", "question", "event_id", "event_slug", "event_title", "series_slug",
    "group_title", "outcomes", "token_ids", "outcome_prices", "neg_risk", "neg_risk_market_id",
    "neg_risk_other", "neg_risk_augmented", "end_date", "start_date", "created_at", "active", "closed",
    "accepting_orders", "archived", "restricted", "tick_size", "min_size", "fee_rate", "fee_exponent",
    "fee_type", "liquidity", "volume", "volume24h", "best_bid", "best_ask", "last_price", "change_1h",
    "change_24h", "change_1w", "uma_status", "description", "resolution_source", "sports_type",
    "provider", "strike_type", "floor_strike", "cap_strike",
]
JSON_FIELDS = {"outcomes", "token_ids", "outcome_prices"}
DATE_FIELDS = {"end_date", "start_date", "created_at"}
BOOL_FIELDS = {"neg_risk", "neg_risk_other", "neg_risk_augmented", "active", "closed", "accepting_orders", "archived", "restricted"}
PROVIDER_SQL = "COALESCE(provider, 'polymarket')"

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS markets (
  {", ".join(f + (" TEXT PRIMARY KEY" if f == "id" else "") for f in FIELDS)},
  seen_at TEXT,
  price_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_markets_slug ON markets(slug);
CREATE INDEX IF NOT EXISTS ix_markets_cond ON markets(condition_id);
CREATE INDEX IF NOT EXISTS ix_markets_event ON markets(event_id);
CREATE INDEX IF NOT EXISTS ix_markets_end ON markets(end_date);
CREATE INDEX IF NOT EXISTS ix_markets_nrm ON markets(neg_risk_market_id);
CREATE INDEX IF NOT EXISTS ix_markets_tok0 ON markets(json_extract(token_ids, '$[0]'));
CREATE INDEX IF NOT EXISTS ix_markets_tok1 ON markets(json_extract(token_ids, '$[1]'));
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS marks (
  token_id TEXT NOT NULL,
  ts TEXT NOT NULL,
  bid REAL,
  ask REAL,
  PRIMARY KEY (token_id, ts)
);
CREATE TABLE IF NOT EXISTS kalshi_series (
  ticker TEXT PRIMARY KEY,
  category TEXT,
  fee_multiplier REAL,
  title TEXT,
  sources TEXT
);
"""

MAX_DESCRIPTION = 3000  # as regras completas eu busco sob demanda em `pp market`


def _to_db(m: Market) -> tuple:
    row = m.to_row()
    out = []
    for f in FIELDS:
        v = row[f]
        if f == "description" and v:
            v = v[:MAX_DESCRIPTION]
        if f in JSON_FIELDS:
            v = json.dumps(v)
        elif f in BOOL_FIELDS:
            v = int(bool(v))
        out.append(v)
    return tuple(out)


def _from_db(r: sqlite3.Row) -> Market:
    kw = {}
    for f in FIELDS:
        v = r[f]
        if f in JSON_FIELDS:
            v = json.loads(v) if v else []
        elif f in DATE_FIELDS:
            v = parse_ts(v)
        elif f in BOOL_FIELDS:
            v = bool(v)
        elif v is None and f in ("fee_rate", "liquidity", "volume", "volume24h"):
            v = 0.0
        elif v is None and f in ("provider", "strike_type"):
            v = "polymarket" if f == "provider" else ""
        kw[f] = v
    return Market(**kw)


def active_provider() -> str:
    from polypredictor.exchange import active_provider as ap

    return ap()


class Catalog:
    def __init__(self, path=None):
        paths.ensure()
        self.db = sqlite3.connect(path or paths.catalog_db, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        # Migração simples: colunas novas entram sem precisar apagar o catálogo.
        have = {r[1] for r in self.db.execute("PRAGMA table_info(markets)")}
        for col in FIELDS + ["seen_at", "price_at"]:
            if col not in have:
                self.db.execute(f"ALTER TABLE markets ADD COLUMN {col}")
        self.db.commit()

    # ---------- meta ----------
    def meta_get(self, key: str, default=None):
        r = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(r["value"]) if r else default

    def meta_set(self, key: str, value) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", (key, json.dumps(value)))
        self.db.commit()

    # ---------- escrita ----------
    def upsert(self, markets: Iterable[Market], seen_at: str | None = None) -> int:
        seen_at = seen_at or iso()
        cols = FIELDS + ["seen_at", "price_at"]
        sql = f"INSERT OR REPLACE INTO markets({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})"
        rows = [(*_to_db(m), seen_at, seen_at) for m in markets if m.id]
        self.db.executemany(sql, rows)
        self.db.commit()
        return len(rows)

    def set_prices(self, prices: dict[str, tuple[float | None, float | None]]) -> int:
        """Atualizo bid/ask pelo token SIM (primeiro token de cada mercado)."""
        now = iso()
        n = 0
        for token, (bid, ask) in prices.items():
            cur = self.db.execute(
                "UPDATE markets SET best_bid=?, best_ask=?, price_at=? WHERE json_extract(token_ids, '$[0]')=?",
                (bid, ask, now, token),
            )
            n += cur.rowcount
        self.db.commit()
        return n

    def add_marks(self, marks: dict[str, tuple[float | None, float | None]], ts: str | None = None) -> None:
        ts = ts or iso()
        self.db.executemany(
            "INSERT OR REPLACE INTO marks(token_id, ts, bid, ask) VALUES(?, ?, ?, ?)",
            [(t, ts, b, a) for t, (b, a) in marks.items()],
        )
        self.db.commit()

    def marks_for(self, token_id: str, since: dt.datetime | None = None) -> list[tuple[dt.datetime, float | None, float | None]]:
        rows = self.db.execute(
            "SELECT ts, bid, ask FROM marks WHERE token_id=? AND ts>=? ORDER BY ts",
            (token_id, iso(since) if since else ""),
        ).fetchall()
        return [(parse_ts(r["ts"]), r["bid"], r["ask"]) for r in rows]

    # ---------- leitura ----------
    def get(self, ref: str) -> Market | None:
        ref = ref.strip()
        if ref.startswith(kalshi.PREFIX):
            col = "id"
        elif kalshi.looks_like_ticker(ref):
            col, ref = "id", kalshi.PREFIX + ref
        else:
            col = "condition_id" if ref.startswith("0x") else ("id" if ref.isdigit() else "slug")
        r = self.db.execute(f"SELECT * FROM markets WHERE {col}=? ORDER BY closed LIMIT 1", (ref,)).fetchone()
        return _from_db(r) if r else None

    def by_token(self, token_id: str) -> Market | None:
        for idx in ("$[0]", "$[1]"):
            r = self.db.execute(
                f"SELECT * FROM markets WHERE json_extract(token_ids, '{idx}')=? LIMIT 1", (token_id,)
            ).fetchone()
            if r:
                return _from_db(r)
        return None

    def open_markets(self, where: str = "", params: tuple = (), provider: str | None = None) -> list[Market]:
        """Mercados abertos do provedor ativo (ou de `provider`; "all" para os dois)."""
        provider = provider or active_provider()
        sql = "SELECT * FROM markets WHERE closed=0 AND active=1 AND archived=0"
        args: tuple = ()
        if provider != "all":
            sql += f" AND {PROVIDER_SQL}=?"
            args = (provider,)
        if where:
            sql += f" AND ({where})"
        return [_from_db(r) for r in self.db.execute(sql, args + tuple(params)).fetchall()]

    def event_markets(self, event_id: str) -> list[Market]:
        return self.open_markets("event_id=?", (event_id,), provider="all")

    def count_open(self, provider: str | None = None) -> int:
        provider = provider or active_provider()
        return self.db.execute(
            f"SELECT COUNT(*) FROM markets WHERE closed=0 AND active=1 AND {PROVIDER_SQL}=?", (provider,)
        ).fetchone()[0]

    def search(self, query: str, limit: int = 30, provider: str | None = None) -> list[Market]:
        like = f"%{query.strip()}%"
        return self.open_markets("(question LIKE ? OR event_title LIKE ? OR slug LIKE ?)", (like, like, like), provider)[:limit]

    # ---------- séries do Kalshi ----------
    def refresh_kalshi_series(self) -> int:
        rows = [
            (s.get("ticker"), s.get("category"), kalshi.num(s.get("fee_multiplier")), s.get("title"),
             json.dumps([x.get("url") for x in s.get("settlement_sources") or [] if x.get("url")]))
            for s in kalshi.series_list() if s.get("ticker")
        ]
        self.db.executemany("INSERT OR REPLACE INTO kalshi_series(ticker, category, fee_multiplier, title, sources) VALUES(?,?,?,?,?)", rows)
        self.db.commit()
        self.meta_set("kalshi_series_at", iso())
        return len(rows)

    def kalshi_series_info(self) -> dict[str, dict]:
        if self.db.execute("SELECT 1 FROM kalshi_series LIMIT 1").fetchone() is None:
            self.refresh_kalshi_series()
        return {
            r["ticker"]: {"category": r["category"], "fee_multiplier": r["fee_multiplier"], "title": r["title"],
                          "settlement_sources": [{"url": u} for u in json.loads(r["sources"] or "[]")]}
            for r in self.db.execute("SELECT * FROM kalshi_series")
        }

    def _kalshi_markets(self, raws: Iterable[dict], series: dict[str, dict]) -> list[Market]:
        return [Market.from_kalshi(raw, series.get((raw.get("event_ticker") or "").split("-")[0])) for raw in raws]

    # ---------- sincronização ----------
    def full_sweep_due(self, provider: str | None = None) -> bool:
        provider = provider or active_provider()
        key = "last_full_sweep" if provider == "polymarket" else f"last_full_sweep_{provider}"
        last = parse_ts(self.meta_get(key))
        hours = config.load().catalog.full_sweep_hours
        return last is None or (utcnow() - last).total_seconds() > hours * 3600

    def full_sweep(self) -> dict:
        """Polymarket: varro os abertos com liquidez mínima; o que sumiu da varredura sai do catálogo.

        Sem filtro são ~193 mil mercados (8,5 min, 700 MB), quase todos props de esporte sem book.
        Com liquidez >= catalog.min_liquidity fica em ~40 mil e cabe em ~2 min.
        """
        t0 = time.perf_counter()
        start = iso()
        min_liq = config.load().catalog.min_liquidity
        batch: list[Market] = []
        n = 0
        for raw in gamma.iter_markets({"closed": "false", "liquidity_num_min": min_liq}):
            batch.append(Market.from_gamma(raw))
            if len(batch) >= 1000:
                n += self.upsert(batch, seen_at=start)
                batch.clear()
        n += self.upsert(batch, seen_at=start)
        gone = self.db.execute(f"DELETE FROM markets WHERE seen_at < ? AND {PROVIDER_SQL}='polymarket'", (start,)).rowcount
        cutoff = iso(utcnow() - dt.timedelta(days=30))
        self.db.execute("DELETE FROM marks WHERE ts < ?", (cutoff,))
        self.db.commit()
        self.meta_set("last_full_sweep", start)
        return {"markets": n, "removed": gone, "seconds": round(time.perf_counter() - t0, 1)}

    def kalshi_full_sweep(self) -> dict:
        """Kalshi: todos os abertos (sem os combos), guardando só os que têm algum negócio ou as séries que eu opero."""
        t0 = time.perf_counter()
        start = iso()
        self.refresh_kalshi_series()
        series = self.kalshi_series_info()
        keep_series = set(config.load().get("kalshi", {}).get("crypto_series", []))
        batch: list[dict] = []
        n = seen = 0
        for raw in kalshi.iter_markets(status="open"):
            seen += 1
            active = (kalshi.num(raw.get("volume_24h_fp")) or 0) > 0 or (kalshi.num(raw.get("open_interest_fp")) or 0) > 0
            if active or (raw.get("event_ticker") or "").split("-")[0] in keep_series:
                batch.append(raw)
            if len(batch) >= 1000:
                n += self.upsert(self._kalshi_markets(batch, series), seen_at=start)
                batch.clear()
        n += self.upsert(self._kalshi_markets(batch, series), seen_at=start)
        gone = self.db.execute(f"DELETE FROM markets WHERE seen_at < ? AND {PROVIDER_SQL}='kalshi'", (start,)).rowcount
        self.db.commit()
        self.meta_set("last_full_sweep_kalshi", start)
        return {"markets": n, "seen": seen, "removed": gone, "seconds": round(time.perf_counter() - t0, 1)}

    def kalshi_refresh_series(self, tickers: list[str]) -> int:
        """Preço fresco das séries que o robô opera (uma consulta paginada por série)."""
        series = self.kalshi_series_info()
        n = 0
        for s in tickers:
            n += self.upsert(self._kalshi_markets(kalshi.iter_markets(series_ticker=s, status="open"), series))
        return n

    def is_empty(self, provider: str | None = None) -> bool:
        provider = provider or active_provider()
        return self.db.execute(f"SELECT 1 FROM markets WHERE {PROVIDER_SQL}=? LIMIT 1", (provider,)).fetchone() is None

    def refresh_hot(self, n: int | None = None) -> int:
        n = n or config.load().catalog.hot_markets
        raws = gamma.list_markets({"closed": "false", "order": "volume24hr", "ascending": "false"}, n)
        return self.upsert(Market.from_gamma(r) for r in raws)

    def refresh_new(self, pages: int | None = None) -> int:
        pages = pages or config.load().catalog.new_markets_pages
        raws = gamma.list_markets({"closed": "false", "order": "createdAt", "ascending": "false"}, pages * 100)
        return self.upsert(Market.from_gamma(r) for r in raws)

    def refresh_markets(self, refs: list[str]) -> int:
        """Atualizo mercados específicos (ex.: onde tenho posição) direto do provedor de cada um."""
        ids = [r for r in refs if r]
        if not ids:
            return 0
        k_ids = [i[len(kalshi.PREFIX):] for i in ids if i.startswith(kalshi.PREFIX)]
        p_ids = [i for i in ids if not i.startswith(kalshi.PREFIX)]
        n = 0
        if p_ids:
            raws = gamma.get_markets(ids=p_ids) + gamma.get_markets(ids=p_ids, closed=True)
            n += self.upsert(Market.from_gamma(r) for r in raws)
        if k_ids:
            n += self.upsert(self._kalshi_markets(kalshi.markets_by_tickers(k_ids), self.kalshi_series_info()))
        return n

    def refresh_prices(self, markets: list[Market]) -> int:
        """Bid/ask do SIM em lote: CLOB /prices no Polymarket, /markets?tickers= no Kalshi."""
        from polypredictor import exchange

        tokens = [m.yes_token for m in markets if m.yes_token]
        if not tokens:
            return 0
        prices = exchange.top_of_book(tokens)
        self.set_prices(prices)
        for m in markets:
            bid, ask = prices.get(m.yes_token, (m.best_bid, m.best_ask))
            m.best_bid, m.best_ask = bid, ask
        return len(prices)

    def sync(self, full: bool | None = None, provider: str | None = None) -> dict:
        provider = provider or active_provider()
        stats: dict = {"provider": provider}
        if provider == "kalshi":
            if full or (full is None and self.full_sweep_due("kalshi")):
                stats["full"] = self.kalshi_full_sweep()
            stats["cripto"] = self.kalshi_refresh_series(list(config.load().get("kalshi", {}).get("crypto_series", [])))
        else:
            if full or (full is None and self.full_sweep_due("polymarket")):
                stats["full"] = self.full_sweep()
            stats["hot"] = self.refresh_hot()
            stats["new"] = self.refresh_new()
        stats["open"] = self.count_open(provider)
        return stats
