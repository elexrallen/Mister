"""
Capitán x3 al valorar fichajes, filtro de titularidad y cláusulas en duelo.

Casos con números reales de la liga Premier (4-dic): tu mejor capitán es
Maatsen (0,57 M, 4,37 xPts → +8,74 de capitán); Gboho (1,07 M, 6,79 xPts)
daría +13,58; Cuenca/P. David/Udogie salían «comprar ya» con 18-24% de jugar.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import config  # noqa: E402
from competitive_actions import (  # noqa: E402
    available_xi_bodies,
    captain_buy_bonus,
    captain_gain,
    current_captain_gain,
    duel_denial_weight,
    gate_low_play_buys,
)

RULE = {"enabled": True, "mode": "by_market_value"}
MAATSEN = {"id": "18445", "price": 570_000, "xpts": 4.37, "xpts_p_play": 0.91}
GBOHO = {"id": "5215626", "price": 1_067_000, "xpts": 6.79, "xpts_p_play": 0.91}
OKAFOR = {"id": "65344", "price": 6_112_000, "xpts": 7.04, "xpts_p_play": 0.91}


def test_captain_gain_by_price_tier() -> None:
    assert abs(captain_gain(GBOHO, RULE) - 13.58) < 1e-9
    assert abs(captain_gain(OKAFOR, RULE) - 7.04) < 1e-9  # x2
    assert captain_gain({**GBOHO, "xpts_p_play": 0.4}, RULE) == 0.0  # no capitaneable
    assert captain_gain(GBOHO, {"enabled": False}) == 0.0


def test_fixed_multiplier_mode() -> None:
    rule = {"enabled": True, "mode": "fixed", "multiplier": 2}
    assert abs(captain_gain(GBOHO, rule) - 6.79) < 1e-9


def test_current_gain_from_recommended_xi() -> None:
    rec = {"captain": {"expected_gain": 8.74}}
    assert current_captain_gain(rec, [], RULE) == 8.74
    assert abs(current_captain_gain(None, [MAATSEN], RULE) - 8.74) < 1e-9


def test_bonus_only_over_current_captain() -> None:
    bonus, extra = captain_buy_bonus(GBOHO, current_gain=8.74, captain_rule=RULE)
    assert abs(extra - 4.84) < 0.01 and bonus == round(4.84 * config.CAPTAIN_BUY_PTS_WEIGHT), (bonus, extra)
    # Okafor (x2) no mejora a Maatsen de capitán: sin bonus
    assert captain_buy_bonus(OKAFOR, current_gain=8.74, captain_rule=RULE) == (0, 0.0)


def test_bonus_halved_near_5m_and_capped() -> None:
    # 18 pts extra x 6 = 108, a la mitad por estar cerca de 5 M = 54 → tope 40
    near = {"price": 4_600_000, "xpts": 9.0, "xpts_p_play": 0.95}
    assert captain_buy_bonus(near, current_gain=0.0, captain_rule=RULE) == (config.CAPTAIN_BUY_MAX_BONUS, 18.0)
    # 4 pts extra x 6 = 24 lejos de 5 M; 12 cerca
    far = {"price": 1_000_000, "xpts": 2.0, "xpts_p_play": 0.95}
    assert captain_buy_bonus(far, current_gain=0.0, captain_rule=RULE) == (24, 4.0)
    assert captain_buy_bonus({**far, "price": 4_600_000}, current_gain=0.0, captain_rule=RULE) == (12, 4.0)


def _buy(pid: str, **kw) -> dict:
    return {"player_id": pid, "action": "buy_now", "why": "cubre hueco", **kw}


def test_low_play_buys_demoted() -> None:
    plan = [_buy("cuenca"), _buy("gboho"), _buy("udogie"), {"player_id": "x", "action": "sell"}]
    out = gate_low_play_buys(plan, {"cuenca": 0.18, "gboho": 0.91, "udogie": 0.24})
    acts = {r["player_id"]: r["action"] for r in out}
    assert acts == {"cuenca": "wait", "gboho": "buy_now", "udogie": "wait", "x": "sell"}, acts
    cuenca = next(r for r in out if r["player_id"] == "cuenca")
    assert cuenca["why"].startswith("solo 18% de jugar"), cuenca["why"]


def test_resale_plays_and_unknown_untouched() -> None:
    plan = [_buy("flip", appreciation_play=True), _buy("cpu", cpu_spread_play=True), _buy("nodata")]
    out = gate_low_play_buys(plan, {"flip": 0.1, "cpu": 0.1})
    assert all(r["action"] == "buy_now" for r in out), out


def test_no_gate_when_cannot_field_eleven() -> None:
    out = gate_low_play_buys([_buy("a")], {"a": 0.1}, xi_short=True)
    assert out[0]["action"] == "buy_now"


def test_available_bodies_counts_fit_players_not_reliable_starters() -> None:
    # Caso real: 15 fichas, 3 lesionados (Guessand, Yalcouyé, Smith Rowe) y
    # varios suplentes al 18%. Hay 12 cuerpos: sí llegas a 11, el filtro aplica.
    squad = [{"id": str(i), "injury": False} for i in range(12)]
    squad += [{"id": "inj1", "injury": True}, {"id": "inj2", "external": {"availability": "injured"}}]
    squad += [{"id": "sus", "external": {"availability": "suspended"}}]
    squad += [{"id": "blank", "gw_blank": True}]
    assert available_xi_bodies(squad) == 12
    assert available_xi_bodies(squad[:10]) == 10
    assert available_xi_bodies(None) == 0


def test_duel_weight() -> None:
    assert duel_denial_weight([{"team_id": "r1"}]) == 1.0
    assert abs(duel_denial_weight([{}] * 9) - 1 / 9) < 1e-9
    assert duel_denial_weight([]) == 0.0


def main() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"ok {fn.__name__}")
    print(f"{len(tests)} tests OK")


if __name__ == "__main__":
    main()
