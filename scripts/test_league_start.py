"""
Reparto inicial de una liga creada a mitad de temporada.

Caso real (Premier, liga creada el 25-nov-2026): sin `created_ts` en _FG_user
el motor caía al 24-jul, valoraba la plantilla inicial a precios de julio
(26,1 M en vez de ~45 M) y estimaba 23,9 M de caja propia con 4,9 M reales.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rival_finances import DEFAULT_SORTEO, resolve_league_start  # noqa: E402

ADMIN = {
    "community": {"id": 2564583, "created": "25 nov 2026", "startingBalance": 50000000},
    "sport": {"parameters": {"defaultBalance": 50000000}},
}


def test_admin_created_date_wins_over_default() -> None:
    sorteo, budget, source = resolve_league_start({}, {}, ADMIN)
    assert sorteo == date(2026, 11, 25), sorteo
    assert budget == 50_000_000, budget
    assert source == "admin_created", source


def test_override_wins() -> None:
    sorteo, budget, source = resolve_league_start(
        {"sorteo_date": "2026-07-24", "starting_budget": 40_000_000}, {}, ADMIN
    )
    assert sorteo == date(2026, 7, 24) and budget == 40_000_000 and source == "override"


def test_account_creation_is_ignored() -> None:
    # Caso real: _FG_user.created_ts = alta de la CUENTA (24-jul-2026), no de
    # la liga. Con él la caja propia salía 23,9 M en vez de 4,9 M.
    account_ts = 1_784_902_607  # 2026-07-24
    sorteo, _b, source = resolve_league_start({}, {"created_ts": account_ts}, ADMIN)
    assert source == "admin_created" and sorteo == date(2026, 11, 25), (sorteo, source)
    sorteo, _b, source = resolve_league_start({}, {"created_ts": account_ts}, None)
    assert source == "default", (sorteo, source)


def test_admin_created_before_uc_created() -> None:
    join_ts = 1_796_083_200  # 2026-12-01 UTC: alta del usuario en la liga
    sorteo, _b, source = resolve_league_start({}, {"uc_created": join_ts}, ADMIN)
    assert source == "admin_created" and sorteo == date(2026, 11, 25), (sorteo, source)


def test_uc_created_when_no_admin() -> None:
    join_ts = 1_796_083_200  # 2026-12-01 UTC
    sorteo, _b, source = resolve_league_start({}, {"uc_created": join_ts}, None)
    assert source == "uc_created" and sorteo == date(2026, 12, 1), (sorteo, source)


def test_admin_starting_balance_used() -> None:
    admin = {"community": {"created": "1 dic 2026", "startingBalance": 30000000}}
    sorteo, budget, _s = resolve_league_start({}, {}, admin)
    assert sorteo == date(2026, 12, 1) and budget == 30_000_000


def test_nothing_known_falls_back() -> None:
    sorteo, budget, source = resolve_league_start(None, None, None)
    assert sorteo == DEFAULT_SORTEO and budget == 50_000_000 and source == "default"


def main() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"ok {fn.__name__}")
    print(f"{len(tests)} tests OK")


if __name__ == "__main__":
    main()
