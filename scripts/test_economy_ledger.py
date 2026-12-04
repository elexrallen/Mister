"""Regresión: ingreso de jornada desde premios cobrados (ledger) y fallback."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from league_rules import _prize_cash_parts, economy_from_ledger  # noqa: E402
from season_ledger import empty_ledger  # noqa: E402


def led_with(payments: list[tuple[int, int]], uc: str = "1") -> dict:
    led = empty_ledger("x")
    for i, (pay, pool) in enumerate(payments, start=1):
        led["gameweeks"][str(4000 + i)] = {
            "jornada": i,
            "closed_at": f"2026-09-{i:02d}T10:00:00",
            "source": "feed",
            "rows": {
                uc: {"points": 50, "rank": 1, "team_value": 1, "payment": pay, "pool_amount": pool},
                "2": {"points": 40, "rank": 2, "team_value": 1, "payment": 3_000_000, "pool_amount": 0},
            },
        }
    return led


def test_ledger_real_average() -> None:
    eco = economy_from_ledger(
        {"expected_gw_cash": 450000, "source": "prizes_euros"},
        led_with([(2250000, 1200000), (3000000, 0), (2000000, 500000)]),
        "1",
    )
    assert eco["expected_gw_cash"] == 2983333, eco
    assert eco["source"] == "ledger_real" and eco["confidence"] == "high"
    assert eco["ledger_sample"] == 3
    assert eco["expected_gw_cash_by_uc"]["2"] == 3000000


def test_uses_last_five_only() -> None:
    eco = economy_from_ledger({}, led_with([(9_000_000, 0)] + [(1_000_000, 0)] * 5), "1")
    assert eco["expected_gw_cash"] == 1000000 and eco["ledger_sample"] == 5


def test_too_few_jornadas_keeps_formula() -> None:
    base = {"expected_gw_cash": 450000}
    assert economy_from_ledger(base, led_with([(1, 0)]), "1")["expected_gw_cash"] == 450000


def test_does_not_mutate_input() -> None:
    base = {"expected_gw_cash": 450000}
    economy_from_ledger(base, led_with([(1, 0)] * 3), "1")
    assert base == {"expected_gw_cash": 450000}


def test_fallback_excludes_best_xi_and_adds_positions() -> None:
    total, parts = _prize_cash_parts(
        {"goals": 200000, "best_xi": 250000, "positions": {"1": 1200000, "10": 3200000}}
    )
    assert "best_xi" not in parts
    assert parts["positions_avg"] == 2200000
    assert total == 2400000


def test_positions_estimate_is_low_confidence() -> None:
    from league_rules import resolve_economy

    eco = resolve_economy({"rewards": True, "prizes": {"goals": 200000, "positions": {"1": 1200000}}})
    assert eco["expected_gw_cash"] == 1400000 and eco["confidence"] == "low", eco


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("OK")
