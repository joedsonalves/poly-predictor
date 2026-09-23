"""Textos que eu mostro no terminal (e que o agente lê): mercado, busca e diagnóstico."""
from __future__ import annotations

import shutil
import subprocess
import time

from polypredictor import config
from polypredictor.apis import clob, data, gamma
from polypredictor.config import paths
from polypredictor.models import Market
from polypredictor.util import cents, fmt_local, hours_until, pct, usd, utcnow


def kalshi_market_view(ref: str, max_rules: int = 2500) -> str:
    from polypredictor import exchange

    m = exchange.kalshi_market(ref)
    if m is None:
        return f"Não achei o mercado '{ref}' no Kalshi. Use `pp search`."
    h = hours_until(m.end_date)
    status = "FECHADO" if m.closed else ("aceitando ordens" if m.accepting_orders else "sem ordens")
    lines = [
        f"# {m.question}  (Kalshi)",
        f"Status: {status} | fecha: {fmt_local(m.end_date)}" + (f" ({h:.1f} h)" if h is not None else "")
        + f" | vol 24h {usd(m.volume24h)} | taxa taker {m.fee_rate:.3f}·P·(1−P) (arredonda o centavo para cima)",
        f"ticker: {m.slug} | evento: {m.event_slug} | série: {m.series_slug} | link: {m.url}",
    ]
    if m.strike_type:
        lines.append(f"Strike: {m.strike_type} {m.floor_strike if m.floor_strike is not None else ''}"
                     f"{' – ' + str(m.cap_strike) if m.cap_strike is not None else ''}")
    if not m.closed:
        lines.append("\n## Book")
        for outcome, token in zip(m.outcomes, m.token_ids):
            try:
                b = exchange.book(token)
            except Exception as exc:
                lines.append(f"- {outcome}: sem book ({exc})")
                continue
            lines.append(f"- {outcome}: bid {cents(b.best_bid)} / ask {cents(b.best_ask)} | profundidade ±2¢: compra {usd(b.depth_usd('BUY'))}, venda {usd(b.depth_usd('SELL'))}")
    else:
        lines.append(f"Resultado: {m.uma_status or '?'}")
    rules = m.description[:max_rules] + ("…" if len(m.description) > max_rules else "")
    lines.append(f"\n## Regras de resolução\n{rules or '(sem regras)'}")
    if m.resolution_source:
        lines.append(f"Fonte: {m.resolution_source}")
    return "\n".join(lines)


def market_view(ref: str, max_rules: int = 2500) -> str:
    from polypredictor.apis import kalshi

    if kalshi.looks_like_ticker(ref):
        return kalshi_market_view(ref, max_rules)
    raw = gamma.get_market(ref)
    if not raw:
        return f"Não achei o mercado '{ref}'. Use `pp search` para encontrar o slug."
    m = Market.from_gamma(raw)
    lines = [f"# {m.question}"]
    if m.event_title and m.event_title != m.question:
        lines.append(f"Evento: {m.event_title} ({m.event_slug})")
    h = hours_until(m.end_date)
    status = "FECHADO" if m.closed else ("aceitando ordens" if m.accepting_orders else "sem ordens")
    lines.append(
        f"Status: {status} | fim: {fmt_local(m.end_date)} ({h / 24:.1f} dias) | "
        f"vol 24h {usd(m.volume24h)} | liquidez {usd(m.liquidity)} | taxa taker {m.fee_rate:.3f} ({m.fee_type or 'sem'})"
        if h is not None
        else f"Status: {status} | vol 24h {usd(m.volume24h)} | liquidez {usd(m.liquidity)}"
    )
    lines.append(f"slug: {m.slug} | condition: {m.condition_id} | neg_risk: {m.neg_risk} | link: {m.url}")
    if m.closed:
        lines.append(f"Preços finais: {dict(zip(m.outcomes, m.outcome_prices))} | UMA: {m.uma_status}")
    else:
        books = clob.books(m.token_ids)
        lines.append("\n## Book")
        for outcome, token in zip(m.outcomes, m.token_ids):
            b = books.get(token)
            if not b:
                lines.append(f"- {outcome}: sem book")
                continue
            lines.append(
                f"- {outcome}: bid {cents(b.best_bid)} / ask {cents(b.best_ask)} | "
                f"profundidade ±2¢: compra {usd(b.depth_usd('BUY'))}, venda {usd(b.depth_usd('SELL'))} | "
                f"mín {b.min_size:g} shares, tick {b.tick_size:g}"
            )
        try:
            hist = clob.price_history(m.yes_token, interval="1w", fidelity=60)
            if hist:
                ps = [p for _, p in hist]
                lines.append(
                    f"\nHistórico 7d ({m.outcomes[0]}): mín {cents(min(ps))}, máx {cents(max(ps))}, "
                    f"primeiro {cents(ps[0])}, último {cents(ps[-1])} | Δ1h {pct(m.change_1h, sign=True)} "
                    f"Δ24h {pct(m.change_24h, sign=True)} Δ7d {pct(m.change_1w, sign=True)}"
                )
        except Exception as exc:  # o histórico é opcional
            lines.append(f"(sem histórico: {exc})")
    rules = m.description[:max_rules] + ("…" if len(m.description) > max_rules else "")
    lines.append(f"\n## Regras de resolução\n{rules or '(sem descrição)'}")
    if m.resolution_source:
        lines.append(f"Fonte: {m.resolution_source}")
    return "\n".join(lines)


def is_placeholder(m: Market) -> bool:
    return (m.best_bid or 0) <= 0.001 and (m.best_ask if m.best_ask is not None else 1) >= 0.999


def search_view(query: str, limit: int = 8) -> str:
    from polypredictor.exchange import active_provider

    if active_provider() == "kalshi":
        from polypredictor.catalog import Catalog

        found = Catalog().search(query, limit=limit * 5)
        if not found:
            return f"Nada encontrado para '{query}' no catálogo do Kalshi."
        return "\n".join(f"- {m.question}: bid {cents(m.best_bid)} / ask {cents(m.best_ask)} | fecha {fmt_local(m.end_date)} | ticker: {m.slug}" for m in found)
    events = gamma.search(query, limit=limit)
    if not events:
        return f"Nada encontrado para '{query}'."
    out = []
    for ev in events:
        markets = [Market.from_gamma({**mk, "events": [ev]}) for mk in ev.get("markets") or []]
        # Eu escondo os placeholders (book vazio: bid 0 / ask 100¢) que os eventos aumentáveis trazem.
        markets = [mk for mk in markets if not mk.closed and not is_placeholder(mk)]
        out.append(f"## {ev.get('title')}  (evento: {ev.get('slug')}, vol 24h {usd(ev.get('volume24hr') or 0)})")
        markets.sort(key=lambda mk: -(mk.last_price or mk.best_bid or 0))
        for mk in markets[:12]:
            name = mk.group_title or mk.question
            out.append(f"- {name}: bid {cents(mk.best_bid)} / ask {cents(mk.best_ask)} | slug: {mk.slug}")
        if len(markets) > 12:
            out.append(f"- … mais {len(markets) - 12} opções")
    return "\n".join(out)


def status_view() -> str:
    from polypredictor import runner
    from polypredictor.state import load_state
    from polypredictor.util import local_tz, parse_ts

    cfg = config.load()
    st = load_state()
    now = utcnow()
    lines = [
        "# Estado do robô",
        f"- clone: {'ROBÔ (produção)' if paths.is_runtime else 'dev'} | modo {cfg.general.mode} | intervalo {cfg.schedule.tick_minutes} min",
        f"- pausado: {'SIM — ' + paths.pause_flag.read_text(encoding='utf-8') if paths.pause_flag.exists() else 'não'}",
        f"- tick rodando agora: {'sim' if runner.lock_active() else 'não'}",
    ]
    last = parse_ts(st.get("last_tick_start"))
    if last:
        t = st.get("last_tick") or {}
        lines.append(
            f"- último tick: #{t.get('tick', st.get('tick', '?'))} em {fmt_local(last)} ({st.get('last_tick_seconds', '?')}s) — "
            f"patrimônio {usd(t.get('equity'))}, {t.get('entries', 0)} entradas, {t.get('exits', 0)} saídas"
            + (f" | ERRO: {t['error']}" if t.get("error") else "")
        )
        nxt = runner.next_tick_at(st)
        lines.append(f"- próximo tick: {fmt_local(nxt)}" + (" (vencido; roda no próximo minuto)" if nxt and nxt <= now else ""))
    else:
        lines.append("- nenhum tick rodou ainda")
    a = cfg.agent
    today = now.astimezone(local_tz()).date().isoformat()
    lines.append(
        f"- agente: {'ligado' if a.enabled else 'desligado'} ({a.model}/{a.get('effort', '-')}, a cada {a.every_n_ticks} tick(s), "
        f"janela {a.get('active_hours', '00-24')}) | execuções hoje: {(st.get('agent_runs') or {}).get(today, 0)}/{a.get('max_runs_per_day', '-')}"
    )
    backoff = parse_ts(st.get("agent_backoff_until"))
    if backoff and backoff > now:
        lines.append(f"- agente em espera: cota da assinatura volta às {fmt_local(backoff)}")
    la = st.get("last_agent")
    if la:
        lines.append(
            f"- última execução do agente: {fmt_local(parse_ts(la.get('at')))} — {'ok' if la.get('ok') else 'FALHOU'} "
            f"em {la.get('seconds', '?')}s, {la.get('turns', '?')} turnos"
            + (f" | {la.get('error')}" if not la.get("ok") else "")
        )
    for key, label in (("last_git_error", "último erro de git"), ("last_ship_error", "último erro de ship")):
        if st.get(key):
            lines.append(f"- {label}: {st[key]}")
    try:
        from polypredictor import scheduler

        lines.append(f"- agendador do Windows: {scheduler.status_line()}")
    except Exception as exc:  # o agendador é opcional (ex.: clone dev)
        lines.append(f"- agendador do Windows: indisponível ({exc})")
    return "\n".join(lines)


def _check(name: str, fn) -> str:
    t0 = time.perf_counter()
    try:
        detail = fn()
        return f"- {name}: ok ({(time.perf_counter() - t0) * 1000:.0f} ms){' — ' + detail if detail else ''}"
    except Exception as exc:
        return f"- {name}: FALHOU — {exc}"


def doctor_view() -> str:
    from polypredictor import http

    cfg = config.load()
    lines = [
        "# pp doctor",
        f"- clone: {'ROBÔ (produção)' if paths.is_runtime else 'dev'} — {paths.root}",
        f"- modo: {cfg.general.mode} | provedor: {cfg.general.get('provider', 'polymarket')} | ledger: {paths.ledger}",
    ]
    lines.append(_check("Gamma API", lambda: f"{len(gamma.list_markets({'closed': 'false'}, 1))} mercado de teste"))
    lines.append(_check("CLOB API", lambda: str(http.get(f'{clob.CLOB}/time'))))
    lines.append(_check("Data API", lambda: "leaderboard ok" if data.leaderboard(limit=1) else "leaderboard vazio"))

    def kalshi_state():
        from polypredictor.apis import kalshi

        st = http.get(f"{kalshi.BASE}/exchange/status") or {}
        return "negociação aberta" if st.get("trading_active") else "negociação fechada"

    lines.append(_check("Kalshi API", kalshi_state))

    def geo():
        g = http.get("https://polymarket.com/api/geoblock")
        where = f"{g.get('country')}/{g.get('region')}"
        return f"BLOQUEADO em {where} — paper ok, dinheiro real proibido daqui" if g.get("blocked") else f"liberado em {where}"

    lines.append(_check("Geobloqueio", geo))

    def git_state():
        from polypredictor import gitops

        d = gitops.dirty()
        return f"branch {gitops.current_branch()}, {'limpo' if not d else str(len(d)) + ' arquivos pendentes'}"

    lines.append(_check("git", git_state))

    def gh_state():
        out = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=30)
        return f"logado como {out.stdout.strip()}" if out.returncode == 0 else f"sem login: {out.stderr.strip()}"

    lines.append(_check("GitHub CLI", gh_state))

    def claude_state():
        exe = shutil.which("claude")
        if not exe:
            return "claude não está no PATH"
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
        return f"{out.stdout.strip()} ({exe})"

    lines.append(_check("Claude CLI", claude_state))
    lines.append(f"- agora: {fmt_local(utcnow())} ({cfg.general.timezone})")
    return "\n".join(lines)
