"""Treinamento do modelo de cripto com o histórico do Kalshi (mercados já liquidados).

Três perguntas, todas respondidas só com o que eu sabia em cada momento (sem olhar o futuro):
1. Calibração: com o preço e a volatilidade daquele instante, a probabilidade do modelo bate com a frequência
   real? Ajusto a escala da volatilidade por antecedência (menor log loss).
2. Modelo x mercado: no mesmo instante, o bid/ask do Kalshi acertava mais ou menos que o modelo? Ajusto o peso da
   mistura modelo/mercado (menor Brier).
3. Estratégia: comprando no ask sempre que o edge líquido passa do mínimo, quanto teria dado? Escolho o edge mínimo
   pelo lucro simulado.
Treino nos dias mais antigos e valido nos mais recentes; só aplico o que melhora fora da amostra.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import math
import statistics
import time
from collections import defaultdict

from polypredictor import http
from polypredictor.apis import kalshi
from polypredictor.config import paths
from polypredictor.fees import fee_per_share
from polypredictor.pricing import mixture, p_above
from polypredictor.strategies.crypto import COINBASE, KALSHI_ASSETS, YEAR
from polypredictor.util import iso, table, utcnow

log = logging.getLogger(__name__)
TRAIN_DIR = paths.data / "train"
HORIZONS = [0.25, 0.5, 0.75, 1, 2, 3, 4, 6, 12, 23]            # horas antes do vencimento (calibração)
MKT_MINUTES = [55, 45, 30, 15]                                   # minutos antes do vencimento (modelo x mercado)
# Os mercados horários do Kalshi abrem exatamente 1 h antes do vencimento: é nessa hora que tudo acontece.
BUCKETS = [(0, 1, 1, "≤ 1 h"), (1, 3, 3, "1–3 h"), (3, 8, 8, "3–8 h"), (8, 24, 24, "8–24 h")]  # (de, até, chave, rótulo)
MIN_GAIN = 0.003  # melhora relativa mínima de log loss na validação para eu chamar de ajuste (e não de ruído)
SCALES = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.35, 1.5, 1.75, 2.0, 2.5]
WEIGHTS = [round(0.1 * i, 1) for i in range(11)]
EDGES = [0.02, 0.03, 0.04, 0.05, 0.07, 0.10]
LOT = 20  # contratos por trade simulado (a taxa do Kalshi arredonda por ordem; 1 contrato exageraria o custo)
DERIBIT = {"BTC": "BTC", "ETH": "ETH"}


# ---------------------------------------------------------------- dados
def coinbase_closes(product: str, start: int, end: int, gran: int = 300) -> dict[int, float]:
    """Fechamentos de 5 min da Coinbase (início do candle → preço de fechamento)."""
    out: dict[int, float] = {}
    cur = start
    while cur < end:
        stop = min(cur + gran * 299, end)
        rows = http.get(f"https://api.exchange.coinbase.com/products/{product}/candles",
                        params={"granularity": gran, "start": iso(dt.datetime.fromtimestamp(cur, dt.timezone.utc)),
                                "end": iso(dt.datetime.fromtimestamp(stop, dt.timezone.utc))}) or []
        for row in rows:
            out[int(row[0])] = float(row[4])
        cur = stop
        time.sleep(0.25)
    return out


def dvol_hourly(currency: str, start: int, end: int) -> dict[int, float]:
    out: dict[int, float] = {}
    cur_end = end * 1000
    while True:
        res = http.get("https://www.deribit.com/api/v2/public/get_volatility_index_data",
                       params={"currency": currency, "start_timestamp": start * 1000, "end_timestamp": cur_end, "resolution": "3600"}) or {}
        rows = (res.get("result") or {}).get("data") or []
        for ts, _o, _h, _l, c in rows:
            out[int(ts) // 1000] = float(c) / 100
        cont = (res.get("result") or {}).get("continuation")
        if not cont or not rows or cont <= start * 1000:
            return out
        cur_end = int(cont)


def _spot_at(closes: dict[int, float], t: int) -> float | None:
    # O candle que começa 5 min antes fecha exatamente em t.
    for back in range(300, 1800, 300):
        if t - back in closes:
            return closes[t - back]
    return None


def _rv24(closes: dict[int, float], t: int) -> float | None:
    """Volatilidade realizada das últimas 24 h (retornos de 5 min), anualizada."""
    xs = [closes[k] for k in range(t - 86400, t, 300) if k in closes]
    if len(xs) < 200:
        return None
    rets = [math.log(b / a) for a, b in zip(xs, xs[1:]) if a > 0 and b > 0]
    return statistics.pstdev(rets) * math.sqrt(288 * 365.25) if len(rets) > 100 else None


def _dvol_at(series: dict[int, float], t: int) -> float | None:
    for back in range(0, 4 * 3600, 3600):
        k = (t - back) // 3600 * 3600
        if k in series:
            return series[k]
    return None


def _spec(m: dict) -> tuple[str, float, float | None] | None:
    st = (m.get("strike_type") or "").lower()
    lo, hi = kalshi.num(m.get("floor_strike")), kalshi.num(m.get("cap_strike"))
    if st in ("greater", "greater_or_equal") and lo is not None:
        return "above", lo, None
    if st in ("less", "less_or_equal") and hi is not None:
        return "below", hi, None
    if st == "between" and lo is not None and hi is not None:
        return "range", lo, hi
    return None


def model_p(kind: str, k1: float, k2: float | None, S: float, T: float, sigma: float, mix) -> float:
    if kind == "above":
        return mixture(p_above, S, k1, T, sigma, mix)
    if kind == "below":
        return 1 - mixture(p_above, S, k1, T, sigma, mix)
    return max(0.0, mixture(p_above, S, k1, T, sigma, mix) - mixture(p_above, S, k2, T, sigma, mix))


def collect(series: list[str], days: int, max_markets: int, mix, say=print) -> dict:
    """Monto as amostras: calibração (todas as combinações evento × antecedência × strike perto do preço) e,
    para um subconjunto de mercados, o bid/ask histórico do Kalshi nos mesmos instantes."""
    TRAIN_DIR.mkdir(parents=True, exist_ok=True)
    (TRAIN_DIR / "candles").mkdir(exist_ok=True)
    now = int(utcnow().timestamp()) // 3600 * 3600
    start = now - days * 86400
    samples: list[dict] = []
    market_samples: list[dict] = []
    basis: list[float] = []
    for s in series:
        asset = KALSHI_ASSETS.get(s)
        if not asset:
            continue
        say(f"[{s}] baixando mercados liquidados de {days} dias…")
        markets = [m for m in kalshi.settled(s, min_close_ts=start, max_close_ts=now) if m.get("result") in ("yes", "no")]
        say(f"[{s}] {len(markets)} mercados; preço (Coinbase) e volatilidade (Deribit/realizada)…")
        closes = coinbase_closes(COINBASE[asset], start - 2 * 86400, now)
        dvol = dvol_hourly(DERIBIT[asset], start - 86400, now) if asset in DERIBIT else {}
        by_event: dict[str, list[dict]] = defaultdict(list)
        for m in markets:
            by_event[m["event_ticker"]].append(m)
        chosen: dict[str, dict] = {}
        for ev, ms in sorted(by_event.items()):
            close = int(dt.datetime.fromisoformat(ms[0]["close_time"].replace("Z", "+00:00")).timestamp())
            final = kalshi.num(ms[0].get("expiration_value"))
            spot_close = _spot_at(closes, close)
            if final and spot_close:
                basis.append((spot_close / final - 1) * 1e4)
            for h in HORIZONS:
                t = close - int(h * 3600)
                S = _spot_at(closes, t)
                sigma = _dvol_at(dvol, t) or _rv24(closes, t)
                if not S or not sigma:
                    continue
                T = h * 3600 / YEAR
                near = []
                for m in ms:
                    spec = _spec(m)
                    if not spec:
                        continue
                    kind, k1, k2 = spec
                    ref = k1 if k2 is None else (k1 + k2) / 2
                    z = abs(math.log(ref / S)) / (sigma * math.sqrt(T))
                    if z > 2.5:
                        continue  # longe demais: o modelo e o mercado dizem 0 ou 100, não ensina nada
                    samples.append({"series": s, "asset": asset, "ticker": m["ticker"], "event": ev, "close": close, "t": t, "h": h,
                                    "kind": kind, "k1": k1, "k2": k2, "S": S, "sigma": sigma, "T": T,
                                    "y": 1 if m["result"] == "yes" else 0})
                    near.append((z, m))
            # Para comparar com o mercado: os 3 strikes mais perto do preço 30 min antes (nunca pelo resultado).
            S30 = _spot_at(closes, close - 1800)
            if S30:
                ranked = []
                for m in ms:
                    spec = _spec(m)
                    if spec:
                        ref = spec[1] if spec[2] is None else (spec[1] + spec[2]) / 2
                        ranked.append((abs(math.log(ref / S30)), m))
                for _z, m in sorted(ranked, key=lambda x: x[0])[:3]:
                    chosen[m["ticker"]] = {"series": s, "close": close, "m": m}
        # Bid/ask históricos só para um subconjunto (uma chamada por mercado).
        picks = list(chosen.items())
        if len(picks) > max_markets:
            step = len(picks) / max_markets
            picks = [picks[int(i * step)] for i in range(max_markets)]
        say(f"[{s}] {sum(1 for x in samples if x['series'] == s)} amostras de calibração; candles de {len(picks)} mercados…")
        prices: dict[str, dict[int, tuple[float, float]]] = {}
        for i, (ticker, info) in enumerate(picks):
            cache = TRAIN_DIR / "candles" / f"{ticker}_1m.json"
            if cache.exists():
                raw = json.loads(cache.read_text(encoding="utf-8"))
            else:
                try:
                    raw = kalshi.candlesticks(info["series"], ticker, info["close"] - 3600, info["close"], 1)
                except Exception as exc:
                    log.warning("candles de %s falharam: %s", ticker, exc)
                    continue
                cache.write_text(json.dumps(raw), encoding="utf-8")
                kalshi.throttle()
            book = {}
            for c in raw:
                bid = kalshi.num((c.get("yes_bid") or {}).get("close_dollars"))
                ask = kalshi.num((c.get("yes_ask") or {}).get("close_dollars"))
                if bid and ask and 0 < bid < ask < 1:
                    book[int(c["end_period_ts"])] = (bid, ask)
            prices[ticker] = book
            if (i + 1) % 200 == 0:
                say(f"[{s}] candles {i + 1}/{len(picks)}")
        # Amostras modelo x mercado: bid/ask de minuto a 55/45/30/15 min do vencimento.
        for ticker, info in picks:
            book = prices.get(ticker) or {}
            spec = _spec(info["m"])
            if not book or not spec:
                continue
            for mins in MKT_MINUTES:
                t = info["close"] - mins * 60
                S = _spot_at(closes, t)
                sigma = _dvol_at(dvol, t) or _rv24(closes, t)
                if t not in book or not S or not sigma:
                    continue
                bid, ask = book[t]
                market_samples.append({"series": s, "ticker": ticker, "close": info["close"], "t": t, "h": mins / 60,
                                       "kind": spec[0], "k1": spec[1], "k2": spec[2], "S": S, "sigma": sigma,
                                       "T": mins * 60 / YEAR, "y": 1 if info["m"]["result"] == "yes" else 0, "bid": bid, "ask": ask})
    return {"samples": samples, "market": market_samples, "basis_bps": statistics.median(basis) if basis else None,
            "days": days, "series": series}


# ---------------------------------------------------------------- ajuste
def _ll(p: float, y: int) -> float:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def _bucket(h: float) -> tuple:
    return next(b for b in BUCKETS if b[0] < h <= b[1])


def fit(data: dict, mix, w_live: float = 0.7, e_live: float = 0.03) -> dict:
    xs = data["samples"]
    if not xs:
        return {"ok": False, "motivo": "sem amostras"}
    closes = sorted({x["close"] for x in xs})
    cut = closes[int(len(closes) * 0.7)]  # 70% dos vencimentos mais antigos para treinar, 30% para validar
    train = [x for x in xs if x["close"] < cut]
    valid = [x for x in xs if x["close"] >= cut]
    out: dict = {"ok": True, "amostras": len(xs), "vencimentos": len(closes), "corte": iso(dt.datetime.fromtimestamp(cut, dt.timezone.utc)),
                 "basis_bps": data.get("basis_bps"), "escalas": {}, "series": data["series"], "dias": data["days"]}

    # 1) escala da volatilidade por faixa de antecedência
    for lo, hi, key, label in BUCKETS:
        tr = [x for x in train if lo < x["h"] <= hi]
        va = [x for x in valid if lo < x["h"] <= hi]
        if len(tr) < 200 or len(va) < 50:
            out["escalas"][label] = {"k": 1.0, "n": len(tr), "nota": "poucas amostras; mantenho 1,0", "chave": key}
            continue
        loss = {k: statistics.mean(_ll(model_p(x["kind"], x["k1"], x["k2"], x["S"], x["T"], x["sigma"] * k, mix), x["y"]) for x in tr) for k in SCALES}
        best = min(loss, key=loss.get)
        v_best = statistics.mean(_ll(model_p(x["kind"], x["k1"], x["k2"], x["S"], x["T"], x["sigma"] * best, mix), x["y"]) for x in va)
        v_one = statistics.mean(_ll(model_p(x["kind"], x["k1"], x["k2"], x["S"], x["T"], x["sigma"], mix), x["y"]) for x in va)
        gain = (v_one - v_best) / v_one if v_one else 0.0
        out["escalas"][label] = {"k": best, "n": len(tr), "n_valid": len(va), "logloss_treino": loss[best], "logloss_valid": v_best,
                                 "logloss_valid_k1": v_one, "ganho": gain, "melhora": gain >= MIN_GAIN, "chave": key}

    def p_of(x):
        k = out["escalas"][_bucket(x["h"])[3]]["k"]
        return model_p(x["kind"], x["k1"], x["k2"], x["S"], x["T"], x["sigma"] * k, mix)

    # 2) modelo x mercado (só onde eu tenho o bid/ask histórico)
    mk = [x for x in data.get("market") or [] if x["ask"] - x["bid"] <= 0.10]
    mk_tr = [x for x in mk if x["close"] < cut]
    mk_va = [x for x in mk if x["close"] >= cut]
    for x in mk_tr + mk_va:
        x["p"] = p_of(x)
        x["mid"] = (x["bid"] + x["ask"]) / 2

    def brier(rows, w):
        return statistics.mean((w * r["p"] + (1 - w) * r["mid"] - r["y"]) ** 2 for r in rows)

    out["amostras_mercado"] = len(mk)
    if len(mk_tr) >= 100 and len(mk_va) >= 30:
        b = {w: brier(mk_tr, w) for w in WEIGHTS}
        w_best = min(b, key=b.get)
        out["mistura"] = {"w": w_best, "n": len(mk_tr), "n_valid": len(mk_va),
                          "brier_modelo_valid": brier(mk_va, 1.0), "brier_mercado_valid": brier(mk_va, 0.0),
                          "brier_mistura_valid": brier(mk_va, w_best), "brier_mistura_treino": b[w_best]}
    else:
        out["mistura"] = {"w": None, "n": len(mk_tr), "nota": "poucos preços históricos para comparar com o mercado"}

    # 3) edge mínimo pelo lucro simulado (primeiro instante em que o sinal aparece, por mercado)
    w_fit = out["mistura"].get("w")

    def simulate(rows, e, w):
        first: dict[str, dict] = {}
        for r in sorted(rows, key=lambda r: r["t"]):
            if r["ticker"] in first:
                continue
            p = w * r["p"] + (1 - w) * r["mid"]
            fy = fee_per_share(r["ask"], 0.07)
            fn = fee_per_share(1 - r["bid"], 0.07)
            ey, en = p - r["ask"] - fy, (1 - p) - (1 - r["bid"]) - fn
            if max(ey, en) < e:
                continue
            if ey >= en:
                cost = r["ask"] + math.ceil(fy * LOT * 100 - 1e-9) / 100 / LOT
                pnl = r["y"] - cost
            else:
                cost = (1 - r["bid"]) + math.ceil(fn * LOT * 100 - 1e-9) / 100 / LOT
                pnl = (1 - r["y"]) - cost
            first[r["ticker"]] = {"pnl": pnl, "cost": cost}
        n = len(first)
        tot = sum(v["pnl"] for v in first.values())
        cost = sum(v["cost"] for v in first.values())
        return {"n": n, "pnl": tot, "roi": tot / cost if cost else None, "acerto": sum(v["pnl"] > 0 for v in first.values()) / n if n else None}

    if w_fit is not None:
        sims = {e: (simulate(mk_tr, e, w_fit), simulate(mk_va, e, w_fit)) for e in EDGES}
        ok = {e: v for e, v in sims.items() if v[0]["n"] >= 20 and (v[0]["roi"] or 0) > 0}
        e_best = max(ok, key=lambda e: ok[e][0]["pnl"]) if ok else None
        out["edge"] = {"melhor": e_best, "w": w_fit, "tabela": {str(e): {"treino": v[0], "valid": v[1]} for e, v in sims.items()}}
        # O que a configuração que está rodando agora teria feito nesses mesmos dias.
        live = {e: (simulate(mk_tr, e, w_live), simulate(mk_va, e, w_live)) for e in EDGES}
        out["config_atual"] = {"w": w_live, "edge": e_live, "tabela": {str(e): {"treino": v[0], "valid": v[1]} for e, v in live.items()}}
    return out


def recommended_changes(res: dict) -> dict:
    """O que eu mudaria na config — só o que melhorou fora da amostra."""
    changes: dict = {}
    esc = res.get("escalas") or {}
    if any(v.get("melhora") for v in esc.values()):
        changes["strategies.crypto.vol_scale_by_hours"] = [[v["chave"], v["k"] if v.get("melhora") else 1.0] for v in esc.values()]
    mix = res.get("mistura") or {}
    if mix.get("w") is not None and mix["brier_mistura_valid"] < min(mix["brier_mercado_valid"], mix["brier_modelo_valid"]):
        changes["strategies.crypto.model_weight"] = mix["w"]
    e = (res.get("edge") or {}).get("melhor")
    if e is not None:
        v = res["edge"]["tabela"][str(e)]["valid"]
        if v["n"] >= 10 and (v["roi"] or 0) > 0:
            changes["strategies.crypto.min_edge"] = e
    return changes


def report(res: dict) -> str:
    if not res.get("ok"):
        return f"# Treinamento de cripto (Kalshi)\n\nSem resultado: {res.get('motivo')}"
    lines = [
        "# Treinamento de cripto (Kalshi)",
        f"{res['amostras']:,} amostras de {res['vencimentos']} vencimentos ({', '.join(res['series'])}, últimos {res['dias']} dias). "
        f"Treino antes de {res['corte'][:16].replace('T', ' ')} UTC, validação depois.",
        f"Diferença mediana entre o preço da Coinbase e o índice de liquidação do Kalshi no vencimento: "
        f"{res['basis_bps']:+.1f} bps." if res.get("basis_bps") is not None else "",
        "",
        "## 1. Escala da volatilidade (calibração contra o resultado real)",
    ]
    rows = []
    for label, v in res["escalas"].items():
        if "logloss_valid" in v:
            rows.append([label, v["n"], v.get("n_valid", "-"), f"{v['k']:.2f}", f"{v['logloss_valid_k1']:.4f}", f"{v['logloss_valid']:.4f}",
                         f"{v['ganho']:+.2%}", "sim" if v["melhora"] else "não"])
        else:
            rows.append([label, v["n"], "-", "1.00", "-", "-", "-", v.get("nota", "")])
    lines.append(table(rows, ["Antecedência", "Amostras treino", "Amostras validação", "Escala ajustada", "Log loss validação (escala 1,0)",
                              "Log loss validação (ajustada)", "Ganho", f"Melhorou ≥ {MIN_GAIN:.1%}?"]))
    mix = res.get("mistura") or {}
    lines += ["", f"## 2. Modelo x mercado (bid/ask de minuto do Kalshi a {', '.join(map(str, MKT_MINUTES))} min do vencimento)"]
    if mix.get("w") is not None:
        lines.append(table([[mix["n"], mix["n_valid"], f"{mix['brier_modelo_valid']:.4f}", f"{mix['brier_mercado_valid']:.4f}", f"{mix['w']:.1f}", f"{mix['brier_mistura_valid']:.4f}"]],
                           ["Amostras treino", "Amostras validação", "Brier modelo", "Brier mercado", "Peso do modelo ajustado", "Brier mistura"]))
    else:
        lines.append(mix.get("nota", "sem dados"))
    live = res.get("config_atual") or {}
    if live:
        lines += ["", f"## 3. O que a configuração atual teria feito (peso do modelo {live['w']}, 1 trade por mercado, no ask, com taxa)"]
        rows = []
        for e, v in live["tabela"].items():
            t, va = v["treino"], v["valid"]
            mark = " ← em uso" if abs(float(e) - live["edge"]) < 1e-9 else ""
            rows.append([f"{e}{mark}", t["n"], f"{t['pnl']:+.2f}", f"{t['roi']:+.1%}" if t["roi"] is not None else "-",
                         f"{t['acerto']:.0%}" if t["acerto"] is not None else "-",
                         va["n"], f"{va['pnl']:+.2f}", f"{va['roi']:+.1%}" if va["roi"] is not None else "-"])
        lines.append(table(rows, ["Edge mínimo", "Trades treino", "PnL treino (US$/contrato)", "ROI treino", "Acerto treino",
                                  "Trades validação", "PnL validação", "ROI validação"]))
    edge = res.get("edge") or {}
    if edge:
        lines += ["", f"## 4. Edge mínimo com o peso ajustado ({edge.get('w')})"]
        rows = []
        for e, v in edge["tabela"].items():
            t, va = v["treino"], v["valid"]
            rows.append([e, t["n"], f"{t['pnl']:+.2f}", f"{t['roi']:+.1%}" if t["roi"] is not None else "-",
                         va["n"], f"{va['pnl']:+.2f}", f"{va['roi']:+.1%}" if va["roi"] is not None else "-"])
        lines.append(table(rows, ["Edge mínimo", "Trades treino", "PnL treino (US$/contrato)", "ROI treino", "Trades validação", "PnL validação", "ROI validação"]))
        lines.append(f"Melhor no treino: {edge['melhor'] if edge['melhor'] is not None else 'nenhum com ROI > 0'}.")
    changes = recommended_changes(res)
    lines += ["", "## Recomendação"]
    lines += [f"- `{k}` = {json.dumps(v)}" for k, v in changes.items()] or ["- Nada muda: nenhum ajuste melhorou fora da amostra."]
    return "\n".join(x for x in lines if x is not None)


def run(days: int = 14, series: list[str] | None = None, max_markets: int = 1200, say=print, reuse_hours: float = 6) -> dict:
    from polypredictor import config

    s = config.load().strategies.crypto
    mix = [tuple(x) for x in s.vol_mixture]
    series = series or ["KXBTCD", "KXETHD"]
    TRAIN_DIR.mkdir(parents=True, exist_ok=True)
    cache = TRAIN_DIR / f"samples_{'-'.join(series)}_{days}d.json"
    data = None
    if cache.exists() and time.time() - cache.stat().st_mtime < reuse_hours * 3600:
        data = json.loads(cache.read_text(encoding="utf-8"))
        say(f"reaproveitando as amostras de {cache.name}")
    if data is None:
        data = collect(series, days, max_markets, mix, say)
        cache.write_text(json.dumps(data), encoding="utf-8")
    res = fit(data, mix, float(s.get("model_weight", 0.7)), float(s.get("min_edge", 0.03)))
    res["gerado"] = iso()
    TRAIN_DIR.mkdir(parents=True, exist_ok=True)
    (TRAIN_DIR / "result.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    return res
