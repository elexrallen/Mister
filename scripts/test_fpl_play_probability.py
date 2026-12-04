"""
Probabilidad de jugar con la señal oficial de FPL.

- Baja oficial FPL (0%) → no disponible, salvo once confirmado de Mister.
- % FPL 25/50/75 limita el resultado (no lo sube).
- El 18% de «no sale en el once de Predicted11» se contrasta con las
  titularidades reales de FPL.
- Sin previa, las titularidades FPL sustituyen al 45% «sin señal».
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from expected_points import P_PLAY_UNAVAILABLE, P_PLAY_UNKNOWN, probability_of_playing  # noqa: E402
from external_data import _apply_fpl  # noqa: E402
from scrapers.fpl import match_candidates, parse_fpl_players  # noqa: E402

BOOT = json.loads((ROOT / "scripts" / "fixtures" / "fpl_bootstrap_min.json").read_text())
CANDS = match_candidates(parse_fpl_players(BOOT))


def _player(name: str, team: str, **ext) -> dict:
    p = {"name": name, "team": team, "external": {"availability": "unknown", **ext}}
    return p


def test_apply_fpl_marks_official_injury() -> None:
    p = _player("E. Nketiah", "Crystal")
    ext = p["external"]
    assert _apply_fpl(p, ext, CANDS)
    assert ext["availability"] == "injured" and ext["availability_source"] == "fpl", ext
    assert p["injury"] is True
    prob, why = probability_of_playing(p)
    assert prob == P_PLAY_UNAVAILABLE and "FPL" in why, (prob, why)


def test_confirmed_xi_beats_fpl_injury() -> None:
    p = _player("E. Nketiah", "Crystal")
    _apply_fpl(p, p["external"], CANDS)
    p["gw_probable_xi"] = True
    p["gw_confirmed"] = True
    prob, _ = probability_of_playing(p)
    assert prob > 0.9, prob


def test_ff_injury_not_overridden_by_confirmed_logic() -> None:
    p = _player("X. Nadie", "Brighton", availability="injured")
    p["gw_probable_xi"] = True
    p["gw_confirmed"] = True
    prob, _ = probability_of_playing(p)
    assert prob == P_PLAY_UNAVAILABLE


def test_fpl_chance_caps_preview() -> None:
    p = _player("Alysson", "Aston", gw_lineup_prob=100, lineup_prob_source="predicted11")
    _apply_fpl(p, p["external"], CANDS)
    # 75% es golpe menor: no se marca «duda física»
    assert p["external"]["availability"] == "unknown", p["external"]
    prob, why = probability_of_playing(p)
    assert abs(prob - 0.75) < 1e-9 and "FPL 75%" in why, (prob, why)


def test_fpl_chance_never_raises() -> None:
    p = _player("Alysson", "Aston", gw_lineup_prob=40, lineup_prob_source="predicted11")
    _apply_fpl(p, p["external"], CANDS)
    prob, _ = probability_of_playing(p)
    assert abs(prob - 0.40) < 1e-9, prob


def test_inferred_bench_blends_with_real_starts() -> None:
    # De Cuyper: titular las 13 jornadas, pero «no sale» en Pred11 → no 18%.
    p = _player(
        "M. De Cuyper", "Brighton",
        gw_lineup_prob=18, lineup_prob_source="predicted11", gw_prob_inferred=True,
    )
    _apply_fpl(p, p["external"], CANDS)
    prob, why = probability_of_playing(p)
    assert abs(prob - 0.59) < 1e-9 and "FPL" in why, (prob, why)


def test_inferred_bench_for_real_sub_stays_low() -> None:
    p = _player(
        "C. Kostoulas", "Brighton",
        gw_lineup_prob=18, lineup_prob_source="predicted11", gw_prob_inferred=True,
    )
    _apply_fpl(p, p["external"], CANDS)
    prob, _ = probability_of_playing(p)
    assert prob < 0.30, prob


def test_published_pred11_percent_untouched() -> None:
    p = _player("C. Kostoulas", "Brighton", gw_lineup_prob=29, lineup_prob_source="predicted11")
    _apply_fpl(p, p["external"], CANDS)
    prob, _ = probability_of_playing(p)
    assert abs(prob - 0.29) < 1e-9, prob


def test_no_preview_uses_fpl_starts() -> None:
    p = _player("M. De Cuyper", "Brighton")
    _apply_fpl(p, p["external"], CANDS)
    prob, why = probability_of_playing(p)
    assert abs(prob - 0.90) < 1e-9 and "FPL" in why, (prob, why)


def test_no_signal_unchanged_without_fpl() -> None:
    prob, _ = probability_of_playing(_player("X. Nadie", "Brighton"))
    assert prob == P_PLAY_UNKNOWN


def main() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"ok {fn.__name__}")
    print(f"{len(tests)} tests OK")


if __name__ == "__main__":
    main()
