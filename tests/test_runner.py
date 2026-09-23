import datetime as dt

from polypredictor import runner
from polypredictor.engine import TickReport
from polypredictor.util import iso

UTC = dt.timezone.utc


def brt(h: int, m: int = 0) -> dt.datetime:
    # 23/09/2026 em Brasília (UTC-3)
    return dt.datetime(2026, 9, 23, h + 3, m, tzinfo=UTC) if h + 3 < 24 else dt.datetime(2026, 9, 24, h + 3 - 24, m, tzinfo=UTC)


def test_active_hours_simple_and_wrapping():
    assert runner.in_active_hours("00-24", brt(3))
    assert runner.in_active_hours("08-23", brt(12))
    assert not runner.in_active_hours("08-23", brt(23, 30))
    assert runner.in_active_hours("22:30-06:00", brt(23))
    assert runner.in_active_hours("22:30-06:00", brt(5, 59))
    assert not runner.in_active_hours("22:30-06:00", brt(12))
    assert runner.in_active_hours("lixo", brt(12))  # formato inválido não bloqueia o robô


def test_parse_reset_epoch_and_clock():
    now = brt(4, 0)
    assert runner.parse_reset("Claude AI usage limit reached|1790150400", now) == dt.datetime.fromtimestamp(1790150400, UTC)
    five_am = runner.parse_reset("5-hour limit reached ∙ resets 5am", now)
    assert five_am == brt(5, 0)
    # "resets 3am" às 4h já passou hoje: é amanhã.
    assert runner.parse_reset("You've hit your limit · resets 3am", now) == brt(3, 0) + dt.timedelta(days=1)
    assert runner.parse_reset("resets 17:30", now) == brt(17, 30)
    assert runner.parse_reset("sem horário", now) is None


def test_tick_due_respects_interval(monkeypatch):
    now = dt.datetime(2026, 9, 23, 7, 0, tzinfo=UTC)
    assert runner.tick_due({}, now)
    assert not runner.tick_due({"last_tick_start": iso(now - dt.timedelta(minutes=5))}, now)
    # Folga de 20 s para o disparo do agendador.
    assert runner.tick_due({"last_tick_start": iso(now - dt.timedelta(minutes=9, seconds=45))}, now)


def test_pr_title_uses_agent_headline():
    rep = TickReport(tick=7, started=dt.datetime.now(UTC))
    rep.entries.append("[crypto] COMPREI 10 No …")
    title, body = runner.tick_pr_text(rep, {"ok": True, "summary": "**Comprei PAM a 92¢ depois de confirmar a vitória**\n- detalhe"})
    assert title == "Tick 7: Comprei PAM a 92¢ depois de confirmar a vitória"
    assert "COMPREI 10 No" in body and "- detalhe" in body
    title, _ = runner.tick_pr_text(rep, None)
    assert title == "Tick 7: 1 entrada(s) automática(s)"


def test_agent_gate_cadence_and_urgency(monkeypatch):
    from polypredictor.config import Section

    cfg = Section({"agent": {"enabled": True, "every_n_ticks": 6, "active_hours": "00-24", "max_runs_per_day": 24, "skip_when_idle": True}})
    state: dict = {}
    monkeypatch.setattr(runner, "load_state", lambda: state)
    rep = TickReport(tick=7, started=dt.datetime.now(UTC))
    rep.research.append(object())
    assert runner.agent_gate(rep, cfg, review_due=False) == (False, "roda a cada 6 ticks")
    rep.tick = 12
    assert runner.agent_gate(rep, cfg, review_due=False)[0]
    # Fora da cadência: posição nova pedindo atenção fura a fila; a mesma posição já vista, não.
    rep.tick = 13
    rep.attention.append("Mercado X (Yes): caiu de 60¢ para 40¢ — revisar a tese [research] `mercado-x`")
    assert runner.agent_gate(rep, cfg, review_due=False)[0]
    state["agent_seen_attention"] = runner.attention_keys(rep)
    assert runner.agent_gate(rep, cfg, review_due=False)[0] is False
    assert runner.agent_gate(rep, cfg, review_due=True)[0]
    # Teto diário.
    today = dt.datetime.now(UTC).astimezone(runner.local_tz()).date().isoformat()
    state["agent_runs"] = {today: 24}
    rep.tick = 18
    assert runner.agent_gate(rep, cfg, review_due=False)[1].startswith("teto diário")


def test_urgency_ignores_quant_positions_and_respects_gap(monkeypatch):
    from polypredictor.config import Section

    cfg = Section({"agent": {"enabled": True, "every_n_ticks": 30, "active_hours": "00-24", "max_runs_per_day": 24,
                             "skip_when_idle": True, "urgent_min_gap_minutes": 60}})
    state: dict = {}
    monkeypatch.setattr(runner, "load_state", lambda: state)
    rep = TickReport(tick=7, started=dt.datetime.now(UTC))
    # Posição de clima oscilando não chama o agente (o motor cuida dela).
    rep.attention.append("Clima X (No): caiu de 60¢ para 40¢ — revisar a tese [weather] `clima-x`")
    assert runner.agent_gate(rep, cfg, review_due=False)[0] is False
    # Posição do agente chama, mas não se ele rodou há menos de 1 h.
    rep.attention.append("Eleição Y (Yes): caiu de 80¢ para 60¢ — revisar a tese [endgame] `eleicao-y`")
    state["last_agent"] = {"at": iso(dt.datetime.now(UTC) - dt.timedelta(minutes=20))}
    assert runner.agent_gate(rep, cfg, review_due=False)[0] is False
    state["last_agent"] = {"at": iso(dt.datetime.now(UTC) - dt.timedelta(minutes=90))}
    assert runner.agent_gate(rep, cfg, review_due=False)[0] is True
