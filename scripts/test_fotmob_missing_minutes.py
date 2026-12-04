"""
FotMob sin dato no es «0 minutos».

Caso real (Premier, 4-dic): FotMob emparejó 46 jugadores y no rellenó
ninguno; todos salían con `minutos_ultimos_5 = 0` y el motor leía a De Cuyper
o Andrés (titulares al 100%) como jugadores sin minutos.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import fotmob_service  # noqa: E402
from fotmob_service import _defaults, _stats_from_matches, enrich_players_with_fotmob  # noqa: E402
from payload_slim import slim_fotmob  # noqa: E402


def test_defaults_have_no_minutes() -> None:
    for source in ("skip", "fail"):
        d = _defaults(source=source)
        assert d["minutos_ultimos_5"] is None, d
        assert d["goles_ultimos_5"] is None, d


def test_no_parsed_matches_is_unknown() -> None:
    stats = _stats_from_matches([])
    assert stats["minutos_ultimos_5"] is None, stats
    assert stats["goles_ultimos_5"] is None, stats


def test_parsed_matches_without_minutes_is_zero() -> None:
    # Partidos reales en los que no jugó: eso sí es 0.
    stats = _stats_from_matches([{"minutesPlayed": 0}, {"minutesPlayed": 0}])
    assert stats["minutos_ultimos_5"] == 0, stats


def test_parsed_matches_sum_minutes() -> None:
    stats = _stats_from_matches([{"minutesPlayed": 90}, {"minutesPlayed": 45, "goals": 1}])
    assert stats["minutos_ultimos_5"] == 135, stats
    assert stats["goles_ultimos_5"] == 1, stats


def test_skipped_players_slim_to_nothing() -> None:
    players = [{"id": "1", "name": "M. De Cuyper", "team": "Brighton"}]
    out, _meta = enrich_players_with_fotmob(players, focus_ids=set())
    fm = out[0]["fotmob_stats"]
    assert fm["minutos_ultimos_5"] is None, fm
    assert slim_fotmob(fm) is None, slim_fotmob(fm)


def test_failed_lookup_is_unknown() -> None:
    orig = fotmob_service.search_fotmob_player
    fotmob_service.search_fotmob_player = lambda *_a, **_k: (None, 0)
    try:
        fm = fotmob_service.get_player_fotmob_stats("C. Andrés", "Brighton")
    finally:
        fotmob_service.search_fotmob_player = orig
    assert fm["minutos_ultimos_5"] is None, fm


def test_off_by_default_makes_no_requests() -> None:
    import os

    os.environ.pop("MISTER_FOTMOB", None)
    calls = []
    orig = fotmob_service.get_player_fotmob_stats
    fotmob_service.get_player_fotmob_stats = lambda *a, **k: calls.append(a) or {}
    try:
        out, meta = enrich_players_with_fotmob([{"id": "1", "name": "A", "team": "B"}])
    finally:
        fotmob_service.get_player_fotmob_stats = orig
    assert calls == [] and meta["fotmob"] == "off", (calls, meta)
    assert out[0]["fotmob_stats"]["minutos_ultimos_5"] is None


def test_matched_without_ratings_is_fail() -> None:
    import os

    os.environ["MISTER_FOTMOB"] = "1"
    orig = fotmob_service.get_player_fotmob_stats
    fotmob_service.get_player_fotmob_stats = lambda *a, **k: {
        **_defaults(source="fail"), "fotmob_id": 7, "match_score": 95,
    }
    orig_sleep = fotmob_service.time.sleep
    fotmob_service.time.sleep = lambda *_a: None
    try:
        _out, meta = enrich_players_with_fotmob([{"id": "1", "name": "A", "team": "B"}])
    finally:
        fotmob_service.get_player_fotmob_stats = orig
        fotmob_service.time.sleep = orig_sleep
        os.environ.pop("MISTER_FOTMOB", None)
    assert meta["matched"] == 1 and meta["fotmob"] == "fail", meta


def main() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"ok {fn.__name__}")
    print(f"{len(tests)} tests OK")


if __name__ == "__main__":
    main()
