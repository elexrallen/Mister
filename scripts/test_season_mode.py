"""Regresión: probabilidad de título y enfoque de temporada."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from season_ledger import empty_ledger  # noqa: E402
from season_mode import compute_season_mode, load_season_config  # noqa: E402


def ledger(series: dict[str, list[int | None]], names: dict[str, str] | None = None) -> dict:
    """Ledger sintético: series de puntos por jornada (misma longitud)."""
    led = empty_ledger("x")
    n = max(len(v) for v in series.values())
    for i in range(n):
        rows = {}
        for uc, pts in series.items():
            if i < len(pts):
                rows[uc] = {"points": pts[i], "rank": None, "team_value": None,
                            "payment": 2_000_000, "pool_amount": 0}
        led["gameweeks"][str(5000 + i)] = {
            "jornada": i + 1, "closed_at": f"2026-09-{i + 1:02d}T10:00:00",
            "source": "feed", "rows": rows,
        }
    for uc, name in (names or {}).items():
        led["managers"][uc] = {"name": name}
    return led


def wave(mean: float, n: int, amp: int = 12) -> list[int]:
    return [int(mean + (amp if i % 2 else -amp)) for i in range(n)]


def standings(points: dict[str, int], names: dict[str, str]) -> list[dict]:
    return [{"team_id": uc, "manager": names[uc], "points": p} for uc, p in points.items()]


NAMES = {"me": "Emilio", "fr": "Francisco", "ru": "Ruben"}


def big_lead():
    led = ledger({"me": wave(63, 15), "fr": wave(48, 15), "ru": wave(42, 15)}, NAMES)
    st = standings({"me": 949, "fr": 727, "ru": 634}, NAMES)
    rivals = [
        {"team_id": "fr", "manager": "Francisco", "liquidity_estimated": -7_000_000,
         "bid_cap_estimated": 38_000_000, "position_gaps": ["GK", "DF"]},
        {"team_id": "ru", "manager": "Ruben", "liquidity_estimated": 14_000_000,
         "bid_cap_estimated": 46_000_000, "position_gaps": ["FW"]},
    ]
    return led, st, rivals


def test_big_lead_protects() -> None:
    led, st, rivals = big_lead()
    sm = compute_season_mode(led, st, "me", rivals=rivals,
                             economy={"expected_gw_cash_by_uc": {"fr": 3_400_000}})
    assert sm["status"] == "ok", sm
    assert sm["stance"] == "proteger" and sm["p_title"] >= 0.95, sm["p_title"]
    assert sm["jornadas_jugadas"] == 15 and sm["jornadas_restantes"] == 23
    assert sm["lead"] == 222 and sm["lead_per_gw_needed"] == 9.7
    assert sm["weights"] == {"xi_reliability": 1.0, "deny_threats": 1.0,
                             "clause_depth": 1.0, "churn_brake": 1.0}
    t = sm["threats"][0]
    assert t["name"] == "Francisco" and t["gap"] == -222
    assert t["bid_cap_est"] == 38_000_000 and t["position_gaps"] == ["GK", "DF"]
    assert t["expected_gw_cash"] == 3_400_000
    assert len(sm["series"]["me"]) == 15 and sm["series"]["second"][0] == 36
    assert sm["stance_why"]


def test_tight_race_consolidates() -> None:
    led = ledger({"me": wave(55, 18), "fr": wave(55, 18)}, NAMES)
    sm = compute_season_mode(led, standings({"me": 1000, "fr": 990}, NAMES), "me")
    assert sm["stance"] == "consolidar", sm["p_title"]
    assert sm["weights"]["xi_reliability"] == 0.5 and sm["weights"]["churn_brake"] == 0.5


def test_far_behind_chases() -> None:
    led = ledger({"me": wave(50, 28), "fr": wave(55, 28)}, NAMES)
    sm = compute_season_mode(led, standings({"me": 1400, "fr": 1550}, NAMES), "me")
    assert sm["stance"] == "remontar" and sm["lead"] == -150
    assert sm["weights"]["xi_reliability"] == 0 and sm["weights"]["deny_threats"] == 0
    assert sm["weights"]["clause_depth"] == 1.0 and sm["lead_per_gw_needed"] == 0
    # Persiguiendo no se frena la compraventa (spec §4.4: solo en proteger)
    assert sm["weights"]["churn_brake"] == 0


def test_thin_is_neutral() -> None:
    led = ledger({"me": wave(70, 3), "fr": wave(40, 3)}, NAMES)
    sm = compute_season_mode(led, standings({"me": 210, "fr": 120}, NAMES), "me")
    assert sm["status"] == "thin" and sm["stance"] == "consolidar"
    assert all(v == 0 for v in sm["weights"].values())


def test_deterministic() -> None:
    led, st, rivals = big_lead()
    a = compute_season_mode(led, st, "me", rivals=rivals)
    b = compute_season_mode(led, st, "me", rivals=rivals)
    assert a["p_title"] == b["p_title"]


def test_late_joiner_and_null_points() -> None:
    me = wave(60, 15)
    me[4] = None
    led = ledger({"me": me, "fr": wave(50, 15), "late": wave(30, 5)},
                 {**NAMES, "late": "Armando"})
    st = standings({"me": 900, "fr": 750, "late": 150}, {**NAMES, "late": "Armando"})
    sm = compute_season_mode(led, st, "me")
    assert sm["status"] == "ok" and 0 <= sm["p_title"] <= 1


def test_off_switch() -> None:
    led, st, _ = big_lead()
    os.environ["MISTER_SEASON_MODE_OFF"] = "1"
    try:
        sm = compute_season_mode(led, st, "me")
    finally:
        del os.environ["MISTER_SEASON_MODE_OFF"]
    assert sm["status"] == "off" and all(v == 0 for v in sm["weights"].values())


def test_empty_ledger_unavailable() -> None:
    sm = compute_season_mode(empty_ledger("x"), standings({"me": 10, "fr": 5}, NAMES), "me")
    assert sm["status"] == "unavailable" and all(v == 0 for v in sm["weights"].values())


def test_knob_disabled_in_config() -> None:
    led, st, _ = big_lead()
    cfg = load_season_config()
    cfg["knobs"] = {**cfg["knobs"], "churn_brake": False}
    sm = compute_season_mode(led, st, "me", cfg=cfg)
    assert sm["weights"]["churn_brake"] == 0 and sm["weights"]["xi_reliability"] == 1.0
    assert sm["knobs"]["churn_brake"] is False


def test_pipeline_helper_failsoft() -> None:
    from data_engine import build_season_mode

    league = {"me": {"team_id": "me", "points": 10}, "rivals": [{"team_id": "fr", "points": 5}]}
    sm = build_season_mode(empty_ledger("x"), league, "me", None)
    assert sm["status"] == "unavailable"
    broken = build_season_mode({"gameweeks": {"1": "basura"}}, {"rivals": "x"}, "me", None)
    assert broken["status"] == "unavailable" and all(v == 0 for v in broken["weights"].values())


def test_played_floor_from_calendar() -> None:
    # Historial parcial (5 jornadas) a mitad de temporada: el calendario manda
    led = ledger({"me": wave(63, 5), "fr": wave(48, 5)}, NAMES)
    sm = compute_season_mode(led, standings({"me": 949, "fr": 727}, NAMES), "me", played_floor=15)
    assert sm["status"] == "ok" and sm["jornadas_jugadas"] == 15 and sm["jornadas_restantes"] == 23


def test_played_floor_helper() -> None:
    from data_engine import played_jornadas_floor

    assert played_jornadas_floor({"jornada": 15, "gameweek_status": "unstarted"}) == 14
    assert played_jornadas_floor({"jornada": 15, "gameweek_status": "finished"}) == 15
    assert played_jornadas_floor(None) is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("OK")
