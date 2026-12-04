"""
La pestaña Hoy muestra lo que la cola de acciones decide hacer hoy.

Caso real (Premier, 4-dic): cycle_plan solo pujaba por el once ideal
(Szoboszlai 18 M, Wirtz 13 M… fuera de caja o sin listado) y Hoy decía «sin
movimientos», mientras la cola tenía «pujar por Gboho» y «vender Yalcouyé».
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cycle_plan import KIND_BID, KIND_LIST, merge_action_plan_moves  # noqa: E402

EMPTY = {
    "narrative": "Emegha, Ouattara y Adli cierran el once objetivo pero no tienen listado.",
    "moves": [],
    "counts": {"bid": 0, "list": 0, "clause": 0, "accept": 0},
}

ACTION_PLAN = [
    {"player_id": "yal", "name": "M. Yalcouyé", "action": "sell", "price": 6_392_000,
     "package_note": "Pon en venta hoy", "why": "Pon en venta hoy; liquidez"},
    {"player_id": "gbo", "name": "Y. Gboho", "action": "buy_now", "queue_role": "primary_target",
     "bid": 1_173_700, "package_note": "Clave del mercado — pujar ya",
     "why": "Clave del mercado — pujar ya; cubre carencia crítica; de capitán suma +4.8 pts/jornada"},
    {"player_id": "oka", "name": "N. Okafor", "action": "wait", "queue_role": "also_good", "bid": 6_723_200},
    {"player_id": "isk", "name": "A. Isak", "action": "buy_now", "queue_role": "out_of_budget", "bid": 16_000_000},
]


def test_empty_cycle_gets_funded_queue() -> None:
    out = merge_action_plan_moves(EMPTY, ACTION_PLAN, {"gbo": {"team": "Coventry"}})
    kinds = {m["player_id"]: m["kind"] for m in out["moves"]}
    assert kinds == {"yal": KIND_LIST, "gbo": KIND_BID}, kinds
    gbo = next(m for m in out["moves"] if m["player_id"] == "gbo")
    assert gbo["amount"] == 1_173_700 and gbo["team"] == "Coventry" and gbo["source"] == "action_plan"
    assert "de capitán" in gbo["why"], gbo["why"]
    assert out["counts"]["bid"] == 1 and out["counts"]["list"] == 1, out["counts"]
    assert out["narrative"].startswith("Hoy: pujar por Y. Gboho"), out["narrative"]
    assert "poner en venta a M. Yalcouyé" in out["narrative"]
    assert EMPTY["moves"] == []  # no muta la entrada


def test_existing_move_not_duplicated() -> None:
    cp = {**EMPTY, "moves": [{"kind": KIND_BID, "player_id": "gbo", "name": "Y. Gboho"}]}
    out = merge_action_plan_moves(cp, ACTION_PLAN)
    assert sum(1 for m in out["moves"] if m["player_id"] == "gbo") == 1
    assert out["counts"]["bid"] == 1


def test_nothing_to_add_keeps_plan() -> None:
    out = merge_action_plan_moves(EMPTY, [ACTION_PLAN[2]])
    assert out is EMPTY


def test_flip_on_keeps_frozen_squad_out() -> None:
    """Caso real (Liga del patio, 4-dic): con la reventa encendida se listaron
    Koundé y R. Hernández, congelados, porque la cola normal se colaba en el ciclo."""
    flip_plan = {
        "narrative": "Plantilla congelada (23).",
        "moves": [],
        "counts": {"bid": 0, "list": 0, "clause": 0, "accept": 0},
        "flip": {"enabled": True, "frozen_count": 23},
    }
    out = merge_action_plan_moves(flip_plan, ACTION_PLAN)
    assert out is flip_plan
    assert out["moves"] == []


def main() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"ok {fn.__name__}")
    print(f"{len(tests)} tests OK")


if __name__ == "__main__":
    main()
