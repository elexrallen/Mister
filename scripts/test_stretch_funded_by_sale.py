"""
Un fichaje «stretch» que tapa un hueco entra en la cola si una venta que
cobras antes del pitido lo paga.

Caso real (Premier, 4-dic): caja 4,91 M, Gboho 1,17 M y Okafor 6,72 M. Al
vender a Yalcouyé (VM 6,39 M, con recorte del 50 % cuenta 3,2 M) quedas en
+0,22 M al pitido. Sin esa venta, o si no llega, Okafor espera.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from competitive_actions import finalize_action_plan  # noqa: E402

BAL = 4_914_000


def _buy(pid: str, pos: str, cost: float, fit: str, tier: str) -> dict:
    return {
        "player_id": pid,
        "name": pid,
        "position": pos,
        "action": "buy_now",
        "bid": cost,
        "cost": cost,
        "price": cost,
        "on_daily_market": True,
        "market_mode": "auction",
        "budget_fit": fit,
        "target_tier": tier,
        "solvency_blocked": False,
        "fills_need": True,
        "fills_coverage_gap": True,
        "bid_cap": 16_185_500,
        "priority_score": 150,
        "wait_risk": "medium",
        "why": "cubre hueco",
    }


def _plan() -> list[dict]:
    return [
        {"player_id": "yalcouye", "name": "Yalcouyé", "position": "MF", "action": "sell",
         "price": 6_392_000, "expected_proceeds": 6_392_000},
        _buy("gboho", "MF", 1_173_700, "comfortable", "realistic"),
        _buy("okafor", "FW", 6_723_200, "stretch", "stretch"),
    ]


def _actions(cover: float, *, gaps: int = 1) -> dict:
    out, _pkg = finalize_action_plan(
        _plan(),
        balance=BAL,
        funding_info={"cash_reserved": 0, "xi_gap_count": gaps},
        market_mode="auction",
        squad_size=15,
        max_squad=25,
        xi_gap_count=gaps,
        timely_sale_coverage=cover,
    )
    return {r["player_id"]: r for r in out}


def test_sale_funds_stretch_buy() -> None:
    acts = _actions(3_196_000)
    assert acts["gboho"]["action"] == "buy_now", acts["gboho"]
    assert acts["okafor"]["action"] == "buy_now", acts["okafor"]
    assert acts["okafor"].get("sale_funded") is True
    assert "venta de Yalcouyé" in acts["okafor"]["package_note"], acts["okafor"]["package_note"]


def test_without_timely_sale_only_cash_buy() -> None:
    acts = _actions(0.0)
    assert acts["gboho"]["action"] == "buy_now"
    assert acts["okafor"]["action"] != "buy_now", acts["okafor"]


def test_not_enough_cover_would_leave_you_negative() -> None:
    # 4,91 − 1,17 − 6,72 + 2,5 = −0,48 M al pitido → no
    acts = _actions(2_500_000)
    assert acts["okafor"]["action"] != "buy_now", acts["okafor"]


def test_concentration_cap_still_applies_with_many_gaps() -> None:
    # Con 7 huecos en el once no se mete el 40 %+ de la caja en uno solo
    acts = _actions(3_196_000, gaps=7)
    assert acts["okafor"]["action"] != "buy_now", acts["okafor"]


def main() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"ok {fn.__name__}")
    print(f"{len(tests)} tests OK")


if __name__ == "__main__":
    main()
