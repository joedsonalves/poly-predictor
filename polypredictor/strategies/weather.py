"""Clima: temperatura máxima/mínima diária por cidade, resolvida pela estação METAR do aeroporto.

Para cada evento (cidade + dia) eu monto a distribuição do extremo do dia:
- centro: previsão determinística de alta resolução (Open-Meteo best_match; nos EUA inclui o HRRR),
  corrigida pelo viés da estação medido nos últimos ~10 dias (previsto x METAR observado);
- incerteza: os 122 membros de ensemble (GFS, ECMWF, ICON) recentrados nesse centro, cada um com um
  kernel normal cujo desvio cresce com a antecedência (e nunca fica abaixo do erro histórico da estação);
- observação: o extremo já registrado hoje pelos METARs (limite inferior da máxima / superior da mínima).
Máxima final = max(observado, futuro) → P(final < t) = 1[obs < t] · Φ((t − x)/sd), média sobre os membros.

Só as horas que ainda faltam entram na previsão. A Open-Meteo gratuita limita ~10 mil chamadas/dia, então
eu guardo as previsões em cache por 1 hora e o viés da estação por 1 dia.
"""
from __future__ import annotations

import calendar
import datetime as dt
import json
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
from polypredictor.util import utcnow

TITLE_RE = re.compile(r"(Highest|Lowest) temperature in (.+?) on (\w+) (\d{1,2})\??", re.I)
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
INF = float("inf")
FORECAST_TTL = 3600
CACHE_DIR = paths.data / "cache" / "weather"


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


def _local_obs(records: list[dict], tz: ZoneInfo, unit: str) -> dict[dt.date, list[float]]:
    by_day: dict[dt.date, list[float]] = defaultdict(list)
    for o in records:
        if o.get("temp") is None or o.get("metarType", "METAR") != "METAR":
            continue
        t = dt.datetime.fromtimestamp(o.get("obsTime", 0), dt.timezone.utc).astimezone(tz)
        by_day[t.date()].append(c_to(unit, float(o["temp"])))
    return by_day


class WeatherStrategy:
    name = "weather"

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
        name = f"{icao}_{unit}_fc.json"
        cached = _read_cache(name, ttl=FORECAST_TTL)
        if cached:
            return cached
        det = external.deterministic(lat, lon, unit, days)
        try:
            ens = external.ensemble(lat, lon, unit, days)
        except Exception:
            ens = {}
        # Centro = média hora a hora dos modelos determinísticos disponíveis (média multi-modelo erra menos).
        series = [v for k, v in det["hourly"].items() if k.startswith("temperature_2m")]
        mean = []
        for values in zip(*series):
            ok = [x for x in values if x is not None]
            mean.append(sum(ok) / len(ok) if ok else None)
        data = {
            "tz": det.get("timezone") or "UTC",
            "det_time": det["hourly"]["time"],
            "det": mean,
            "n_models": len(series),
            "ens_time": (ens.get("hourly") or {}).get("time", []),
            "ens": {k: v for k, v in (ens.get("hourly") or {}).items() if k.startswith("temperature_2m")},
        }
        _write_cache(name, data)
        return data

    def station_bias(self, icao: str, unit: str, fc: dict, tz: ZoneInfo) -> dict:
        """Viés (observado − previsto) da máxima e da mínima diárias nos últimos dias; recalculo 1x por dia."""
        today = utcnow().astimezone(tz).date()
        name = f"{icao}_{unit}_bias.json"
        cached = _read_cache(name, day=today.isoformat())
        if cached:
            return cached
        obs = _local_obs(external.metars(icao, hours=360), tz, unit)
        det_by_day: dict[dt.date, list[float]] = defaultdict(list)
        for t, v in zip(fc["det_time"], fc["det"]):
            if v is not None:
                det_by_day[dt.date.fromisoformat(t[:10])].append(v)
        err_hi, err_lo = [], []
        for day, temps in obs.items():
            if day >= today or len(temps) < 18 or len(det_by_day.get(day, [])) < 20:
                continue
            err_hi.append(max(temps) - max(det_by_day[day]))
            err_lo.append(min(temps) - min(det_by_day[day]))
        out = {"n": len(err_hi)}
        for kind, errs in (("high", err_hi), ("low", err_lo)):
            out[f"bias_{kind}"] = statistics.median(errs) if len(errs) >= 3 else 0.0
            out[f"sd_{kind}"] = statistics.stdev(errs) if len(errs) >= 4 else None
        _write_cache(name, out, day=today.isoformat())
        return out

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
            for (m, _b), p_model in zip(items, probs):
                p = blend(p_model, m, float(s.get("model_weight", 0.5)))
                res.probs.update(token_probs(m, p))
                res.preds.append((m, p_model, p))
                side = best_side(m, p)
                if not side:
                    continue
                outcome, price, prob, edge = side
                if edge < s.min_edge or not s.min_price <= price <= s.max_price:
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

        def future_idx(times: list[str]) -> list[int]:
            out = []
            for i, t in enumerate(times):
                ts = dt.datetime.fromisoformat(t).replace(tzinfo=tz)
                if ts.date() == date and ts + dt.timedelta(minutes=30) > now_local:
                    out.append(i)
            return out

        pick = max if kind == "high" else min
        det_idx = future_idx(fc["det_time"])
        det_vals = [fc["det"][i] for i in det_idx if fc["det"][i] is not None]
        bias = self.station_bias(icao, unit, fc, tz)
        members: list[float] = []
        if det_vals:
            center = pick(det_vals) + bias[f"bias_{kind}"]
            ens_idx = future_idx(fc["ens_time"])
            raw = []
            for values in fc["ens"].values():
                vals = [values[i] for i in ens_idx if values[i] is not None]
                if vals:
                    raw.append(pick(vals))
            if raw:
                # O ensemble global é largo demais para o dia 0-1 (grade de 25 km); eu uso só uma fração do
                # espalhamento dele em torno do centro corrigido — a incerteza principal vem do erro histórico.
                mean = sum(raw) / len(raw)
                shrink = float(s.get("ensemble_shrink", 0.3))
                members = [center + shrink * (x - mean) for x in raw]
            else:
                members = [center]

        obs = None
        n_obs = 0
        if lead <= 0:
            temps = _local_obs(self._obs.get(icao, []), tz, unit).get(date, [])
            n_obs = len(temps)
            if temps:
                obs = pick(temps)
        if not members and obs is None:
            return None
        sds = list(s.kernel_sd_f)
        sd = sds[min(max(lead, 0), len(sds) - 1)] * to_unit
        hist_sd = bias.get(f"sd_{kind}")
        if hist_sd:
            sd = max(sd, hist_sd)
        probs = [bucket_prob(b, members, obs, sd, kind) for b in buckets]
        # Hoje sem observação, ou estação sem histórico de viés: não opero sozinho.
        confiavel = not (lead <= 0 and obs is None) and bias.get("n", 0) >= 4
        resumo = f"centro {pick(det_vals) + bias[f'bias_{kind}']:.1f}°{unit} (viés {bias[f'bias_{kind}']:+.1f}, n={bias.get('n', 0)}), sd {sd:.1f}, {len(members)} membros" if det_vals else "dia encerrado"
        if obs is not None:
            resumo += f", observado {obs:.1f}°{unit} ({n_obs} METARs)"
        return probs, {"lead": lead, "obs": obs, "confiavel": confiavel, "resumo": resumo}
