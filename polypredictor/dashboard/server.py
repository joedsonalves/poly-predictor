"""Dashboard web local do Poly-Predictor (http://127.0.0.1:8787).

Servidor da biblioteca padrão (sem dependência nova), só em 127.0.0.1. Como o agente navega na web com o meu
Chrome, eu me protejo de página maliciosa: toda chamada da API exige um token que só a própria página conhece,
o cabeçalho Host tem que ser o local (contra DNS rebinding) e POST de outra origem é recusado.

Toda mudança de configuração feita aqui vira commit → PR → merge, como qualquer micro atualização. O ship
espera o tick em andamento terminar e segura a trava do tick enquanto roda, para os dois nunca mexerem no git
ao mesmo tempo.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import mimetypes
import os
import queue
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from polypredictor import config, runner
from polypredictor.config import paths
from polypredictor.dashboard import configedit
from polypredictor.state import history, load_state
from polypredictor.util import iso, local_tz, parse_ts, utcnow

log = logging.getLogger("polypredictor.dashboard")
STATIC = Path(__file__).parent / "static"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0)
MAX_BODY = 256 * 1024


# ---------------------------------------------------------------- cache
class TTLCache:
    def __init__(self):
        self._data: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()

    def get(self, key: str, ttl: float, fn):
        now = time.monotonic()
        with self._lock:
            hit = self._data.get(key)
            if hit and now - hit[0] < ttl:
                return hit[1]
        value = fn()
        with self._lock:
            self._data[key] = (time.monotonic(), value)
        return value

    def drop(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)


CACHE = TTLCache()


# ---------------------------------------------------------------- ship da config
class Shipper:
    """Fila de ships pedidos pelo dashboard (uma thread só, na ordem)."""

    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.last: dict | None = None
        self.pending = 0
        threading.Thread(target=self._loop, name="shipper", daemon=True).start()

    def submit(self, title: str, body: str, ship_paths: list[str]) -> None:
        self.pending += 1
        self.q.put((title, body, ship_paths))

    def _loop(self) -> None:
        from polypredictor import gitops

        while True:
            title, body, ship_paths = self.q.get()
            try:
                deadline = time.time() + 30 * 60
                lock = runner.TickLock()
                while not lock.acquire():
                    if time.time() > deadline:
                        raise RuntimeError("o tick não liberou a trava em 30 min")
                    time.sleep(5)
                try:
                    url = gitops.ship(title, body, prefix="dash", paths=ship_paths)
                finally:
                    lock.release()
                self.last = {"at": iso(), "title": title, "url": url, "ok": True,
                             "note": None if url else "nada para enviar (o tick já tinha levado a mudança)"}
            except Exception as exc:
                log.exception("ship do dashboard falhou")
                self.last = {"at": iso(), "title": title, "ok": False, "error": str(exc)[:400]}
            finally:
                self.pending -= 1


SHIPPER: Shipper | None = None


# ---------------------------------------------------------------- dados
def _ledger_state():
    from polypredictor.paper.ledger import Ledger

    return Ledger().state()


def _marks(state) -> dict:
    from polypredictor.portfolio import position_marks

    tokens = tuple(sorted(state.positions))
    if not tokens:
        return {}
    return CACHE.get(f"marks:{hash(tokens)}", 45, lambda: position_marks(state))


def _num(x, digits: int = 4):
    return None if x is None else round(float(x), digits)


def api_overview(_q) -> dict:
    from polypredictor.portfolio import summarize

    cfg = config.reload()
    st = load_state()
    now = utcnow()
    state = _ledger_state()
    try:
        marks = _marks(state)
    except Exception as exc:  # sem rede: marco pelo custo
        log.warning("marcação falhou: %s", exc)
        marks = {}
    s = summarize(state, marks)
    a = cfg.agent
    today = now.astimezone(local_tz()).date().isoformat()
    backoff = parse_ts(st.get("agent_backoff_until"))
    lock = runner.lock_info() if runner.lock_active() else None
    nxt = runner.next_tick_at(st)
    pause_text = paths.pause_flag.read_text(encoding="utf-8") if paths.pause_flag.exists() else ""
    return {
        "now": iso(now),
        "clone": "robô" if paths.is_runtime else "dev",
        "root": str(paths.root),
        "mode": cfg.general.mode,
        "paused": paths.pause_flag.exists(),
        "pause_reason": pause_text.split(" ", 1)[1] if " " in pause_text else "",
        "running": bool(lock),
        "running_since": (lock or {}).get("since"),
        "tick_minutes": cfg.schedule.tick_minutes,
        "last_tick": st.get("last_tick"),
        "last_tick_start": st.get("last_tick_start"),
        "next_tick": iso(nxt) if nxt else None,
        "summary": {
            "equity": _num(s.equity, 2), "cash": _num(s.cash, 2), "positions_value": _num(s.positions_value, 2),
            "unrealized": _num(s.unrealized, 2), "realized": _num(s.realized, 2), "deposits": _num(s.deposits, 2),
            "fees": _num(s.fees, 2), "roi": _num(s.roi, 5), "open_positions": len(state.positions), "closed_trades": len(state.closed),
        },
        "agent": {
            "enabled": bool(a.get("enabled", True)), "model": a.get("model"), "effort": a.get("effort"),
            "every_n_ticks": a.get("every_n_ticks"), "active_hours": a.get("active_hours"),
            "max_runs_per_day": a.get("max_runs_per_day"), "runs_today": (st.get("agent_runs") or {}).get(today, 0),
            "backoff_until": iso(backoff) if backoff and backoff > now else None,
            "last": st.get("last_agent"),
        },
        "errors": {"git": st.get("last_git_error"), "ship": st.get("last_ship_error")},
        "dashboard_ship": {"pending": SHIPPER.pending if SHIPPER else 0, "last": SHIPPER.last if SHIPPER else None},
    }


def api_scheduler(_q) -> dict:
    from polypredictor import scheduler

    def fetch():
        out = {}
        for key, name in (("tick", scheduler.TICK_TASK), ("dashboard", scheduler.DASH_TASK)):
            try:
                info = scheduler.info(name)
            except Exception as exc:
                info = {"error": str(exc)}
            if info and info.get("Dir"):
                info["here"] = os.path.normcase(os.path.abspath(info["Dir"])) == os.path.normcase(str(paths.root))
            out[key] = info
        return out

    return CACHE.get("scheduler", 20, fetch)


def api_history(q) -> dict:
    limit = int((q.get("limit") or ["1500"])[0])
    return {"ticks": history(limit)}


def api_positions(_q) -> dict:
    from polypredictor.util import hours_until

    state = _ledger_state()
    try:
        marks = _marks(state)
    except Exception:
        marks = {}
    open_rows = []
    for p in sorted(state.positions.values(), key=lambda x: x.end_date or ""):
        bid, ask = marks.get(p.token_id) or (None, None)
        value = p.shares * bid if bid is not None else None
        h = hours_until(parse_ts(p.end_date))
        open_rows.append({
            "question": p.question, "outcome": p.outcome, "slug": p.slug, "strategy": p.strategy,
            "shares": _num(p.shares, 2), "avg_cost": _num(p.avg_cost), "cost": _num(p.cost, 2),
            "bid": bid, "ask": ask, "value": _num(value, 2), "pnl": _num(value - p.cost, 2) if value is not None else None,
            "model_prob": p.model_prob, "entry_price": _num(p.entry_price), "end_date": p.end_date,
            "hours_left": _num(h, 1), "opened_at": p.opened_at, "thesis": p.thesis,
            "url": (f"https://kalshi.com/markets/{p.slug.split('-')[0].lower()}" if p.token_id.startswith("K:")
                    else f"https://polymarket.com/market/{p.slug}") if p.slug else None,
        })
    closed = [
        {"question": t.question, "outcome": t.outcome, "slug": t.slug, "strategy": t.strategy, "opened_at": t.opened_at,
         "closed_at": t.closed_at, "how": t.how, "invested": _num(t.invested, 2), "pnl": _num(t.pnl, 2), "roi": _num(t.roi),
         "entry_price": _num(t.entry_price), "exit_price": _num(t.exit_price), "model_prob": t.model_prob}
        for t in reversed(state.closed[-300:])
    ]
    return {"open": open_rows, "closed": closed}


def api_performance(_q) -> dict:
    from polypredictor.report import CRITERIA, performance_rows

    state = _ledger_state()
    try:
        marks = _marks(state)
    except Exception:
        marks = {}
    cfg = config.load()
    strategies = []
    for name, sc in (cfg.get("strategies") or {}).items():
        strategies.append({"name": name, "enabled": bool(sc.get("enabled", True)),
                           "auto_execute": sc.get("auto_execute"), "min_edge": sc.get("min_edge")})
    last = (load_state().get("last_tick") or {}).get("strategies") or {}
    return {"rows": performance_rows(state, marks), "strategies": strategies, "last_run": last, "criteria": CRITERIA}


def api_briefing(_q) -> dict:
    f = paths.briefings / "latest.md"
    if not f.exists():
        return {"text": "", "at": None}
    return {"text": f.read_text(encoding="utf-8"), "at": iso(dt.datetime.fromtimestamp(f.stat().st_mtime, dt.timezone.utc))}


def api_config(_q) -> dict:
    return configedit.schema()


def api_logs(q) -> dict:
    n = min(int((q.get("lines") or ["300"])[0]), 3000)
    files = sorted(paths.logs.glob("tick-*.log"))
    lines: list[str] = []
    for f in reversed(files[-2:]):
        chunk = f.read_text(encoding="utf-8", errors="replace").splitlines()
        lines = chunk + lines
        if len(lines) >= n:
            break
    return {"lines": lines[-n:], "files": [f.name for f in files[-7:]]}


def _brain_file(rel: str) -> Path:
    target = (paths.brain / rel).resolve()
    if paths.brain.resolve() not in target.parents or target.suffix != ".md":
        raise PermissionError("caminho fora do cérebro")
    return target


def api_brain(_q) -> dict:
    from polypredictor.brain import MARKETS_DIR, journal_path, market_notes

    notes = []
    for slug, meta in market_notes().items():
        f = paths.brain / meta["_arquivo"]
        try:
            mtime = f.stat().st_mtime
        except OSError:
            continue
        notes.append({"slug": slug, "file": meta["_arquivo"], "mercado": meta.get("mercado", slug), "decisao": meta.get("decisao"),
                      "prob": meta.get("prob_estimada"), "preco": meta.get("preco_na_analise"), "atualizado": meta.get("atualizado"),
                      "categoria": meta.get("categoria"), "mtime": mtime})
    notes.sort(key=lambda n: -n["mtime"])
    j = journal_path()
    others = []
    for folder in ("05 - Lições", "06 - Revisões", "01 - Estratégias", "02 - Playbooks"):
        for f in sorted((paths.brain / folder).glob("*.md")):
            others.append({"folder": folder, "file": f"{folder}/{f.name}", "name": f.stem})
    return {
        "notes": notes[:200], "total_notes": len(notes), "markets_dir": MARKETS_DIR,
        "journal": {"file": f"{j.parent.name}/{j.name}", "text": j.read_text(encoding="utf-8") if j.exists() else ""},
        "others": others, "vault": str(paths.brain),
    }


def api_note(q) -> dict:
    rel = (q.get("path") or [""])[0]
    f = _brain_file(rel)
    return {"file": rel, "text": f.read_text(encoding="utf-8") if f.exists() else ""}


def api_lab(_q) -> dict:
    from polypredictor import lab

    def fetch():
        db = lab.connect()
        try:
            return {"summary": lab.summary(db), "rows": lab.scores(db)}
        finally:
            db.close()

    return CACHE.get("lab", 300, fetch)


GET_ROUTES = {
    "/api/overview": api_overview,
    "/api/scheduler": api_scheduler,
    "/api/history": api_history,
    "/api/positions": api_positions,
    "/api/performance": api_performance,
    "/api/briefing": api_briefing,
    "/api/config": api_config,
    "/api/logs": api_logs,
    "/api/brain": api_brain,
    "/api/note": api_note,
    "/api/lab": api_lab,
}


# ---------------------------------------------------------------- ações
def _fmt(v) -> str:
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (list, str)) else str(v).lower() if isinstance(v, bool) else str(v)


def post_config(body: dict) -> dict:
    changes = body.get("changes") or {}
    if not isinstance(changes, dict) or not changes:
        raise ValueError("nenhuma alteração enviada")
    changed = configedit.apply_changes(changes)
    config.reload()
    if not changed:
        return {"changed": [], "message": "Nada mudou."}
    names = ", ".join(k.split(".", 1)[-1] if k.count(".") == 1 else k for k, _, _ in changed[:3])
    title = f"Ajusto pelo dashboard: {names}" + (" e mais" if len(changed) > 3 else "")
    body_lines = ["Mudei a configuração pelo dashboard:", ""]
    body_lines += [f"- `{k}`: {_fmt(old)} → {_fmt(new)}" for k, old, new in changed]
    SHIPPER.submit(title, "\n".join(body_lines), ["config.toml"])
    return {"changed": [{"key": k, "old": old, "new": new} for k, old, new in changed],
            "message": "Salvo. O PR com a mudança está na fila (espera o tick em andamento terminar)."}


def post_pause(body: dict) -> dict:
    paths.ensure()
    reason = str(body.get("reason") or "pausado pelo dashboard")[:200]
    paths.pause_flag.write_text(f"{iso()} {reason}", encoding="utf-8")
    return {"paused": True}


def post_resume(_body: dict) -> dict:
    paths.pause_flag.unlink(missing_ok=True)
    return {"paused": False}


def _python() -> str:
    pyw = paths.venv_scripts / "pythonw.exe"
    return str(pyw) if pyw.exists() else sys.executable


def post_tick(body: dict) -> dict:
    if runner.lock_active():
        return {"started": False, "message": "Já existe um tick em andamento."}
    mode = body.get("agent", "auto")
    args = [_python(), "-m", "polypredictor", "tick", "--force"]
    if mode == "on":
        args.append("--agent")
    elif mode == "off":
        args.append("--no-agent")
    subprocess.Popen(args, cwd=paths.root, creationflags=NO_WINDOW | DETACHED, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    return {"started": True, "message": "Tick disparado. Acompanhe em Logs."}


def post_schedule(body: dict) -> dict:
    from polypredictor import scheduler

    target = body.get("target", "tick")
    action = body.get("action")
    name = scheduler.DASH_TASK if target == "dashboard" else scheduler.TICK_TASK
    if action == "install":
        if target == "tick" and not paths.is_runtime:
            raise ValueError("este dashboard está no clone dev; o agendador do tick deve apontar para o clone do robô")
        (scheduler.install_dashboard if target == "dashboard" else scheduler.install_tick)()
        msg = "Tarefa instalada."
    elif action == "remove":
        msg = "Tarefa removida." if scheduler.remove(name) else "A tarefa não existia."
    elif action == "run":
        msg = "Tarefa disparada." if scheduler.run_now(name) else "Não consegui disparar."
    else:
        raise ValueError("ação inválida")
    CACHE.drop("scheduler")
    return {"message": msg}


def post_agent_backoff_clear(_body: dict) -> dict:
    from polypredictor.state import save_state

    save_state(agent_backoff_until=None)
    return {"message": "Espera do agente zerada; ele volta a rodar no próximo tick elegível."}


POST_ROUTES = {
    "/api/config": post_config,
    "/api/pause": post_pause,
    "/api/resume": post_resume,
    "/api/tick": post_tick,
    "/api/schedule": post_schedule,
    "/api/agent/clear-backoff": post_agent_backoff_clear,
}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "PolyPredictor"
    token = ""
    allowed_hosts: set[str] = set()

    def log_message(self, fmt, *args):  # sem poluir o console; erros vão para o log
        log.debug("%s - %s", self.address_string(), fmt % args)

    # -- utilidades
    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, status: int = 200) -> None:
        self._send(status, json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"), "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        return (self.headers.get("Host") or "").lower() in self.allowed_hosts

    def _api_ok(self) -> bool:
        return secrets.compare_digest(self.headers.get("X-PP-Token") or "", self.token)

    # -- GET
    def do_GET(self):
        if not self._host_ok():
            return self._send(403, b"host", "text/plain")
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            html = (STATIC / "index.html").read_text(encoding="utf-8").replace("{{TOKEN}}", self.token)
            return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
        if url.path.startswith("/static/"):
            f = (STATIC / url.path[len("/static/"):]).resolve()
            if STATIC.resolve() not in f.parents or not f.is_file():
                return self._send(404, b"nao encontrado", "text/plain")
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            return self._send(200, f.read_bytes(), ctype)
        fn = GET_ROUTES.get(url.path)
        if fn is None:
            return self._send(404, b"nao encontrado", "text/plain")
        if not self._api_ok():
            return self._json({"error": "token inválido"}, 403)
        try:
            return self._json(fn(parse_qs(url.query)))
        except PermissionError as exc:
            return self._json({"error": str(exc)}, 403)
        except Exception as exc:
            log.exception("GET %s falhou", url.path)
            return self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    # -- POST
    def do_POST(self):
        if not self._host_ok():
            return self._send(403, b"host", "text/plain")
        origin = self.headers.get("Origin")
        if origin and origin.lower().replace("http://", "") not in self.allowed_hosts:
            return self._json({"error": "origem recusada"}, 403)
        if not self._api_ok():
            return self._json({"error": "token inválido"}, 403)
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._json({"error": "use application/json"}, 415)
        fn = POST_ROUTES.get(urlparse(self.path).path)
        if fn is None:
            return self._json({"error": "rota inexistente"}, 404)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._json({"error": "corpo grande demais"}, 413)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            return self._json(fn(body if isinstance(body, dict) else {}))
        except (ValueError, KeyError) as exc:
            return self._json({"error": str(exc)}, 400)
        except Exception as exc:
            log.exception("POST %s falhou", self.path)
            return self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)


def serve(port: int = 8787, open_browser: bool = False) -> int:
    global SHIPPER
    paths.ensure()
    fh = logging.FileHandler(paths.logs / "dashboard.log", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(fh)
    logging.getLogger().setLevel(logging.INFO)
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    Handler.token = secrets.token_urlsafe(24)
    Handler.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as exc:
        msg = f"A porta {port} já está em uso (o dashboard já está aberto?): {exc}"
        log.error(msg)
        if sys.stdout is not None:
            print(msg)
        return 1
    SHIPPER = Shipper()
    url = f"http://127.0.0.1:{port}"
    log.info("dashboard no ar em %s (%s)", url, paths.root)
    if sys.stdout is not None:
        print(f"Dashboard no ar: {url}  (clone {'do robô' if paths.is_runtime else 'dev'}; Ctrl+C para sair)")
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0
