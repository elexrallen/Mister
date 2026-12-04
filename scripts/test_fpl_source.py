"""
API oficial de Fantasy Premier League como fuente de disponibilidad y minutos.

Fixture con la forma real de `bootstrap-static` (recortada): este entorno no
llega a FPL; la Action sí.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from scrapers.fpl import finished_gameweeks, match_candidates, parse_fpl_players  # noqa: E402
from scrapers.name_match import match_player  # noqa: E402

BOOT = json.loads((ROOT / "scripts" / "fixtures" / "fpl_bootstrap_min.json").read_text())


def _by_name(recs, name):
    return next(r for r in recs if r["name"] == name)


def test_finished_gameweeks() -> None:
    assert finished_gameweeks(BOOT) == 13


def test_parse_status_and_chance() -> None:
    recs = parse_fpl_players(BOOT)
    dc = _by_name(recs, "Maxim De Cuyper")
    assert dc["availability"] == "available" and dc["chance_next"] == 100, dc
    assert dc["start_share"] == 1.0 and dc["team"] == "Brighton & Hove Albion", dc
    aly = _by_name(recs, "Alysson Edward Franciny Lima")
    assert aly["availability"] == "doubt" and aly["chance_next"] == 75, aly
    ket = _by_name(recs, "Eddie Nketiah")
    assert ket["availability"] == "injured" and ket["chance_next"] == 0, ket
    bruno = _by_name(recs, "Bruno Borges Fernandes")
    assert bruno["availability"] == "suspended" and bruno["team"] == "Manchester United", bruno
    assert abs(_by_name(recs, "Charalampos Kostoulas")["start_share"] - 4 / 13) < 0.01


def test_parse_garbage_is_empty() -> None:
    assert parse_fpl_players(None) == []
    assert parse_fpl_players({"elements": "x"}) == []


def test_match_mister_abbreviated_names() -> None:
    cands = match_candidates(parse_fpl_players(BOOT))
    hit, score = match_player("M. De Cuyper", "Brighton", cands)
    assert hit and hit["_fpl"]["fpl_id"] == 101, (hit, score)
    hit, _ = match_player("C. Kostoulas", "Brighton", cands)
    assert hit and hit["_fpl"]["fpl_id"] == 102
    # Mononimo de Mister ↔ web_name de FPL
    hit, _ = match_player("Alysson", "Aston", cands)
    assert hit and hit["_fpl"]["fpl_id"] == 103, hit
    # Mister recorta «Manchester»: el nombre decide entre City y United
    hit, _ = match_player("J. Grealish", "Manchester", cands)
    assert hit and hit["_fpl"]["fpl_id"] == 105, hit


def test_no_false_match() -> None:
    cands = match_candidates(parse_fpl_players(BOOT))
    hit, _ = match_player("E. Haaland", "Manchester", cands)
    assert hit is None, hit


def test_enrich_end_to_end_premier() -> None:
    import external_data

    fpl = parse_fpl_players(BOOT)
    bundle = {
        "futbolfantasy": [{"name": "Maxim De Cuyper", "team": "Brighton", "availability": "available", "lineup_prob": 90}],
        "jornadaperfecta": [],
        "predicted11": [],
        "fpl": fpl,
        "ff_matchday": {"status": "fail", "fixtures": [], "players": []},
        "status": {"futbolfantasy": "ok", "predicted11": "ok", "fpl": "ok", "ff_matchday": "fail"},
    }
    orig_fetch, orig_save = external_data.fetch_all_external, external_data._save_json
    external_data.fetch_all_external = lambda *a, **k: bundle
    external_data._save_json = lambda *a, **k: None
    try:
        players = [
            {"id": "1", "name": "M. De Cuyper", "team": "Brighton"},
            {"id": "2", "name": "E. Nketiah", "team": "Crystal"},
            {"id": "3", "name": "Z. Nadie", "team": "Brighton"},
        ]
        out, meta = external_data.enrich_players_with_external(players, competition="premier")
    finally:
        external_data.fetch_all_external, external_data._save_json = orig_fetch, orig_save
    assert meta["fpl"] == "ok" and meta["fpl_matched"] == 2, meta
    dc, ket, nadie = out
    assert dc["external"]["fpl_chance"] == 100 and dc["external"]["fpl_start_share"] == 1.0, dc["external"]
    # Nketiah no está en FF: la baja la da solo FPL
    assert ket["external"]["availability"] == "injured" and ket["injury"] is True, ket
    assert "fpl_status" not in nadie["external"], nadie["external"]


def main() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"ok {fn.__name__}")
    print(f"{len(tests)} tests OK")


if __name__ == "__main__":
    main()
