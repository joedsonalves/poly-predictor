import tomllib

import pytest

from polypredictor.dashboard import configedit

SAMPLE = """# topo
[general]
mode = "paper"                  # paper | live
timezone = "America/Sao_Paulo"

[schedule]
tick_minutes = 10               # intervalo entre ticks

[risk]
kelly_fraction = 0.25           # fração do Kelly
max_new_positions_per_tick = 6  # teto por tick

[strategies.crypto]
enabled = true
vol_mixture = [[0.8, 0.85], [0.2, 1.5]]   # mistura

[agent]
active_hours = "00-24"          # janela
effort = "medium"
"""


@pytest.fixture
def cfg(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text(SAMPLE, encoding="utf-8")
    return p


def test_fields_carry_comments_and_types(cfg):
    fields, _ = configedit.load_fields(cfg)
    by = {f.path: f for f in fields}
    assert by["schedule.tick_minutes"].value == 10 and by["schedule.tick_minutes"].type == "int"
    assert by["schedule.tick_minutes"].comment == "intervalo entre ticks"
    assert by["strategies.crypto.vol_mixture"].type == "list"
    assert by["risk.kelly_fraction"].rules["max"] == 1  # limite genérico de fração
    assert by["general.mode"].rules["readonly"]


def test_apply_changes_keeps_comments_and_alignment(cfg):
    changed = configedit.apply_changes({"schedule.tick_minutes": 5, "risk.kelly_fraction": "0.3", "strategies.crypto.enabled": False}, cfg)
    assert {c[0] for c in changed} == {"schedule.tick_minutes", "risk.kelly_fraction", "strategies.crypto.enabled"}
    text = cfg.read_text(encoding="utf-8")
    assert "tick_minutes = 5                # intervalo entre ticks" in text
    assert "kelly_fraction = 0.3            # fração do Kelly" in text
    assert "enabled = false" in text
    data = tomllib.loads(text)
    assert data["schedule"]["tick_minutes"] == 5 and data["risk"]["kelly_fraction"] == 0.3
    # Nada muda quando o valor é o mesmo.
    assert configedit.apply_changes({"schedule.tick_minutes": 5}, cfg) == []


def test_apply_changes_validates(cfg):
    before = cfg.read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        configedit.apply_changes({"general.mode": "live"}, cfg)
    with pytest.raises(ValueError):
        configedit.apply_changes({"schedule.tick_minutes": 0}, cfg)
    with pytest.raises(ValueError):
        configedit.apply_changes({"schedule.tick_minutes": 2.5}, cfg)
    with pytest.raises(ValueError):
        configedit.apply_changes({"risk.kelly_fraction": 1.5}, cfg)
    with pytest.raises(ValueError):
        configedit.apply_changes({"agent.active_hours": "sempre"}, cfg)
    with pytest.raises(ValueError):
        configedit.apply_changes({"agent.effort": "turbo"}, cfg)
    with pytest.raises(ValueError):
        configedit.apply_changes({"nao.existe": 1}, cfg)
    assert cfg.read_text(encoding="utf-8") == before  # nenhuma escrita parcial


def test_lists_and_crlf(tmp_path):
    p = tmp_path / "config.toml"
    p.write_bytes(SAMPLE.replace("\n", "\r\n").encode("utf-8"))
    configedit.apply_changes({"strategies.crypto.vol_mixture": "[[0.7, 0.8], [0.3, 1.6]]"}, p)
    raw = p.read_bytes().decode("utf-8")
    assert "vol_mixture = [[0.7, 0.8], [0.3, 1.6]]    # mistura\r\n" in raw  # comentário na mesma coluna
    assert tomllib.loads(raw)["strategies"]["crypto"]["vol_mixture"] == [[0.7, 0.8], [0.3, 1.6]]
