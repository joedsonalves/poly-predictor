"""Configuração (config.toml) e caminhos do projeto."""
from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Section(dict):
    """Dicionário com acesso por atributo, para eu escrever cfg.risk.kelly_fraction."""

    def __getattr__(self, key):
        try:
            value = self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc
        return Section(value) if isinstance(value, dict) else value


@lru_cache(maxsize=1)
def load() -> Section:
    with open(ROOT / "config.toml", "rb") as fh:
        return Section(tomllib.load(fh))


class Paths:
    root = ROOT
    data = ROOT / "data"
    logs = ROOT / "data" / "logs"
    briefings = ROOT / "data" / "briefings"
    catalog_db = ROOT / "data" / "catalog.sqlite"
    state = ROOT / "data" / "state.json"
    brain = ROOT / "brain"
    agent_prompt = ROOT / "agent" / "tick.md"
    pause_flag = ROOT / "PAUSE"

    @property
    def is_runtime(self) -> bool:
        return (ROOT / "runtime.local").exists()

    @property
    def ledger(self) -> Path:
        # Eu só escrevo o ledger oficial no clone do robô; no dev as ordens vão para um rascunho local.
        if self.is_runtime:
            return ROOT / "ledger" / "paper.jsonl"
        return self.data / "sandbox_ledger.jsonl"

    def ensure(self) -> None:
        for d in (self.data, self.logs, self.briefings):
            d.mkdir(parents=True, exist_ok=True)


paths = Paths()
