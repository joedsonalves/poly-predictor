"""Briefing do tick (o que o agente lê) e painéis/diário do cérebro (o que eu leio no Obsidian)."""
from __future__ import annotations

from polypredictor import brain
from polypredictor.config import paths
from polypredictor.engine import TickReport
from polypredictor.paper.ledger import Ledger
from polypredictor.portfolio import portfolio_view
from polypredictor.report import performance_view
from polypredictor.state import load_state
from polypredictor.util import cents, fmt_local, local_tz, pct, table, usd, utcnow


def daily_review_due() -> bool:
    now = utcnow().astimezone(local_tz())
    return load_state().get("last_daily_review") != now.date().isoformat() and now.hour >= 22


def _signal_line(s, notes: dict) -> str:
    note = notes.get(s.market.slug)
    tag = f" | nota: [[{note['_arquivo'][:-3]}]] (decisão: {note.get('decisao', '?')})" if note else ""
    price = f" @ {cents(s.price)}" if s.price is not None else ""
    return f"**[{s.strategy}]** {s.market.label[:110]} — {s.outcome}{price} — {s.reason} | `{s.market.slug}`{tag}"


def briefing_markdown(rep: TickReport, max_research: int | None = None) -> str:
    s = rep.summary
    notes = brain.market_notes()
    # A fila tem exatamente o que o agente consegue pesquisar numa execução: nada de "deixei de fora".
    if max_research is None:
        from polypredictor import config

        max_research = int(config.load().agent.get("max_research_per_tick", 3))
    out = [
        f"# Briefing — tick {rep.tick} — {fmt_local(rep.started)} (horário de Brasília)",
        f"Modo **PAPER** | patrimônio {usd(s.equity)} ({pct(s.roi, sign=True)}) | caixa {usd(s.cash)} | posições {usd(s.positions_value)} | "
        f"realizado {usd(s.realized, sign=True)} | não realizado {usd(s.unrealized, sign=True)}",
        f"Motor levou {rep.seconds}s | catálogo: {rep.catalog} | laboratório: {rep.lab}",
    ]
    if daily_review_due():
        out.append("\n> [!important] REVISÃO DIÁRIA PENDENTE — siga a seção 'Revisão diária' do protocolo neste tick.")
    if rep.alerts:
        out.append("\n## Alertas")
        out += [f"- {a}" for a in rep.alerts]
    out.append("\n## O que o motor fez neste tick")
    done = [f"Liquidação: {x}" for x in rep.settlements] + [f"Saída: {x}" for x in rep.exits] + [f"Entrada: {x}" for x in rep.entries]
    out += [f"- {x}" for x in done] or ["- Nada executado."]

    ledger = Ledger()
    state = ledger.state()
    out.append("\n## Posições abertas")
    if state.positions:
        rows = []
        for p in sorted(state.positions.values(), key=lambda x: x.end_date or ""):
            bid, ask = rep.marks.get(p.token_id) or (None, None)
            pnl = p.shares * bid - p.cost if bid is not None else None
            rows.append([p.question[:60], p.outcome, f"{p.shares:g}", cents(p.avg_cost), f"{cents(bid)}/{cents(ask)}",
                         usd(pnl, sign=True) if pnl is not None else "-", f"{p.model_prob:.2f}" if p.model_prob is not None else "-",
                         p.strategy, (p.end_date or "")[:10], p.slug])
        out.append(table(rows, ["Mercado", "Lado", "Shares", "Custo", "Bid/Ask", "PnL", "Prob", "Estratégia", "Fim", "slug"]))
    else:
        out.append("Sem posições.")
    if rep.attention:
        out.append("\n## Posições que pedem atenção")
        out += [f"- {a}" for a in rep.attention]

    out.append("\n## Sinais quantitativos (modelo vs preço)")
    any_quant = False
    for r in rep.results:
        trades = [x for x in r.signals if x.kind in ("trade", "arb")]
        if not trades:
            continue
        any_quant = True
        # Estratégia quantitativa sem execução automática está em avaliação: eu só conto os sinais para o
        # agente não gastar pesquisa com um modelo que ainda não provou nada.
        if r.name in ("crypto", "weather") and not any(x.auto for x in trades):
            out.append(f"### {r.name}\n- {len(trades)} sinais em avaliação (execução automática desligada): não operar manualmente.")
            continue
        out.append(f"### {r.name}")
        for x in trades[:6]:
            flag = "auto" if x.auto else "manual"
            out.append(f"- ({flag}, edge {x.edge:+.3f}) {x.market.label[:100]} — {x.outcome} @ {cents(x.price)} — {x.reason} | `{x.market.slug}`")
    if not any_quant:
        out.append("- Nenhum sinal quantitativo acima do edge mínimo.")

    out.append(f"\n## Fila de pesquisa para o agente ({min(max_research, len(rep.research))} de {len(rep.research)} candidatos; pesquise todos)")
    if rep.research:
        out += [f"{i}. {_signal_line(x, notes)}" for i, x in enumerate(rep.research[:max_research], 1)]
    else:
        out.append("- Fila vazia.")

    out.append("\n## Estatísticas das estratégias")
    for r in rep.results:
        out.append(f"- {r.name}: {r.stats}" + (f" | erros: {r.errors[:2]}" if r.errors else ""))
    if rep.rejections:
        out.append("\n## Ordens automáticas recusadas")
        out += [f"- {x}" for x in rep.rejections[:10]]
    return "\n".join(out) + "\n"


def write_outputs(rep: TickReport) -> str:
    """Grava briefing (data/), painéis e diário (brain/). Devolvo o texto do briefing."""
    text = briefing_markdown(rep)
    paths.briefings.mkdir(parents=True, exist_ok=True)
    (paths.briefings / "latest.md").write_text(text, encoding="utf-8")
    stamp = rep.started.astimezone(local_tz()).strftime("%Y%m%d-%H%M")
    (paths.briefings / f"{stamp}.md").write_text(text, encoding="utf-8")
    for old in sorted(paths.briefings.glob("2*.md"))[:-300]:
        old.unlink(missing_ok=True)

    state = Ledger().state()
    brain.write_panel("Portfólio", portfolio_view(state, rep.marks))
    brain.write_panel("Performance", performance_view(state, rep.marks))
    lab_panel = paths.brain / brain.PANEL_DIR / "Laboratório.md"
    if rep.tick % 6 == 0 or not lab_panel.exists():
        try:
            from polypredictor.lab import lab_view

            brain.write_panel("Laboratório", lab_view())
        except Exception as exc:  # o painel é informativo; não pode derrubar o tick
            rep.alerts.append(f"painel do laboratório: {exc}")
    top = rep.research[:8]
    last = [
        f"# Último tick: {rep.tick} em {fmt_local(rep.started)}",
        f"Patrimônio {usd(rep.summary.equity)} ({pct(rep.summary.roi, sign=True)}) — detalhes em [[Portfólio]] e [[Performance]].",
        "",
        "## Execuções do motor",
    ]
    last += [f"- {x}" for x in rep.settlements + rep.exits + rep.entries] or ["- Nada executado."]
    last += ["", "## Topo da fila de pesquisa"]
    last += [f"- [{x.strategy}] {x.market.label[:100]} — {x.reason}" for x in top] or ["- Vazia."]
    brain.write_panel("Último tick", "\n".join(last))
    # Só o clone do robô escreve no diário: no dev as ordens vão para o ledger de rascunho e não aconteceram.
    if rep.eventful and paths.is_runtime:
        brain.append_journal(
            f"tick {rep.tick} (motor)",
            [f"Liquidei: {x}" for x in rep.settlements] + [f"Saí: {x}" for x in rep.exits]
            + [f"Entrei: {x}" for x in rep.entries] + [f"Alerta: {x}" for x in rep.alerts],
        )
    return text
