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
