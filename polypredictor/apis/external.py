"""Fontes externas: Binance (preço e candles), Deribit (volatilidade implícita), Open-Meteo (modelos e
ensemble), api.weather.gov (previsão oficial da NWS) e aviationweather.gov (estações e METAR)."""
from __future__ import annotations

import datetime as dt
import re
import time

from polypredictor import http

BINANCE_HOSTS = ["https://api.binance.com", "https://data-api.binance.vision"]


def _binance(path: str, params: dict):
    last = None
    for host in BINANCE_HOSTS:
        try:
            return http.get(f"{host}{path}", params=params, retries=1)
        except Exception as exc:  # se um host falhar eu tento o espelho público
            last = exc
    raise last  # type: ignore[misc]


def coinbase_price(product: str) -> float:
    """Preço à vista em dólar (o índice CF Benchmarks do Kalshi é calculado sobre bolsas em USD como a Coinbase)."""
    res = http.get(f"https://api.exchange.coinbase.com/products/{product}/ticker", retries=1) or {}
    return float(res["price"])


def binance_price(symbol: str) -> float:
    return float(_binance("/api/v3/ticker/price", {"symbol": symbol})["price"])


def binance_klines(symbol: str, interval: str, start_ms: int | None = None, limit: int = 1000) -> list[list]:
    """Candles [open_time, open, high, low, close, ...]; eu pagino até alcançar o presente."""
    out: list[list] = []
    params = {"symbol": symbol, "interval": interval, "limit": limit}
    if start_ms is not None:
        params["startTime"] = start_ms
    for _ in range(10):
        page = _binance("/api/v3/klines", params)
        if not page:
            break
        out.extend(page)
        if len(page) < limit or start_ms is None:
            break
        params["startTime"] = page[-1][0] + 1
    return out


def deribit_dvol(currency: str) -> float | None:
    """DVOL da Deribit (vol implícita de 30 dias, anualizada) como fração: 38.5 → 0.385."""
    now = int(time.time() * 1000)
    res = http.get(
        "https://www.deribit.com/api/v2/public/get_volatility_index_data",
        params={"currency": currency, "start_timestamp": now - 6 * 3600 * 1000, "end_timestamp": now, "resolution": "3600"},
    )
    rows = (res or {}).get("result", {}).get("data") or []
    return rows[-1][4] / 100.0 if rows else None


def station_info(icao: str) -> dict | None:
    rows = http.get("https://aviationweather.gov/api/data/stationinfo", params={"ids": icao.upper(), "format": "json"}) or []
    return rows[0] if rows else None


def metars(icaos: str | list[str], hours: int = 48) -> list[dict]:
    """METARs de uma ou várias estações (a API aceita ids separados por vírgula)."""
    ids = icaos if isinstance(icaos, str) else ",".join(icaos)
    return http.get("https://aviationweather.gov/api/data/metar", params={"ids": ids.upper(), "format": "json", "hours": hours}) or []


DET_MODELS = "best_match,ecmwf_ifs025,gfs_seamless,icon_seamless,ukmo_seamless"


def deterministic(lat: float, lon: float, unit: str, days: int, past_days: int = 10) -> dict:
    """Previsões determinísticas de 5 modelos (best_match inclui o HRRR nos EUA), com dias passados para medir viés."""
    return http.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat,
            "longitude": lon,
            "hourly": "temperature_2m",
            "models": DET_MODELS,
            "temperature_unit": "fahrenheit" if unit == "F" else "celsius",
            "timezone": "auto",
            "past_days": past_days,
            "forecast_days": days,
        },
    )


def iso_hours(duration: str) -> int:
    """Duração ISO 8601 da NWS (PT1H, PT13H, P1DT6H, P7D) em horas."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", duration or "")
    if not m:
        return 1
    return max(1, int(m[1] or 0) * 24 + int(m[2] or 0))


def nws_grid_url(lat: float, lon: float) -> str | None:
    """URL da grade de previsão da NWS para o ponto (só existe nos EUA)."""
    res = http.get(f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}") or {}
    return (res.get("properties") or {}).get("forecastGridData")


def nws_hourly(grid_url: str) -> list[tuple[str, float]]:
    """Temperatura horária da previsão oficial da NWS (°C), expandindo os períodos de várias horas."""
    props = (http.get(grid_url) or {}).get("properties") or {}
    out: list[tuple[str, float]] = []
    for v in (props.get("temperature") or {}).get("values") or []:
        if v.get("value") is None or "/" not in (v.get("validTime") or ""):
            continue
        start, dur = v["validTime"].split("/", 1)
        t0 = dt.datetime.fromisoformat(start)
        for h in range(iso_hours(dur)):
            out.append(((t0 + dt.timedelta(hours=h)).isoformat(), float(v["value"])))
    return out


def ensemble(lat: float, lon: float, unit: str, days: int) -> dict:
    return http.get(
        "https://ensemble-api.open-meteo.com/v1/ensemble",
        params={
            "latitude": lat,
            "longitude": lon,
            "hourly": "temperature_2m",
            "models": "gfs_seamless,ecmwf_ifs025,icon_seamless",
            "temperature_unit": "fahrenheit" if unit == "F" else "celsius",
            "timezone": "auto",
            "forecast_days": days,
        },
    )
