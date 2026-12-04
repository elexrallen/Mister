"""
Historial de liga jornada a jornada.

Fuente: tarjetas `gameweek_end` (puntos, puesto, valor y premio de cada
mánager) y `gameweek_end_pools` (porra) de POST /ajax/feed. Fallback: la
diferencia de puntos de /standings cuando una jornada cierra sin tarjeta.

Vive en cache/season_ledger/<id_community>.json, junto a rival_finances.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rival_finances import (
    _gameweek_prize_positions,
    _pool_prize_rows,
    normalize_gameweek_id,
    parse_mister_money,
)

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
LEDGER_DIR = ROOT / "cache" / "season_ledger"
VERSION = 1


def empty_ledger(community_id: str) -> dict[str, Any]:
    return {
        "version": VERSION,
        "community_id": str(community_id),
        "updated_at": None,
        "managers": {},
        "gameweeks": {},
        "backfill": {"oldest_jornada": None, "complete": False},
    }


def ledger_path(community_id: str) -> Path:
    return LEDGER_DIR / f"{community_id}.json"


def load_ledger(community_id: str) -> dict[str, Any]:
    path = ledger_path(str(community_id))
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty_ledger(community_id)
    if not isinstance(raw, dict) or not isinstance(raw.get("gameweeks"), dict):
        return empty_ledger(community_id)
    base = empty_ledger(community_id)
    base.update(raw)
    return base


def save_ledger(ledger: dict[str, Any]) -> None:
    ledger["updated_at"] = datetime.now(timezone.utc).isoformat()
    path = ledger_path(str(ledger.get("community_id") or "unknown"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def needs_backfill(community_id: str) -> bool:
    return not load_ledger(str(community_id)).get("gameweeks")


def _int_or_none(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool) or raw == "":
        return None
    try:
        return int(round(float(raw)))
    except (TypeError, ValueError):
        return None


def _iso(raw: Any) -> str | None:
    if not raw:
        return None
    text = str(raw).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text[:19], fmt).isoformat()
        except ValueError:
            continue
    return text


def _uc(raw: Any) -> str | None:
    val = _int_or_none(raw)
    return str(val) if val else None


def _touch_backfill(ledger: dict[str, Any], jornada: int | None) -> None:
    if jornada is None:
        return
    bf = ledger.setdefault("backfill", {"oldest_jornada": None, "complete": False})
    oldest = bf.get("oldest_jornada")
    if oldest is None or jornada < int(oldest):
        bf["oldest_jornada"] = jornada
    bf["complete"] = bf.get("oldest_jornada") == 1


def ingest_feed_cards(ledger: dict[str, Any], cards: list[dict[str, Any]] | None) -> int:
    """Añade/actualiza jornadas desde tarjetas del feed. Devuelve nº de gameweeks tocados."""
    touched: set[str] = set()
    pools: list[tuple[str, dict[str, Any]]] = []
    gws = ledger.setdefault("gameweeks", {})
    managers = ledger.setdefault("managers", {})
    for c in cards or []:
        if not isinstance(c, dict):
            continue
        cat = str(c.get("category") or "").strip().lower()
        data = c.get("data")
        if not isinstance(data, dict):
            continue
        gw_id = normalize_gameweek_id(data.get("id_gameweek"))
        if not gw_id:
            continue
        if cat == "gameweek_end_pools":
            pools.append((gw_id, data))
            continue
        if cat != "gameweek_end":
            continue
        positions = _gameweek_prize_positions(data)
        rows: dict[str, dict[str, Any]] = {}
        for pos in positions:
            uc = _uc(pos.get("idUc") or pos.get("id_uc"))
            if not uc:
                continue
            user = pos.get("user") if isinstance(pos.get("user"), dict) else {}
            if user.get("name"):
                managers.setdefault(uc, {})["name"] = str(user["name"])
            rows[uc] = {
                "points": _int_or_none(pos.get("points")),
                "rank": _int_or_none(pos.get("rank")),
                "team_value": _int_or_none(pos.get("teamValue")),
                "payment": int(parse_mister_money(pos.get("payment") or 0) or 0),
                "pool_amount": 0,
            }
        if not rows:
            continue
        jornada = _int_or_none(data.get("gameweek"))
        created = _iso(c.get("created") or c.get("updated"))
        prev = gws.get(gw_id) if isinstance(gws.get(gw_id), dict) else {}
        prev_seen = str(prev.get("card_created") or "")
        if prev and prev_seen and created and created < prev_seen:
            # Tarjeta más antigua que la ya aplicada: solo adelanta el cierre.
            if created < str(prev.get("closed_at") or created):
                prev["closed_at"] = created
            touched.add(gw_id)
            continue
        for uc, row in rows.items():
            old = (prev.get("rows") or {}).get(uc) or {}
            row["pool_amount"] = int(old.get("pool_amount") or 0)
        closed = created
        if prev.get("closed_at") and (not created or str(prev["closed_at"]) < created):
            closed = prev["closed_at"]
        if jornada is not None:
            # La tarjeta real sustituye a la jornada deducida de /standings
            for key in [k for k in gws if str(k).startswith("diff-")]:
                if _int_or_none((gws.get(key) or {}).get("jornada")) == jornada:
                    del gws[key]
        gws[gw_id] = {
            "jornada": jornada,
            "closed_at": closed,
            "card_created": created,
            "source": "feed",
            "rows": rows,
        }
        _touch_backfill(ledger, jornada)
        touched.add(gw_id)
    for gw_id, data in pools:
        gw = gws.get(gw_id)
        if not isinstance(gw, dict):
            continue
        for row in _pool_prize_rows(data):
            uc = _uc(row.get("id") or row.get("id_uc") or row.get("idUc"))
            if not uc or uc not in gw["rows"]:
                continue
            gw["rows"][uc]["pool_amount"] = int(parse_mister_money(row.get("amount") or 0) or 0)
        touched.add(gw_id)
    return len(touched)


def closed_jornadas(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for gw_id, gw in (ledger.get("gameweeks") or {}).items():
        if not isinstance(gw, dict):
            continue
        item = dict(gw)
        item["gameweek_id"] = gw_id
        out.append(item)
    out.sort(key=lambda g: (str(g.get("closed_at") or ""), int(g.get("jornada") or 0)))
    return out


def manager_series(ledger: dict[str, Any]) -> dict[str, list[int | None]]:
    """Puntos por jornada cerrada (orden de cierre). None si la fila no trae puntos."""
    series: dict[str, list[int | None]] = {}
    for gw in closed_jornadas(ledger):
        for uc, row in (gw.get("rows") or {}).items():
            series.setdefault(str(uc), []).append(row.get("points"))
    return series


def ingest_standings_diff(
    ledger: dict[str, Any],
    standings: list[dict[str, Any]] | None,
    *,
    jornada: int | None,
    gameweek_status: str | None,
) -> bool:
    """Jornada cerrada sin tarjeta: puntos = total actual − suma de la serie previa."""
    if str(gameweek_status or "") != "finished" or jornada is None:
        return False
    gws = ledger.setdefault("gameweeks", {})
    if any(int(g.get("jornada") or -1) == int(jornada) for g in gws.values() if isinstance(g, dict)):
        return False
    series = manager_series(ledger)
    rows: dict[str, dict[str, Any]] = {}
    for st in standings or []:
        uc = _uc(st.get("team_id"))
        total = _int_or_none(st.get("points"))
        if not uc or total is None:
            continue
        if st.get("manager"):
            ledger.setdefault("managers", {}).setdefault(uc, {})["name"] = str(st["manager"])
        prev = series.get(uc)
        pts = None
        # Solo con historial completo desde J1: si no, la resta mezcla jornadas que faltan
        complete = bool((ledger.get("backfill") or {}).get("complete"))
        if complete and prev and all(p is not None for p in prev):
            pts = total - sum(int(p) for p in prev)
        rows[uc] = {"points": pts, "rank": None, "team_value": None, "payment": 0, "pool_amount": 0}
    if not rows:
        return False
    gws[f"diff-{int(jornada)}"] = {
        "jornada": int(jornada),
        "closed_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds"),
        "source": "standings_diff",
        "rows": rows,
    }
    _touch_backfill(ledger, int(jornada))
    return True
