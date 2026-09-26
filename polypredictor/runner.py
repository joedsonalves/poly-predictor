"""Tick completo: git → motor → agente Claude → ship.

O Agendador do Windows chama `pp tick --heartbeat` a cada minuto. Esse processo leve (o lançador) confere
pausa, trava e intervalo; se o tick venceu, puxa a main e dispara o tick de verdade num processo novo — assim
o tick sempre roda com o código recém-mergeado e o intervalo muda só editando `schedule.tick_minutes`.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time

from polypredictor import config
from polypredictor.config import paths
from polypredictor.state import append_history, load_state, save_state
from polypredictor.util import fmt_local, iso, local_tz, parse_ts, utcnow

log = logging.getLogger("polypredictor.tick")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOCK_STALE_MINUTES = 40

# O que o agente pode usar. Fica no código (e não na config) porque o próprio agente edita o config.toml, e no
# modo -p o settings.json do projeto não vale para uma pasta que nunca foi aberta de forma interativa.
AGENT_ALLOWED = [
    "Bash(pp *)", "Bash(pp)", "Bash(cd *)",
    "Read", "Glob", "Grep",
    "Edit(brain/**)", "Edit(config.toml)",
    "WebSearch", "WebFetch",
    "mcp__claude-in-chrome",
]
AGENT_DENIED = ["Bash(pp ship *)", "Bash(git *)", "Read(./.env)", "Read(./.env.*)", "Edit(./.env)", "Edit(./.env.*)"]
LIMIT_RE = re.compile(r"usage limit|limit reached|hit your (?:usage )?limit|out of (?:extra )?usage|limite de uso", re.I)


# ---------------------------------------------------------------- log
def setup_logging() -> None:
    root = logging.getLogger()
    if any(getattr(h, "_pp_tick", False) for h in root.handlers):
        return
    paths.ensure()
    day = utcnow().astimezone(local_tz()).date().isoformat()
    fh = logging.FileHandler(paths.logs / f"tick-{day}.log", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    fh._pp_tick = True  # type: ignore[attr-defined]
    # O console só mostra avisos: o progresso eu imprimo com say(), senão cada linha sairia duas vezes.
    for h in root.handlers:
        if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler):
            h.setLevel(logging.WARNING)
    root.addHandler(fh)
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # Guardo 30 dias de log.
    for old in sorted(paths.logs.glob("tick-*.log"))[:-30]:
        old.unlink(missing_ok=True)


def say(msg: str) -> None:
    """Mensagem para o console (quando existe; no pythonw não existe) e para o log."""
    log.info(msg)
    if sys.stdout is not None:
        print(msg, flush=True)


# ---------------------------------------------------------------- trava
def pid_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        # os.kill(pid, 0) no Windows MATA o processo; eu consulto o código de saída pela API.
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def lock_info() -> dict | None:
    try:
        return json.loads(paths.tick_lock.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {} if paths.tick_lock.exists() else None


def lock_active() -> bool:
    info = lock_info()
    if info is None:
        return False
    since = parse_ts(info.get("since"))
    pid = int(info.get("pid") or 0)
    fresh = since is not None and (utcnow() - since).total_seconds() < LOCK_STALE_MINUTES * 60
    return fresh and (pid_alive(pid) if pid else True)


class TickLock:
    def __init__(self):
        self.acquired = False

    def acquire(self) -> bool:
        paths.ensure()
        for _ in range(2):
            try:
                fd = os.open(paths.tick_lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if lock_active():
                    return False
                paths.tick_lock.unlink(missing_ok=True)  # trava velha de um tick que morreu
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"pid": os.getpid(), "since": iso()}, fh)
            self.acquired = True
            return True
        return False

    def release(self) -> None:
        if self.acquired:
            paths.tick_lock.unlink(missing_ok=True)
            self.acquired = False


# ---------------------------------------------------------------- agenda
def tick_due(st: dict | None = None, now: dt.datetime | None = None) -> bool:
    st = load_state() if st is None else st
    minutes = float(config.load().schedule.get("tick_minutes", 10))
    last = parse_ts(st.get("last_tick_start"))
    # 20 s de folga para o disparo do agendador, que nunca cai exatamente no mesmo segundo.
    return last is None or ((now or utcnow()) - last).total_seconds() >= minutes * 60 - 20


def next_tick_at(st: dict | None = None) -> dt.datetime | None:
    st = load_state() if st is None else st
    last = parse_ts(st.get("last_tick_start"))
    if last is None:
        return None
    return last + dt.timedelta(minutes=float(config.load().schedule.get("tick_minutes", 10)))


def in_active_hours(spec: str, now: dt.datetime | None = None) -> bool:
    """Janela local tipo "08-23" ou "22:30-06:00" (atravessando a meia-noite)."""
    spec = (spec or "00-24").strip()
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*-\s*(\d{1,2})(?::(\d{2}))?", spec)
    if not m:
        return True
    start = int(m[1]) * 60 + int(m[2] or 0)
    end = int(m[3]) * 60 + int(m[4] or 0)
    local = (now or utcnow()).astimezone(local_tz())
    cur = local.hour * 60 + local.minute
    if start == end or (start == 0 and end >= 24 * 60):
        return True
    return start <= cur < end if start < end else (cur >= start or cur < end)


# ---------------------------------------------------------------- lançador
def launch(heartbeat: bool, force: bool, child_args: list[str]) -> int:
    """Processo leve chamado pelo agendador (ou por `pp tick`): decide se roda e dispara o tick."""
    setup_logging()
    if paths.pause_flag.exists() and not force:
        if not heartbeat:
            say("Robô pausado (pp resume para retomar, ou pp tick --force).")
        return 0
    if lock_active():
        if not heartbeat:
            say("Já existe um tick em andamento.")
        return 0
    if heartbeat and not tick_due():
        return 0
    if paths.is_runtime and config.load().schedule.get("git_sync", True):
        from polypredictor import gitops

        try:
            before = gitops.run("git", "rev-parse", "HEAD", check=False)
            gitops.sync_main()
            if gitops.run("git", "rev-parse", "HEAD", check=False) != before:
                restart_dashboard()
        except Exception as exc:  # sem rede ou conflito: rodo com o código local mesmo
            log.warning("git sync falhou: %s", exc)
            save_state(last_git_error=f"{fmt_local(utcnow())}: {exc}")
    cmd = [sys.executable, "-m", "polypredictor", "tick", "--run", *child_args]
    # No terminal o filho herda o console (eu vejo o progresso); no agendador (pythonw) não abre janela.
    flags = NO_WINDOW if sys.stdout is None else 0
    return subprocess.run(cmd, cwd=paths.root, creationflags=flags).returncode


def restart_dashboard() -> None:
    """Chegou código novo: o dashboard (processo longo) precisa subir de novo para usar a versão nova."""
    from polypredictor import scheduler

    try:
        info = scheduler.info(scheduler.DASH_TASK)
        here = info and os.path.normcase(os.path.abspath(info.get("Dir") or "")) == os.path.normcase(str(paths.root))
        if here and info.get("State") == "Running":
            scheduler.restart(scheduler.DASH_TASK)
            log.info("dashboard reiniciado com o código novo")
    except Exception as exc:
        log.warning("não consegui reiniciar o dashboard: %s", exc)


# ---------------------------------------------------------------- agente
QUANT_TAGS = ("[crypto]", "[weather]", "[arb]")


def attention_keys(rep) -> list[str]:
    """Identidade estável de cada ponto de atenção (o texto muda com o preço; o slug e o tipo não).

    Posições das estratégias quantitativas ficam de fora: quem cuida delas é o motor (saída pelo modelo). Em 23/09
    as 25 posições de clima oscilando chamaram o agente quase todo tick e queimaram a cota.
    """
    keys = []
    for line in rep.attention:
        if any(tag in line for tag in QUANT_TAGS):
            continue
        slug = line.rsplit("`", 2)[-2] if line.count("`") >= 2 else line[:60]
        kind = "fim" if "termina em" in line else "queda"
        keys.append(f"{kind}:{slug}")
    return sorted(set(keys))


def agent_gate(rep, cfg, review_due: bool, forced: bool = False) -> tuple[bool, str]:
    a = cfg.agent
    if forced:
        return True, "forçado"
    if not a.get("enabled", True):
        return False, "agente desligado na config"
    st = load_state()
    until = parse_ts(st.get("agent_backoff_until"))
    if until and utcnow() < until:
        return False, f"limite de uso da assinatura até {fmt_local(until)}"
    every = int(a.get("every_n_ticks", 1))
    # Fora da cadência eu só chamo o agente para o que é urgente: posição nova pedindo atenção ou revisão diária.
    new_attention = set(attention_keys(rep)) - set(st.get("agent_seen_attention") or [])
    last_run = parse_ts((st.get("last_agent") or {}).get("at"))
    gap = float(a.get("urgent_min_gap_minutes", 60))
    cooled = last_run is None or (utcnow() - last_run).total_seconds() >= gap * 60
    urgent = (bool(new_attention) and cooled) or review_due
    if every > 1 and rep.tick % every and not urgent:
        return False, f"roda a cada {every} ticks"
    if not in_active_hours(str(a.get("active_hours", "00-24"))):
        return False, f"fora da janela {a.get('active_hours')}"
    today = utcnow().astimezone(local_tz()).date().isoformat()
    runs = int((st.get("agent_runs") or {}).get(today, 0))
    if runs >= int(a.get("max_runs_per_day", 144)):
        return False, f"teto diário de {runs} execuções atingido"
    if a.get("skip_when_idle", True) and not (rep.research or rep.attention or rep.eventful or review_due):
        return False, "nada novo para o agente"
    return True, ""


def build_prompt(briefing: str, cfg, rep, review_due: bool) -> str:
    a = cfg.agent
    protocol = paths.agent_prompt.read_text(encoding="utf-8")
    params = [
        "# Parâmetros deste tick",
        f"- tick {rep.tick} às {fmt_local(rep.started)} (horário de Brasília); você tem até {a.timeout_minutes} min, então seja objetivo",
        f"- pesquise no máximo {a.max_research_per_tick} mercado(s) da fila",
        f"- edge líquido mínimo para apostar: {a.get('min_edge', 0.03)} (use 0.05 se a regra de resolução for ambígua)",
        f"- Chrome disponível: {'sim' if a.get('chrome', True) else 'não'}",
        f"- revisão diária: {'PENDENTE — faça neste tick' if review_due else 'não'}",
        f"- clone: {'robô (ledger oficial)' if paths.is_runtime else 'dev (ledger de rascunho)'}",
        f"- provedor ativo: {cfg.general.get('provider', 'polymarket')}",
    ]
    return f"{protocol}\n\n---\n\n" + "\n".join(params) + f"\n\n---\n\n{briefing}"


def find_claude(cfg) -> str | None:
    custom = str(cfg.agent.get("claude_path") or "").strip()
    if custom and os.path.exists(custom):
        return custom
    found = shutil.which("claude")
    if found:
        return found
    for guess in (os.path.expanduser("~/.local/bin/claude.exe"), os.path.expanduser("~/AppData/Roaming/npm/claude.cmd")):
        if os.path.exists(guess):
            return guess
    return None


def kill_tree(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, creationflags=NO_WINDOW)
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def parse_reset(text: str, now: dt.datetime | None = None) -> dt.datetime | None:
    """Quando a cota volta: "...|1790150400" (epoch) ou "resets 5am"/"resets 17:30" (horário local)."""
    now = now or utcnow()
    if m := re.search(r"\|(\d{10})\b", text):
        return dt.datetime.fromtimestamp(int(m[1]), dt.timezone.utc)
    if m := re.search(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text, re.I):
        hour, minute = int(m[1]), int(m[2] or 0)
        if m[3]:
            hour = hour % 12 + (12 if m[3].lower() == "pm" else 0)
        local = now.astimezone(local_tz())
        target = local.replace(hour=hour % 24, minute=minute, second=0, microsecond=0)
        if target <= local:
            target += dt.timedelta(days=1)
        return target.astimezone(dt.timezone.utc)
    return None


def _last_json(stdout: str) -> dict:
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {}


def run_agent(prompt: str, cfg) -> dict:
    a = cfg.agent
    exe = find_claude(cfg)
    if not exe:
        return {"ok": False, "error": "claude não encontrado no PATH (configure agent.claude_path)"}
    cmd = [
        exe, "-p", "--output-format", "json", "--model", str(a.get("model", "sonnet")),
        "--permission-mode", "dontAsk", "--no-session-persistence",
        "--allowed-tools", *AGENT_ALLOWED,
        # O ship é do runner; o agente não mexe em git nem lê segredos.
        "--disallowed-tools", *AGENT_DENIED,
    ]
    if a.get("effort"):
        cmd += ["--effort", str(a.effort)]
    cmd.append("--chrome" if a.get("chrome", True) else "--no-chrome")
    env = {**os.environ, "POLYPREDICTOR_TICK": "1", "PYTHONIOENCODING": "utf-8"}
    if paths.venv_scripts.exists():
        env["PATH"] = str(paths.venv_scripts) + os.pathsep + env.get("PATH", "")
    timeout = float(a.get("timeout_minutes", 8)) * 60
    t0 = time.monotonic()
    proc = subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace", cwd=paths.root, env=env, creationflags=NO_WINDOW,
    )
    try:
        stdout, stderr = proc.communicate(prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        # O claude abre subprocessos (bash, MCP); mato a árvore inteira para não sobrar nada preso.
        kill_tree(proc.pid)
        try:
            stdout, stderr = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            stdout, stderr = "", ""
        return {"ok": False, "error": f"estourou {a.get('timeout_minutes', 8)} min", "seconds": round(time.monotonic() - t0)}

    data = _last_json(stdout)
    text = str(data.get("result") or "")
    out = {
        "ok": proc.returncode == 0 and bool(data) and not data.get("is_error"),
        "summary": text.strip(),
        "seconds": round(time.monotonic() - t0),
        "turns": data.get("num_turns"),
        "cost_usd": data.get("total_cost_usd"),
        "denials": len(data.get("permission_denials") or []),
        "denied": [
            f"{d.get('tool_name')}: {str((d.get('tool_input') or {}).get('command') or (d.get('tool_input') or {}).get('file_path') or d.get('tool_input'))[:160]}"
            for d in (data.get("permission_denials") or [])[:8]
        ],
    }
    if not out["ok"]:
        blob = f"{text} {stderr[-3000:]} {stdout[-1000:] if not data else ''}"
        out["error"] = (text or stderr or stdout or f"código {proc.returncode}").strip()[:500]
        if LIMIT_RE.search(blob):
            until = parse_reset(blob) or utcnow() + dt.timedelta(minutes=30)
            out["limited_until"] = iso(until + dt.timedelta(minutes=2))
    return out


# ---------------------------------------------------------------- tick
def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        line = line.strip().lstrip("#*-> ").strip().strip("*").strip()
        if line:
            return line[:90]
    return ""


def tick_pr_text(rep, agent: dict | None) -> tuple[str, str]:
    parts = []
    if rep.entries:
        parts.append(f"{len(rep.entries)} entrada(s) automática(s)")
    if rep.exits:
        parts.append(f"{len(rep.exits)} saída(s)")
    if rep.settlements:
        parts.append(f"{len(rep.settlements)} liquidação(ões)")
    headline = _first_line(agent.get("summary", "")) if agent and agent.get("ok") else ""
    title = f"Tick {rep.tick}: {headline or ', '.join(parts) or 'atualizo o cérebro'}"
    body = ["## Motor"]
    body += [f"- {x}" for x in rep.settlements + rep.exits + rep.entries] or ["- Nada executado."]
    body += ["", "## Agente"]
    if agent is None:
        body.append("Não rodou neste tick.")
    elif agent.get("ok"):
        body.append(agent.get("summary") or "(sem resumo)")
    else:
        body.append(f"Falhou: {agent.get('error')}")
    return title, "\n".join(body)


def run_tick(agent_flag: bool | None = None, ship_flag: bool | None = None) -> int:
    setup_logging()
    lock = TickLock()
    if not lock.acquire():
        say("Outro tick está em andamento; saio sem fazer nada.")
        return 0
    try:
        return _run(agent_flag, ship_flag)
    finally:
        lock.release()


def _run(agent_flag: bool | None, ship_flag: bool | None) -> int:
    t0 = utcnow()
    cfg = config.reload()
    save_state(last_tick_start=iso(t0))
    from polypredictor.briefing import daily_review_due, write_outputs
    from polypredictor.engine import run_engine

    entry: dict = {"start": iso(t0)}
    rep = None
    try:
        rep = run_engine(execute=True)
        text = write_outputs(rep)
        entry.update(tick=rep.tick, equity=round(rep.summary.equity, 2), cash=round(rep.summary.cash, 2),
                     entries=len(rep.entries), exits=len(rep.exits), settlements=len(rep.settlements),
                     research=len(rep.research), alerts=rep.alerts[:5], engine_seconds=rep.seconds,
                     strategies={r.name: {"sinais": len(r.signals), "auto": sum(1 for x in r.signals if x.auto),
                                          "erros": len(r.errors), "segundos": r.stats.get("segundos")} for r in rep.results})
        say(f"Tick {rep.tick}: motor em {rep.seconds}s — patrimônio ${rep.summary.equity:,.2f}, "
            f"{len(rep.entries)} entradas, {len(rep.exits)} saídas, {len(rep.settlements)} liquidações, fila {len(rep.research)}")
    except Exception as exc:
        log.exception("motor falhou")
        entry["error"] = f"motor: {exc}"
        text = None

    agent_result = None
    review_due = False
    if rep is not None and text is not None and agent_flag is not False:
        review_due = daily_review_due()
        ok, why = agent_gate(rep, cfg, review_due, forced=agent_flag is True)
        if ok:
            say("Chamando o agente Claude…")
            try:
                agent_result = run_agent(build_prompt(text, cfg, rep, review_due), cfg)
            except Exception as exc:
                log.exception("agente falhou")
                agent_result = {"ok": False, "error": str(exc)}
            say(f"Agente: {'ok' if agent_result.get('ok') else 'FALHOU'} em {agent_result.get('seconds', '?')}s"
                + (f" — {agent_result.get('error')}" if not agent_result.get("ok") else f" — {_first_line(agent_result.get('summary', ''))}"))
            _record_agent(agent_result, review_due)
            if agent_result.get("ok"):
                save_state(agent_seen_attention=attention_keys(rep), reviewed_attention=_reviewed(rep))
        else:
            say(f"Agente não chamado: {why}")
            entry["agent_skipped"] = why
    if agent_result is not None:
        entry["agent"] = {k: agent_result.get(k) for k in ("ok", "seconds", "turns", "cost_usd", "error", "denials")}

    ship_on = paths.is_runtime and config.load().schedule.get("ship", True)
    if ship_flag is not None:
        ship_on = ship_flag
    if ship_on and rep is not None:
        from polypredictor import gitops

        try:
            if gitops.dirty():
                title, body = tick_pr_text(rep, agent_result)
                url = gitops.ship(title, body, prefix="tick")
                entry["pr"] = url
                say(f"Ship: {url}")
        except Exception as exc:
            log.exception("ship falhou")
            entry["ship_error"] = str(exc)[:300]
            save_state(last_ship_error=f"{fmt_local(utcnow())}: {exc}")

    entry["seconds"] = round((utcnow() - t0).total_seconds(), 1)
    append_history(entry)
    save_state(last_tick_end=iso(), last_tick_seconds=entry["seconds"], last_tick=entry)
    return 1 if "error" in entry else 0


def _reviewed(rep) -> dict:
    """Preço de cada posição que estava na atenção quando o agente revisou (para não repetir sem novidade)."""
    st = load_state()
    out = {k: v for k, v in (st.get("reviewed_attention") or {}).items()
           if (parse_ts(v.get("at")) or utcnow()) > utcnow() - dt.timedelta(days=3)}
    slugs = {line.rsplit("`", 2)[-2] for line in rep.attention if line.count("`") >= 2}
    try:
        from polypredictor.paper.ledger import Ledger

        for p in Ledger().state().positions.values():
            if p.slug in slugs:
                bid = (rep.marks.get(p.token_id) or (None, None))[0]
                out[p.token_id] = {"bid": bid, "at": iso()}
    except Exception as exc:  # não pode derrubar o tick
        log.warning("não consegui guardar as revisões do agente: %s", exc)
    return out


def _record_agent(result: dict, review_due: bool) -> None:
    st = load_state()
    today = utcnow().astimezone(local_tz()).date().isoformat()
    runs = {d: n for d, n in (st.get("agent_runs") or {}).items() if d >= (dt.date.fromisoformat(today) - dt.timedelta(days=7)).isoformat()}
    runs[today] = int(runs.get(today, 0)) + 1
    updates: dict = {"agent_runs": runs, "last_agent": {**{k: result.get(k) for k in ("ok", "seconds", "turns", "cost_usd", "error", "denied")}, "at": iso(), "summary": (result.get("summary") or "")[:2000]}}
    if result.get("denied"):
        log.warning("agente teve %d ferramenta(s) negada(s): %s", len(result["denied"]), result["denied"])
    if result.get("limited_until"):
        updates["agent_backoff_until"] = result["limited_until"]
        log.warning("cota da assinatura esgotada; agente volta em %s", result["limited_until"])
    if result.get("ok") and review_due:
        updates["last_daily_review"] = today
    save_state(**updates)
