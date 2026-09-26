"""Motor determinístico do tick: catálogo → liquidação → estratégias → saídas → entradas automáticas → briefing."""
from __future__ import annotations

import datetime as dt
import logging
import os
import subprocess
import sys
import uuid
from dataclasses import dataclass, field

from polypredictor import brain, config
from polypredictor.catalog import Catalog
from polypredictor.config import paths
from polypredictor.fees import fee_per_share
from polypredictor.paper.broker import PaperBroker
from polypredictor.paper.ledger import Ledger
from polypredictor.paper.settle import settle_resolved
from polypredictor.portfolio import Summary, bid_marks, position_marks, summarize
from polypredictor.state import load_state, save_state
from polypredictor.strategies import run_all
from polypredictor.strategies.base import Context, Result, Signal
from polypredictor.util import hours_until, iso, parse_ts, utcnow

log = logging.getLogger(__name__)
QUANT = {"crypto", "weather"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0)


@dataclass
class TickReport:
    tick: int
    started: dt.datetime
    catalog: dict = field(default_factory=dict)
    settlements: list[str] = field(default_factory=list)
    exits: list[str] = field(default_factory=list)
    entries: list[str] = field(default_factory=list)
    rejections: list[str] = field(default_factory=list)
    results: list[Result] = field(default_factory=list)
    research: list[Signal] = field(default_factory=list)
    attention: list[str] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)
    summary: Summary | None = None
    marks: dict = field(default_factory=dict)
    lab: dict = field(default_factory=dict)
    seconds: float = 0.0

    @property
    def eventful(self) -> bool:
        # Alerta sozinho não vira entrada no diário (vai para o log e o dashboard); só operação de verdade.
        return bool(self.settlements or self.exits or self.entries)


def sweep_running() -> bool:
    lock = paths.data / "sweep.lock"
    if not lock.exists():
        return False
    age = utcnow().timestamp() - lock.stat().st_mtime
    return age < 30 * 60


def spawn_background_sweep(provider: str = "polymarket") -> None:
    """Disparo a varredura completa num processo separado para não travar o tick."""
    exe = sys.executable
    pyw = exe.replace("python.exe", "pythonw.exe")
    if os.path.exists(pyw):
        exe = pyw
    subprocess.Popen(
        [exe, "-m", "polypredictor", "catalog", "--full", "--provider", provider],
        cwd=paths.root,
        creationflags=NO_WINDOW | DETACHED,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def run_engine(execute: bool = True, only: list[str] | None = None) -> TickReport:
    paths.ensure()
    cfg = config.load()
    st = load_state()
    tick = int(st.get("tick", 0)) + 1
    rep = TickReport(tick=tick, started=utcnow())
    ledger = Ledger()
    ledger.ensure_init()
    broker = PaperBroker(ledger)
    cat = Catalog()

    # 1) Catálogo do provedor ativo: varredura completa só se vazio (bloqueia) ou vencida (em segundo plano).
    from polypredictor.exchange import active_provider

    provider = active_provider()
    rep.catalog["provedor"] = provider
    try:
        if cat.is_empty(provider):
            rep.catalog["full"] = cat.kalshi_full_sweep() if provider == "kalshi" else cat.full_sweep()
        elif cat.full_sweep_due(provider) and not sweep_running():
            spawn_background_sweep(provider)
            rep.catalog["full"] = "disparada em segundo plano"
        if provider == "kalshi":
            rep.catalog["cripto"] = cat.kalshi_refresh_series(list(cfg.get("kalshi", {}).get("crypto_series", [])))
        else:
            rep.catalog["hot"] = cat.refresh_hot()
            rep.catalog["new"] = cat.refresh_new()
        rep.catalog["abertos"] = cat.count_open(provider)
    except Exception as exc:
        rep.alerts.append(f"catálogo: {exc}")

    # 2) Liquidação de mercados resolvidos.
    try:
        rep.settlements = settle_resolved(ledger)
    except Exception as exc:
        rep.alerts.append(f"liquidação: {exc}")

    # 3) Posições: dados frescos e marcação a mercado.
    state = ledger.state()
    try:
        cat.refresh_markets(sorted({p.market_id for p in state.positions.values()}))
        rep.marks = position_marks(state)
        cat.add_marks(rep.marks)
    except Exception as exc:
        rep.alerts.append(f"marcação: {exc}")

    # 4) Estratégias.
    ctx = Context(catalog=cat, now=utcnow(), tick=tick, state=state, researched=brain.market_notes())
    rep.results = run_all(ctx, only=only)
    probs: dict[str, float] = {}
    for r in rep.results:
        probs.update(r.probs)
        rep.alerts += [f"{r.name}: {e}" for e in r.errors[:3]]

    # 4b) Laboratório de edge: guardo as previsões sombra e busco resultados de mercados vencidos.
    try:
        from polypredictor import lab

        db = lab.connect()
        rep.lab = {"gravadas": lab.record(rep.results, ctx.now, db=db), **lab.resolve(db=db)}
        db.close()
    except Exception as exc:
        rep.alerts.append(f"laboratório: {exc}")

    # 5) Saídas pelo modelo (só nas quantitativas; as de pesquisa quem decide é o agente).
    if execute:
        _manage_exits(rep, broker, cat, state, probs, cfg)

    # 6) Entradas automáticas.
    if execute:
        _auto_execute(rep, broker, ledger, cfg)

    # 7) Fila de pesquisa e pontos de atenção.
    rep.research = _research_queue(rep.results)
    state = ledger.state()
    rep.marks = position_marks(state) if state.positions else {}
    rep.attention = _attention(state, rep.marks, ctx.now)
    rep.summary = summarize(state, rep.marks)
    rep.seconds = round((utcnow() - rep.started).total_seconds(), 1)
    save_state(tick=tick, last_engine=iso(), equity=round(rep.summary.equity, 2))
    return rep


def _manage_exits(rep: TickReport, broker: PaperBroker, cat: Catalog, state, probs: dict[str, float], cfg) -> None:
    margin = float(cfg.risk.get("exit_margin", 0.03))
    for pos in list(state.positions.values()):
        if pos.strategy not in QUANT or pos.token_id not in probs:
            continue
        bid = (rep.marks.get(pos.token_id) or (None, None))[0]
        m = cat.get(pos.market_id)
        if bid is None or m is None:
            continue
        p = probs[pos.token_id]
        net = bid - fee_per_share(bid, m.fee_rate, m.fee_exponent)
        if net > p + margin:
            res = broker.sell(m, pos.outcome, reason=f"modelo {p:.1%} abaixo do bid líquido {net:.1%}: realizo", extra={"tick": rep.tick})
            (rep.exits if res.ok else rep.rejections).append(res.message)


def breaker_tripped(state, strategy: str, cfg) -> str | None:
    """Disjuntor: se as últimas operações encerradas da estratégia perderam mais que o limite, ela para de entrar
    sozinha até eu (ou a revisão) decidir. `strategies.<nome>.breaker_since` recomeça a contagem numa mudança de regra."""
    r = cfg.risk
    window, min_n, limit = int(r.get("breaker_window", 30)), int(r.get("breaker_min_trades", 15)), float(r.get("breaker_roi", -0.05))
    since = str((cfg.get("strategies") or {}).get(strategy, {}).get("breaker_since") or "")
    trades = [t for t in state.closed if t.strategy == strategy and (t.opened_at or "") >= since][-window:]
    if len(trades) < min_n:
        return None
    invested = sum(t.invested for t in trades)
    roi = sum(t.pnl for t in trades) / invested if invested else 0.0
    return f"ROI {roi:+.1%} nas últimas {len(trades)} operações (limite {limit:+.0%})" if roi < limit else None


def _auto_execute(rep: TickReport, broker: PaperBroker, ledger: Ledger, cfg) -> None:
    signals = [s for r in rep.results for s in r.signals if s.auto and s.kind in ("trade", "arb")]
    state0 = ledger.state()
    tripped = {name: why for name in {s.strategy for s in signals} if (why := breaker_tripped(state0, name, cfg))}
    for name, why in tripped.items():
        rep.alerts.append(f"disjuntor de {name}: entradas automáticas suspensas — {why}")
    signals = [s for s in signals if s.strategy not in tripped]
    signals.sort(key=lambda s: -(s.edge or 0))
    held = {p.market_id for p in ledger.state().positions.values()}
    # Carência: depois de sair de um mercado eu não entro de novo nele (de nenhum lado) por algumas horas. Perto do
    # vencimento, com o preço colado no strike, o modelo oscila e trocar de lado a cada tick paga spread e taxa
    # duas vezes (23/09: BTC acima de 84 mil, SIM → venda → NÃO → venda em 21 min, −US$ 24).
    cool = float(cfg.risk.get("reentry_cooldown_hours", 2.0))
    since = iso(utcnow() - dt.timedelta(hours=cool))
    held |= {e.get("market_id") for e in ledger.events() if e.get("type") == "fill" and e.get("side") == "SELL" and (e.get("ts") or "") >= since}
    # Várias posições no mesmo vencimento são a mesma aposta no preço daquela hora (26/09: 9 posições no BTC/ETH
    # das 17h, caudas dos dois lados, perdendo juntas). Limito quantas o motor abre por evento.
    per_event: dict[str, int] = {}
    for p in ledger.state().positions.values():
        if p.event_id:
            per_event[p.event_id] = per_event.get(p.event_id, 0) + 1
    max_per_event = int(cfg.risk.get("max_positions_per_event", 2))
    budget = int(cfg.risk.max_new_positions_per_tick)
    for sig in signals:
        if budget <= 0:
            break
        if sig.kind == "arb":
            basket = uuid.uuid4().hex[:8]
            done = []
            for m, outcome, shares in sig.legs:
                res = broker.buy(m, outcome, prob=None, strategy="arb", shares=shares, ignore_limits=True, thesis=sig.reason, extra={"tick": rep.tick, "basket": basket})
                done.append(res.ok)
                if not res.ok:
                    rep.alerts.append(f"arbitragem {basket} ficou incompleta: {res.message}")
                    break
            if all(done):
                rep.entries.append(f"[arb] {sig.reason}")
                budget -= 1
            continue
        if sig.market.id in held:
            continue
        if sig.market.event_id and per_event.get(sig.market.event_id, 0) >= max_per_event:
            continue
        min_edge = float(cfg.strategies[sig.strategy].get("min_edge", 0.05))
        res = broker.buy(
            sig.market, sig.outcome, prob=sig.model_prob, strategy=sig.strategy, auto=True, min_edge=min_edge,
            thesis=sig.reason, marks=bid_marks(rep.marks), extra={"tick": rep.tick, "signal_edge": round(sig.edge or 0, 4)},
        )
        if res.ok:
            rep.entries.append(f"[{sig.strategy}] {res.message}")
            held.add(sig.market.id)
            if sig.market.event_id:
                per_event[sig.market.event_id] = per_event.get(sig.market.event_id, 0) + 1
            budget -= 1
        else:
            rep.rejections.append(f"[{sig.strategy}] {sig.market.slug}: {res.message}")


# Onde erro de preço é mais provável vem primeiro. Endgame comum (92–98¢ com o prazo ainda correndo) quase sempre
# está com preço justo: em 23/09 ele ocupava a fila inteira e o agente pesquisava e passava tick após tick.
PRIORITY = {"arb": 0, "endgame_prazo": 1, "movers": 2, "new_markets": 3, "smart_money": 4, "endgame": 5}


def _priority(s: Signal) -> int:
    if s.strategy == "endgame" and "prazo técnico" in s.reason:
        return PRIORITY["endgame_prazo"]  # evento que pode já ter acontecido: dá para confirmar o resultado
    return PRIORITY.get(s.strategy, 9)


def _research_queue(results: list[Result]) -> list[Signal]:
    # Sinais quantitativos sem execução automática ficam só na seção própria do briefing; na fila entram
    # os de pesquisa e as cestas de arbitragem que precisam de conferência humana.
    queue = [s for r in results for s in r.signals if s.kind == "research" or (s.kind == "arb" and not s.auto)]
    queue.sort(key=lambda s: (_priority(s), -s.score))
    # Um item por evento (5 strikes do mesmo mercado de gasolina não são 5 pesquisas) e nada já decidido:
    # preço abaixo de 5¢ ou acima de 95¢ só entra se for endgame que passou do prazo (conferir o resultado).
    out, seen = [], set()
    for s in queue:
        key = s.market.event_id or s.market.id
        decided = s.price is None or not 0.05 <= s.price <= 0.95
        if key in seen or (decided and _priority(s) != PRIORITY["endgame_prazo"] and s.kind != "arb"):
            continue
        seen.add(key)
        out.append(s)
    # Alterno entre as estratégias (1 de cada por rodada, na ordem de prioridade): 5 mercados de gasolina de
    # estados diferentes não podem ocupar a execução inteira do agente.
    groups: dict[int, list[Signal]] = {}
    for s in out:
        groups.setdefault(_priority(s), []).append(s)
    mixed: list[Signal] = []
    while any(groups.values()):
        for pr in sorted(groups):
            if groups[pr]:
                mixed.append(groups[pr].pop(0))
    return mixed


def _attention(state, marks, now) -> list[str]:
    """Posições que o agente precisa decidir.

    Ficam de fora (26/09): as quantitativas, que o motor gerencia pelo modelo (listá-las só fazia o agente escrever
    "não mexi" em todo tick), e as que o agente já revisou há menos de 24 h sem o preço ter andado 8¢ desde então
    (o oleoduto saudita foi revisado 8 vezes seguidas e comia o tempo das pesquisas novas).
    """
    reviewed = load_state().get("reviewed_attention") or {}
    out = []
    for p in state.positions.values():
        if p.strategy in QUANT:
            continue
        bid = (marks.get(p.token_id) or (None, None))[0]
        h = hours_until(parse_ts(p.end_date), now)
        seen = reviewed.get(p.token_id) or {}
        at = parse_ts(seen.get("at"))
        fresh = at is not None and (now - at).total_seconds() < 24 * 3600
        moved = bid is not None and seen.get("bid") is not None and abs(bid - float(seen["bid"])) >= 0.08
        if fresh and not moved and not (h is not None and 0 < h < 6):
            continue
        if bid is not None and p.entry_price is not None and bid < p.entry_price - 0.15:
            out.append(f"{p.question[:70]} ({p.outcome}): caiu de {p.entry_price * 100:.0f}¢ para {bid * 100:.0f}¢ — revisar a tese [{p.strategy}] `{p.slug}`")
        if h is not None and 0 < h < 24:
            out.append(f"{p.question[:70]} ({p.outcome}): termina em {h:.0f}h [{p.strategy}] `{p.slug}`")
    return out
