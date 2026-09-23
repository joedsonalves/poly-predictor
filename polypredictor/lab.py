"""Laboratório de edge: previsões sombra de todo mercado que as estratégias quantitativas avaliam.

A cada tick eu guardo, por mercado e por fatia de 3 horas, a probabilidade do modelo (crua e misturada com o mercado) e o
book (bid/ask). Quando o mercado resolve, comparo o Brier do modelo com o Brier do próprio mercado (meio do
spread) e simulo o que teria acontecido se eu comprasse 1 share em cada sinal acima do edge mínimo. Isso prova —
ou derruba — um modelo em poucos dias e em milhares de mercados, sem gastar a banca de paper.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
from collections import defaultdict

from polypredictor import config
from polypredictor.config import paths
from polypredictor.fees import fee_per_share
from polypredictor.util import iso, table, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS preds (
  strategy TEXT NOT NULL,
  market_id TEXT NOT NULL,
  slot TEXT NOT NULL,            -- fatia de 3 h (AAAA-MM-DDTHH): no máximo uma previsão por mercado por fatia
  ts TEXT NOT NULL,
  p_model REAL,                  -- prob do SIM pelo modelo puro
  p_blend REAL,                  -- prob do SIM misturada com o mercado (é a que decide o trade)
  bid REAL, ask REAL,            -- book do SIM no momento
  fee_rate REAL, fee_exp REAL,
  lead_h REAL,                   -- horas até o fim do mercado
  end_date TEXT,
  label TEXT,
  PRIMARY KEY (strategy, market_id, slot)
);
CREATE INDEX IF NOT EXISTS ix_preds_market ON preds(market_id);
CREATE TABLE IF NOT EXISTS outcomes (
  market_id TEXT PRIMARY KEY,
  yes REAL,                      -- pagamento final do SIM (0, 0.5 ou 1); NULL = conferido e ainda aberto
  checked_at TEXT,
  resolved_at TEXT
);
"""
SLOT_HOURS = 3  # ~27 mil previsões por dia; hora a hora seriam ~80 mil
LEAD_BUCKETS = [(0, 6, "< 6 h"), (6, 24, "6–24 h"), (24, 72, "1–3 d"), (72, 1e9, "> 3 d")]


def connect() -> sqlite3.Connection:
    paths.ensure()
    db = sqlite3.connect(paths.data / "lab.sqlite", timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db


def record(results, now: dt.datetime | None = None, db: sqlite3.Connection | None = None) -> int:
    """Guardo as previsões que as estratégias deixaram em Result.preds."""
    now = now or utcnow()
    slot = f"{now:%Y-%m-%d}T{now.hour // SLOT_HOURS * SLOT_HOURS:02d}"
    rows = []
    streams = []
    for r in results:
        streams.append((r.name, getattr(r, "preds", [])))
        streams += list((getattr(r, "variants", None) or {}).items())
    for name, preds in streams:
        for m, p_model, p_blend in preds:
            # Sem book dos dois lados o mercado já fechou (o catálogo às vezes demora a saber): não serve de teste.
            if m.end_date is None or m.best_bid is None or m.best_ask is None:
                continue
            rows.append((
                name, m.id, slot, iso(now), p_model, p_blend, m.best_bid, m.best_ask, m.fee_rate, m.fee_exponent,
                round((m.end_date - now).total_seconds() / 3600, 2), iso(m.end_date), (m.label or "")[:160],
            ))
    if not rows:
        return 0
    own = db is None
    db = db or connect()
    db.executemany(
        "INSERT OR REPLACE INTO preds(strategy, market_id, slot, ts, p_model, p_blend, bid, ask, fee_rate, fee_exp, lead_h, end_date, label) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    db.commit()
    if own:
        db.close()
    return len(rows)


def _final_yes(raw: dict) -> float | None:
    from polypredictor.models import Market

    m = Market.from_gamma(raw)
    if not m.closed or not m.outcome_prices:
        return None
    p = m.outcome_prices[0]
    return p if abs(p * 2 - round(p * 2)) < 1e-6 else None


def resolve(limit: int = 400, recheck_hours: float = 2.0, db: sqlite3.Connection | None = None) -> dict:
    """Busco o resultado dos mercados vencidos (no máximo `limit` por tick, cada um a cada `recheck_hours`)."""
    from polypredictor.apis import gamma

    own = db is None
    db = db or connect()
    now = utcnow()
    due = [r["market_id"] for r in db.execute(
        """SELECT p.market_id FROM preds p LEFT JOIN outcomes o ON o.market_id = p.market_id
           WHERE p.end_date < ? AND (o.market_id IS NULL OR (o.yes IS NULL AND o.checked_at < ?))
           GROUP BY p.market_id ORDER BY MIN(p.end_date) LIMIT ?""",
        (iso(now - dt.timedelta(minutes=30)), iso(now - dt.timedelta(hours=recheck_hours)), limit),
    )]
    from polypredictor import exchange

    resolved = 0
    for i in range(0, len(due), 50):
        chunk = due[i : i + 50]
        k_chunk = [m for m in chunk if exchange.is_kalshi(m)]
        p_chunk = [m for m in chunk if not exchange.is_kalshi(m)]
        found = {str(raw.get("id")): raw for raw in gamma.get_markets(ids=p_chunk, closed=True)} if p_chunk else {}
        k_paid = exchange.kalshi_payouts([m[2:] for m in k_chunk]) if k_chunk else {}
        for mid in chunk:
            if exchange.is_kalshi(mid):
                yes = k_paid.get(mid[2:])
            else:
                yes = _final_yes(found[mid]) if mid in found else None
            db.execute(
                "INSERT OR REPLACE INTO outcomes(market_id, yes, checked_at, resolved_at) VALUES(?,?,?,?)",
                (mid, yes, iso(now), iso(now) if yes is not None else None),
            )
            resolved += yes is not None
    # Guardo 60 dias de previsão; é o meu conjunto de dados.
    db.execute("DELETE FROM preds WHERE ts < ?", (iso(now - dt.timedelta(days=60)),))
    db.commit()
    if own:
        db.close()
    return {"conferidos": len(due), "resolvidos": resolved}


def _side_trade(p: float, bid: float | None, ask: float | None, rate: float, exp: float, min_edge: float):
    """Replico a decisão das estratégias: compro o lado com maior edge líquido, se passar do mínimo."""
    best = None
    if ask and 0 < ask < 1:
        e = p - ask - fee_per_share(ask, rate, exp)
        best = ("SIM", ask, e)
    if bid and 0 < bid < 1:
        price = 1 - bid
        e = (1 - p) - price - fee_per_share(price, rate, exp)
        if best is None or e > best[2]:
            best = ("NÃO", price, e)
    return best if best and best[2] >= min_edge else None


def scores(db: sqlite3.Connection | None = None, since_days: float = 30) -> list[dict]:
    """Brier do modelo x mercado e trades simulados, por estratégia e por antecedência."""
    own = db is None
    db = db or connect()
    cfg = config.load().strategies
    rows = db.execute(
        """SELECT p.*, o.yes FROM preds p JOIN outcomes o ON o.market_id = p.market_id
           WHERE o.yes IS NOT NULL AND p.ts >= ? ORDER BY p.ts""",
        (iso(utcnow() - dt.timedelta(days=since_days)),),
    ).fetchall()
    if own:
        db.close()
    acc: dict[tuple[str, str], dict] = defaultdict(lambda: {"n": 0, "markets": set(), "bm": 0.0, "bb": 0.0, "bk": 0.0})
    trades: dict[str, dict] = defaultdict(lambda: {"n": 0, "pnl": 0.0, "cost": 0.0, "wins": 0})
    traded: set[tuple[str, str]] = set()
    for r in rows:
        bid, ask, y = r["bid"], r["ask"], r["yes"]
        if bid is None or ask is None or ask - bid > 0.2 or r["p_model"] is None:
            continue  # sem book decente não existe "preço do mercado" para comparar
        mid = (bid + ask) / 2
        bucket = next(label for lo, hi, label in LEAD_BUCKETS if lo <= max(r["lead_h"] or 0, 0) < hi)
        for key in ((r["strategy"], "todas"), (r["strategy"], bucket)):
            a = acc[key]
            a["n"] += 1
            a["markets"].add(r["market_id"])
            a["bm"] += (r["p_model"] - y) ** 2
            a["bb"] += ((r["p_blend"] if r["p_blend"] is not None else r["p_model"]) - y) ** 2
            a["bk"] += (mid - y) ** 2
        # Trade simulado: a primeira fatia em que o sinal passa do edge mínimo, 1 share.
        k = (r["strategy"], r["market_id"])
        if k in traded:
            continue
        sc = cfg.get(r["strategy"].split(":")[0], {})  # variante usa o edge mínimo da estratégia-mãe
        t = _side_trade(r["p_blend"] if r["p_blend"] is not None else r["p_model"], bid, ask, r["fee_rate"] or 0.0,
                        r["fee_exp"] or 1.0, float(sc.get("min_edge", 0.05)))
        if t is None:
            continue
        traded.add(k)
        side, price, _edge = t
        payout = y if side == "SIM" else 1 - y
        cost = price + fee_per_share(price, r["fee_rate"] or 0.0, r["fee_exp"] or 1.0)
        s = trades[r["strategy"]]
        s["n"] += 1
        s["cost"] += cost
        s["pnl"] += payout - cost
        s["wins"] += payout - cost > 0
    out = []
    for (strategy, bucket), a in sorted(acc.items(), key=lambda kv: (kv[0][0], kv[0][1] != "todas", kv[0][1])):
        n = a["n"]
        t = trades.get(strategy, {}) if bucket == "todas" else {}
        out.append({
            "strategy": strategy, "bucket": bucket, "n": n, "markets": len(a["markets"]),
            "brier_model": a["bm"] / n, "brier_blend": a["bb"] / n, "brier_market": a["bk"] / n,
            # > 0: modelo melhor que o mercado. Com o mercado quase perfeito (preços colados em 0/1) a razão explode.
            "skill": 1 - a["bm"] / a["bk"] if a["bk"] / n > 1e-4 else None,
            "trades": t.get("n"), "trade_pnl": t.get("pnl"), "trade_roi": (t["pnl"] / t["cost"]) if t.get("cost") else None,
            "trade_hit": (t["wins"] / t["n"]) if t.get("n") else None,
        })
    return out


def summary(db: sqlite3.Connection | None = None) -> dict:
    own = db is None
    db = db or connect()
    total = db.execute("SELECT COUNT(*), COUNT(DISTINCT market_id), MIN(ts) FROM preds").fetchone()
    res = db.execute("SELECT COUNT(*) FROM outcomes WHERE yes IS NOT NULL").fetchone()[0]
    if own:
        db.close()
    return {"predictions": total[0], "markets": total[1], "since": total[2], "resolved_markets": res}


def lab_view() -> str:
    s = summary()
    rows = scores()
    lines = [
        "# Laboratório de edge",
        f"{s['predictions']:,} previsões em {s['markets']:,} mercados desde {(s['since'] or '-')[:16].replace('T', ' ')} UTC; "
        f"{s['resolved_markets']:,} mercados já resolvidos.",
        "",
    ]
    if not rows:
        lines.append("Ainda sem mercados resolvidos com previsão registrada (os primeiros resolvem em ~1 dia).")
    else:
        lines.append(table(
            [[r["strategy"], r["bucket"], r["n"], r["markets"], f"{r['brier_model']:.4f}", f"{r['brier_blend']:.4f}", f"{r['brier_market']:.4f}",
              f"{r['skill']:+.1%}" if r["skill"] is not None else "-",
              r["trades"] if r["trades"] is not None else "", f"{r['trade_pnl']:+.2f}" if r["trade_pnl"] is not None else "",
              f"{r['trade_roi']:+.1%}" if r["trade_roi"] is not None else ""] for r in rows],
            ["Estratégia", "Antecedência", "Previsões", "Mercados", "Brier modelo", "Brier misturado", "Brier mercado", "Habilidade",
             "Trades simulados", "PnL (US$/share)", "ROI"],
        ))
    lines += [
        "",
        "- **Habilidade** = 1 − Brier modelo / Brier mercado. Positiva e estável = o modelo sabe algo que o preço não sabe.",
        "- **Trades simulados**: 1 share na primeira fatia de 3 h em que o sinal passou do edge mínimo da estratégia, comprando no ask, com taxa.",
        "- Regra para religar a execução automática: habilidade > 0 e ROI simulado > 0 com pelo menos 300 previsões resolvidas.",
    ]
    return "\n".join(lines)
