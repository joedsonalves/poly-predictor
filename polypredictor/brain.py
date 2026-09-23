"""Ponte com o cérebro Obsidian (`brain/`): notas de mercado, diário e painéis gerados pelo motor."""
from __future__ import annotations

from pathlib import Path

from polypredictor.config import paths
from polypredictor.models import Market
from polypredictor.util import fmt_local, iso, local_tz, utcnow

MARKETS_DIR = "03 - Mercados"
JOURNAL_DIR = "04 - Diário"
PANEL_DIR = "07 - Painel"


def parse_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    meta = {}
    for line in text[3:end].splitlines():
        if ":" in line and not line.startswith((" ", "\t", "-")):
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta


def market_notes() -> dict[str, dict]:
    """slug -> frontmatter de cada nota em 03 - Mercados (é assim que eu sei o que já foi pesquisado)."""
    out: dict[str, dict] = {}
    folder = paths.brain / MARKETS_DIR
    if not folder.exists():
        return out
    for f in folder.glob("*.md"):
        try:
            meta = parse_frontmatter(f.read_text(encoding="utf-8"))
        except OSError:
            continue
        meta["_arquivo"] = f"{MARKETS_DIR}/{f.name}"
        out[meta.get("slug") or f.stem] = meta
    return out


def note_path(slug: str) -> Path:
    return paths.brain / MARKETS_DIR / f"{slug}.md"


def create_market_note(m: Market, price: float | None) -> tuple[Path, bool]:
    path = note_path(m.slug)
    if path.exists():
        return path, False
    now = iso()
    rules = (m.description or "").strip().replace("\n\n", "\n")
    rules = rules[:1500] + ("…" if len(rules) > 1500 else "")
    content = f"""---
slug: {m.slug}
mercado: "{m.question.replace('"', "'")}"
evento: "{m.event_title.replace('"', "'")}"
categoria: {m.category}
condition_id: {m.condition_id}
link: {m.url}
fim: {iso(m.end_date) if m.end_date else ''}
criado: {now}
atualizado: {now}
preco_na_analise: {price if price is not None else ''}
prob_estimada:
decisao: pendente
revisar_apos:
tags: [mercado, {m.category}]
---

# {m.question}

> [!info] Regras de resolução (copiadas do Polymarket)
> {rules.replace(chr(10), chr(10) + '> ')}

## O que eu sei (com fontes)
-

## Probabilidade
- Visão de fora (taxa-base):
- Visão de dentro (o que muda neste caso):
- Estimativa final:

## Decisão
-

## Histórico
- {fmt_local(utcnow())}: nota criada com o preço em {f'{price * 100:.1f}¢' if price is not None else '?'}
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return path, True


def journal_path(day=None) -> Path:
    day = day or utcnow().astimezone(local_tz()).date()
    return paths.brain / JOURNAL_DIR / f"{day.isoformat()}.md"


def append_journal(title: str, lines: list[str]) -> None:
    path = journal_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        day = path.stem
        path.write_text(f"---\ntags: [diario]\n---\n# Diário {day}\n\nVoltar: [[00 - Home]]\n", encoding="utf-8", newline="\n")
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(f"\n### {fmt_local(utcnow(), with_date=False)} — {title}\n")
        for line in lines:
            fh.write(f"- {line}\n")


def write_panel(name: str, content: str) -> None:
    path = paths.brain / PANEL_DIR / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    header = f"---\ntags: [painel]\natualizado: {iso()}\n---\n> Gerado automaticamente pelo motor em {fmt_local(utcnow())}. Não edite à mão.\n\n"
    path.write_text(header + content + "\n", encoding="utf-8", newline="\n")
