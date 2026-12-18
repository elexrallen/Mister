"""
Disponibilidad de jugadores: lectura de Mister y cruce con Fútbol Fantasy.

Regresiones del snapshot de J17 (dic-2026):
- Mister `team_id=5` es el Celta, no el Betis: los 24 jugadores del Celta
  salían como «Betis» y no cruzaban con FF.
- Estado Mister: `doubt` / `other` se ignoraban y la regex HTML buscaba
  `st-injured`, clase que Mister no usa (es `st-injury`).
- Lista de lesionados FF vs previa: Yuri (previa 90%, once probable Mister)
  salía como baja al 2% de jugar.
- Un lesionado según Mister sin baja en FF contaba como sano.
- Un % bajo de la previa (gw_out) se leía como «Descartado» al 3%.
- Previa con el nombre escrito distinto que la página de equipo: el jugador
  se quedaba sin % de jornada.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import external_data  # noqa: E402
from expected_points import P_PLAY_UNAVAILABLE, probability_of_playing  # noqa: E402
from mister_client import (  # noqa: E402
    classify_mister_status,
    mister_status_from_html,
    normalize_sw_player,
    team_label,
)


def _run_enrich(monkeypatch, players, *, ff=None, matchday_players=None):
    bundle = {
        "futbolfantasy": ff or [],
        "jornadaperfecta": [],
        "predicted11": [],
        "fpl": [],
        "ff_matchday": {
            "status": "ok",
            "jornada": 17,
            "fixtures": [],
            "players": matchday_players or [],
        },
        "status": {"futbolfantasy": "ok", "ff_matchday": "ok"},
    }
    monkeypatch.setattr(external_data, "fetch_all_external", lambda *a, **k: bundle)
    monkeypatch.setattr(external_data, "_save_json", lambda *a, **k: None)
    out, _meta = external_data.enrich_players_with_external(players, competition="laliga")
    return {p["name"]: p for p in out}


def test_team_ids_betis_and_celta() -> None:
    assert team_label("4") == "Betis"
    assert team_label("5") == "Celta"


def test_mister_status_values() -> None:
    assert classify_mister_status("injury") == "injured"
    assert classify_mister_status("doubt") == "doubt"
    assert classify_mister_status("other") == "other"
    assert classify_mister_status(None) is None
    assert classify_mister_status("sanction") == "suspended"


def test_mister_status_from_avatar_class() -> None:
    html = '<div class="player-avatar player-avatar--md st-injury" data-id_player="1">'
    assert mister_status_from_html(html) == "injured"
    assert mister_status_from_html('class="player-avatar st-doubt"') == "doubt"
    assert mister_status_from_html('class="player-avatar"') is None


def test_sw_player_keeps_doubt_without_marking_injury() -> None:
    p = normalize_sw_player(
        {"id": 1, "name": "Yeremay Hernández", "id_team": 6, "value": 1, "status": "doubt"}
    )
    assert p["mister_status"] == "doubt" and p["injury"] is False
    q = normalize_sw_player(
        {"id": 2, "name": "Frenkie De Jong", "id_team": 3, "value": 1, "status": "injury"}
    )
    assert q["mister_status"] == "injured" and q["injury"] is True


def test_market_html_reads_status_classes() -> None:
    from mister_client import parse_market_players

    html = (ROOT / "cache" / "probe" / "market.html").read_text(encoding="utf-8", errors="replace")
    by_name = {p["name"]: p for p in parse_market_players(html)}
    assert by_name["G. Guedes"]["injury"] is True
    assert by_name["Y. Hernández"]["mister_status"] == "doubt"
    assert by_name["Y. Hernández"]["injury"] is False
    assert by_name["L. Cabrera"]["mister_status"] == "other"


def test_previa_beats_ff_injury_list(monkeypatch) -> None:
    players = [
        {"name": "Yuri Berchiche", "team": "Athletic", "gw_probable_xi": True},
        {"name": "Pedri", "team": "Barcelona", "gw_probable_xi": False},
    ]
    ff = [
        {"name": "Yuri Berchiche", "team": "Athletic", "availability": "injured",
         "lineup_prob": 0, "source": "futbolfantasy"},
        {"name": "Pedri", "team": "Barcelona", "availability": "injured",
         "lineup_prob": 0, "source": "futbolfantasy"},
    ]
    md = [
        {"name": "Yuri Berchiche", "team": "Athletic", "role": "starter", "lineup_prob": 90},
        {"name": "Pedri", "team": "Barcelona", "role": "bench", "lineup_prob": 10},
    ]
    out = _run_enrich(monkeypatch, players, ff=ff, matchday_players=md)
    yuri = out["Yuri Berchiche"]
    assert yuri["external"]["availability"] == "doubt"
    assert yuri["injury"] is False
    prob, why = probability_of_playing(yuri)
    assert prob > 0.8, (prob, why)
    pedri = out["Pedri"]
    assert pedri["external"]["availability"] == "injured"
    prob, why = probability_of_playing(pedri)
    assert prob == P_PLAY_UNAVAILABLE, (prob, why)


def test_mister_injury_counts_when_ff_does_not_know(monkeypatch) -> None:
    players = [
        # Sin match externo
        {"name": "V. Júnior", "team": "Real Madrid", "injury": True,
         "mister_status": "injured"},
        # FF solo lo tiene en su página de equipo («available» por defecto)
        {"name": "Gonçalo Guedes", "team": "Real Sociedad", "injury": True,
         "mister_status": "injured"},
    ]
    ff = [{"name": "Gonçalo Guedes", "team": "Real Sociedad", "availability": "available",
           "lineup_prob": 70, "source": "futbolfantasy"}]
    out = _run_enrich(monkeypatch, players, ff=ff)
    for name in ("V. Júnior", "Gonçalo Guedes"):
        p = out[name]
        assert p["external"]["availability"] == "injured", p["external"]
        assert p["external"]["availability_source"] == "mister"
        prob, _why = probability_of_playing(p)
        assert prob == P_PLAY_UNAVAILABLE, (name, prob)


def test_mister_doubt_is_kept(monkeypatch) -> None:
    players = [{"name": "Yeremay Hernández", "team": "Deportivo", "mister_status": "doubt"}]
    out = _run_enrich(monkeypatch, players)
    assert out["Yeremay Hernández"]["external"]["availability"] == "doubt"


def test_low_previa_is_bench_not_discarded(monkeypatch) -> None:
    players = [{"name": "Jiří Letáček", "team": "Getafe"}]
    md = [{"name": "Jiří Letáček", "team": "Getafe", "role": "bench", "lineup_prob": 30}]
    out = _run_enrich(monkeypatch, players, matchday_players=md)
    p = out["Jiří Letáček"]
    prob, why = probability_of_playing(p)
    assert abs(prob - 0.30) < 1e-9 and "Descartado" not in why, (prob, why)


def test_previa_name_variant_merges_with_team_page(monkeypatch) -> None:
    players = [{"name": "J. Koundé", "team": "Barcelona", "gw_probable_xi": True}]
    ff = [{"name": "Jules Koundé", "team": "Barcelona", "availability": "available",
           "lineup_prob": 60, "source": "futbolfantasy"}]
    md = [{"name": "Jules Kounde", "team": "Barcelona", "role": "starter", "lineup_prob": 85}]
    out = _run_enrich(monkeypatch, players, ff=ff, matchday_players=md)
    p = out["J. Koundé"]
    assert p["gw_lineup_prob"] == 85, p
    md2 = [{"name": "Koundé", "team": "Barcelona", "role": "starter", "lineup_prob": 85}]
    out2 = _run_enrich(monkeypatch, players, ff=[dict(ff[0])], matchday_players=md2)
    assert out2["J. Koundé"]["gw_lineup_prob"] == 85


def test_surname_only_previa_does_not_merge_ambiguous(monkeypatch) -> None:
    players = [{"name": "Nico Williams", "team": "Athletic"}]
    ff = [
        {"name": "Nico Williams", "team": "Athletic", "availability": "available",
         "lineup_prob": 90, "source": "futbolfantasy"},
        {"name": "Iñaki Williams", "team": "Athletic", "availability": "available",
         "lineup_prob": 50, "source": "futbolfantasy"},
    ]
    md = [{"name": "Williams", "team": "Athletic", "role": "bench", "lineup_prob": 20}]
    out = _run_enrich(monkeypatch, players, ff=ff, matchday_players=md)
    assert out["Nico Williams"].get("gw_lineup_prob") != 20


def test_previa_ignores_info_icon_alt(monkeypatch) -> None:
    """El icono «Más info» va antes de la foto y no es el nombre del jugador."""
    from bs4 import BeautifulSoup

    from scrapers import ff_matchday

    def card(pid: str, name: str, slug: str, pct: int, info: bool) -> str:
        icon = '<img alt="Más info" src="i.png">' if info else ""
        return (
            f'<div class="jugador_{pid} campo camiseta-wrapper">'
            f'<a class="camiseta" href="#">{icon}<span class="probabilidad-widget">'
            f'<span>{pct}%</span></span><div class="fotocontainer">'
            f'<img alt="{name}" class="fotozoom"></div></a>'
            f'<a href="/jugadores/{slug}/laliga-26-27">{name}</a></div>'
        )

    html = (
        '<div class="local">'
        + card("1", "Jules Koundé", "jules-kounde", 60, True)
        + card("2", "Pau Cubarsí", "pau-cubarsi", 80, True)
        + card("3", "Raphinha", "raphinha", 90, False)
        + "</div>"
    )
    monkeypatch.setattr(ff_matchday, "get_soup", lambda *a, **k: BeautifulSoup(html, "lxml"))
    players = ff_matchday._parse_match_previa({"url": "x", "home": "Barcelona", "away": "Real Sociedad"})
    got = {p["name"]: p["lineup_prob"] for p in players}
    assert got == {"Jules Koundé": 60, "Pau Cubarsí": 80, "Raphinha": 90}, got


def test_initial_plus_junior_matches_full_name() -> None:
    from scrapers.name_match import match_player

    cands = [
        {"name": "Vinicius Junior", "team": "Real Madrid"},
        {"name": "Eduardo Camavinga", "team": "Real Madrid"},
    ]
    hit, _ = match_player("V. Júnior 💥", "Real Madrid", cands)
    assert hit and hit["name"] == "Vinicius Junior"
    hit, _ = match_player("Vinícius Júnior", "Real Madrid", cands)
    assert hit and hit["name"] == "Vinicius Junior"
