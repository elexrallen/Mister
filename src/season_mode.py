"""
Modo temporada: probabilidad de título y enfoque (proteger / consolidar / remontar).

Simula las jornadas restantes con la media y la regularidad reales de cada
mánager (historial de liga) y traduce la probabilidad de título en un enfoque
con pesos para los ajustes del motor. El objetivo del usuario es asegurar el
título: cuando "más puntos" y "más opciones de ganar" chocan, manda lo segundo.
"""

from __future__ import annotations

import json
import math
import os
import random
import statistics
from pathlib import Path
from typing import Any

from season_ledger import closed_jornadas

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "season_mode.json"

KNOBS = ("xi_reliability", "deny_threats", "clause_depth", "churn_brake")

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": True,
    "total_jornadas": 38,
    "simulations": 10000,
    "seed": 20261204,
    "shrink_k": 6,
    "min_jornadas": 4,
    "protect_at": 0.80,
    "chase_below": 0.35,
    "knobs": {k: True for k in KNOBS},
}

# Peso de cada ajuste por enfoque (remontar: once fiable y negar fichajes no actúan).
STANCE_WEIGHTS: dict[str, dict[str, float]] = {
    "proteger": {k: 1.0 for k in KNOBS},
    "consolidar": {k: 0.5 for k in KNOBS},
    "remontar": {"xi_reliability": 0.0, "deny_threats": 0.0, "clause_depth": 1.0, "churn_brake": 1.0},
}


def load_season_config() -> dict[str, Any]:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    if isinstance(raw, dict):
        knobs = raw.pop("knobs", None)
        cfg.update({k: v for k, v in raw.items() if k in cfg})
        if isinstance(knobs, dict):
            cfg["knobs"].update({k: bool(v) for k, v in knobs.items() if k in KNOBS})
    return cfg


def _zero_weights() -> dict[str, float]:
    return {k: 0.0 for k in KNOBS}


def _base(status: str, cfg: dict[str, Any], **extra: Any) -> dict[str, Any]:
    out = {
        "status": status,
        "stance": "consolidar",
        "stance_why": None,
        "p_title": None,
        "p_top3": None,
        "lead": None,
        "lead_per_gw_needed": None,
        "jornadas_jugadas": 0,
        "jornadas_restantes": None,
        "total_jornadas": int(cfg.get("total_jornadas") or 38),
        "threats": [],
        "series": {"jornadas": [], "me": [], "second": []},
        "knobs": dict(cfg.get("knobs") or {}),
        "weights": _zero_weights(),
    }
    out.update(extra)
    return out


def _num(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def _stance_for(p_title: float, cfg: dict[str, Any]) -> str:
    if p_title >= float(cfg["protect_at"]):
        return "proteger"
    if p_title >= float(cfg["chase_below"]):
        return "consolidar"
    return "remontar"


def compute_season_mode(
    ledger: dict[str, Any] | None,
    standings: list[dict[str, Any]] | None,
    my_uc: str,
    *,
    rivals: list[dict[str, Any]] | None = None,
    economy: dict[str, Any] | None = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = cfg or load_season_config()
    if os.environ.get("MISTER_SEASON_MODE_OFF") == "1" or not cfg.get("enabled", True):
        return _base("off", cfg)

    my_uc = str(my_uc or "")
    totals: dict[str, float] = {}
    names: dict[str, str] = {}
    for row in standings or []:
        uc = str(row.get("team_id") or "")
        pts = _num(row.get("points"))
        if uc and pts is not None:
            totals[uc] = pts
            if row.get("manager"):
                names[uc] = str(row["manager"])
    gws = closed_jornadas(ledger or {})
    if not gws or my_uc not in totals or len(totals) < 2:
        return _base("unavailable", cfg)
    for uc, info in ((ledger or {}).get("managers") or {}).items():
        if isinstance(info, dict) and info.get("name"):
            names.setdefault(str(uc), str(info["name"]))

    played = len(gws)
    total_j = int(cfg.get("total_jornadas") or 38)
    remaining = max(0, total_j - played)

    # Serie por mánager (solo puntos válidos) y media/desviación de liga
    series: dict[str, list[float]] = {uc: [] for uc in totals}
    for gw in gws:
        for uc, row in (gw.get("rows") or {}).items():
            pts = _num((row or {}).get("points"))
            if uc in series and pts is not None:
                series[uc].append(pts)
    pooled = [p for v in series.values() for p in v]
    if not pooled:
        return _base("unavailable", cfg)
    m_league = statistics.fmean(pooled)
    s_league = statistics.pstdev(pooled) if len(pooled) > 1 else 10.0
    k = float(cfg.get("shrink_k") or 6)

    params: dict[str, tuple[float, float]] = {}
    for uc, vals in series.items():
        n = len(vals)
        m = statistics.fmean(vals) if vals else m_league
        s = statistics.pstdev(vals) if n > 1 else s_league
        m_adj = (n * m + k * m_league) / (n + k)
        s_adj = s if n >= 6 else max(s, s_league)
        params[uc] = (m_adj, s_adj)

    # Suma de `remaining` normales independientes = una normal (exacto para este modelo)
    rng = random.Random(int(cfg.get("seed") or 0))
    sims = int(cfg.get("simulations") or 10000)
    ucs = sorted(totals)
    wins = {uc: 0 for uc in ucs}
    top3 = {uc: 0 for uc in ucs}
    root = math.sqrt(remaining)
    for _ in range(sims):
        final = []
        for uc in ucs:
            m_adj, s_adj = params[uc]
            add = rng.gauss(m_adj * remaining, s_adj * root) if remaining else 0.0
            final.append((totals[uc] + add, uc))
        final.sort(reverse=True)
        wins[final[0][1]] += 1
        for _, uc in final[:3]:
            top3[uc] += 1
    p_title = {uc: wins[uc] / sims for uc in ucs}

    others = sorted((uc for uc in ucs if uc != my_uc), key=lambda u: -totals[u])
    best_other = others[0]
    lead = int(round(totals[my_uc] - totals[best_other]))
    need = round(max(0, lead) / remaining, 1) if remaining else None

    status = "ok" if played >= int(cfg.get("min_jornadas") or 4) else "thin"
    stance = _stance_for(p_title[my_uc], cfg) if status == "ok" else "consolidar"
    weights = _zero_weights()
    if status == "ok":
        knobs = cfg.get("knobs") or {}
        weights = {
            kn: (STANCE_WEIGHTS[stance][kn] if knobs.get(kn, True) else 0.0) for kn in KNOBS
        }

    rival_by_uc = {str(r.get("team_id")): r for r in rivals or [] if isinstance(r, dict)}
    by_uc_cash = (economy or {}).get("expected_gw_cash_by_uc") or {}
    threat_ucs = [uc for uc in others if p_title[uc] >= 0.01]
    if not threat_ucs:
        threat_ucs = others[:2]
    threats = []
    for uc in sorted(threat_ucs, key=lambda u: (-p_title[u], -totals[u])):
        r = rival_by_uc.get(uc) or {}
        threats.append({
            "uc": uc,
            "name": names.get(uc) or uc,
            "p_title": round(p_title[uc], 3),
            "gap": int(round(totals[uc] - totals[my_uc])),
            "avg": round(statistics.fmean(series[uc]), 1) if series[uc] else None,
            "cash_est": r.get("liquidity_estimated"),
            "bid_cap_est": r.get("bid_cap_estimated"),
            "expected_gw_cash": by_uc_cash.get(uc),
            "position_gaps": list(r.get("position_gaps") or []),
        })

    # Acumulados por jornada cerrada (tú vs el que hoy va 2º / 1º)
    acc_me, acc_second, labels = [], [], []
    run_me = run_second = 0.0
    for gw in gws:
        rows = gw.get("rows") or {}
        run_me += _num((rows.get(my_uc) or {}).get("points")) or 0.0
        run_second += _num((rows.get(best_other) or {}).get("points")) or 0.0
        acc_me.append(int(run_me))
        acc_second.append(int(run_second))
        labels.append(gw.get("jornada"))

    rival_name = names.get(best_other) or best_other
    if lead >= 0:
        why = (
            f"{lead} pts de ventaja con {remaining} jornadas: "
            f"{rival_name} necesitaría +{need}/jornada"
        )
    else:
        per = round(-lead / remaining, 1) if remaining else None
        why = (
            f"{-lead} pts por detrás de {rival_name} con {remaining} jornadas: "
            f"necesitas +{per}/jornada"
        )
    if status == "thin":
        why = f"Historial corto ({played} jornadas): enfoque neutral"

    return {
        **_base(status, cfg),
        "stance": stance,
        "stance_why": why,
        "p_title": round(p_title[my_uc], 3),
        "p_top3": round(top3[my_uc] / sims, 3),
        "lead": lead,
        "lead_per_gw_needed": need,
        "jornadas_jugadas": played,
        "jornadas_restantes": remaining,
        "second_name": rival_name,
        "threats": threats,
        "series": {"jornadas": labels, "me": acc_me, "second": acc_second},
        "weights": weights,
    }
