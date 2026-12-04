"""
Calibración por fuente de p_jugar.

Cada predicción guarda qué señal fijó la probabilidad de jugar (Mister,
Predicted11, FPL…). Al cerrar la jornada, el error del xPts se agrupa por esa
fuente: así se decide con datos cuánto pesa cada una.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from expected_points import expected_points, play_source_tag  # noqa: E402
from model_calibration import build_calibration  # noqa: E402
from performance_audit import format_markdown  # noqa: E402


def test_tags() -> None:
    assert play_source_tag("Once confirmado en Mister") == "mister_confirmado"
    assert play_source_tag("Once probable en Mister + Predicted11 100%") == "mister_probable"
    assert play_source_tag("Predicted11 29% titular") == "predicted11"
    assert play_source_tag("FF 70% titular") == "ff_previa"
    assert play_source_tag("Titular 92% de las jornadas (FPL, sin previa)") == "fpl_titularidades"
    assert play_source_tag("Fuera del once de Predicted11 · titular 100% de las jornadas (FPL)") == "pred11_omitido_fpl"
    assert play_source_tag("Predicted11 100% titular · FPL 75% (Knock)") == "predicted11+fpl_cap"
    assert play_source_tag("Baja (injured · FPL)") == "baja"
    assert play_source_tag("Sin señal de titularidad") == "sin_senal"


def test_expected_points_exposes_source() -> None:
    out = expected_points({"name": "x", "gw_lineup_prob": 80, "lineup_prob_source": "predicted11", "external": {}})
    assert out["xpts_p_source"] == "predicted11", out


def _snap(date, status, xpts=None, pts=None):
    return {"date": date, "jornada": 14, "gameweek_status": status, "xpts": xpts or {}, "gw_points": pts or {}}


def test_by_source_groups_errors() -> None:
    snaps = [
        _snap("2026-12-04", "unstarted", xpts={
            "1": [5.0, 0.9, "mister_probable"],
            "2": [4.0, 0.9, "mister_probable"],
            "3": [3.0, 0.29, "predicted11"],
            "4": [2.0, 0.5],  # snapshot antiguo sin fuente
        }),
        _snap("2026-12-07", "finished", pts={"1": 7, "2": 4, "3": 0, "4": 2}),
    ]
    cal = build_calibration(snaps, current_jornada=15)
    by = cal["by_source"]
    assert set(by) == {"mister_probable", "predicted11"}, by
    assert by["mister_probable"]["sample"] == 2 and by["mister_probable"]["bias"] == -1.0, by
    assert by["mister_probable"]["mean_p_play"] == 0.9
    assert by["predicted11"]["bias"] == 3.0, by
    md = format_markdown({"slug": "x", "calibration": cal})
    assert "| mister_probable | 2 |" in md, md


def main() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
        print(f"ok {fn.__name__}")
    print(f"{len(tests)} tests OK")


if __name__ == "__main__":
    main()
