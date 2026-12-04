"""
Plan de un ciclo de mercado: texto + movimientos ejecutables.

Listar hoy → en el siguiente ciclo aceptas la oferta (≈ VM) y el dinero llega al instante.
No hay wait / scout / avoid.
"""

from __future__ import annotations

from typing import Any

import config
from competitive_actions import (
    _has_play_minutes,
    _has_starter_signal,
    _is_floor_vm,
    _lineup_pct,
    _money,
    _recent_minutes,
    appreciation_play_score,
    clause_executable,
    clause_roi_gate,
    cpu_spread_min_solvency_hours,
    has_negative_trend,
    has_positive_trend,
    is_clause_starter_eligible,
    is_resale_play,
    is_rival_market_listing,
    is_xi_quality_starter,
    micro_sell_allowed,
    mister_bid_cap,
    resolve_transfer_wait_hours,
    sells_settle_before_deadline,
    xi_gap_reserve,
    xi_owned_ids,
)

KIND_ACCEPT = "accept_offer"
KIND_LIST = "list_for_sale"
KIND_BID = "bid"
KIND_CLAUSE = "clause_bid"
KIND_DECLINE = "decline_offer"
KIND_HOLD = "hold_offer"

FORBIDDEN_ACTIONS = {"wait", "scout", "avoid"}

# Cláusula Hoy: el salto vs el titular que saldría tiene que ser claro.
CLAUSE_MIN_XPTS_GAP = 2.5
CLAUSE_MIN_XPTS_RATIO = 0.25
# No liquidar a quien rota de verdad: minutos recientes + producción.
# Mister a veces marca "sit" a un suplente que juega 60' y puntúa.
SALE_KEEP_MINUTES_L5 = 180.0
SALE_KEEP_PPG = 4.5
SALE_KEEP_POINTS = 20.0
SALE_KEEP_TOP_RATIO = 0.70
SALE_KEEP_TOP_MIN = 12.0


def _f(v: Any) -> float | None:
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def _pid(row: dict[str, Any]) -> str:
    return str(row.get("player_id") or row.get("id") or "").strip()


def _price(row: dict[str, Any]) -> float:
    return _money(row.get("price") or row.get("market_value") or row.get("cost"))


def _vm(row: dict[str, Any]) -> float:
    """VM de Mister, no el precio de salida/ask de un listado."""
    return _money(row.get("market_value") or row.get("price") or row.get("cost"))


def compute_value_trend(
    player_id: str,
    current_price: float,
    series: dict[str, list[float]] | None = None,
    *,
    price_delta_1d: float | None = None,
    trend: str | None = None,
) -> dict[str, Any]:
    """
    delta_cycle / delta_1d / delta_5d / accel a partir de la serie de snapshots.
    Decelera si sigue en positivo pero la segunda mitad de la ventana sube menos.
    consecutive_up: tramos finales de VM que suben de verdad (≥1%).
    """
    prices = list((series or {}).get(str(player_id)) or [])
    try:
        current = float(current_price or 0)
    except (TypeError, ValueError):
        current = 0.0
    if current > 0 and (not prices or abs(prices[-1] - current) > 1):
        prices = prices + [current]

    delta_cycle = None
    delta_1d = _f(price_delta_1d)
    delta_5d = None
    accel = None

    distinct: list[float] = []
    for px in prices:
        if px is None or px <= 0:
            continue
        if not distinct or abs(px - distinct[-1]) > 0.01:
            distinct.append(float(px))

    if len(distinct) >= 2:
        delta_cycle = (distinct[-1] - distinct[-2]) / distinct[-2]
        if delta_1d is None:
            delta_1d = delta_cycle
        if distinct[0] > 0:
            delta_5d = (distinct[-1] - distinct[0]) / distinct[0]
    elif len(prices) >= 2 and prices[0] > 0:
        delta_5d = (prices[-1] - prices[0]) / prices[0]
    if len(distinct) >= 4 and distinct[0] > 0:
        mid_i = len(distinct) // 2
        mid_p = distinct[mid_i]
        if mid_p > 0:
            first_leg = (mid_p - distinct[0]) / distinct[0]
            second_leg = (distinct[-1] - mid_p) / mid_p
            accel = second_leg - first_leg

    if delta_5d is None and delta_1d is not None:
        delta_5d = delta_1d
    if delta_5d is None and trend == "up":
        delta_5d = 0.02
    elif delta_5d is None and trend == "down":
        delta_5d = -0.02

    last_down = bool(
        trend == "down"
        or (delta_1d is not None and delta_1d < -0.003)
        or (delta_cycle is not None and delta_cycle < -0.003)
    )
    last_up = bool(
        trend == "up"
        or (delta_1d is not None and delta_1d >= 0.01)
        or (delta_cycle is not None and delta_cycle >= 0.01)
    )
    decelerating = bool(
        delta_5d is not None
        and delta_5d > 0
        and (
            last_down
            or (accel is not None and accel < -0.005)
        )
    )
    rising = bool(last_up and not last_down)
    consecutive_up = 0
    up_step = 0.01
    for i in range(len(distinct) - 1, 0, -1):
        prev, cur = distinct[i - 1], distinct[i]
        if prev > 0 and (cur - prev) / prev >= up_step:
            consecutive_up += 1
        else:
            break
    abs_gain = 0.0
    if consecutive_up and len(distinct) > consecutive_up:
        abs_gain = float(distinct[-1] - distinct[-1 - consecutive_up])
    elif len(distinct) >= 2:
        abs_gain = float(distinct[-1] - distinct[0])
    return {
        "delta_cycle": round(delta_cycle, 4) if delta_cycle is not None else None,
        "delta_1d": round(delta_1d, 4) if delta_1d is not None else None,
        "delta_5d": round(delta_5d, 4) if delta_5d is not None else None,
        "accel": round(accel, 4) if accel is not None else None,
        "decelerating": decelerating,
        "rising": rising,
        "consecutive_up": consecutive_up,
        "abs_gain": round(abs_gain, 2),
    }


def attach_value_trends(
    rows: list[dict[str, Any]] | None,
    series: dict[str, list[float]] | None = None,
) -> list[dict[str, Any]]:
    """Anota plantilla y mercado con la misma métrica de revalorización."""
    out = list(rows or [])
    for row in out:
        if not isinstance(row, dict):
            continue
        pid = _pid(row)
        if not pid:
            continue
        trend = compute_value_trend(
            pid,
            _vm(row),
            series,
            price_delta_1d=_f(row.get("price_delta_1d") or row.get("delta_1d")),
            trend=row.get("trend"),
        )
        for key, val in trend.items():
            if key == "delta_5d" and row.get("delta_5d") is not None and val is None:
                continue
            row[key] = val
    return out


def squad_value_summary(squad: list[dict[str, Any]] | None) -> dict[str, Any]:
    """VM actual de plantilla y Δ agregado (reconstruido desde delta_5d)."""
    now = 0.0
    prev = 0.0
    n_up = 0
    n_down = 0
    n_decel = 0
    for p in squad or []:
        price = _price(p)
        now += price
        d = _f(p.get("delta_5d"))
        if d is not None and d > -0.99:
            prev += price / (1.0 + d)
            if d >= 0.005:
                n_up += 1
            elif d <= -0.005:
                n_down += 1
        else:
            prev += price
        if p.get("decelerating"):
            n_decel += 1
    delta = ((now - prev) / prev) if prev > 0 else None
    return {
        "current": round(now, 0),
        "previous": round(prev, 0),
        "delta_5d": round(delta, 4) if delta is not None else None,
        "n_rising": n_up,
        "n_falling": n_down,
        "n_decelerating": n_decel,
    }


def _fmt_money(v: Any) -> str:
    n = _money(v)
    if n >= 1_000_000:
        txt = f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return f"{txt}M €"
    if n >= 1_000:
        return f"{n / 1_000:.0f}k €"
    return f"{n:.0f} €"


def _fmt_pct(v: Any) -> str:
    d = _f(v)
    if d is None:
        return ""
    sign = "+" if d >= 0 else ""
    return f"{sign}{d * 100:.0f}%"


def _join_names(names: list[str]) -> str:
    clean = [n for n in names if n]
    if not clean:
        return ""
    if len(clean) == 1:
        return clean[0]
    if len(clean) == 2:
        return f"{clean[0]} y {clean[1]}"
    return f"{', '.join(clean[:-1])} y {clean[-1]}"


def _player_ref(row: dict[str, Any], *, kind: str, why: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    ref = {
        "kind": kind,
        "player_id": _pid(row),
        "id": _pid(row),
        "name": row.get("name"),
        "position": row.get("position"),
        "team": row.get("team"),
        "team_id": row.get("team_id"),
        "photo_url": row.get("photo_url"),
        "team_logo_url": row.get("team_logo_url"),
        "price": _price(row),
        "delta_5d": row.get("delta_5d"),
        "delta_cycle": row.get("delta_cycle"),
        "accel": row.get("accel"),
        "decelerating": bool(row.get("decelerating")),
        "why": why,
        "on_daily_market": bool(row.get("on_daily_market")),
    }
    ref.update(_exec_fields(row))
    if extra:
        ref.update(extra)
    return ref


def _exec_fields(row: dict[str, Any]) -> dict[str, Any]:
    """
    Identificadores que necesita el ejecutor para mandar el POST.

    El move viaja del motor al ejecutor sin volver a consultar Mister, así que
    si `id_market` u `owner_id` no llegan aquí la operación no se puede armar y
    el ejecutor la descarta en vez de adivinar.
    """
    owner = (
        row.get("owner_id")
        or row.get("listed_by_owner_id")
        or row.get("id_owner")
        or row.get("owner")
    )
    shield = row.get("shield")
    if shield is None and isinstance(row.get("external"), dict):
        shield = row["external"].get("shield")
    return {
        "owner_id": str(owner) if owner not in (None, "", 0, "0") else None,
        "id_market": row.get("id_market"),
        "id_bid": row.get("id_bid") or row.get("offer_id"),
        "shield": shield,
        "shielded": bool(row.get("shielded") or (_f(shield) or 0) > 0),
        "clause_known": bool(row.get("clause_known")),
        "listed_by_rival": bool(row.get("listed_by_rival")),
        "on_sale": bool(row.get("on_sale") or row.get("listed_for_sale")),
        "is_xi_starter": bool(row.get("is_xi_starter", is_xi_quality_starter(row))),
        "positive_trend": bool(row.get("positive_trend", has_positive_trend(row))),
        "points_trend": row.get("points_trend"),
        "rising": row.get("rising"),
        "trend": row.get("trend"),
        "owner_signed_hours": row.get("owner_signed_hours"),
        "owner_signed_recently": bool(row.get("owner_signed_recently")),
    }


def _production(p: dict[str, Any]) -> float:
    for key in ("xpts", "ff_mister_avg", "avg_ppg", "form"):
        v = _f(p.get(key))
        if v is not None:
            return v
    return 0.0


def _keep_riding(p: dict[str, Any]) -> bool:
    """Sigue subiendo lo bastante como para no venderlo solo porque 'frena'."""
    d5 = _f(p.get("delta_5d"))
    floor = float(getattr(config, "CYCLE_STRONG_RISE", 0.08) or 0.08)
    if d5 is None or d5 < floor:
        return False
    if p.get("trend") == "down":
        return False
    now = _f(p.get("price_delta_1d")) or _f(p.get("delta_cycle")) or _f(p.get("delta_1d"))
    if now is not None and now < 0:
        return False
    return True


def _market_much_hotter(owned_delta: float | None, market_row: dict[str, Any] | None) -> bool:
    """El listado del mercado revaloriza claramente más que la pieza propia."""
    if market_row is None or owned_delta is None:
        return False
    md = _f(market_row.get("delta_5d"))
    if md is None:
        return False
    margin = float(getattr(config, "CYCLE_LIST_SWAP_MARGIN", 0.08) or 0.08)
    floor = float(getattr(config, "CYCLE_STRONG_RISE", 0.08) or 0.08)
    return md >= floor and md >= owned_delta + margin


def _is_usable_starter(p: dict[str, Any], xi_ids: set[str]) -> bool:
    """Titular real. Estar en el once recomendado no basta: a veces mete banquillo."""
    if is_xi_quality_starter(p):
        return True
    lp = _lineup_pct(p)
    return lp is not None and lp >= 70


def _sale_recent_minutes(p: dict[str, Any]) -> float | None:
    mins = _recent_minutes(p)
    if mins is not None:
        return mins
    ext = p.get("external") if isinstance(p.get("external"), dict) else {}
    fm = ext.get("fotmob_stats") if isinstance(ext.get("fotmob_stats"), dict) else {}
    raw = fm.get("minutos_ultimos_5")
    try:
        return float(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def _ppg(p: dict[str, Any]) -> float | None:
    for key in ("avg_ppg", "ff_mister_avg", "mister_avg", "form"):
        v = _f(p.get(key))
        if v is not None:
            return v
    return None


def _points_total(p: dict[str, Any]) -> float | None:
    return _f(p.get("points") if p.get("points") is not None else p.get("points_total"))


def _is_rotation_regular(p: dict[str, Any]) -> bool:
    """Suplente que juega minutos de verdad y puntúa: no es un parche."""
    mins = _sale_recent_minutes(p)
    if mins is None or mins < SALE_KEEP_MINUTES_L5:
        return False
    ppg = _ppg(p)
    if ppg is not None and ppg >= SALE_KEEP_PPG:
        return True
    pts = _points_total(p)
    return pts is not None and pts >= SALE_KEEP_POINTS


def _squad_scoring_keepers(squad: list[dict[str, Any]] | None) -> set[str]:
    """Los que más puntúan de la plantilla: no venderlos por un 'sit' de Mister."""
    scored: list[tuple[str, float]] = []
    for p in squad or []:
        pts = _points_total(p)
        pid = _pid(p)
        if not pid or pts is None or pts < SALE_KEEP_TOP_MIN:
            continue
        scored.append((pid, pts))
    if not scored:
        return set()
    best = max(pts for _pid, pts in scored)
    floor = max(SALE_KEEP_TOP_MIN, best * SALE_KEEP_TOP_RATIO)
    return {pid for pid, pts in scored if pts + 1e-9 >= floor}


def _offer_quality_reason(
    player: dict[str, Any],
    xi_ids: set[str],
    pct: float | None,
    *,
    target_owned: set[str] | None = None,
    keeper_ids: set[str] | None = None,
) -> str | None:
    """Prima sobre VM o fade real. Titular / rotación que puntúa / keep-riding no se cierran solos."""
    if (
        _hold_from_sale(
            player, target_owned=target_owned or set(), keeper_ids=keeper_ids
        )
        or _keep_riding(player)
    ):
        return None
    premium = float(getattr(config, "CYCLE_OFFER_PREMIUM_PCT", 1.0) or 1.0)
    if pct is not None and pct > premium + 1e-9:
        return "premium"
    if _list_score(player) >= 28:
        return "fade"
    return None


def _owned_target_ids(gw_target_xi: dict[str, Any] | None) -> set[str]:
    """Fichas propias que ya están en el once objetivo: no se venden."""
    ids: set[str] = set()
    coverage = (gw_target_xi or {}).get("coverage") or {}
    for raw in coverage.get("owned_ids") or []:
        if raw:
            ids.add(str(raw))
    for row in (gw_target_xi or {}).get("xi") or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("ownership") or "") != "owned":
            continue
        pid = _pid(row)
        if pid:
            ids.add(pid)
    return ids


def _hold_from_sale(
    p: dict[str, Any],
    *,
    target_owned: set[str],
    keeper_ids: set[str] | None = None,
) -> bool:
    """No listar: once objetivo, titular real, o rotación que juega y puntúa."""
    pid = _pid(p)
    if pid and pid in target_owned:
        return True
    if _is_usable_starter(p, set()):
        return True
    if _is_rotation_regular(p):
        return True
    return bool(pid and keeper_ids and pid in keeper_ids)


def _is_recover_sale(
    p: dict[str, Any],
    xi_ids: set[str],
    *,
    keeper_ids: set[str] | None = None,
) -> bool:
    """Banquillo vendible para tapar deuda: no titular, no rotación que puntúa, no flecha."""
    pid = _pid(p)
    if not pid:
        return False
    if _hold_from_sale(p, target_owned=set(), keeper_ids=keeper_ids):
        return False
    if _keep_riding(p):
        return False
    return True


def _pos(p: dict[str, Any] | None) -> str:
    return str((p or {}).get("position") or "").upper()


def _row_xpts(p: dict[str, Any] | None) -> float:
    return _f((p or {}).get("xpts")) or 0.0


def _worst_usable_starter_at_pos(
    *,
    position: str,
    recommended_xi: dict[str, Any] | None,
    squad: list[dict[str, Any]] | None,
    xi_ids: set[str],
) -> dict[str, Any] | None:
    """El titular usable más flojo de esa línea: el que saldría del once."""
    pos = (position or "").upper()
    if not pos:
        return None
    by_id = {_pid(p): p for p in (squad or []) if _pid(p)}
    cands: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in (recommended_xi or {}).get("xi") or []:
        if not isinstance(row, dict):
            continue
        pid = _pid(row)
        if not pid:
            continue
        owned = by_id.get(pid) or {}
        row_pos = _pos(row) or _pos(owned)
        if row_pos != pos:
            continue
        merged = {**owned, **{k: v for k, v in row.items() if v is not None}}
        if pid not in seen:
            seen.add(pid)
            cands.append(merged)
    for p in squad or []:
        pid = _pid(p)
        if not pid or pid in seen:
            continue
        if _pos(p) != pos:
            continue
        if not _is_usable_starter(p, xi_ids):
            continue
        seen.add(pid)
        cands.append(p)
    if not cands:
        return None
    return min(cands, key=_row_xpts)


def _clause_upgrade_is_material(
    target_xpts: float,
    incumbent_xpts: float | None,
) -> bool:
    """Salto claro vs el titular que saldría. Hueco vacío o xPts desconocidos = sí."""
    if incumbent_xpts is None:
        return True
    gap = target_xpts - incumbent_xpts
    if incumbent_xpts <= 0:
        return gap > 0
    return (
        gap + 1e-9 >= CLAUSE_MIN_XPTS_GAP
        and gap + 1e-9 >= incumbent_xpts * CLAUSE_MIN_XPTS_RATIO
    )


def _recover_pool(
    squad: list[dict[str, Any]],
    *,
    xi_ids: set[str],
    skip_ids: set[str],
    keeper_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    rows = [
        p
        for p in squad
        if _pid(p)
        and _pid(p) not in skip_ids
        and _is_recover_sale(p, xi_ids, keeper_ids=keeper_ids)
    ]
    rows.sort(key=lambda p: (-_list_score(p), -_price(p)))
    return rows


def _recovery_capacity(
    pool: list[dict[str, Any]],
    *,
    sale_remaining: int,
    listed_timely: float,
) -> float:
    extra = sum(_price(p) for p in pool[: max(0, sale_remaining)])
    return listed_timely + extra


def _list_score(p: dict[str, Any]) -> float:
    """Más alto = mejor candidato a listar (banquillo cuyo VM ya no tira)."""
    score = 0.0
    if p.get("decelerating"):
        score += 40.0
    d5 = _f(p.get("delta_5d"))
    if d5 is not None:
        if d5 <= 0:
            score += 22.0
        elif d5 < 0.04:
            score += 16.0
        elif d5 < 0.08:
            score += 6.0
        else:
            score -= 28.0
    acc = _f(p.get("accel"))
    if acc is not None and acc < 0:
        score += 12.0
    lp = _lineup_pct(p)
    mins = _sale_recent_minutes(p)
    plays_regular = mins is not None and mins >= SALE_KEEP_MINUTES_L5
    # Mister marca "sit" a suplentes que juegan 60': no sumar "juega poco".
    if not plays_regular:
        if lp is not None and lp < 45:
            score += 24.0
        elif lp is not None and lp < 60:
            score += 8.0
    prod = _ppg(p)
    if prod is None:
        prod = _production(p)
    if prod < 3.5:
        score += 16.0
    elif prod < 5.0:
        score += 6.0
    if p.get("injury") or (p.get("external") or {}).get("availability") in ("injured", "suspended"):
        score += 10.0
    return score


def _starter_coverage_hole(p: dict[str, Any]) -> bool:
    """Hueco real del once: titular usable (≥70%) que cubre una carencia."""
    if not (p.get("fills_coverage_gap") or p.get("fills_structural") or p.get("fills_need")):
        return False
    lp = _lineup_pct(p)
    return lp is not None and lp >= 70.0


def _bid_score(p: dict[str, Any]) -> float:
    appr, _why = appreciation_play_score(p)
    score = float(appr)
    d5 = _f(p.get("delta_5d")) or 0.0
    strong = float(getattr(config, "CYCLE_STRONG_RISE", 0.08) or 0.08)
    fills_gap = bool(
        p.get("fills_coverage_gap") or p.get("fills_structural") or p.get("fills_need")
    )
    if p.get("decelerating"):
        score -= 24.0
    elif appr > 0:
        if d5 >= 0.10:
            score += 20.0
        elif d5 >= strong:
            score += 12.0
    elif d5 <= -strong:
        score -= 36.0
    elif d5 < 0:
        score -= 14.0
    # Hueco real: titular usable con VM de verdad. Un parche 200k que no
    # juega no se cuela como puja de revalorización.
    live_gap = fills_gap and d5 >= 0 and not p.get("decelerating")
    if live_gap and _has_play_minutes(p) and not _is_floor_vm(p):
        score += 28.0
    elif _starter_coverage_hole(p) and not _is_floor_vm(p) and not p.get("decelerating"):
        score += 12.0
    if is_xi_quality_starter(p) and has_positive_trend(p):
        score += 10.0
    elif has_negative_trend(p):
        score -= 20.0
    if p.get("is_upgrade") or p.get("upgrade_worth_buy"):
        score += 14.0
    if not p.get("on_daily_market") and p.get("seller") != "market":
        score -= 40.0
    return score


def _sale_limit(league_rules: dict[str, Any] | None) -> int:
    rules = league_rules or {}
    eco = rules.get("economy") if isinstance(rules.get("economy"), dict) else {}
    try:
        limit = int(eco.get("sale_limit") or rules.get("sale_limit") or 5)
    except (TypeError, ValueError):
        limit = 5
    return max(1, limit)


def _max_squad(league_rules: dict[str, Any] | None, fallback: int = 25) -> int:
    rules = league_rules or {}
    try:
        n = int(rules.get("max_squad") or fallback or 25)
    except (TypeError, ValueError):
        n = fallback
    return max(11, n)


def _offer_pct(offer: dict[str, Any], player: dict[str, Any] | None = None) -> float | None:
    pct = _f(offer.get("pct_of_vm"))
    if pct is not None:
        return pct
    amount = _money(offer.get("amount") or offer.get("bid"))
    vm = _money(offer.get("market_value") or (player or {}).get("price"))
    if vm <= 0:
        return None
    return amount / vm


_STARTER_FIELD_KEYS = (
    "lineup_prob",
    "gw_lineup_prob",
    "gw_starter",
    "xpts_p_play",
    "p_play",
    "signal",
    "external",
    "injury",
    "gw_out",
    "gw_blank",
    "points_trend",
    "trend",
    "delta_5d",
    "rising",
)


def _merge_starter_fields(
    base: dict[str, Any],
    *sources: dict[str, Any] | None,
) -> dict[str, Any]:
    """Completa LP/señal desde filas más ricas (destino, pool) sin pisar lo ya conocido."""
    out = dict(base)
    for src in sources:
        if not isinstance(src, dict):
            continue
        for key in _STARTER_FIELD_KEYS:
            if out.get(key) is None and src.get(key) is not None:
                out[key] = src.get(key)
        for key in ("owner_id", "owner_name", "owner_team", "clause", "xpts", "price", "market_value"):
            if out.get(key) is None and src.get(key) is not None:
                out[key] = src.get(key)
    return out


def _clause_target_rows(gw_target_xi: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Huecos del once objetivo alcanzables solo por cláusula. Casi cubiertos, no."""
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    coverage = (gw_target_xi or {}).get("coverage") or {}
    near_ids = {
        _pid(s)
        for s in (coverage.get("near_slots") or [])
        if isinstance(s, dict) and _pid(s)
    }
    sources: list[Any] = []
    sources.extend(coverage.get("missing_slots") or [])
    sources.extend((gw_target_xi or {}).get("xi") or [])
    for slot in sources:
        if not isinstance(slot, dict):
            continue
        if slot.get("near"):
            continue
        if str(slot.get("reachable") or "") != "clause":
            continue
        pid = _pid(slot)
        if not pid or pid in near_ids or pid in seen:
            continue
        seen.add(pid)
        rows.append(slot)
    return rows


def _destination_clause_rows(
    destination_15: list[dict[str, Any]] | None,
    path: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """
    Cláusulas ya elegidas por el destino 15 (path ciclo 0 + buys clause).

    El once objetivo a veces marca `near` o publica sin LP; el destino sí trae
    LP/owner/cláusula y es la fuente que Hoy debe poder ejecutar.
    """
    by_id: dict[str, dict[str, Any]] = {}
    for row in destination_15 or []:
        if not isinstance(row, dict):
            continue
        if row.get("reach") != "clause" and str(row.get("acquisition") or "") != "clause":
            continue
        pid = _pid(row)
        if not pid:
            continue
        clause = _money(row.get("clause") or row.get("amount") or row.get("acquisition_cost"))
        if clause <= 0:
            continue
        seed = dict(row)
        seed["reachable"] = "clause"
        seed["clause"] = clause
        seed["clause_known"] = True
        by_id[pid] = seed
    # Path ciclo 0 primero: es la cláusula que el plan pluriciclo quiere hoy.
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for step in path or []:
        if not isinstance(step, dict):
            continue
        if str(step.get("kind") or "") != "clause":
            continue
        try:
            cycle = int(step.get("cycle") if step.get("cycle") is not None else 99)
        except (TypeError, ValueError):
            cycle = 99
        if cycle != 0:
            continue
        pid = _pid(step)
        if not pid or pid in seen:
            continue
        base = by_id.pop(pid, {})
        merged = _merge_starter_fields(
            {
                **base,
                **step,
                "reachable": "clause",
                "clause": _money(step.get("amount") or step.get("clause") or base.get("clause")),
                "clause_known": True,
            },
            base,
        )
        if _money(merged.get("clause")) <= 0:
            continue
        seen.add(pid)
        ordered.append(merged)
    for pid, row in by_id.items():
        if pid in seen:
            continue
        ordered.append(row)
    return ordered


def _pick_hoy_clause(
    *,
    gw_target_xi: dict[str, Any] | None,
    rival_upgrades: list[dict[str, Any]] | None,
    remaining: float,
    accept_ids: set[str],
    recommended_xi: dict[str, Any] | None = None,
    squad: list[dict[str, Any]] | None = None,
    xi_ids: set[str] | None = None,
    league_rules: dict[str, Any] | None = None,
    destination_15: list[dict[str, Any]] | None = None,
    path: list[dict[str, Any]] | None = None,
    player_index: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Como mucho 1 cláusula de Hoy: upgrade material vs quien sale, ROI OK, cabe."""
    by_upgrade = {
        _pid(r): r
        for r in (rival_upgrades or [])
        if isinstance(r, dict) and _pid(r)
    }
    xi_rows = {
        _pid(r): r
        for r in (gw_target_xi or {}).get("xi") or []
        if isinstance(r, dict) and _pid(r)
    }
    idx = player_index or {}
    xi_ids = xi_ids or set()
    seeds: list[dict[str, Any]] = []
    seen: set[str] = set()
    for slot in _destination_clause_rows(destination_15, path) + _clause_target_rows(
        gw_target_xi
    ):
        pid = _pid(slot)
        if not pid or pid in seen:
            continue
        seen.add(pid)
        seeds.append(slot)
    best: tuple[float, dict[str, Any]] | None = None
    for slot in seeds:
        pid = _pid(slot)
        if not pid or pid in accept_ids:
            continue
        rival = by_upgrade.get(pid) or {}
        xi_row = xi_rows.get(pid) or {}
        rich = idx.get(pid) or {}
        cost = _money(
            rival.get("clause")
            or rival.get("bid")
            or slot.get("clause")
            or slot.get("acquisition_cost")
            or rich.get("clause")
        )
        if cost <= 0 or cost > remaining + 1:
            continue
        if rival.get("solvency_blocked") or rival.get("budget_fit") == "blocked":
            continue
        vm = _money(
            rival.get("market_value")
            or rival.get("price")
            or slot.get("price")
            or slot.get("market_value")
            or rich.get("price")
            or rich.get("market_value")
        )
        target_x = (
            _f(slot.get("xpts"))
            or _f(rival.get("xpts"))
            or _f(rich.get("xpts"))
            or 0.0
        )
        incumbent = _worst_usable_starter_at_pos(
            position=_pos(slot) or _pos(rival) or _pos(rich),
            recommended_xi=recommended_xi,
            squad=squad,
            xi_ids=xi_ids,
        )
        if incumbent is not None:
            your_xpts = _row_xpts(incumbent)
            your_name = incumbent.get("name")
        elif slot.get("your_xpts") is not None:
            your_xpts = _f(slot.get("your_xpts"))
            your_name = slot.get("your_name")
        else:
            your_xpts = None
            your_name = slot.get("your_name")
        if not _clause_upgrade_is_material(target_x, your_xpts):
            continue
        merged_probe = _merge_starter_fields({**xi_row, **slot, **rival}, rich, slot, rival)
        if has_negative_trend(merged_probe):
            continue
        if not is_clause_starter_eligible(merged_probe):
            continue
        if _has_starter_signal(merged_probe) and not is_xi_quality_starter(merged_probe):
            continue
        upgrade = _f(rival.get("upgrade_score"))
        if upgrade is None:
            gap = target_x - (your_xpts or 0.0)
            upgrade = max(30.0, gap * 10.0)
        roi_ok, roi_why = clause_roi_gate(
            upgrade_score=upgrade,
            clause=cost,
            market_value=vm or None,
            fills=True,
        )
        if not roi_ok:
            continue
        merged_probe["clause"] = cost
        merged_probe["clause_known"] = True
        ok_now, _why = clause_executable(merged_probe, league_rules=league_rules)
        if not ok_now:
            continue
        score = float(rival.get("clause_roi") or 0) * 10.0 + upgrade
        # Preferir la cláusula del path ciclo 0 / destino frente a un scout del XI.
        if slot.get("acquisition") == "clause" or slot.get("reach") == "clause":
            score += 40.0
        row = _merge_starter_fields({**xi_row, **slot, **rival}, rich)
        row["clause"] = cost
        row["market_value"] = vm or row.get("market_value")
        row["upgrade_score"] = upgrade
        row["roi_why"] = roi_why
        row["closes_gw_target"] = True
        row["your_xpts"] = your_xpts
        if your_name:
            row["your_name"] = your_name
        if not row.get("owner_id"):
            row["owner_id"] = (
                rival.get("owner_id")
                or slot.get("owner_id")
                or rich.get("owner_id")
            )
        if not row.get("owner_name") and not row.get("owner_team"):
            row["owner_name"] = (
                slot.get("owner_name")
                or rival.get("owner_team")
                or rival.get("owner_name")
                or rich.get("owner_name")
            )
        if best is None or score > best[0]:
            best = (score, row)
    if best is None:
        return None
    return best[1]


def _positive_market_id(raw: Any) -> int | None:
    if raw in (None, "", 0, "0", False):
        return None
    try:
        n = int(float(raw))
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _is_listable_bid(row: dict[str, Any]) -> bool:
    """
    /ajax/bid solo se arma con un listado real (id_market > 0).

    El strip diario no siempre trae el id: si el jugador está en el mercado
    de hoy, el ejecutor lo hidrata con player-community-info. Un libre sin
    listado no tiene formulario: POST con id_market=0 responde 400.
    """
    if _positive_market_id(row.get("id_market")):
        return True
    if row.get("on_daily_market") or row.get("seller") == "market":
        return True
    own = str(row.get("ownership") or "")
    reach = str(row.get("reachable") or "")
    return own == "daily_market" or reach == "daily_market"


def _is_target_buy_slot(slot: dict[str, Any]) -> bool:
    """Hueco del once objetivo fichable por mercado o como libre. No cláusula."""
    if not isinstance(slot, dict) or slot.get("near"):
        return False
    if str(slot.get("ownership") or "") == "owned":
        return False
    reach = str(slot.get("reachable") or "")
    own = str(slot.get("ownership") or "")
    if reach == "clause":
        return False
    if own == "rival" and reach != "daily_market":
        return False
    return reach in ("daily_market", "free") or own in ("daily_market", "free")


def _target_buy_seeds(gw_target_xi: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Filas del once objetivo que este ciclo puede fichar (libre o mercado)."""
    coverage = (gw_target_xi or {}).get("coverage") or {}
    near_ids = {
        _pid(s)
        for s in (coverage.get("near_slots") or [])
        if isinstance(s, dict) and _pid(s)
    }
    by_id: dict[str, dict[str, Any]] = {}
    sources: list[Any] = []
    sources.extend(coverage.get("missing_slots") or [])
    sources.extend((gw_target_xi or {}).get("xi") or [])
    for slot in sources:
        if not _is_target_buy_slot(slot):
            continue
        pid = _pid(slot)
        if not pid or pid in near_ids:
            continue
        prev = by_id.get(pid) or {}
        by_id[pid] = {**prev, **slot}
    return list(by_id.values())


def _merge_target_row(
    seed: dict[str, Any],
    extra: dict[str, Any],
    base: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    merged = {**seed, **extra, **(base or {})}
    if is_rival_market_listing(merged):
        return None
    if merged.get("solvency_blocked") or merged.get("budget_fit") == "blocked":
        return None
    cost = _money(
        merged.get("bid")
        or merged.get("puja_recomendada")
        or merged.get("price")
        or merged.get("market_value")
    )
    if cost <= 0:
        return None
    merged["bid"] = _money(merged.get("bid")) or cost
    merged["puja_recomendada"] = _money(merged.get("puja_recomendada")) or cost
    merged["closes_gw_target"] = True
    return merged


def _with_target_buys(
    market: list[dict[str, Any]],
    *,
    gw_target_xi: dict[str, Any] | None,
    extras: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """
    Mete en la cola de pujas a los listados del once objetivo.

    El strip diario a veces omite a un titular que sí está en el mercado.
    Los libres sin listado no entran aquí: /ajax/bid exige id_market.
    """
    pool: dict[str, dict[str, Any]] = {}
    for row in market:
        pid = _pid(row)
        if pid:
            pool[pid] = dict(row)
    extra_by = {_pid(o): o for o in (extras or []) if isinstance(o, dict) and _pid(o)}
    for seed in _target_buy_seeds(gw_target_xi):
        pid = _pid(seed)
        if not pid:
            continue
        merged = _merge_target_row(seed, extra_by.get(pid) or {}, pool.get(pid))
        if not merged or not _is_listable_bid(merged):
            continue
        if not (merged.get("on_daily_market") or merged.get("seller") == "market"):
            merged["seller"] = "market"
            merged["ownership"] = merged.get("ownership") or "daily_market"
        pool[pid] = merged
    return list(pool.values())


def _unlisted_target_watch(
    *,
    gw_target_xi: dict[str, Any] | None,
    extras: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Libres del once objetivo sin listado: se persiguen cuando salgan al mercado."""
    extra_by = {_pid(o): o for o in (extras or []) if isinstance(o, dict) and _pid(o)}
    watch: list[dict[str, Any]] = []
    seen: set[str] = set()
    for seed in _target_buy_seeds(gw_target_xi):
        pid = _pid(seed)
        if not pid or pid in seen:
            continue
        merged = _merge_target_row(seed, extra_by.get(pid) or {})
        if not merged or _is_listable_bid(merged):
            continue
        merged["seller"] = merged.get("seller") or "free"
        merged["ownership"] = merged.get("ownership") or "free"
        merged["wait_listing"] = True
        watch.append(merged)
        seen.add(pid)
    return watch


def _reachable_target_ids(gw_target_xi: dict[str, Any] | None) -> set[str]:
    """Huecos del once objetivo que este ciclo puede cerrar. Casi cubiertos, no."""
    ids: set[str] = set()
    coverage = (gw_target_xi or {}).get("coverage") or {}
    near_ids = {
        _pid(s)
        for s in (coverage.get("near_slots") or [])
        if isinstance(s, dict) and _pid(s)
    }
    for slot in coverage.get("missing_slots") or []:
        if not isinstance(slot, dict):
            continue
        if slot.get("near"):
            continue
        reach = str(slot.get("reachable") or "")
        if reach in ("daily_market", "free", "clause"):
            pid = _pid(slot)
            if pid and pid not in near_ids:
                ids.add(pid)
    for row in (gw_target_xi or {}).get("xi") or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("ownership") or "") not in ("daily_market", "free"):
            continue
        if str(row.get("reachable") or "") == "no":
            continue
        pid = _pid(row)
        if pid and pid not in near_ids and not row.get("near"):
            ids.add(pid)
    return ids


def build_cycle_plan(
    *,
    me: dict[str, Any] | None = None,
    squad: list[dict[str, Any]] | None = None,
    opportunities: list[dict[str, Any]] | None = None,
    sales_state: dict[str, Any] | None = None,
    recommended_xi: dict[str, Any] | None = None,
    gw_target_xi: dict[str, Any] | None = None,
    league_rules: dict[str, Any] | None = None,
    market_cycle: dict[str, Any] | None = None,
    market_mode: str = "auction",
    max_squad: int | None = None,
    rival_upgrades: list[dict[str, Any]] | None = None,
    free_agents: list[dict[str, Any]] | None = None,
    hours_to_jornada: float | None = None,
    hours_to_solvency_deadline: float | None = None,
    solvency_target: str | None = None,
    destination_15: list[dict[str, Any]] | None = None,
    path: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Fuente de verdad de la pestaña Hoy.

    1) Ofertas: aceptar solo prima/fade o si hace falta caja/plaza para el plan.
       El resto queda en cartera (no es venta). Outlier → no cerrar.
       2) Pujar/fichar el once objetivo si hay plazas y el jugador está
       listado (id_market). Un libre sin listado se vigila, no se POST-ea.
       El techo es maxDebt. Titular real y sin tendencia a la baja.
    3) Como mucho 1 cláusula si cierra un hueco no-near del XI, ROI OK y cabe
       en el margen residual.
       4) Si el gasto deja negativo: ventas que cobren antes del deadline de
       scoring (esta jornada si no ha empezado; la siguiente si ya está en curso).
       Aceptar oferta = ya; listar = siguiente ciclo.
       5) Listar todos los banquillos viables (VM que ya no tira), no uno.
          Estar en el once recomendado no blinda: se conservan el once objetivo
          propio, titulares reales y rotación que juega minutos y puntúa
          (Mister a veces marca "sit" a quien entra 60'). El sale_limit es el techo.
    """
    me = me or {}
    squad = list(squad or me.get("squad") or [])
    extras = [
        o
        for o in list(opportunities or []) + list(free_agents or [])
        if isinstance(o, dict)
    ]
    market = [
        o
        for o in extras
        if o.get("on_daily_market") or o.get("seller") == "market"
    ]
    market = _with_target_buys(
        market, gw_target_xi=gw_target_xi, extras=extras
    )
    watch_free = _unlisted_target_watch(gw_target_xi=gw_target_xi, extras=extras)
    state = sales_state or me.get("sales_state") or {}
    rules = league_rules or {}
    xi_ids = xi_owned_ids(recommended_xi)
    target_ids = _reachable_target_ids(gw_target_xi)
    target_owned = _owned_target_ids(gw_target_xi)
    keeper_ids = _squad_scoring_keepers(squad)
    listed_ids = {str(x) for x in (state.get("listed_ids") or []) if x}
    for p in squad:
        pid = _pid(p)
        if pid and (p.get("on_sale") or p.get("listed_for_sale")):
            listed_ids.add(pid)

    sale_limit = _sale_limit(rules)
    listed_count = len(listed_ids)
    sale_remaining = max(0, sale_limit - listed_count)
    cap = int(max_squad or _max_squad(rules))
    squad_n = len(squad)
    balance = _money(me.get("balance"))
    try:
        max_debt = float(me["max_debt"]) if me.get("max_debt") is not None else None
    except (TypeError, ValueError):
        max_debt = None
    pending = [o for o in (state.get("pending_offers") or []) if isinstance(o, dict)]
    by_id = {_pid(p): p for p in squad if _pid(p)}
    outlier_pct = float(getattr(config, "CYCLE_OFFER_OUTLIER_PCT", 0.82) or 0.82)
    premium_pct = float(getattr(config, "CYCLE_OFFER_PREMIUM_PCT", 1.0) or 1.0)
    impatient_pct = float(getattr(config, "CPU_SPREAD_IMPATIENT_PCT", 0.98) or 0.98)
    max_bids = int(getattr(config, "CYCLE_MAX_BIDS", 3) or 3)
    max_lists = min(int(getattr(config, "CYCLE_MAX_LISTS", 5) or 5), sale_remaining)
    fixed = (market_mode or "auction") == "fixed"
    verb_bid = "ficha" if fixed else "puja"
    verb_bid_inf = "Fichar" if fixed else "Pujar"
    transfer_wait_h = resolve_transfer_wait_hours(rules.get("transfer_wait"))

    moves: list[dict[str, Any]] = []
    accept_ids: set[str] = set()
    cash_from_accepts = 0.0
    slots_from_accepts = 0
    hold_rows: list[dict[str, Any]] = []

    mc_pre = dict(market_cycle or {})
    hours_deadline_pre = _f(hours_to_solvency_deadline)
    if hours_deadline_pre is None:
        hours_deadline_pre = _f(hours_to_jornada)
    if hours_deadline_pre is None:
        hours_deadline_pre = _f(mc_pre.get("hours_to_jornada")) or _f(
            me.get("hours_to_jornada")
        )
    cycle_h_pre = _f(mc_pre.get("cycle_hours")) or float(
        getattr(config, "MARKET_CYCLE_HOURS", 24) or 24
    )
    min_sol_h = cpu_spread_min_solvency_hours(
        transfer_wait_hours=transfer_wait_h, cycle_hours=cycle_h_pre
    )
    solvency_tight = (
        hours_deadline_pre is not None and hours_deadline_pre < min_sol_h * 1.25
    )
    for offer in pending:
        pid = _pid(offer)
        player = by_id.get(pid) or offer
        pct = _offer_pct(offer, player)
        amount = _money(offer.get("amount") or offer.get("bid"))
        vm = _money(offer.get("market_value") or player.get("price"))
        extra = {
            "amount": amount,
            "market_value": vm,
            "pct_of_vm": round(pct, 4) if pct is not None else None,
            "from_machine": bool(offer.get("from_machine", True)),
            "mister_url": state.get("mister_offers_url"),
        }
        if pct is not None and pct < outlier_pct:
            why = (
                f"Oferta a {pct * 100:.0f}% del VM ({_fmt_money(amount)} vs {_fmt_money(vm)}): "
                f"demasiado baja. Rechaza y vuelve a listarlo si quieres mantener el colchón."
            )
            moves.append(_player_ref(player, kind=KIND_DECLINE, why=why, extra=extra))
            continue
        packed = {
            "pid": pid,
            "player": player,
            "amount": amount,
            "vm": vm,
            "pct": pct,
            "extra": extra,
        }
        reason = _offer_quality_reason(
            player, xi_ids, pct, target_owned=target_owned, keeper_ids=keeper_ids
        )
        if reason == "premium":
            why = (
                f"El sistema paga {_fmt_money(amount)} vs {_fmt_money(vm)} de VM: "
                f"cierra, te están pagando de más y ya no conviene guardar la opción."
            )
            moves.append(_player_ref(player, kind=KIND_ACCEPT, why=why, extra={**extra, "accept_reason": "premium"}))
            accept_ids.add(pid)
            cash_from_accepts += amount
            slots_from_accepts += 1
        elif reason == "fade":
            why = (
                f"Oferta {_fmt_money(amount)} por {player.get('name')}: "
                f"es un fade (VM plano / no entra en el once). Cierra la rotación."
            )
            moves.append(_player_ref(player, kind=KIND_ACCEPT, why=why, extra={**extra, "accept_reason": "fade"}))
            accept_ids.add(pid)
            cash_from_accepts += amount
            slots_from_accepts += 1
        elif (
            bool(offer.get("from_machine", True))
            and pct is not None
            and not _is_usable_starter(player, xi_ids)
            and not _keep_riding(player)
            and (
                (transfer_wait_h > 0 and pct >= premium_pct)
                or (solvency_tight and pct >= impatient_pct)
            )
        ):
            why = (
                f"Oferta máquina {_fmt_money(amount)} ({pct * 100:.1f}% VM): "
                f"cierra sin esperar más"
                + (
                    " — espera compra→venta alarga el puente."
                    if transfer_wait_h > 0 and pct >= premium_pct
                    else " — el deadline de solvencia aprieta."
                )
            )
            moves.append(
                _player_ref(
                    player,
                    kind=KIND_ACCEPT,
                    why=why,
                    extra={**extra, "accept_reason": "cpu_spread_impatient"},
                )
            )
            accept_ids.add(pid)
            cash_from_accepts += amount
            slots_from_accepts += 1
        else:
            hold_rows.append(packed)

    free_slots = max(0, cap - squad_n + slots_from_accepts)
    spendable = mister_bid_cap(balance + cash_from_accepts, max_debt)
    cash_after_accepts = balance + cash_from_accepts

    mc = dict(market_cycle or {})
    # Scoring: si la jornada ya empezó, el pitido de hoy no es el deadline.
    hours_deadline = _f(hours_to_solvency_deadline)
    if hours_deadline is None:
        hours_deadline = _f(hours_to_jornada)
    if hours_deadline is None:
        hours_deadline = _f(mc.get("hours_to_jornada")) or _f(me.get("hours_to_jornada"))
    next_gw = str(solvency_target or "").strip().lower() == "siguiente"
    gw_deadline_txt = "la siguiente jornada" if next_gw else "la jornada"
    hours_to_end = _f(mc.get("hours_to_end"))
    cycle_h = _f(mc.get("cycle_hours")) or float(getattr(config, "MARKET_CYCLE_HOURS", 24) or 24)
    # Listas este ciclo; al empezar el siguiente aceptas y cobra al instante.
    lag = hours_to_end if hours_to_end is not None else _f(mc.get("cash_lag_hours"))
    if lag is None:
        lag = 0.0 if fixed else max(cycle_h, 1.0)
    settle_new = bool(fixed) or sells_settle_before_deadline(
        hours_to_deadline=hours_deadline,
        cash_lag_hours=lag,
    )
    listed_lag = lag
    listed_timely = 0.0
    if settle_new or sells_settle_before_deadline(
        hours_to_deadline=hours_deadline,
        cash_lag_hours=listed_lag,
    ):
        for p in squad:
            pid = _pid(p)
            if (
                pid
                and pid in listed_ids
                and pid not in accept_ids
                and _is_recover_sale(p, xi_ids, keeper_ids=keeper_ids)
            ):
                listed_timely += _price(p)
    recover_base = _recover_pool(
        squad, xi_ids=xi_ids, skip_ids=accept_ids | listed_ids, keeper_ids=keeper_ids
    )
    # Menos de 500k no tapa un fichaje: no cuenta como caja recuperable.
    no_drop = float(getattr(config, "SELL_NO_DROP_VM", 500_000) or 500_000)
    recover_base = [p for p in recover_base if _price(p) >= no_drop - 1]
    recover_cap = _recovery_capacity(
        recover_base if settle_new else [],
        sale_remaining=sale_remaining,
        listed_timely=listed_timely,
    )

    def _covers_shortfall(new_spent: float) -> bool:
        short = new_spent - cash_after_accepts
        if short <= 1:
            return True
        return recover_cap + 1 >= short

    bid_cands: list[tuple[float, dict[str, Any]]] = []
    for o in market:
        pid = _pid(o)
        if not pid or pid in accept_ids:
            continue
        if o.get("solvency_blocked") or o.get("budget_fit") == "blocked":
            # ko_cover: aún no hay venta oportuna en la ficha, pero este ciclo
            # puede listar una que cobre antes del pitido. over_cap no pasa.
            if str(o.get("block_reason") or "") != "ko_cover":
                continue
        if o.get("gw_out") or (o.get("external") or {}).get("availability") in ("injured", "suspended"):
            continue
        if is_rival_market_listing(o):
            # El rival acepta la oferta del sistema al VM; no hay flip.
            continue
        if not _is_listable_bid(o):
            continue
        cost = _money(o.get("bid") or o.get("puja_recomendada") or o.get("price"))
        if cost <= 0:
            continue
        d5 = _f(o.get("delta_5d"))
        strong = float(getattr(config, "CYCLE_STRONG_RISE", 0.08) or 0.08)
        if d5 is not None and d5 <= -strong and not _starter_coverage_hole(o):
            continue
        # Reventa (harvest CPU / revalorización): solo si el VM sube.
        # El once puede pujar por un titular plano; el flip no.
        if is_resale_play(o):
            if not has_positive_trend(o):
                continue
        elif has_negative_trend(o):
            continue
        if not o.get("cpu_spread_play") and not o.get("flip_play"):
            known_bench = _has_starter_signal(o) and not is_xi_quality_starter(o)
            if known_bench or (not is_xi_quality_starter(o) and pid not in target_ids):
                continue
        score = _bid_score(o)
        closes_target = pid in target_ids
        fills_hole = bool(
            closes_target
            or _starter_coverage_hole(o)
            or o.get("fills_coverage_gap")
            or o.get("fills_structural")
            or o.get("fills_need")
        )
        if not fills_hole:
            if o.get("debt_risk") and not o.get("cpu_spread_play"):
                continue
            if o.get("budget_fit") not in ("comfortable", "tight", None):
                if not o.get("cpu_spread_play"):
                    continue
        if closes_target:
            score += 36.0
            o = dict(o)
            o["closes_gw_target"] = True
            if is_xi_quality_starter(o) and has_positive_trend(o):
                score += 12.0
        if o.get("cpu_spread_play"):
            score = max(score, 14.0)
            o = dict(o)
            o["cpu_spread_play"] = True
        if score < 12 and not closes_target:
            continue
        bid_cands.append((score, o))
    bid_cands.sort(key=lambda x: (-int(bool(x[1].get("closes_gw_target"))), -x[0]))

    def _take_hold(row: dict[str, Any], reason: str, why: str) -> None:
        nonlocal cash_from_accepts, slots_from_accepts, free_slots, cash_after_accepts
        extra = {**row["extra"], "accept_reason": reason}
        moves.append(_player_ref(row["player"], kind=KIND_ACCEPT, why=why, extra=extra))
        accept_ids.add(row["pid"])
        cash_from_accepts += row["amount"]
        slots_from_accepts += 1
        if row in hold_rows:
            hold_rows.remove(row)
        free_slots = max(0, cap - squad_n + slots_from_accepts)
        cash_after_accepts = balance + cash_from_accepts

    target_cands = [o for _s, o in bid_cands if o.get("closes_gw_target")]
    filler_cands = [o for _s, o in bid_cands if not o.get("closes_gw_target")]
    # Una plaza basta para ganar un ticket del once; el resto se sobresuscribe
    # porque los rivales pujan. Los fillers sí ocupan plaza física.
    wanted_slots = (1 if target_cands else 0) + min(
        len(filler_cands), max(0, max_bids - (1 if target_cands else 0))
    )
    wanted_slots = min(max_bids, wanted_slots)
    if free_slots < wanted_slots:
        need_n = wanted_slots - free_slots
        pool = [
            r
            for r in hold_rows
            if not _is_usable_starter(r["player"], xi_ids) and not _keep_riding(r["player"])
        ]
        pool.sort(key=lambda r: -_list_score(r["player"]))
        for row in pool[:need_n]:
            _take_hold(
                row,
                "need_slot",
                (
                    f"Acepta {_fmt_money(row['amount'])} por {row['player'].get('name')}: "
                    f"libera plaza para el plan de este ciclo. El resto de ofertas sigue en cartera."
                ),
            )

    bids: list[dict[str, Any]] = []
    spent = 0.0
    used_pos: set[str] = set()
    closed_gap_ids: set[str] = set()
    if free_slots > 0:
        for score, o in bid_cands:
            if len(bids) >= max_bids:
                break
            cost = _money(o.get("bid") or o.get("puja_recomendada") or o.get("price"))
            if spent + cost > spendable + 1:
                continue
            if not _covers_shortfall(spent + cost):
                continue
            is_target = bool(o.get("closes_gw_target"))
            pos = str(o.get("position") or "")
            # Objetivos del once: misma línea y más tickets que plazas.
            # Fillers: una por línea y sin pasarse de cupo físico.
            if not is_target:
                n_targets = sum(1 for b in bids if b.get("closes_gw_target"))
                n_fillers = sum(1 for b in bids if not b.get("closes_gw_target"))
                slots_used = min(n_targets, 1) + n_fillers
                if slots_used >= free_slots:
                    continue
                if pos and pos in used_pos:
                    continue
            remaining_budget = max(0.0, spendable - spent)
            reserve_info = xi_gap_reserve(
                gw_target_xi,
                market,
                exclude_position=pos or None,
                exclude_player_id=_pid(o) or None,
                closed_player_ids=closed_gap_ids,
            )
            reserve = float(reserve_info.get("reserve") or 0)
            techo = max(0.0, remaining_budget - reserve)
            if reserve > 0 and cost > techo + 1:
                continue
            d5 = _f(o.get("delta_5d"))
            why_bits = []
            if o.get("closes_gw_target"):
                why_bits.append("entra en el once objetivo de la jornada")
                if str(o.get("seller") or o.get("ownership") or "") == "free":
                    why_bits.append("libre, aún sin dueño")
            if is_xi_quality_starter(o):
                why_bits.append("titular real")
            if has_positive_trend(o):
                why_bits.append("tendencia positiva")
            if o.get("fills_coverage_gap") or o.get("fills_structural") or o.get("fills_need"):
                why_bits.append("cubre un hueco de plantilla")
            if d5 is not None:
                why_bits.append(f"revaloriza {_fmt_pct(d5)}")
            if o.get("decelerating") is False and o.get("rising"):
                why_bits.append("sigue al alza")
            if o.get("cpu_spread_play"):
                if transfer_wait_h <= 0:
                    why_bits.append("harvest CPU: listar ya al fichar")
                else:
                    why_bits.append(
                        f"harvest CPU: listar tras {transfer_wait_h:.0f}h de espera"
                    )
            if reserve > 0:
                why_bits.append(
                    f"techo {_fmt_money(techo)} tras reservar {_fmt_money(reserve)} "
                    f"para {int(reserve_info.get('holes') or 0)} hueco(s)"
                )
            why = (
                f"{'Ficha' if fixed else 'Puja por'} {o.get('name')} "
                f"({_fmt_money(cost)}"
                + (f", {'; '.join(why_bits)}" if why_bits else "")
                + ")."
            )
            extra = {
                "bid": cost,
                "amount": cost,
                "closes_gw_target": bool(o.get("closes_gw_target")),
                "fills_need": bool(o.get("fills_need")),
                "fills_coverage_gap": bool(o.get("fills_coverage_gap")),
                "fills_structural": bool(o.get("fills_structural")),
                "is_xi_starter": is_xi_quality_starter(o),
                "positive_trend": has_positive_trend(o),
                "cpu_spread_play": bool(o.get("cpu_spread_play")),
                "cpu_spread_list_now": bool(o.get("cpu_spread_play")) and transfer_wait_h <= 0,
                "appreciation_play": bool(
                    o.get("appreciation_play")
                    or (
                        (d5 or 0) >= 0.04
                        and o.get("rising")
                        and not o.get("decelerating")
                        and appreciation_play_score(o)[0] > 0
                    )
                ),
                "spend_cap": round(techo, 0),
                "gap_reserve": round(reserve, 0),
            }
            bids.append(_player_ref(o, kind=KIND_BID, why=why, extra=extra))
            spent += cost
            closed_gap_ids.add(_pid(o))
            if pos:
                used_pos.add(pos)
        moves.extend(bids)

    clauses: list[dict[str, Any]] = []
    remaining = max(0.0, spendable - spent)
    slots_left = max(0, free_slots - len(bids))
    if slots_left > 0 and remaining > 0:
        skip_clause: set[str] = set(accept_ids)
        picked = None
        for _ in range(6):
            cand = _pick_hoy_clause(
                gw_target_xi=gw_target_xi,
                rival_upgrades=rival_upgrades,
                remaining=remaining,
                accept_ids=skip_clause,
                recommended_xi=recommended_xi,
                squad=squad,
                xi_ids=xi_ids,
                league_rules=rules,
                destination_15=destination_15,
                path=path,
                player_index={
                    _pid(o): o
                    for o in extras
                    if isinstance(o, dict) and _pid(o)
                },
            )
            if not cand:
                break
            cost = _money(cand.get("clause") or cand.get("bid"))
            reserve_info = xi_gap_reserve(
                gw_target_xi,
                market,
                exclude_position=_pos(cand) or None,
                exclude_player_id=_pid(cand) or None,
                closed_player_ids=closed_gap_ids,
            )
            reserve = float(reserve_info.get("reserve") or 0)
            techo = max(0.0, remaining - reserve)
            if reserve > 0 and cost > techo + 1:
                pid = _pid(cand)
                if not pid or pid in skip_clause:
                    break
                skip_clause.add(pid)
                continue
            if _covers_shortfall(spent + cost):
                picked = cand
                picked["_gap_reserve"] = reserve
                picked["_spend_cap"] = techo
                break
            pid = _pid(cand)
            if not pid or pid in skip_clause:
                break
            skip_clause.add(pid)
        if picked:
            cost = _money(picked.get("clause") or picked.get("bid"))
            reserve = float(picked.get("_gap_reserve") or 0)
            techo = float(picked.get("_spend_cap") or remaining)
            why = (
                f"Cláusula de {picked.get('name')} ({_fmt_money(cost)}): "
                f"cierra un hueco del once objetivo"
                + (
                    f" frente a {picked.get('your_name')}"
                    if picked.get("your_name")
                    else ""
                )
                + (
                    f" · techo {_fmt_money(techo)} tras reservar {_fmt_money(reserve)}"
                    if reserve > 0
                    else ""
                )
                + "."
            )
            extra = {
                "bid": cost,
                "amount": cost,
                "clause": cost,
                "closes_gw_target": True,
                "is_xi_starter": is_xi_quality_starter(picked),
                "positive_trend": has_positive_trend(picked),
                "owner_name": picked.get("owner_name") or picked.get("owner_team"),
                "spend_cap": round(techo, 0),
                "gap_reserve": round(reserve, 0),
            }
            clause_move = _player_ref(picked, kind=KIND_CLAUSE, why=why, extra=extra)
            clauses.append(clause_move)
            moves.append(clause_move)
            spent += cost
            closed_gap_ids.add(_pid(picked))

    taken_ids = {_pid(b) for b in bids}
    leftover = [
        o
        for _score, o in bid_cands
        if _pid(o) not in taken_ids
    ]
    next_targets: list[dict[str, Any]] = []
    for o in watch_free + leftover:
        pid = _pid(o)
        if not pid or pid in taken_ids:
            continue
        next_targets.append(o)
        taken_ids.add(pid)
        if len(next_targets) >= 3:
            break

    shortfall = max(0.0, spent - cash_after_accepts)
    if shortfall > 1 and not settle_new:
        cash_pool = [
            r
            for r in hold_rows
            if not _is_usable_starter(r["player"], xi_ids) and not _keep_riding(r["player"])
        ]
        cash_pool.sort(key=lambda r: -float(r["amount"]))
        for row in cash_pool:
            if spent - cash_after_accepts <= 1:
                break
            _take_hold(
                row,
                "need_cash",
                (
                    f"Acepta {_fmt_money(row['amount'])} por {row['player'].get('name')}: "
                    f"cobra ya y tapa el negativo antes de {gw_deadline_txt}. "
                    f"Listar otro cobraría el siguiente ciclo."
                ),
            )
        shortfall = max(0.0, spent - cash_after_accepts)

    recover_lists: list[dict[str, Any]] = []
    recover_ids: set[str] = set()
    recover_need = max(0.0, shortfall - listed_timely)
    if recover_need > 1 and settle_new and sale_remaining > 0:
        covered = 0.0
        for p in recover_base:
            if len(recover_lists) >= sale_remaining:
                break
            if covered >= recover_need - 1:
                break
            pid = _pid(p)
            proceeds = _price(p)
            if proceeds <= 0:
                continue
            if not micro_sell_allowed(proceeds, funding_shortfall=recover_need):
                continue
            recover_ids.add(pid)
            recover_lists.append(
                _player_ref(
                    p,
                    kind=KIND_LIST,
                    why=(
                        f"Pon en venta a {p.get('name')} (≈ {_fmt_money(proceeds)}): "
                        f"el siguiente ciclo aceptas y el dinero llega al instante, "
                        f"antes de {gw_deadline_txt}."
                    ),
                    extra={
                        "expected_proceeds": proceeds,
                        "amount": proceeds,
                        "list_reason": "recover_debt",
                    },
                )
            )
            covered += proceeds
    if recover_lists:
        names = _join_names([m.get("name") or "" for m in recover_lists])
        note = (
            f"lista a {names}: el siguiente ciclo aceptas y recuperas el negativo "
            f"antes de {gw_deadline_txt}"
        )
        for row in bids:
            why = (row.get("why") or "").rstrip(".")
            row["why"] = f"{why}; {note}."
            row["debt_recovery"] = True
        for row in clauses:
            why = (row.get("why") or "").rstrip(".")
            row["why"] = f"{why}; {note}."
            row["debt_recovery"] = True

    fade_cands: list[tuple[float, dict[str, Any]]] = []
    swap_cands: list[tuple[float, dict[str, Any], dict[str, Any]]] = []
    for p in squad:
        pid = _pid(p)
        if not pid or pid in listed_ids or pid in accept_ids or pid in recover_ids:
            continue
        if _hold_from_sale(p, target_owned=target_owned, keeper_ids=keeper_ids):
            continue
        d5 = _f(p.get("delta_5d"))
        if _keep_riding(p):
            # Con plazas libres se puede fichar lo que más sube y conservar esta pieza.
            if free_slots > 0:
                continue
            beaters = [o for _s, o in bid_cands if _market_much_hotter(d5, o)]
            if not beaters:
                continue
            best_beater = max(beaters, key=lambda o: _f(o.get("delta_5d")) or 0.0)
            swap_cands.append((-(d5 or 0.0), p, best_beater))
            continue
        score = _list_score(p)
        if score < 28:
            continue
        fade_cands.append((score, p))
    swap_cands.sort(key=lambda x: x[0])
    fade_cands = [
        (score, p) for score, p in fade_cands if micro_sell_allowed(_price(p))
    ]
    fade_cands.sort(key=lambda x: -x[0])

    lists: list[dict[str, Any]] = list(recover_lists)
    # Varios swaps si hay varios candidatos: no 1:1 con las pujas de hoy.
    swap_cap = max_lists
    for _rank, p, beater in swap_cands:
        if len(lists) >= swap_cap:
            break
        if _price(p) < no_drop - 1:
            continue
        if not micro_sell_allowed(_price(p), need_slot=True):
            continue
        d5 = _f(p.get("delta_5d"))
        md = _f(beater.get("delta_5d"))
        why = (
            f"Plantilla llena ({squad_n}/{cap}). "
            f"{beater.get('name')} revaloriza {_fmt_pct(md)} frente a su {_fmt_pct(d5)}. "
            f"Listarlo: el siguiente ciclo aceptas (≈ {_fmt_money(_price(p))}) y cobra al instante."
        )
        lists.append(
            _player_ref(
                p,
                kind=KIND_LIST,
                why=why,
                extra={
                    "expected_proceeds": _price(p),
                    "amount": _price(p),
                    "list_reason": "swap",
                    "swap_for_name": beater.get("name"),
                    "swap_for_delta_5d": md,
                },
            )
        )
    for score, p in fade_cands:
        if len(lists) >= max_lists:
            break
        d5 = _f(p.get("delta_5d"))
        bits = []
        if d5 is not None and d5 <= 0:
            bits.append("el VM ya no sube")
        elif p.get("decelerating"):
            bits.append("el VM se está quedando plano")
        else:
            bits.append("no entra en el once")
        if _lineup_pct(p) is not None and (_lineup_pct(p) or 0) < 45:
            bits.append("juega poco")
        why = (
            f"Pon en venta a {p.get('name')}: {', '.join(bits)}. "
            f"El siguiente ciclo aceptas (≈ {_fmt_money(_price(p))}) y el dinero llega al instante."
        )
        lists.append(
            _player_ref(
                p,
                kind=KIND_LIST,
                why=why,
                extra={
                    "expected_proceeds": _price(p),
                    "amount": _price(p),
                    "list_reason": "fade",
                },
            )
        )
    moves.extend(lists)

    holds: list[dict[str, Any]] = []
    for row in hold_rows:
        why = (
            f"Oferta {_fmt_money(row['amount'])}"
            + (f" vs {_fmt_money(row['vm'])} de VM" if row["vm"] else "")
            + ": en cartera, no hace falta cerrarla. Sigue listado como colchón."
        )
        holds.append(
            _player_ref(row["player"], kind=KIND_HOLD, why=why, extra={**row["extra"], "hold": True})
        )
    moves.extend(holds)

    value_sum = squad_value_summary(squad)
    constraints = {
        "squad_size": squad_n,
        "max_squad": cap,
        "free_slots": max(0, cap - squad_n),
        "free_slots_after_accepts": free_slots,
        "sale_limit": sale_limit,
        "listed_count": listed_count,
        "sale_remaining": sale_remaining,
        "balance": balance,
        "cash_from_accepts": round(cash_from_accepts, 0),
        "spendable": round(spendable, 0),
        "bid_cap": round(spendable, 0),
        "max_debt": max_debt,
        "market_mode": "fixed" if fixed else "auction",
        "projected_cash": round(cash_after_accepts - spent, 0),
        "debt_shortfall": round(shortfall, 0),
        "debt_recovery": bool(recover_lists or (shortfall > 1 and listed_timely >= shortfall - 1)),
        "sells_settle_before_gw": bool(settle_new),
        "hours_to_jornada": hours_to_jornada,
        "hours_to_solvency_deadline": hours_deadline,
        "solvency_target": "siguiente" if next_gw else "esta",
        "holds_count": len(holds),
    }

    headline, narrative = _compose_narrative(
        accepts=[m for m in moves if m["kind"] == KIND_ACCEPT],
        declines=[m for m in moves if m["kind"] == KIND_DECLINE],
        bids=bids,
        clauses=clauses,
        lists=lists,
        holds=holds,
        next_targets=next_targets,
        constraints=constraints,
        fixed=fixed,
        verb_bid=verb_bid,
        verb_bid_inf=verb_bid_inf,
    )

    mc = dict(market_cycle or {})
    cycle_block = {
        "hours_to_end": mc.get("hours_to_end"),
        "minutes_to_end": mc.get("minutes_to_end"),
        "current_ends_at": mc.get("current_ends_at"),
        "cycle_hours": mc.get("cycle_hours"),
        "source": mc.get("source"),
        "market_locked": mc.get("market_locked"),
    }

    kinds = {m["kind"] for m in moves}
    for k in FORBIDDEN_ACTIONS:
        if k in kinds:
            moves = [m for m in moves if m.get("kind") not in FORBIDDEN_ACTIONS]
            break

    return {
        "headline": headline,
        "narrative": narrative,
        "cycle": cycle_block,
        "moves": moves,
        "constraints": constraints,
        "squad_value": value_sum,
        "next_cycle_targets": [
            {
                "player_id": _pid(o),
                "name": o.get("name"),
                "position": o.get("position"),
                "delta_5d": o.get("delta_5d"),
                "price": _price(o),
                "wait_listing": bool(o.get("wait_listing")),
            }
            for o in next_targets[:3]
        ],
        "counts": {
            "accept": sum(1 for m in moves if m["kind"] == KIND_ACCEPT),
            "list": sum(1 for m in moves if m["kind"] == KIND_LIST),
            "bid": sum(1 for m in moves if m["kind"] == KIND_BID),
            "clause": sum(1 for m in moves if m["kind"] == KIND_CLAUSE),
            "decline": sum(1 for m in moves if m["kind"] == KIND_DECLINE),
            "hold": sum(1 for m in moves if m["kind"] == KIND_HOLD),
        },
    }


def _compose_narrative(
    *,
    accepts: list[dict[str, Any]],
    declines: list[dict[str, Any]],
    bids: list[dict[str, Any]],
    lists: list[dict[str, Any]],
    holds: list[dict[str, Any]] | None = None,
    clauses: list[dict[str, Any]] | None = None,
    next_targets: list[dict[str, Any]],
    constraints: dict[str, Any],
    fixed: bool,
    verb_bid: str,
    verb_bid_inf: str,
) -> tuple[str, str]:
    parts: list[str] = []
    gw_deadline_txt = (
        "la siguiente jornada"
        if str(constraints.get("solvency_target") or "") == "siguiente"
        else "la jornada"
    )
    if accepts:
        names = _join_names([m.get("name") or "" for m in accepts])
        parts.append(
            f"Vende a {names} (oferta del sistema"
            + (
                f", {_fmt_money(accepts[0].get('amount'))} vs {_fmt_money(accepts[0].get('market_value'))} de VM"
                if len(accepts) == 1
                else ""
            )
            + "). Libera plaza y caja este ciclo."
        )
    if declines:
        names = _join_names([m.get("name") or "" for m in declines])
        relist = (
            "Vuelve a listarlo si quieres mantener el colchón."
            if len(declines) == 1
            else "Vuelve a listarlos si quieres mantener el colchón."
        )
        parts.append(
            f"No cierres la venta de {names}: la oferta está claramente por debajo del valor de mercado. "
            f"{relist}"
        )
    if holds:
        n = len(holds)
        parts.append(
            f"{n} oferta{'s' if n != 1 else ''} en cartera; ninguna urgente — no hace falta cerrarlas."
        )
    if bids:
        bits = []
        for m in bids:
            label = m.get("name") or ""
            d = _fmt_pct(m.get("delta_5d"))
            if d:
                label = f"{label} ({d})"
            bits.append(label)
        target_n = sum(1 for m in bids if m.get("closes_gw_target"))
        extra = (
            " Varios tickets del once objetivo: los rivales pujan y conviene llevarse al menos uno."
            if target_n >= 2
            else ""
        )
        parts.append(
            f"{'Ficha' if fixed else 'Puja por'} {_join_names(bits)}"
            + (
                f" con las plazas y el margen de deuda disponibles."
                if constraints.get("free_slots_after_accepts")
                else "."
            )
            + extra
        )
    if clauses:
        names = _join_names([m.get("name") or "" for m in clauses])
        parts.append(
            f"Cláusula de {names} "
            f"({_fmt_money(clauses[0].get('clause') or clauses[0].get('amount'))}): "
            f"cierra hueco del once objetivo y cabe en el techo de deuda."
        )
    waiting = [t for t in next_targets if t.get("wait_listing")]
    if waiting:
        names = _join_names([t.get("name") or "" for t in waiting[:3]])
        parts.append(
            f"{names} cierran el once objetivo pero no tienen listado: "
            f"se puja cuando salgan al mercado diario."
        )
    if lists:
        recover = [m for m in lists if m.get("list_reason") == "recover_debt"]
        names = _join_names([m.get("name") or "" for m in lists])
        swaps = [m for m in lists if m.get("list_reason") == "swap"]
        follow = ""
        if next_targets and constraints.get("free_slots_after_accepts", 0) <= 0:
            nxt = _join_names(
                [
                    (t.get("name") or "")
                    + (f" ({_fmt_pct(t.get('delta_5d'))})" if t.get("delta_5d") is not None else "")
                    for t in next_targets[:2]
                ]
            )
            if nxt:
                follow = (
                    f" El siguiente ciclo aceptas (≈ VM) y el dinero llega al instante; "
                    f"entonces podremos ir a por {nxt}."
                )
            else:
                follow = (
                    " El siguiente ciclo aceptas (≈ VM) y el dinero llega al instante; "
                    "entonces podremos ir a por los que más suban."
                )
        elif not bids:
            follow = " El siguiente ciclo aceptas (≈ VM) y el dinero llega al instante."
        if recover and len(recover) == len(lists):
            fade = (
                f"su cobro tapa el negativo antes de {gw_deadline_txt}"
                if len(recover) == 1
                else f"su cobro tapa el negativo antes de {gw_deadline_txt}"
            )
        elif recover:
            fade = f"parte recupera el negativo antes de {gw_deadline_txt}"
        elif swaps and len(swaps) == len(lists):
            fade = "plantilla al tope y el mercado revaloriza más"
        elif any((_f(m.get("delta_5d")) or 0) <= 0 for m in lists):
            fade = (
                "no entra en el once y su VM ya no tira"
                if len(lists) == 1
                else "no entran en el once y su VM ya no tira"
            )
        else:
            fade = (
                "no entra en el once y conviene sacarle el valor de mercado"
                if len(lists) == 1
                else "no entran en el once y conviene sacarles el valor de mercado"
            )
        parts.append(f"Pon en venta a {names}: {fade}.{follow}")

    if not parts:
        headline = "Sin movimientos de mercado"
        narrative = (
            "Este ciclo no hay movimientos de mercado. "
            "Plantilla y listados no ofrecen un intercambio rentable ahora."
        )
        return headline, narrative

    if accepts and (bids or clauses):
        headline = "Vende y " + ("ficha" if fixed else "puja")
    elif accepts:
        headline = "Cierra ventas"
    elif clauses and not bids:
        headline = "Cláusula este ciclo"
    elif bids and clauses:
        headline = f"{verb_bid_inf} y cláusula"
    elif bids and lists:
        headline = f"{verb_bid_inf} y pon en venta"
    elif bids:
        headline = verb_bid_inf + " este ciclo"
    elif lists:
        headline = "Pon en venta"
    elif holds:
        headline = "Ofertas en cartera"
    else:
        headline = "Plan de este ciclo"

    narrative = " ".join(parts)
    return headline, narrative


_MERGE_BUY_ROLES = {"primary", "primary_target", "secondary", "hedge", "cpu_spread"}


def _short_why(item: dict[str, Any], limit: int = 2) -> str:
    """Nota del paquete + los primeros motivos, sin repetirla."""
    note = str(item.get("package_note") or "").strip()
    parts = [p.strip() for p in str(item.get("why") or "").split(";") if p.strip()]
    parts = [p for p in parts if p != note and not note.startswith(p)]
    cap = next((p for p in parts if p.startswith("de capitán")), None)
    picked = parts[:limit]
    if cap and cap not in picked:
        picked.append(cap)
    return " · ".join([x for x in [note, *picked] if x])


def merge_action_plan_moves(
    cycle_plan: dict[str, Any],
    action_plan: list[dict[str, Any]] | None,
    rows_by_id: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Lleva a la pestaña Hoy lo que la cola de acciones decide hacer hoy.

    `cycle_plan` solo puja por el once ideal; con una plantilla recién
    sorteada ese once está fuera de caja o fuera del mercado y Hoy salía
    vacío mientras la cola sí tenía fichajes financiados y ventas.
    """
    if not isinstance(cycle_plan, dict):
        return cycle_plan
    flip = cycle_plan.get("flip")
    if isinstance(flip, dict) and flip.get("enabled"):
        # Reventa encendida: la plantilla está congelada y el ciclo es el del
        # libro de reventa. La cola normal no puede listar ni fichar por encima.
        return cycle_plan
    rows_by_id = rows_by_id or {}
    moves = list(cycle_plan.get("moves") or [])
    have = {(m.get("kind"), str(m.get("player_id") or "")) for m in moves}
    have_ids = {str(m.get("player_id") or "") for m in moves}
    added: list[dict[str, Any]] = []
    for item in action_plan or []:
        act = item.get("action")
        pid = str(item.get("player_id") or "")
        if not pid or pid in have_ids:
            continue
        if act == "buy_now" and item.get("queue_role") in _MERGE_BUY_ROLES:
            kind = KIND_BID
            amount = _money(item.get("bid") or item.get("cost") or item.get("price"))
        elif act == "clause_bid":
            kind = KIND_CLAUSE
            amount = _money(item.get("bid") or item.get("clause") or item.get("acquisition_cost"))
        elif act == "sell":
            kind = KIND_LIST
            amount = _money(item.get("list_at") or item.get("expected_proceeds") or item.get("price"))
        else:
            continue
        if (kind, pid) in have:
            continue
        row = {**item, **(rows_by_id.get(pid) or {}), "id": pid}
        ref = _player_ref(
            row,
            kind=kind,
            why=_short_why(item, limit=0 if kind == KIND_LIST and item.get("package_note") else 2)[:180],
            extra={"amount": amount, "bid": amount if kind != KIND_LIST else None, "source": "action_plan"},
        )
        added.append(ref)
        have_ids.add(pid)
    if not added:
        return cycle_plan
    out = dict(cycle_plan)
    out["moves"] = moves + added
    counts = dict(out.get("counts") or {})
    for key, kind in (("bid", KIND_BID), ("list", KIND_LIST), ("clause", KIND_CLAUSE)):
        counts[key] = sum(1 for m in out["moves"] if m.get("kind") == kind)
    out["counts"] = counts

    def _names(kind: str) -> str:
        return ", ".join(
            f"{m.get('name')} ({_fmt_money(m.get('amount'))})" for m in added if m["kind"] == kind
        )

    bits = []
    if _names(KIND_BID):
        bits.append(f"pujar por {_names(KIND_BID)}")
    if _names(KIND_CLAUSE):
        bits.append(f"pagar la cláusula de {_names(KIND_CLAUSE)}")
    if _names(KIND_LIST):
        bits.append(f"poner en venta a {_names(KIND_LIST)}")
    todo = "Hoy: " + " y ".join(bits) + "."
    prev = str(out.get("narrative") or "").strip()
    out["narrative"] = f"{todo} {prev}".strip() if prev else todo
    return out
