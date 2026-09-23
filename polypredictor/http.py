"""Cliente HTTP compartilhado, com retentativas para 429/5xx e falhas de rede."""
from __future__ import annotations

import logging
import random
import time

import httpx

log = logging.getLogger(__name__)
_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            timeout=httpx.Timeout(30.0, connect=10.0),
            headers={"User-Agent": "poly-predictor/0.1", "Accept": "application/json"},
            follow_redirects=True,
        )
    return _client


class HttpError(RuntimeError):
    def __init__(self, status: int | None, url: str, body: str = ""):
        super().__init__(f"HTTP {status} em {url}: {body[:200]}")
        self.status = status
        self.url = url


def request(method: str, url: str, *, params=None, json=None, retries: int = 3, backoff: float = 1.0):
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            r = client().request(method, url, params=params, json=json)
            if r.status_code == 429 or r.status_code >= 500:
                raise HttpError(r.status_code, url, r.text)
            if r.status_code >= 400:
                # Erro do meu lado (4xx): não adianta repetir.
                raise HttpError(r.status_code, url, r.text)
            # Algumas APIs (ex.: METAR sem dados) respondem 204 ou corpo vazio: trato como "nada".
            if r.status_code == 204 or not r.content.strip():
                return None
            return r.json()
        except HttpError as exc:
            last = exc
            if exc.status is not None and 400 <= exc.status < 500 and exc.status != 429:
                raise
        except (httpx.TransportError, ValueError) as exc:
            last = exc
        if attempt < retries:
            time.sleep(backoff * (2**attempt) + random.random() * 0.3)
    assert last is not None
    raise last


def get(url: str, **kw):
    return request("GET", url, **kw)


def post(url: str, **kw):
    return request("POST", url, **kw)
