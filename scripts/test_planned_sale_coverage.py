"""
Fichaje financiado con la venta que el propio plan recomienda.

Caso real (Premier, 4-dic): caja 4,9 M, techo 16,2 M, jornada en 18 h y
ciclo de 8 h. El plan pedía listar a Yalcouyé (VM 6,4 M) y a la vez marcaba
a Okafor (puja 6,7 M, mejor delantero del mercado) como «fuera de caja»
porque la cobertura al KO solo contaba ventas ya listadas.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from competitive_actions import (  # noqa: E402
    PLANNED_SALE_HAIRCUT,
    evaluate_bid_finance,
    planned_sale_coverage,
)

FUNDING = {"totals": {"sell_to_fund": 6_392_000}}


def test_planned_sale_counts_with_haircut() -> None:
    assert planned_sale_coverage(FUNDING) == round(6_392_000 * PLANNED_SALE_HAIRCUT)


def test_listed_vm_not_double_counted() -> None:
    assert planned_sale_coverage(FUNDING, listed_vm=6_392_000) == 0
    assert planned_sale_coverage(FUNDING, listed_vm=2_000_000) == round(4_392_000 * PLANNED_SALE_HAIRCUT)


def test_no_plan_no_coverage() -> None:
    assert planned_sale_coverage(None) == 0
    assert planned_sale_coverage({}) == 0
    assert planned_sale_coverage({"totals": {"sell_to_fund": None}}) == 0


def _okafor(coverage: float) -> dict:
    return evaluate_bid_finance(
        6_723_200,
        4_914_000,
        min_cost=6_112_000,
        max_debt=16_185_500,
        hours_to_jornada=18.0,
        cash_lag_hours=8.0,
        liquidity_coverage=coverage,
    )


def test_okafor_blocked_without_planned_sale() -> None:
    fin = _okafor(0.0)
    assert fin["solvency_blocked"] and fin.get("block_reason") == "ko_cover", fin


def test_okafor_fundable_with_planned_sale() -> None:
    fin = _okafor(planned_sale_coverage(FUNDING))
    assert not fin["solvency_blocked"], fin
    assert fin["budget_fit"] in ("stretch", "tight"), fin


def test_planned_sale_cannot_fund_beyond_haircut() -> None:
    # 12 M no cabe: 4,9 M + 3,2 M (venta con descuento) se queda corto al KO.
    fin = evaluate_bid_finance(
        12_000_000,
        4_914_000,
        max_debt=16_185_500,
        hours_to_jornada=18.0,
        cash_lag_hours=8.0,
        liquidity_coverage=planned_sale_coverage(FUNDING),
    )
    assert fin["solvency_blocked"] and fin.get("block_reason") == "ko_cover", fin


def main() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"ok {fn.__name__}")
    print(f"{len(tests)} tests OK")


if __name__ == "__main__":
    main()
