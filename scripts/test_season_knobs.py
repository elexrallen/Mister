"""Regresión: ajustes del motor según el enfoque de temporada."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from competitive_actions import (  # noqa: E402
    build_recommended_gw_xi,
    priority_score_buy,
    reliability_reorder,
    season_weight,
    set_season_stance,
)

PROTECT = {"status": "ok", "stance": "proteger",
           "weights": {"xi_reliability": 1.0, "deny_threats": 1.0,
                       "clause_depth": 1.0, "churn_brake": 1.0},
           "threats": [{"uc": "fr", "name": "Francisco", "bid_cap_est": 38_000_000,
                        "position_gaps": ["GK", "DF"]}]}
CONSOLIDATE = {**PROTECT, "stance": "consolidar",
               "weights": {k: 0.5 for k in PROTECT["weights"]}}
CHASE = {**PROTECT, "stance": "remontar",
         "weights": {"xi_reliability": 0.0, "deny_threats": 0.0,
                     "clause_depth": 1.0, "churn_brake": 1.0}}


def r(pid: str, xpts: float, floor: float, *, signal: str = "start", play: float = 90.0) -> dict:
    return {"player": {"id": pid, "xpts": xpts, "xpts_floor": floor, "xpts_p_play": play / 100,
                       "gw_lineup_prob": play},
            "score": xpts * 12, "play": play, "signal": signal}


def _sq(pid: str, pos: str, xpts: float, floor: float, p_play: float = 0.9) -> dict:
    return {"id": pid, "name": pid, "position": pos, "team": "T", "xpts": xpts,
            "xpts_floor": floor, "xpts_p_play": p_play, "gw_lineup_prob": p_play * 100}


def _squad() -> list[dict]:
    sq = [_sq("gk1", "GK", 5.0, 3.0)]
    sq += [_sq(f"df{i}", "DF", 4.0, 3.0) for i in range(1, 5)]
    sq += [_sq(f"mf{i}", "MF", 5.0, 3.5) for i in range(1, 4)]
    sq += [_sq("fw1", "FW", 7.0, 5.0), _sq("fw2", "FW", 6.0, 4.0),
           _sq("fwA", "FW", 5.0, 1.5), _sq("fwB", "FW", 4.7, 4.2)]
    return sq


def _ids(out: dict) -> set[str]:
    return {str(x["player_id"]) for x in out["xi"]}


def test_reliability_prefers_floor_within_margin() -> None:
    rows = [r("A", 6.0, 2.0), r("B", 5.7, 4.5), r("C", 4.0, 4.0)]
    out = reliability_reorder(rows, margin_xpts=0.5)
    assert [x["player"]["id"] for x in out] == ["B", "A", "C"]
    assert out[0]["player"]["season_adjust"] == "xi_reliability"


def test_reliability_never_picks_sit() -> None:
    rows = [r("A", 6.0, 2.0), r("B", 5.9, 5.0, signal="sit", play=20)]
    assert reliability_reorder(rows, margin_xpts=0.5)[0]["player"]["id"] == "A"


def test_weight_zero_keeps_current_xi() -> None:
    set_season_stance(CHASE)
    a = build_recommended_gw_xi(_squad(), formation="4-3-3")
    set_season_stance(None)
    b = build_recommended_gw_xi(_squad(), formation="4-3-3")
    assert _ids(a) == _ids(b)
    assert "fwA" in _ids(b) and "fwB" not in _ids(b)


def test_protect_swaps_to_reliable_forward() -> None:
    set_season_stance(PROTECT)
    try:
        out = build_recommended_gw_xi(_squad(), formation="4-3-3")
    finally:
        set_season_stance(None)
    assert "fwB" in _ids(out) and "fwA" not in _ids(out), _ids(out)


def test_consolidate_uses_half_margin() -> None:
    # 5.0 vs 4.7 = 0.3 > 0.25: en consolidar no cambia
    set_season_stance(CONSOLIDATE)
    try:
        out = build_recommended_gw_xi(_squad(), formation="4-3-3")
        assert season_weight("xi_reliability") == 0.5
    finally:
        set_season_stance(None)
    assert "fwA" in _ids(out), _ids(out)


def _buy(pos: str = "GK", pid: str = "p1") -> dict:
    return {"player_id": pid, "position": pos, "fills_need": True, "budget_fit": "comfortable",
            "wait_risk": "medium"}


def test_deny_bonus_applies_to_threat_gap() -> None:
    set_season_stance(None)
    base = priority_score_buy(_buy())
    set_season_stance(PROTECT)
    item = _buy()
    assert priority_score_buy(item) == base + 20
    assert item["season_adjust"] == "deny_threats"
    # Posición que ninguna amenaza busca: sin bonus
    set_season_stance(None)
    base_fw = priority_score_buy(_buy("FW"))
    set_season_stance(PROTECT)
    assert priority_score_buy(_buy("FW")) == base_fw


def test_deny_bonus_for_threat_target_player() -> None:
    set_season_stance(None)
    base = priority_score_buy(_buy("FW", "oblak"))
    set_season_stance(PROTECT, rival_upgrades=[{"player_id": "oblak", "position": "GK"}])
    # Objetivo concreto de la amenaza aunque la posición del item no sea su hueco
    assert priority_score_buy(_buy("FW", "oblak")) == base + 20


def test_deny_half_in_consolidar() -> None:
    set_season_stance(None)
    base = priority_score_buy(_buy())
    set_season_stance(CONSOLIDATE)
    assert priority_score_buy(_buy()) == base + 10


def test_deny_off_when_chasing() -> None:
    set_season_stance(None)
    base = priority_score_buy(_buy())
    set_season_stance(CHASE)
    item = _buy()
    assert priority_score_buy(item) == base and "season_adjust" not in item


RULES = {"enabled": True, "block": False}
THREATS = [{"uc": "fr", "name": "Francisco", "bid_cap_est": 38_000_000},
           {"uc": "jo", "name": "J*****", "bid_cap_est": 70_000_000, "position_gaps": []}]


def _own(pid: str, pos: str, clause: int, xpts: float, **extra) -> dict:
    p = {"id": pid, "name": pid, "position": pos, "clause": clause, "clause_known": True,
         "xpts": xpts, "xpts_p_play": 0.9, "gw_lineup_prob": 90}
    p.update(extra)
    return p


def test_exposed_when_clause_below_threat_cap() -> None:
    from season_mode import clause_exposure

    squad = [_own("mbappe", "FW", 30_000_000, 6.0), _own("pedri", "MF", 45_000_000, 6.2),
             _own("cheap", "DF", 90_000_000, 3.0)]
    out = clause_exposure(squad, THREATS[:1], {"mbappe", "pedri"}, RULES)
    assert [x["player_id"] for x in out] == ["mbappe"], out
    assert out[0]["threats"] == ["Francisco"] and out[0]["line_left_without_starter"] is True


def test_shielded_or_unknown_not_exposed() -> None:
    from season_mode import clause_exposure

    squad = [_own("a", "FW", 1_000_000, 5.0, shield="2026-12-20"),
             _own("b", "FW", 1_000_000, 5.0, clause_known=False)]
    assert clause_exposure(squad, THREATS, {"a", "b"}, RULES) == []
    assert clause_exposure([_own("c", "FW", 1, 5.0)], THREATS, set(), {"enabled": False}) == []


def test_hidden_squad_threat_counts() -> None:
    from season_mode import clause_exposure

    out = clause_exposure([_own("x", "MF", 60_000_000, 5.0)], THREATS, {"x"}, RULES)
    assert out and out[0]["threats"] == ["J*****"]


def test_backup_starter_means_line_covered() -> None:
    from season_mode import clause_exposure

    squad = [_own("mbappe", "FW", 30_000_000, 6.0), _own("bench_fw", "FW", 90_000_000, 4.0)]
    out = clause_exposure(squad, THREATS[:1], {"mbappe"}, RULES)
    assert out[0]["line_left_without_starter"] is False


def test_depth_need_bonus() -> None:
    from competitive_actions import set_depth_need_positions

    starter = {"player_id": "d1", "position": "FW", "budget_fit": "comfortable",
               "xpts_p_play": 0.9, "gw_lineup_prob": 90}
    set_season_stance(None)
    base = priority_score_buy(dict(starter))
    set_season_stance(PROTECT)
    set_depth_need_positions({"FW"})
    item = dict(starter)
    assert priority_score_buy(item) == base + 25 and item["season_adjust"] == "clause_depth"
    bench = {**starter, "xpts_p_play": 0.2, "gw_lineup_prob": 20}
    set_season_stance(None)
    base_b = priority_score_buy(dict(bench))
    set_season_stance(PROTECT)
    set_depth_need_positions({"FW"})
    assert priority_score_buy(dict(bench)) == base_b  # no titular: no tapa nada


def test_note_never_mentions_blindar() -> None:
    from season_mode import clause_exposure, clause_exposure_note

    out = clause_exposure([_own("mbappe", "FW", 30_000_000, 6.0)], THREATS[:1], {"mbappe"}, RULES)
    note = clause_exposure_note(out)
    assert note["priority"] == "Alta" and note["type"] == "season_clause"
    assert "blind" not in note["reason"].lower() and "Francisco" in note["reason"]
    assert clause_exposure_note([]) is None


def _cheap(pid: str, **extra) -> dict:
    d = {"player_id": pid, "name": pid, "position": "FW", "action": "buy_now", "bid": 160_000}
    d.update(extra)
    return d


def test_brake_drops_cheap_non_need() -> None:
    from competitive_actions import apply_churn_brake

    plan = [_cheap("a"), _cheap("big", bid=5_000_000), {"player_id": "s", "action": "sell", "price": 1}]
    out, braked = apply_churn_brake(plan, weight=1.0, depth_need_positions=set())
    acts = {x["player_id"]: x["action"] for x in out}
    assert acts == {"a": "wait", "big": "buy_now", "s": "sell"}, acts
    assert [b["player_id"] for b in braked] == ["a"]
    a = next(x for x in out if x["player_id"] == "a")
    assert a["season_adjust"] == "churn_brake" and "1 M" in a["why"]


def test_brake_keeps_fills_need() -> None:
    from competitive_actions import apply_churn_brake

    plan = [_cheap("n", fills_need=True), _cheap("g", fills_coverage_gap=True), _cheap("d", position="DF")]
    out, braked = apply_churn_brake(plan, weight=1.0, depth_need_positions={"DF"})
    assert braked == [] and all(x["action"] == "buy_now" for x in out)


def test_brake_removes_cycle_bid_moves() -> None:
    from competitive_actions import apply_churn_brake

    moves = [{"kind": "bid", "player_id": "m", "position": "FW", "amount": 300_000},
             {"kind": "bid", "player_id": "x", "position": "FW", "amount": 300_000, "closes_gw_target": True},
             {"kind": "list", "player_id": "l", "amount": 100_000}]
    out, braked = apply_churn_brake(moves, weight=1.0, depth_need_positions=set())
    assert [m["player_id"] for m in out] == ["x", "l"] and [b["player_id"] for b in braked] == ["m"]


def test_brake_off_in_consolidar() -> None:
    from competitive_actions import apply_churn_brake

    plan = [_cheap("a")]
    out, braked = apply_churn_brake(plan, weight=0.5, depth_need_positions=set())
    assert braked == [] and out[0]["action"] == "buy_now"


def test_brake_queue_cleans_daily_package() -> None:
    from data_engine import brake_queue

    set_season_stance(PROTECT)
    plan = [_cheap("santos", position="DF"), _cheap("otorbi", bid=1_244_100)]
    pkg = {"n_buys": 3, "n_intents": 2,
           "lines": [{"intent": {"player_id": "santos"}, "hedge": {"player_id": "x"}},
                     {"intent": {"player_id": "otorbi"}, "hedge": {"player_id": "santos"}}],
           "primary": {"player_id": "santos"}}
    out, pkg2 = brake_queue(plan, pkg)
    assert [x["action"] for x in out] == ["wait", "buy_now"]
    assert [ln["intent"]["player_id"] for ln in pkg2["lines"]] == ["otorbi"]
    assert pkg2["lines"][0]["hedge"] is None and pkg2["primary"] is None
    assert pkg2["n_intents"] == 1 and pkg2["season_braked"] == ["santos"]
    set_season_stance(None)
    out3, pkg3 = brake_queue([_cheap("z")], pkg)
    assert out3[0]["action"] == "buy_now" and pkg3 is pkg


def test_brake_keeps_structural_cycle_bid() -> None:
    from competitive_actions import apply_churn_brake

    moves = [{"kind": "bid", "player_id": "s", "position": "DF", "amount": 300_000, "fills_structural": True}]
    out, braked = apply_churn_brake(moves, weight=1.0, depth_need_positions=set())
    assert braked == [] and [m["player_id"] for m in out] == ["s"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            set_season_stance(None)
    print("OK")
