"""Clima: temperatura máxima/mínima diária por cidade, resolvida pela estação METAR do aeroporto.

Para cada evento (cidade + dia) eu monto a distribuição do extremo do dia (clima v2, 23/09/2026):
- fontes: cada modelo determinístico da Open-Meteo (ECMWF, GFS, ICON, UKMO; o best_match só entra se não for
  cópia de outro) e, nos EUA, a previsão horária oficial da NWS — que é a que o mercado segue de perto;
- correção por fonte: o viés de cada modelo nesta estação (máxima/mínima observada no METAR − prevista, mediana
  dos últimos ~14 dias). Antes eu tirava a média das séries e corrigia depois; a média achata o pico e a máxima
  saía ~2,5°F fria;
- ajuste intradiário: no próprio dia, o erro que o modelo está cometendo agora (METAR mais recente − previsto
  para aquela hora) persiste e vai decaindo nas horas seguintes;
- combinação: média ponderada pelo inverso da variância do erro de cada fonte; a incerteza junta o erro
  histórico, a antecedência e a divergência entre as fontes; o ensemble global dá o formato da distribuição;
- observação: o extremo já registrado hoje limita a máxima por baixo e a mínima por cima.
Máxima final = max(observado, futuro) → P(final < t) = 1[obs < t] · Φ((t − x)/sd), média sobre os membros.

A Open-Meteo gratuita limita ~10 mil chamadas/dia, então eu guardo previsões em cache por 1 hora e o viés por
estação por 1 dia.
"""
from __future__ import annotations

import calendar
import datetime as dt
import json
import math
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from polypredictor.apis import external
from polypredictor.config import paths
from polypredictor.models import Market
from polypredictor.pricing import norm_cdf
from polypredictor.strategies.base import Context, Result, Signal, best_side, blend, token_probs
from polypredictor.util import parse_ts, utcnow

TITLE_RE = re.compile(r"(Highest|Lowest) temperature in (.+?) on (\w+) (\d{1,2})\??", re.I)
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
INF = float("inf")
FORECAST_TTL = 3600
CACHE_DIR = paths.data / "cache" / "weather"
LEAD_FACTOR = [1.0, 1.25, 1.5, 1.8]  # o erro histórico (medido no dia) cresce com a antecedência


@dataclass
class Bucket:
    lo: float  # borda inferior contínua (ex.: 79.5); -inf se aberta
    hi: float  # borda superior contínua; +inf se aberta
    unit: str


def parse_bucket(title: str) -> Bucket | None:
    t = title.replace("º", "°").replace("−", "-").strip()
    if mm := re.match(r"(-?\d+)\s*°?\s*([FC])\s+or\s+(?:below|lower|less)", t, re.I):
        return Bucket(-INF, int(mm[1]) + 0.5, mm[2].upper())
    if mm := re.match(r"(-?\d+)\s*°?\s*([FC])\s+or\s+(?:higher|above|more)", t, re.I):
        return Bucket(int(mm[1]) - 0.5, INF, mm[2].upper())
    if mm := re.match(r"(-?\d+)\s*[-–]\s*(-?\d+)\s*°?\s*([FC])", t, re.I):
        return Bucket(int(mm[1]) - 0.5, int(mm[2]) + 0.5, mm[3].upper())
    if mm := re.match(r"(-?\d+)\s*°?\s*([FC])$", t, re.I):
        return Bucket(int(mm[1]) - 0.5, int(mm[1]) + 0.5, mm[2].upper())
    return None


def parse_station(description: str) -> str | None:
    if mm := re.search(r"timeseries\?site=([A-Za-z0-9]{4})\b", description):
        return mm[1].upper()
    if mm := re.search(r"wunderground\.com/history/\w+/[\w/-]*?/([A-Za-z0-9]{4})\b", description):
        return mm[1].upper()
    return None


def parse_event(m: Market) -> tuple[str, str, dt.date] | None:
    mm = TITLE_RE.search(m.event_title or m.question)
    if not mm or not m.end_date:
        return None
    month = MONTHS.get(mm[3].lower())
    if not month:
        return None
    year = m.end_date.year
    date = dt.date(year, month, int(mm[4]))
    if (date - m.end_date.date()).days > 180:  # virada de ano
        date = date.replace(year=year - 1)
    kind = "high" if mm[1].lower().startswith("high") else "low"
    return kind, mm[2], date


def c_to(unit: str, c: float) -> float:
    return c * 9 / 5 + 32 if unit == "F" else c


def bucket_prob(bucket: Bucket, members: list[float], obs: float | None, sd: float, kind: str) -> float:
    """Probabilidade do extremo final cair no bucket, dada a previsão futura (membros) e o observado."""
    if not members:
        # Dia encerrado: o valor final é o observado (com um fio de incerteza de arredondamento).
        if obs is None:
            return 0.0
        members, sd, obs = [obs], 0.2, None

    def cdf_final(t: float, x: float) -> float:
        # P(final < t)
        if t == INF:
            return 1.0
        if t == -INF:
            return 0.0
        if kind == "high":
            if obs is not None and obs >= t:
                return 0.0
            return norm_cdf((t - x) / sd)
        # mínima: final = min(obs, Y) → P(final < t) = 1 - P(obs >= t)·P(Y >= t)
        if obs is not None and obs < t:
            return 1.0
        return norm_cdf((t - x) / sd)

    p = sum(cdf_final(bucket.hi, x) - cdf_final(bucket.lo, x) for x in members) / len(members)
    return min(max(p, 0.0), 1.0)


def combine(sources: dict[str, tuple[float, float]], sd_floor: float) -> tuple[float, float, float]:
    """Junto as fontes {nome: (centro corrigido, erro típico)} → (centro, erro combinado, divergência).

    Pondero pelo inverso da variância. Os erros dos modelos são muito correlacionados, então o erro combinado
    não cai com √n: uso a média ponderada das variâncias com um desconto modesto de 15%.
    """
    ws = {k: 1.0 / max(sd, sd_floor) ** 2 for k, (_c, sd) in sources.items()}
    total = sum(ws.values())
    center = sum(ws[k] * c for k, (c, _sd) in sources.items()) / total
    spread = math.sqrt(sum(ws[k] * (c - center) ** 2 for k, (c, _sd) in sources.items()) / total)
    err = 0.85 * math.sqrt(sum(ws[k] * max(sd, sd_floor) ** 2 for k, (_c, sd) in sources.items()) / total)
    return center, err, spread


def _read_cache(name: str, ttl: float | None = None, day: str | None = None):
    path = CACHE_DIR / name
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if ttl is not None and utcnow().timestamp() - data.get("_ts", 0) > ttl:
        return None
    if day is not None and data.get("_day") != day:
        return None
    return data


def _write_cache(name: str, data: dict, day: str | None = None) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    data = {**data, "_ts": utcnow().timestamp(), "_day": day}
    (CACHE_DIR / name).write_text(json.dumps(data), encoding="utf-8")


def _obs_series(records: list[dict], tz: ZoneInfo, unit: str) -> list[tuple[dt.datetime, float]]:
    """METARs de rotina (os que a resolução usa) em horário local, ordenados."""
    out = []
    for o in records:
        if o.get("temp") is None or o.get("metarType", "METAR") != "METAR":
            continue
        t = dt.datetime.fromtimestamp(o.get("obsTime", 0), dt.timezone.utc).astimezone(tz)
        out.append((t, c_to(unit, float(o["temp"]))))
    return sorted(out)


def _local_obs(records: list[dict], tz: ZoneInfo, unit: str) -> dict[dt.date, list[float]]:
    by_day: dict[dt.date, list[float]] = defaultdict(list)
    for t, v in _obs_series(records, tz, unit):
        by_day[t.date()].append(v)
    return by_day


def _at(series: list[tuple[dt.datetime, float]], when: dt.datetime) -> float | None:
    """Valor interpolado da série horária no instante `when`."""
    for (t0, v0), (t1, v1) in zip(series, series[1:]):
        if t0 <= when <= t1:
            span = (t1 - t0).total_seconds() or 1.0
            return v0 + (v1 - v0) * (when - t0).total_seconds() / span
    return None


class WeatherStrategy:
    name = "weather"
    providers = ("polymarket",)  # no Kalshi o clima resolve pelo weather.com/NWS CLI: falta mapear as estações

    def __init__(self):
        self._obs: dict[str, list[dict]] = {}

    # ---------- dados ----------
    def station(self, ctx: Context, icao: str) -> dict | None:
        key = f"station:{icao}"
        info = ctx.catalog.meta_get(key)
        if info is None:
            try:
                raw = external.station_info(icao)
            except Exception:
                raw = None
            if not raw:
                return None
            info = {"lat": raw["lat"], "lon": raw["lon"], "name": raw.get("site")}
            ctx.catalog.meta_set(key, info)
        return info

    def load_obs(self, icaos: list[str]) -> None:
        """Um único pedido de METAR para várias estações (em lotes de 25)."""
        for i in range(0, len(icaos), 25):
            chunk = icaos[i : i + 25]
            try:
                for rec in external.metars(chunk, hours=48):
                    self._obs.setdefault(str(rec.get("icaoId", "")).upper(), []).append(rec)
            except Exception:
                pass
            for icao in chunk:
                self._obs.setdefault(icao, [])

    def forecast(self, icao: str, lat: float, lon: float, unit: str, days: int) -> dict:
        """Série horária de cada modelo (14 dias passados para medir viés + os próximos dias) e o ensemble."""
        name = f"{icao}_{unit}_fc2.json"
        cached = _read_cache(name, ttl=FORECAST_TTL)
        if cached:
            return cached
        det = external.deterministic(lat, lon, unit, days, past_days=14)
        try:
            ens = external.ensemble(lat, lon, unit, days)
        except Exception:
            ens = {}
        models = {}
        for k, v in det["hourly"].items():
            if k.startswith("temperature_2m"):
                models[k.replace("temperature_2m_", "").replace("temperature_2m", "best_match")] = v
        # O best_match é um dos outros modelos (GFS nos EUA, ICON na Alemanha…); contar duas vezes enviesa.
        bm = models.get("best_match")
        if bm is not None and any(k != "best_match" and v == bm for k, v in models.items()):
            models.pop("best_match")
        data = {
            "tz": det.get("timezone") or "UTC",
            "det_time": det["hourly"]["time"],
            "models": models,
            "ens_time": (ens.get("hourly") or {}).get("time", []),
            "ens": {k: v for k, v in (ens.get("hourly") or {}).items() if k.startswith("temperature_2m")},
        }
        _write_cache(name, data)
        return data

    def station_bias(self, icao: str, unit: str, fc: dict, tz: ZoneInfo) -> dict[str, dict]:
        """Viés (observado − previsto) e erro típico da máxima e da mínima diárias, por modelo; 1x por dia."""
        today = utcnow().astimezone(tz).date()
        name = f"{icao}_{unit}_bias2.json"
        cached = _read_cache(name, day=today.isoformat())
        if cached:
            return cached.get("models", {})
        obs = _local_obs(external.metars(icao, hours=360) or [], tz, unit)
        out: dict[str, dict] = {}
        for model, values in fc["models"].items():
            by_day: dict[dt.date, list[float]] = defaultdict(list)
            for t, v in zip(fc["det_time"], values):
                if v is not None:
                    by_day[dt.date.fromisoformat(t[:10])].append(v)
            err_hi, err_lo = [], []
            for day, temps in obs.items():
                if day >= today or len(temps) < 18 or len(by_day.get(day, [])) < 20:
                    continue
                err_hi.append(max(temps) - max(by_day[day]))
                err_lo.append(min(temps) - min(by_day[day]))
            stats = {"n": len(err_hi)}
            for kind, errs in (("high", err_hi), ("low", err_lo)):
                stats[f"bias_{kind}"] = statistics.median(errs) if len(errs) >= 3 else 0.0
                stats[f"sd_{kind}"] = statistics.stdev(errs) if len(errs) >= 4 else None
            out[model] = stats
        _write_cache(name, {"models": out}, day=today.isoformat())
        return out

    def nws(self, ctx: Context, icao: str, lat: float, lon: float, unit: str, tz: ZoneInfo) -> list[tuple[dt.datetime, float]]:
        """Previsão horária oficial da NWS (só estações dos EUA), em horário local e na unidade do mercado."""
        name = f"{icao}_nws.json"
        cached = _read_cache(name, ttl=FORECAST_TTL)
        if not cached:
            key = f"nwsgrid:{icao}"
            url = ctx.catalog.meta_get(key)
            if url is None:
                url = external.nws_grid_url(lat, lon) or ""
                ctx.catalog.meta_set(key, url)
            cached = {"hourly": external.nws_hourly(url) if url else []}
            _write_cache(name, cached)
        out = []
        for t, c in cached.get("hourly", []):
            ts = parse_ts(t)
            if ts is not None:
                out.append((ts.astimezone(tz), c_to(unit, c)))
        return sorted(out)

    # ---------- estratégia ----------
    def run(self, ctx: Context) -> Result:
        s = ctx.scfg("weather")
        res = Result(self.name)
        events: dict[str, list[tuple[Market, Bucket]]] = defaultdict(list)
        for m in ctx.catalog.open_markets("fee_type LIKE 'weather%' AND accepting_orders=1 AND event_title LIKE '%temperature in%'"):
            b = parse_bucket(m.group_title)
            if b:
                events[m.event_id].append((m, b))
        res.stats["eventos"] = len(events)
        if not events:
            return res
        ctx.catalog.refresh_prices([m for v in events.values() for m, _ in v])
        stations = sorted({st for v in events.values() if (st := parse_station(v[0][0].description))})
        self.load_obs(stations)
        skipped: dict[str, int] = defaultdict(int)
        best_edge = None
        max_dis = float(s.get("max_disagreement", 1.0))
        for items in events.values():
            head = items[0][0]
            parsed = parse_event(head)
            icao = parse_station(head.description)
            if not parsed or not icao:
                skipped["sem estação/data"] += 1
                continue
            kind, city, date = parsed
            unit = items[0][1].unit
            try:
                out = self.event_probs(ctx, icao, unit, kind, date, [b for _, b in items], s)
            except Exception as exc:
                res.errors.append(f"{city} {date}: {type(exc).__name__}: {exc}")
                continue
            if out is None:
                skipped["fora da janela"] += 1
                continue
            probs, info = out
            for vname, vprobs in info.pop("variants", {}).items():
                for (m, _b), pv in zip(items, vprobs):
                    res.variants.setdefault(f"weather:{vname}", []).append((m, pv, pv))
            for (m, _b), p_model in zip(items, probs):
                p = blend(p_model, m, float(s.get("model_weight", 0.5)))
                res.probs.update(token_probs(m, p))
                res.preds.append((m, p_model, p))
                side = best_side(m, p)
                if not side:
                    continue
                outcome, price, prob, edge = side
                best_edge = edge if best_edge is None else max(best_edge, edge)
                if edge < s.min_edge or not s.min_price <= price <= s.max_price:
                    continue
                # Discordância gigante com um mercado afiado quase sempre é erro meu (estação, fuso, modelo):
                # não aposto, mas o laboratório continua registrando para eu descobrir.
                if m.best_bid is not None and m.best_ask is not None and abs(p_model - (m.best_bid + m.best_ask) / 2) > max_dis:
                    skipped["discordância grande demais"] += 1
                    continue
                res.signals.append(
                    Signal(
                        strategy=self.name,
                        market=m,
                        outcome=outcome,
                        kind="trade",
                        model_prob=prob,
                        price=price,
                        edge=edge,
                        score=edge,
                        auto=bool(s.auto_execute) and info["confiavel"],
                        reason=f"{city} {date:%d/%m} {'máx' if kind == 'high' else 'mín'} {m.group_title}: modelo {p_model:.1%} → misturado {p:.1%} vs {outcome} a {price * 100:.1f}¢ ({info['resumo']})",
                        details={"p_yes": p, "p_model": p_model, "station": icao, **info},
                    )
                )
        res.stats["pulados"] = dict(skipped)
        res.stats["melhor_edge"] = round(best_edge, 3) if best_edge is not None else None
        res.signals.sort(key=lambda x: -(x.edge or 0))
        return res

    def event_probs(self, ctx: Context, icao: str, unit: str, kind: str, date: dt.date, buckets: list[Bucket], s):
        st = self.station(ctx, icao)
        if not st:
            raise ValueError(f"estação {icao} sem coordenadas")
        fc = self.forecast(icao, st["lat"], st["lon"], unit, int(s.max_days_ahead) + 1)
        tz = ZoneInfo(fc["tz"])
        now_local = ctx.now.astimezone(tz)
        lead = (date - now_local.date()).days
        if lead > s.max_days_ahead or lead < -1:
            return None
        to_unit = 1 if unit == "F" else 5 / 9
        pick = max if kind == "high" else min
        horizon_start = now_local - dt.timedelta(minutes=30)

        # Observado hoje (só no próprio dia) e o METAR mais recente para o ajuste intradiário.
        obs = None
        n_obs = 0
        latest: tuple[dt.datetime, float] | None = None
        if lead <= 0:
            series = [x for x in _obs_series(self._obs.get(icao, []), tz, unit) if x[0].date() == date]
            n_obs = len(series)
            if series:
                obs = pick(v for _t, v in series)
                if (now_local - series[-1][0]).total_seconds() < 2 * 3600:
                    latest = series[-1]
        tau = float(s.get("nowcast_tau_h", 6.0))

        def correct(hourly: list[tuple[dt.datetime, float]], bias: float) -> tuple[float, dt.datetime] | None:
            future = [(t, v) for t, v in hourly if t.date() == date and t > horizon_start and v is not None]
            if not future:
                return None
            t_pick, v_pick = pick(future, key=lambda x: x[1])
            corr = bias
            if latest is not None:
                model_now = _at(hourly, latest[0])
                if model_now is not None:
                    # Erro de agora pesa perto do pico e some longe dele; o viés histórico cobre o resto.
                    w = math.exp(-max((t_pick - latest[0]).total_seconds() / 3600, 0) / tau)
                    corr = w * (latest[1] - model_now) + (1 - w) * bias
            return v_pick + corr, t_pick

        times = [dt.datetime.fromisoformat(t).replace(tzinfo=tz) for t in fc["det_time"]]
        biases = self.station_bias(icao, unit, fc, tz)
        floor = float(s.get("min_model_sd_f", 0.8)) * to_unit
        lf = LEAD_FACTOR[min(max(lead, 0), len(LEAD_FACTOR) - 1)]
        sources: dict[str, tuple[float, float]] = {}
        picks: list[dt.datetime] = []
        for model, values in fc["models"].items():
            b = biases.get(model, {})
            bias = b.get(f"bias_{kind}", 0.0) if b.get("n", 0) >= 3 else 0.0
            sd = b.get(f"sd_{kind}") or float(s.kernel_sd_f[0]) * to_unit
            got = correct(list(zip(times, values)), bias)
            if got:
                sources[model] = (got[0], sd * lf)
                picks.append(got[1])
        if icao.startswith("K") and s.get("use_nws", True):
            try:
                hourly = self.nws(ctx, icao, st["lat"], st["lon"], unit, tz)
            except Exception:
                hourly = []
            got = correct(hourly, 0.0) if hourly else None
            if got:
                sources["nws"] = (got[0], float(s.get("nws_sd_f", 1.3)) * to_unit * lf)
                picks.append(got[1])

        members: list[float] = []
        base_sd = float(s.kernel_sd_f[min(max(lead, 0), len(s.kernel_sd_f) - 1)]) * to_unit
        sd = base_sd
        center = None

        def spread_sd(err: float, spread: float) -> float:
            out = max(base_sd, math.sqrt(err**2 + (0.5 * spread) ** 2))
            if lead <= 0 and picks:
                # Só nas últimas ~4 h antes do pico o erro encolhe (a previsão de curtíssimo prazo acerta muito);
                # antes disso eu mantenho a incerteza cheia para não fabricar edge.
                hours = max(min((t - now_local).total_seconds() for t in picks) / 3600, 0.5)
                out = max(0.6 * to_unit, out * min(1.0, math.sqrt(hours / 4)))
            return out

        if sources:
            center, err, spread = combine(sources, floor)
            sd = spread_sd(err, spread)
            ens_times = [dt.datetime.fromisoformat(t).replace(tzinfo=tz) for t in fc["ens_time"]]
            raw = []
            for values in fc["ens"].values():
                vals = [v for t, v in zip(ens_times, values) if v is not None and t.date() == date and t > horizon_start]
                if vals:
                    raw.append(pick(vals))
            if raw:
                # O ensemble global (grade de 25 km) é largo demais perto do dia; uso só parte do espalhamento
                # dele em torno do centro corrigido, para dar formato (frentes, bimodalidade) à distribuição.
                mean = sum(raw) / len(raw)
                shrink = float(s.get("ensemble_shrink", 0.3))
                members = [center + shrink * (x - mean) for x in raw]
            else:
                members = [center]
        if not members and obs is None:
            return None
        probs = [bucket_prob(b, members, obs, sd, kind) for b in buckets]
        # Variantes só para o laboratório (nos EUA): "só NWS" e "só modelos", para medir quanto peso a NWS merece.
        variants: dict[str, list[float]] = {}
        if center is not None and "nws" in sources and len(sources) > 1:
            for vname, src in (("nws", {"nws": sources["nws"]}), ("modelos", {k: v for k, v in sources.items() if k != "nws"})):
                c_v, e_v, s_v = combine(src, floor)
                members_v = [x - center + c_v for x in members]
                variants[vname] = [bucket_prob(b, members_v, obs, spread_sd(e_v, s_v), kind) for b in buckets]
        # Hoje sem observação, ou estação sem histórico de viés: não opero sozinho.
        confiavel = not (lead <= 0 and obs is None) and max((b.get("n", 0) for b in biases.values()), default=0) >= 4
        if center is not None:
            nws_txt = f", NWS {sources['nws'][0]:.1f}" if "nws" in sources else ""
            resumo = f"centro {center:.1f}°{unit} ({len(sources)} fontes{nws_txt}), sd {sd:.1f}, {len(members)} membros"
        else:
            resumo = "dia encerrado"
        if obs is not None:
            resumo += f", observado {obs:.1f}°{unit} ({n_obs} METARs)"
        return probs, {"lead": lead, "obs": obs, "confiavel": confiavel, "resumo": resumo, "center": center, "sd": sd, "variants": variants}
