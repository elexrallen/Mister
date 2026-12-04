"""Regresión: historial de liga desde tarjetas de fin de jornada."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import season_ledger  # noqa: E402
from season_ledger import (  # noqa: E402
    closed_jornadas,
    empty_ledger,
    ingest_feed_cards,
    ingest_standings_diff,
    manager_series,
)

PROBE = ROOT / "cache" / "probe"


def _cards(name: str) -> list[dict]:
    raw = json.loads((PROBE / name).read_text(encoding="utf-8"))
    return raw if isinstance(raw, list) else []


def card(gw: int, j: int, uc: str, pts: int | None, *, created: str = "2026-09-01 10:45:05",
         payment: int = 1_000_000, name: str = "X") -> dict:
    return {
        "id": gw * 10,
        "created": created,
        "category": "gameweek_end",
        "data": {
            "id_gameweek": gw,
            "gameweek": j,
            "ranking": {"ranking": {"positions": [
                {"idUc": int(uc), "points": pts, "rank": 1, "teamValue": 5,
                 "payment": payment, "user": {"name": name}},
            ]}},
        },
    }


def test_ingest_real_card() -> None:
    led = empty_ledger("2500716")
    n = ingest_feed_cards(led, _cards("feed_admin_cards.json") + _cards("feed_pool_cards.json"))
    gw = led["gameweeks"]["4044"]
    assert n == 3, n  # el fixture trae J1, J2 y J3
    assert gw["jornada"] == 3
    j1 = led["gameweeks"]["3968"]
    # J1 aparece dos veces en el feed: cuenta el primer cierre
    assert j1["jornada"] == 1 and j1["closed_at"] == "2026-08-20T12:34:06", j1
    assert [g["jornada"] for g in closed_jornadas(led)] == [1, 2, 3]
    me = gw["rows"]["15399168"]
    assert me["points"] == 65 and me["rank"] == 1 and me["payment"] == 2250000, me
    assert me["pool_amount"] == 1200000, me
    assert led["managers"]["15399168"]["name"] == "Emilio"
    assert led["backfill"]["oldest_jornada"] == 1 and led["backfill"]["complete"] is True


def test_ingest_idempotent_and_overwrite() -> None:
    led = empty_ledger("1")
    ingest_feed_cards(led, [card(4044, 3, "1", 60)])
    ingest_feed_cards(led, [card(4044, 3, "1", 62)])
    assert len(led["gameweeks"]) == 1
    assert led["gameweeks"]["4044"]["rows"]["1"]["points"] == 62


def test_postponed_jornada_counts_as_closed() -> None:
    led = empty_ledger("1")
    ingest_feed_cards(led, [
        card(4064, 23, "1", 50, created="2026-12-02 23:00:00"),
        card(4055, 14, "1", 70, created="2026-11-30 22:00:00"),
    ])
    assert [g["jornada"] for g in closed_jornadas(led)] == [14, 23]
    assert manager_series(led)["1"] == [70, 50]


def test_standings_diff_only_when_finished_and_missing() -> None:
    led = empty_ledger("1")
    ingest_feed_cards(led, [card(4055, 14, "1", 70, created="2026-11-30 22:00:00")])
    led["backfill"]["complete"] = True  # la resta solo vale con historial desde J1
    rows = [{"team_id": "1", "manager": "A", "points": 140}]
    assert ingest_standings_diff(led, rows, jornada=15, gameweek_status="ongoing") is False
    assert ingest_standings_diff(led, rows, jornada=15, gameweek_status="finished") is True
    last = closed_jornadas(led)[-1]
    assert last["source"] == "standings_diff" and last["jornada"] == 15
    assert last["rows"]["1"]["points"] == 70
    # Ya registrada: no duplica
    assert ingest_standings_diff(led, rows, jornada=15, gameweek_status="finished") is False


def test_standings_diff_without_history_has_null_points() -> None:
    led = empty_ledger("1")
    assert ingest_standings_diff(
        led, [{"team_id": "9", "manager": "B", "points": 300}], jornada=5, gameweek_status="finished"
    ) is True
    assert closed_jornadas(led)[-1]["rows"]["9"]["points"] is None


def test_non_gameweek_cards_ignored() -> None:
    led = empty_ledger("1")
    assert ingest_feed_cards(led, [{"category": "transfer", "data": []}]) == 0
    assert ingest_feed_cards(led, [{"category": "gameweek_end", "data": "basura"}]) == 0


def test_save_load_roundtrip_and_backfill_flag() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        orig = season_ledger.LEDGER_DIR
        season_ledger.LEDGER_DIR = Path(tmp)
        try:
            assert season_ledger.needs_backfill("77") is True
            led = season_ledger.load_ledger("77")
            ingest_feed_cards(led, [card(4044, 3, "1", 60)])
            season_ledger.save_ledger(led)
            assert season_ledger.needs_backfill("77") is False
            assert season_ledger.load_ledger("77")["gameweeks"]["4044"]["rows"]["1"]["points"] == 60
        finally:
            season_ledger.LEDGER_DIR = orig


def test_update_season_ledger_failsoft() -> None:
    from data_engine import update_season_ledger

    with tempfile.TemporaryDirectory() as tmp:
        orig = season_ledger.LEDGER_DIR
        season_ledger.LEDGER_DIR = Path(tmp)
        try:
            led = update_season_ledger(
                "55",
                [{"category": "gameweek_end", "data": "basura"}, None, 7],
                [],
                {"jornada": 15, "gameweek_status": "unstarted"},
            )
            assert led["gameweeks"] == {}
            led = update_season_ledger("55", [card(4044, 3, "1", 60)], [], None)
            assert led["gameweeks"]["4044"]["rows"]["1"]["points"] == 60
            assert season_ledger.load_ledger("55")["gameweeks"]
        finally:
            season_ledger.LEDGER_DIR = orig


def test_feed_card_replaces_standings_diff() -> None:
    led = empty_ledger("1")
    ingest_feed_cards(led, [card(4055, 14, "1", 70, created="2026-11-30 22:00:00")])
    led["backfill"]["complete"] = True
    ingest_standings_diff(led, [{"team_id": "1", "manager": "A", "points": 130}],
                          jornada=15, gameweek_status="finished")
    ingest_feed_cards(led, [card(4056, 15, "1", 61, created="2026-12-08 22:00:00")])
    assert [g["jornada"] for g in closed_jornadas(led)] == [14, 15], closed_jornadas(led)
    assert manager_series(led)["1"] == [70, 61]


def test_standings_diff_needs_complete_history() -> None:
    led = empty_ledger("1")
    ingest_feed_cards(led, [card(4050 + j, j, "1", 60, created=f"2026-10-{j:02d} 22:00:00")
                            for j in (6, 7, 8)])
    assert led["backfill"]["complete"] is False
    ingest_standings_diff(led, [{"team_id": "1", "manager": "A", "points": 540}],
                          jornada=9, gameweek_status="finished")
    assert closed_jornadas(led)[-1]["rows"]["1"]["points"] is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("OK")
