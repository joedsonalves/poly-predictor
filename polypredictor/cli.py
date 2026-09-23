"""CLI `pp`: a porta de entrada que eu, o agendador e o agente Claude usamos."""
from __future__ import annotations

import argparse
import logging
import sys

from polypredictor.util import setup_console


def cmd_doctor(args) -> int:
    from polypredictor.views import doctor_view

    print(doctor_view())
    return 0


def cmd_search(args) -> int:
    from polypredictor.views import search_view

    print(search_view(" ".join(args.query), limit=args.limit))
    return 0


def cmd_market(args) -> int:
    from polypredictor.views import market_view

    print(market_view(args.ref))
    return 0


def cmd_catalog(args) -> int:
    from polypredictor.catalog import Catalog

    cat = Catalog()
    stats = cat.sync(full=True if args.full else None)
    print(f"Catálogo atualizado: {stats}")
    return 0


def cmd_buy(args) -> int:
    from polypredictor.config import paths
    from polypredictor.paper.broker import PaperBroker
    from polypredictor.portfolio import resolve_market

    if not paths.is_runtime:
        print("(clone dev: esta ordem vai para o ledger de rascunho em data/, não para o oficial)")
    if args.usd is None and not args.auto:
        print("Informe --usd X ou --auto (Kelly fracionado).")
        return 2
    market = resolve_market(args.ref)
    res = PaperBroker().buy(
        market,
        args.outcome,
        prob=args.prob,
        strategy=args.strategy,
        usd_amount=args.usd,
        auto=args.auto,
        max_price=args.max_price,
        min_edge=args.min_edge,
        thesis=args.thesis,
    )
    print(res.message if res.ok else f"ORDEM RECUSADA: {res.message}")
    return 0 if res.ok else 3


def cmd_sell(args) -> int:
    from polypredictor.paper.broker import PaperBroker
    from polypredictor.portfolio import resolve_market

    market = resolve_market(args.ref)
    res = PaperBroker().sell(market, args.outcome, shares=None if args.all else args.shares, reason=args.reason, min_price=args.min_price)
    print(res.message if res.ok else f"VENDA RECUSADA: {res.message}")
    return 0 if res.ok else 3


def cmd_portfolio(args) -> int:
    from polypredictor.paper.ledger import Ledger
    from polypredictor.portfolio import portfolio_view, position_marks

    ledger = Ledger()
    ledger.ensure_init()
    state = ledger.state()
    print(portfolio_view(state, position_marks(state)))
    return 0


def cmd_settle(args) -> int:
    from polypredictor.paper.ledger import Ledger
    from polypredictor.paper.settle import settle_resolved

    out = settle_resolved(Ledger())
    print("\n".join(out) or "Nenhuma posição resolvida.")
    return 0


def cmd_ship(args) -> int:
    from polypredictor import gitops

    url = gitops.ship(args.title, args.body or "", prefix=args.prefix)
    print(url or "Nada para enviar: working tree limpo e main sincronizada.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pp", description="Poly-Predictor: meu robô de predição no Polymarket")
    p.add_argument("-v", "--verbose", action="store_true", help="log detalhado")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("doctor", help="checa APIs, geobloqueio e ambiente")
    s.set_defaults(func=cmd_doctor)

    s = sub.add_parser("search", help="busca mercados por texto")
    s.add_argument("query", nargs="+")
    s.add_argument("--limit", type=int, default=6)
    s.set_defaults(func=cmd_search)

    s = sub.add_parser("market", help="detalhes de um mercado (slug, id ou condition id)")
    s.add_argument("ref")
    s.set_defaults(func=cmd_market)

    s = sub.add_parser("buy", help="compra paper (prob = probabilidade DESTE outcome)")
    s.add_argument("ref", help="slug, id ou condition id do mercado")
    s.add_argument("outcome", help="Yes/No ou o nome do outcome")
    s.add_argument("--prob", type=float, help="minha probabilidade para este outcome (0-1)")
    s.add_argument("--strategy", required=True, help="research, endgame, mover, smart_money, …")
    s.add_argument("--thesis", default="", help="por que estou entrando (vai para o ledger)")
    s.add_argument("--usd", type=float, help="valor em US$ (limitado pelas regras de risco)")
    s.add_argument("--auto", action="store_true", help="dimensiona por Kelly fracionado")
    s.add_argument("--max-price", type=float, dest="max_price")
    s.add_argument("--min-edge", type=float, default=0.03, dest="min_edge", help="edge líquido mínimo (padrão 0.03)")
    s.set_defaults(func=cmd_buy)

    s = sub.add_parser("sell", help="vende paper uma posição")
    s.add_argument("ref")
    s.add_argument("outcome")
    s.add_argument("--shares", type=float)
    s.add_argument("--all", action="store_true")
    s.add_argument("--reason", default="", help="por que estou saindo")
    s.add_argument("--min-price", type=float, dest="min_price")
    s.set_defaults(func=cmd_sell)

    s = sub.add_parser("portfolio", help="posições, caixa e PnL")
    s.set_defaults(func=cmd_portfolio)

    s = sub.add_parser("settle", help="liquida posições de mercados já resolvidos")
    s.set_defaults(func=cmd_settle)

    s = sub.add_parser("catalog", help="atualiza o catálogo local de mercados")
    s.add_argument("--full", action="store_true", help="força a varredura completa (~2 min)")
    s.set_defaults(func=cmd_catalog)

    s = sub.add_parser("ship", help="branch + commit + push + PR + merge da mudança atual")
    s.add_argument("-t", "--title", required=True, help="título em primeira pessoa")
    s.add_argument("-b", "--body", default="", help="corpo do PR em primeira pessoa")
    s.add_argument("--prefix", default="dev", help="prefixo da branch (dev, tick, …)")
    s.set_defaults(func=cmd_ship)
    return p


def main(argv: list[str] | None = None) -> int:
    setup_console()
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return args.func(args) or 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        if args.verbose:
            raise
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1
