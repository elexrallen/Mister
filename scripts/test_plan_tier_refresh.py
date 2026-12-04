"""
El plan usa la financiación recalculada, no la etiqueta vieja del mercado.

Caso real (Premier, 4-dic): `annotate_market_budget_risk` evalúa con la caja
sola y marca a Okafor «aspirational» + solvency_blocked. Después
`build_action_plan` lo recalcula contando la venta planificada (stretch), pero
copiaba el tier viejo y `finalize_action_plan` lo mandaba a «Fuera de caja».
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from data_engine import build_action_plan  # noqa: E402


def _opp(pid: str, pos: str, price: float, **kw) -> dict:
    return {
        "id": pid,
        "name": pid.upper(),
        "position": pos,
        "on_daily_market": True,
        "seller": "market",
        "price": price,
        "puja_recomendada": price,
        "puja_minima": price * 0.9,
        "fills_need": True,
        "fills_structural": True,
        "priority": "Alta",
        "priority_score": 70,
        "lineup_prob": 0.9,
        "ff_mister_avg": 5.0,
        "ff_apps": 10,
        "production_score": 50,
        "sample_thin": False,
        **kw,
    }


def _plan(opps: list[dict]) -> list[dict]:
    me = {"balance": 10_000_000, "squad": [], "rank": 2}
    plan, _pkg = build_action_plan(
        me,
        {"alerts": [], "by_position": {"FW": {"coverage": "thin"}}},
        opps,
        [],
        target_board={"primary_targets": [], "moves": {"buy": []}, "cash_reserved": 0},
        funding_info={"cash_reserved": 0, "primary_targets": [], "funding_target": 0, "gap_costs": []},
        market_mode="auction",
        diagnostico_plantilla={"structural_needs": [{"position": "FW", "priority": "Alta"}]},
    )
    return plan


def test_stale_aspirational_tag_is_recomputed() -> None:
    stale = _opp(
        "okafor", "FW", 2_000_000,
        target_tier="aspirational", budget_fit="blocked", solvency_blocked=True,
    )
    item = next(r for r in _plan([stale]) if r.get("player_id") == "okafor")
    assert item["target_tier"] != "aspirational", item
    assert item.get("queue_role") != "out_of_budget", item


def main() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"ok {fn.__name__}")
    print(f"{len(tests)} tests OK")


if __name__ == "__main__":
    main()
