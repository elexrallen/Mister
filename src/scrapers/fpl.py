"""
API oficial de Fantasy Premier League (solo Premier).

Un único GET a `bootstrap-static` (JSON público, sin login ni scraping de
HTML) trae a todos los jugadores con la información oficial que publican los
clubes vía FPL:

  - `status` (a disponible, d duda, i lesión, s sanción, u fuera del club,
    n no disponible) y `chance_of_playing_next_round` (0/25/50/75/100).
  - `news`: el motivo («Hamstring injury - 75% chance of playing»).
  - `minutes` y `starts` de la temporada: titularidad real, no pronóstico.
  - `expected_goal_involvements_per_90` (xG + xA por 90).

Sustituye lo que no da ninguna otra fuente para Premier: disponibilidad
oficial para los jugadores fuera de la previa y minutos reales (FotMob).
Fail-soft: si FPL no responde, se devuelve lista vacía y status `fail`.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .http_util import get_json

log = logging.getLogger("scrapers.fpl")

BOOTSTRAP_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
FPL_SUPPORTED = frozenset({"premier"})
CACHE_PATH = Path(__file__).resolve().parents[1] / "cache" / "fpl_bootstrap.json"
CACHE_TTL = timedelta(hours=6)

# FPL usa nombres cortos; el matching de nombres compara clubes por tokens.
FPL_TEAM_FULL: dict[str, str] = {
    "Man City": "Manchester City",
    "Man Utd": "Manchester United",
    "Nott'm Forest": "Nottingham Forest",
    "Spurs": "Tottenham Hotspur",
    "Wolves": "Wolverhampton Wanderers",
    "Newcastle": "Newcastle United",
    "Brighton": "Brighton & Hove Albion",
    "West Ham": "West Ham United",
    "Leeds": "Leeds United",
    "Ipswich": "Ipswich Town",
    "Leicester": "Leicester City",
    "Coventry": "Coventry City",
    "Hull": "Hull City",
    "Sheffield Utd": "Sheffield United",
    "Luton": "Luton Town",
    "Norwich": "Norwich City",
}

# status FPL → availability del motor
_STATUS_AVAIL: dict[str, str] = {
    "a": "available",
    "d": "doubt",
    "i": "injured",
    "s": "suspended",
    "u": "unavailable",
    "n": "unavailable",
}


def _int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _float(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def finished_gameweeks(bootstrap: dict[str, Any]) -> int:
    events = bootstrap.get("events") if isinstance(bootstrap.get("events"), list) else []
    return sum(1 for e in events if isinstance(e, dict) and e.get("finished"))


def parse_fpl_players(bootstrap: dict[str, Any] | None) -> list[dict[str, Any]]:
    """`bootstrap-static` → registros normalizados (uno por jugador)."""
    if not isinstance(bootstrap, dict):
        return []
    teams = {
        _int(t.get("id")): FPL_TEAM_FULL.get(str(t.get("name") or ""), str(t.get("name") or ""))
        for t in (bootstrap.get("teams") or [])
        if isinstance(t, dict)
    }
    played_gws = finished_gameweeks(bootstrap)
    out: list[dict[str, Any]] = []
    for el in bootstrap.get("elements") or []:
        if not isinstance(el, dict):
            continue
        first = str(el.get("first_name") or "").strip()
        second = str(el.get("second_name") or "").strip()
        web = str(el.get("web_name") or "").strip()
        full = f"{first} {second}".strip() or web
        if not full:
            continue
        status = str(el.get("status") or "a").lower()
        chance = _int(el.get("chance_of_playing_next_round"))
        if chance is None and status == "a":
            # FPL deja el campo a null cuando no hay ninguna incidencia.
            chance = 100
        starts = _int(el.get("starts"))
        minutes = _int(el.get("minutes"))
        start_share = None
        if starts is not None and played_gws > 0:
            start_share = round(max(0.0, min(1.0, starts / float(played_gws))), 3)
        out.append(
            {
                "fpl_id": _int(el.get("id")),
                "name": full,
                "web_name": web,
                "team": teams.get(_int(el.get("team")), ""),
                "status": status,
                "availability": _STATUS_AVAIL.get(status, "unknown"),
                "chance_next": chance,
                "news": str(el.get("news") or "").strip() or None,
                "minutes": minutes,
                "starts": starts,
                "start_share": start_share,
                "played_gws": played_gws,
                "xgi_per90": _float(el.get("expected_goal_involvements_per_90")),
            }
        )
    return out


def match_candidates(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Candidatos para `name_match.match_player`: nombre completo y, si difiere,
    el `web_name` (mononimos y apodos: «Alysson», «João Pedro»).
    """
    cands: list[dict[str, Any]] = []
    for rec in records:
        cands.append({**rec, "_fpl": rec})
        web = rec.get("web_name")
        if web and web.lower() != str(rec.get("name") or "").lower():
            cands.append({**rec, "name": web, "_fpl": rec})
    return cands


def _load_cache() -> dict[str, Any] | None:
    try:
        payload = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _save_cache(bootstrap: dict[str, Any]) -> None:
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(
            json.dumps(
                {"fetched_at": datetime.now(timezone.utc).isoformat(), "bootstrap": bootstrap},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except OSError as exc:
        log.warning("FPL: no se pudo guardar la caché (%s)", exc)


def fetch_fpl(competition: str = "premier") -> tuple[list[dict[str, Any]], str]:
    """(registros, status) con status ok | cache | fail | skip."""
    comp = (competition or "").strip().lower()
    if comp not in FPL_SUPPORTED:
        return [], "skip"
    bootstrap = get_json(BOOTSTRAP_URL, timeout=20)
    if isinstance(bootstrap, dict) and bootstrap.get("elements"):
        _save_cache(bootstrap)
        recs = parse_fpl_players(bootstrap)
        log.info("FPL: %d jugadores (%d jornadas cerradas)", len(recs), finished_gameweeks(bootstrap))
        return recs, "ok"
    cached = _load_cache()
    if cached:
        try:
            age = datetime.now(timezone.utc) - datetime.fromisoformat(str(cached.get("fetched_at")))
        except ValueError:
            age = CACHE_TTL * 2
        if age <= CACHE_TTL * 4:
            log.warning("FPL sin respuesta: uso caché de hace %s", age)
            return parse_fpl_players(cached.get("bootstrap")), "cache"
    log.warning("FPL sin respuesta y sin caché válida")
    return [], "fail"
