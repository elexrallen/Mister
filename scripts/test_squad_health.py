"""
Nota de salud de plantilla: debe medir rendimiento y cobertura, no una
doctrina de pretemporada.

Caso real que la motivó: líder con +222 pts y 98% de título salía 54/100
porque solo Mbappé pasaba el corte de «estrella TOP».
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from squad_analyzer import _salud_score, analyze_squad, refresh_squad_health  # noqa: E402

SNAPSHOT = ROOT / "public" / "data" / "latest_data.json"


def _line(cov: str) -> dict:
    return {"coverage": cov, "status": "ok" if cov == "ok" else "warning"}


def test_strong_xi_scores_high_without_stars() -> None:
    finance = {
        "top_check": {"status": "critical"},
        "bench_inflated": {"ok": True},
    }
    lineas = {"GK": _line("thin"), "DF": _line("ok"), "MF": _line("ok"), "FW": _line("thin")}
    score, breakdown = _salud_score(
        finance,
        lineas,
        {"status": "warning"},
        xi_health={"xi_xpts": 61.7, "target_xpts": 71.65, "xi_count": 11, "xi_target": 11},
        points_phase="active",
    )
    assert score >= 80, (score, breakdown)
    assert [b["key"] for b in breakdown] == ["xi", "coverage", "structure"]
    assert sum(b["max"] for b in breakdown) == 100


def test_stars_only_count_in_preseason() -> None:
    finance = {"top_check": {"status": "critical"}, "bench_inflated": {"ok": True}}
    lineas = {pos: _line("ok") for pos in ("GK", "DF", "MF", "FW")}
    xh = {"xi_xpts": 70.0, "target_xpts": 70.0, "xi_count": 11, "xi_target": 11}
    active, _ = _salud_score(finance, lineas, {"status": "ok"}, xi_health=xh, points_phase="active")
    pre, _ = _salud_score(finance, lineas, {"status": "ok"}, xi_health=xh, points_phase="preseason")
    assert active == 100, active
    assert pre < active, (pre, active)


def test_weak_xi_scores_low() -> None:
    finance = {"top_check": {"status": "ok"}, "bench_inflated": {"ok": False}}
    lineas = {pos: _line("critical") for pos in ("GK", "DF", "MF", "FW")}
    score, _ = _salud_score(
        finance,
        lineas,
        {"status": "critical"},
        xi_health={"xi_xpts": 30.0, "target_xpts": 70.0, "xi_count": 9, "xi_target": 11, "risk_slots": 2},
        points_phase="active",
    )
    assert score < 30, score


def test_no_contradictory_line_tips() -> None:
    diag = {
        "financiero": {"top_check": {"status": "ok"}, "bench_inflated": {"ok": True}},
        "lineas": {"GK": _line("thin"), "DF": _line("ok"), "MF": _line("ok"), "FW": _line("ok")},
        "parches": {"status": "ok"},
        "points_phase": "active",
        "consejos": [
            {"level": "ok", "code": "gk_tandem", "title": "Portería cubierta", "position": "GK"},
            {"level": "suggestion", "code": "depth_gk", "title": "Falta alternativa en GK", "position": "GK"},
            {"level": "ok", "code": "df_ok", "title": "Defensa estable", "position": "DF"},
        ],
    }
    refresh_squad_health(diag)
    codes = [t["code"] for t in diag["consejos"]]
    assert "gk_tandem" not in codes, codes
    assert codes == ["depth_gk", "df_ok"], codes


def test_snapshot_leader_is_healthy() -> None:
    if not SNAPSHOT.exists():
        return
    data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    me = data.get("me") or {}
    squad = me.get("squad") or []
    if not squad:
        return
    diag = analyze_squad(
        squad,
        balance=float(me.get("balance") or 0),
        squad_value=float(me.get("squad_value") or 0) or None,
        points_phase="active",
        formation=me.get("formation"),
        recommended_xi=data.get("recommended_xi"),
        target_xi=data.get("gw_target_xi"),
    )
    titles = [t.get("title") for t in diag["consejos"]]
    print("snapshot salud", diag["salud_score"], diag["salud_breakdown"])
    assert diag["salud_score"] >= 75, diag["salud_breakdown"]
    assert "Faltan estrellas TOP" not in titles, titles


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
