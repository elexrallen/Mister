# Modo temporada Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Guardar el historial de liga jornada a jornada, usar los premios reales como ingreso esperado, calcular la probabilidad de título y un enfoque (`proteger` / `consolidar` / `remontar`) que ajuste el once, los fichajes, la protección frente a cláusulas y la compraventa.

**Architecture:** Dos módulos nuevos y puros (`season_ledger.py`, `season_mode.py`) alimentados por las tarjetas `gameweek_end` del feed que el cliente ya descarga. `data_engine.build_payload` ingiere, calcula y publica `season_mode`; el enfoque se inyecta en `competitive_actions` como contexto de módulo (mismo patrón que `set_matchday_phase`). La PWA lo pinta en `#campaign-banner`.

**Tech Stack:** Python 3.11 stdlib (`random`, `statistics`), JS vanilla en `public/app.js`, tests como scripts `python scripts/test_*.py` (asserts, sin red, mismo estilo que `scripts/test_clauses_ranking.py`).

**Spec:** `docs/superpowers/specs/2026-12-04-modo-temporada-design.md`

## Global Constraints

- Ningún fallo de historial / simulación tumba el pipeline: todo envuelto en try/except con `log.warning`, y `season_mode.status = "unavailable"`.
- Umbrales: `p_title ≥ 0.80` → proteger; `0.35 ≤ p < 0.80` → consolidar; `< 0.35` → remontar. Menos de 4 jornadas en el ledger → `status: "thin"`, enfoque `consolidar`, **peso 0** (ningún ajuste).
- Peso de los ajustes: proteger 1.0, consolidar 0.5, remontar: ajustes 1 y 2 a 0, 3 y 4 a 1.0. `thin`/`unavailable`: 0 para todos.
- Simulación: 10.000 temporadas, `random.Random(20261204)`, normal por jornada, media encogida con k=6 hacia la media de liga, desviación con suelo en la de liga si n<6. 38 jornadas por temporada LaLiga (config `total_jornadas`).
- Config en `config/season_mode.json`; `MISTER_SEASON_MODE_OFF=1` fuerza `status: "off"` y peso 0.
- El usuario **no usa créditos**: nunca sugerir blindar ni subir cláusula.
- Cada item tocado por un ajuste lleva `season_adjust: "<knob>"` (`xi_reliability`, `deny_threats`, `clause_depth`, `churn_brake`).
- Textos de UI en español, sin jerga nueva (nada de "stance", "knob").
- **Cambio sobre el spec (decisión del plan):** el ledger vive en `cache/season_ledger/<id_community>.json` (el cliente solo conoce el id de comunidad, igual que `cache/rival_finances/`), y los workflows lo commitean.

## Review Focus

- Feed sin tarjetas `gameweek_end` (mock, token caducado, feed corto): `season_mode.status` = `unavailable`/`thin` y el resto del payload idéntico a hoy → test en Task 4.
- Jornada aplazada (J23 cerrada antes que la J15): cuenta como jornada cerrada, no como "jornada 23 de 38" → test en Task 1.
- Mánager que entró tarde (Armando: menos jornadas jugadas) o fila con `points` nulo: no rompe medias ni simulación → test en Task 4.
- Un rival con plantilla oculta (`squad_size 0`, "J*****"): puede ser amenaza por puntos; la exposición a cláusula usa su `bid_cap_estimated` aunque no conozcamos su plantilla → test en Task 8.
- El freno de compraventa no puede dejar un hueco del once sin titular: un `buy_now` barato con `fills_need` sobrevive → test en Task 9.

---

## Fase 1 — Historial, premios, simulación, panel

### Task 1: Ledger de temporada

**Files:**
- Create: `src/season_ledger.py`
- Test: `scripts/test_season_ledger.py`

**Interfaces:**
- Produces:
  - `ledger_path(community_id: str) -> Path` → `ROOT/cache/season_ledger/<id>.json`
  - `load_ledger(community_id: str) -> dict` (vacío válido si no existe: `{"version": 1, "community_id": id, "managers": {}, "gameweeks": {}, "backfill": {"oldest_jornada": None, "complete": False}}`)
  - `save_ledger(ledger: dict) -> None`
  - `needs_backfill(community_id: str) -> bool` (True si no hay fichero o `gameweeks` vacío)
  - `ingest_feed_cards(ledger: dict, cards: list[dict]) -> int` (nº de gameweeks añadidos o actualizados)
  - `ingest_standings_diff(ledger: dict, standings: list[dict], *, jornada: int | None, gameweek_status: str | None) -> bool` — `standings` = filas `{team_id, manager, points}`; solo actúa con `gameweek_status == "finished"` y si esa jornada no está ya en el ledger con source feed
  - `closed_jornadas(ledger: dict) -> list[dict]` ordenadas por `closed_at`; cada una `{"gameweek_id", "jornada", "closed_at", "rows": {uc: {...}}}`
  - `manager_series(ledger: dict) -> dict[str, list[int]]` → puntos por jornada cerrada por uc (orden de cierre)

Formato de fila y gameweek exactamente como en el spec (§1). Reutiliza `_gameweek_prize_positions` y `_pool_prize_rows` de `rival_finances`. `closed_at` = `card["created"]` normalizado ISO. Una tarjeta posterior del mismo `id_gameweek` sobrescribe las filas. `backfill.oldest_jornada` = mínimo `jornada` visto; `complete = oldest_jornada == 1`.

- [ ] **Step 1: Write the failing tests** (fixture: las tarjetas reales de `cache/probe/feed_admin_cards.json` y `cache/probe/feed_pool_cards.json`, más tarjetas sintéticas mínimas)

```python
def test_ingest_real_card():
    led = empty(); n = ingest_feed_cards(led, admin_cards + pool_cards)
    gw = led["gameweeks"]["4044"]
    assert n == 1 and gw["jornada"] == 3
    me = gw["rows"]["15399168"]
    assert me["points"] == 65 and me["rank"] == 1 and me["payment"] == 2250000
    assert me["pool_amount"] == 1200000
    assert led["managers"]["15399168"]["name"] == "Emilio"

def test_ingest_idempotent_and_overwrite():
    ingest_feed_cards(led, [card(gw=4044, j=3, uc="1", pts=60)])
    ingest_feed_cards(led, [card(gw=4044, j=3, uc="1", pts=62)])
    assert len(led["gameweeks"]) == 1 and led["gameweeks"]["4044"]["rows"]["1"]["points"] == 62

def test_postponed_jornada_counts_as_closed():
    ingest_feed_cards(led, [card(4055, 14, "1", 70, created="2026-11-30 22:00:00"),
                            card(4064, 23, "1", 50, created="2026-12-02 23:00:00")])
    assert [g["jornada"] for g in closed_jornadas(led)] == [14, 23]
    assert manager_series(led)["1"] == [70, 50]

def test_standings_diff_only_when_finished_and_missing():
    assert ingest_standings_diff(led, rows, jornada=15, gameweek_status="ongoing") is False
    assert ingest_standings_diff(led, rows, jornada=15, gameweek_status="finished") is True
    assert closed_jornadas(led)[-1]["source"] == "standings_diff"

def test_non_gameweek_cards_ignored():
    assert ingest_feed_cards(led, [{"category": "transfer", "data": []}]) == 0
```

(Para `ingest_standings_diff`: puntos de la jornada = `points` actual − suma de la serie previa del uc; si no hay serie previa la fila lleva `points: None`.)

- [ ] **Step 2:** `python scripts/test_season_ledger.py` → falla con `ModuleNotFoundError: season_ledger`.
- [ ] **Step 3:** Implementar `src/season_ledger.py` con las interfaces de arriba.
- [ ] **Step 4:** `python scripts/test_season_ledger.py` → `OK`.
- [ ] **Step 5:** Commit `feat: ledger de temporada desde tarjetas de fin de jornada`.

### Task 2: Conectar el ledger al pipeline

**Files:**
- Modify: `src/mister_client.py` (bloque de finanzas ~2850: `fetch_feed_cards(stop_on_caught_up=...)`; return de `fetch_live_league` ~2985)
- Modify: `src/data_engine.py` (`build_payload`, junto a `league.pop("pool_all")` ~2898)
- Modify: `.github/workflows/daily_update.yml:254`, `.github/workflows/auto_executor.yml` (mismo bloque `git add`)
- Test: `scripts/test_season_ledger.py` (añadir)

**Interfaces:**
- Consumes: Task 1 (`needs_backfill`, `load_ledger`, `ingest_feed_cards`, `ingest_standings_diff`, `save_ledger`).
- Produces: `fetch_live_league()` devuelve además `"feed_cards": list[dict]`; `build_payload` hace `league.pop("feed_cards", [])` y deja en un local `ledger: dict` disponible para Tasks 3–4. Helper nuevo en `data_engine`: `update_season_ledger(community_id: str, cards: list[dict], standings: list[dict], matchday: dict) -> dict` (carga, ingiere, guarda; fail-soft devolviendo el ledger cargado o vacío).

Cambio en el cliente: `stop_on_caught_up=not need_boot and not needs_backfill(cid)` para que la primera vez se lea el feed entero (hasta `MISTER_FEED_MAX_PAGES`). `standings` = `[{"team_id", "manager", "points"}]` de `rivals` + `me`.

- [ ] **Step 1: Failing test** `test_update_season_ledger_failsoft`: con `cards=[{"category": "gameweek_end", "data": "basura"}]` y `standings=[]`, `update_season_ledger` devuelve un dict con `gameweeks == {}` y no lanza (usa `tmp_path` parcheando `season_ledger.ledger_path`).
- [ ] **Step 2:** Ejecutar → falla (`update_season_ledger` no existe).
- [ ] **Step 3:** Implementar helper, el `pop` en `build_payload`, el retorno `feed_cards` y el `stop_on_caught_up`. Añadir `git add cache/season_ledger/ || true` en ambos workflows tras `cache/rival_finances/`.
- [ ] **Step 4:** Test → `OK`. Además `python -c "import sys; sys.path.insert(0,'src'); import data_engine, mister_client"` sin errores.
- [ ] **Step 5:** Commit `feat: el pipeline guarda el historial de liga`.

### Task 3: Ingreso por jornada con premios reales

**Files:**
- Modify: `src/league_rules.py` (`_prize_cash_parts` ~201, `resolve_economy` ~217)
- Modify: `src/data_engine.py` (tras cada `normalize_rules(...)`, ~2884 y ~3011)
- Test: `scripts/test_economy_ledger.py`

**Interfaces:**
- Consumes: Task 1 (`closed_jornadas`), ledger local de Task 2.
- Produces: `economy_from_ledger(economy: dict, ledger: dict, my_uc: str, *, last_n: int = 5, min_n: int = 3) -> dict` en `league_rules.py`. Devuelve copia de `economy` con, si hay ≥`min_n` jornadas con `payment` del usuario: `expected_gw_cash` = media de `payment + (pool_amount or 0)` de las últimas `last_n`, `source: "ledger_real"`, `confidence: "high"`, `ledger_sample: n`, y `expected_gw_cash_by_uc: {uc: media}` para todos los mánagers con ≥`min_n` filas. Si no, devuelve `economy` intacta.

Fallback (sin ledger) en `_prize_cash_parts`: `best_xi` deja de sumarse; se suma la media de `prizes.positions` como `positions_avg` con `confidence: "low"`.

- [ ] **Step 1: Failing tests**

```python
def test_ledger_real_average():
    eco = economy_from_ledger({"expected_gw_cash": 450000}, led_with([(2250000, 1200000), (3000000, 0), (2000000, 500000)]), "1")
    assert eco["expected_gw_cash"] == 2983333 and eco["source"] == "ledger_real"

def test_too_few_jornadas_keeps_formula():
    assert economy_from_ledger({"expected_gw_cash": 450000}, led_with([(1, 0)]), "1")["expected_gw_cash"] == 450000

def test_fallback_excludes_best_xi_and_adds_positions():
    total, parts = _prize_cash_parts({"goals": 200000, "best_xi": 250000, "positions": {"1": 1200000, "10": 3200000}})
    assert "best_xi" not in parts and parts["positions_avg"] == 2200000 and total == 2400000
```

(`expected_gw_cash` redondeado a entero.)

- [ ] **Step 2:** Ejecutar → falla.
- [ ] **Step 3:** Implementar y aplicar `league_rules["economy"] = economy_from_ledger(...)` tras ambos `normalize_rules`.
- [ ] **Step 4:** `python scripts/test_economy_ledger.py` → `OK`; `python scripts/test_gap_reserve.py` y `python scripts/test_sales_solvency.py` siguen en `OK`.
- [ ] **Step 5:** Commit `fix: ingreso de jornada desde premios cobrados`.

### Task 4: Simulación del título y enfoque

**Files:**
- Create: `src/season_mode.py`, `config/season_mode.json`
- Modify: `src/data_engine.py` (`build_payload`: añadir `"season_mode"` al payload junto a `"squad_notes"` ~4374), `src/performance_audit.py:115` (`slim_decisions` añade `"stance"` y `"season_knobs"`)
- Test: `scripts/test_season_mode.py`

**Interfaces:**
- Consumes: Task 1 (`manager_series`, `closed_jornadas`), Task 3 (`expected_gw_cash_by_uc`).
- Produces:
  - `load_season_config() -> dict` (lee el JSON; valores por defecto del Global Constraints si falta)
  - `compute_season_mode(ledger: dict, standings: list[dict], my_uc: str, *, rivals: list[dict] | None = None, economy: dict | None = None, cfg: dict | None = None) -> dict` con exactamente las claves del spec §3 (`status`, `jornadas_jugadas`, `jornadas_restantes`, `p_title`, `p_top3`, `lead`, `lead_per_gw_needed`, `stance`, `stance_why`, `threats[]`, `series`, `knobs`) más `weights: {"xi_reliability", "deny_threats", "clause_depth", "churn_brake"}` (floats según Global Constraints).
  - `standings` = filas `{team_id, manager, points}` (total actual, fuente de verdad para el punto de partida). `jornadas_restantes = total_jornadas − len(closed_jornadas)`.
  - `threats[]`: `{uc, name, p_title, gap, avg, cash_est, bid_cap_est, expected_gw_cash, position_gaps}` tomando `cash_est`/`bid_cap_est`/`position_gaps` de `rivals` (`liquidity_estimated`, `bid_cap_estimated`, `position_gaps`). Amenaza = `p_title ≥ 0.01`; si ninguna, los dos rivales más cercanos.
  - `lead` = puntos propios − mejor rival (negativo si vas detrás). `lead_per_gw_needed = max(0, lead) / jornadas_restantes` redondeado a 1 decimal.
  - `series.me` y `series.second` acumulados por jornada cerrada (el "second" = el rival con más puntos hoy).

`config/season_mode.json`:

```json
{"enabled": true, "total_jornadas": 38, "simulations": 10000, "seed": 20261204,
 "shrink_k": 6, "min_jornadas": 4, "protect_at": 0.80, "chase_below": 0.35,
 "knobs": {"xi_reliability": true, "deny_threats": true, "clause_depth": true, "churn_brake": true}}
```

- [ ] **Step 1: Failing tests**

```python
def test_big_lead_protects():          # 949 vs 727, 15 jornadas, 23 restantes, medias 63/48
    sm = compute_season_mode(led, standings, "me")
    assert sm["status"] == "ok" and sm["stance"] == "proteger" and sm["p_title"] >= 0.95
    assert sm["lead"] == 222 and sm["lead_per_gw_needed"] == 9.7 and sm["weights"]["churn_brake"] == 1.0
    assert sm["threats"][0]["name"] == "Francisco"

def test_tight_race_consolidates():   # ventaja 10 con 20 restantes, medias iguales
    assert compute_season_mode(...)["stance"] == "consolidar"

def test_far_behind_chases():         # −150 con 10 restantes
    sm = compute_season_mode(...); assert sm["stance"] == "remontar" and sm["weights"]["xi_reliability"] == 0

def test_thin_is_neutral():            # 3 jornadas
    sm = compute_season_mode(...); assert sm["status"] == "thin" and all(v == 0 for v in sm["weights"].values())

def test_deterministic():
    assert compute_season_mode(*a)["p_title"] == compute_season_mode(*a)["p_title"]

def test_late_joiner_and_null_points():  # un uc con 5 jornadas y una fila points=None
    sm = compute_season_mode(...); assert 0 <= sm["p_title"] <= 1

def test_off_switch(monkeypatch MISTER_SEASON_MODE_OFF=1):
    assert compute_season_mode(...)["status"] == "off"

def test_empty_ledger_unavailable():
    sm = compute_season_mode(empty_ledger, standings, "me"); assert sm["status"] == "unavailable"
```

(23 jornadas restantes: `round(222/23, 1) == 9.7`.)

- [ ] **Step 2:** Ejecutar → falla.
- [ ] **Step 3:** Implementar. Algoritmo de simulación (no lo fijan los tests):

```
for each uc: n, m, s = len(serie válida), media, pstdev
  m' = (n·m + k·m_liga)/(n+k);  s' = s if n>=6 else max(s, s_liga)
for i in range(N): final[uc] = points_hoy[uc] + Σ_{restantes} rng.gauss(m', s')
  ganador = argmax(final); top3 por orden
p_title[uc] = victorias/N
```

En `build_payload`, envolver en try/except → `{"status": "unavailable", "error": str(exc), "weights": {todos 0}}`.
- [ ] **Step 4:** `python scripts/test_season_mode.py` → `OK`; `python scripts/test_performance_audit.py` → `OK`.
- [ ] **Step 5:** Commit `feat: probabilidad de título y enfoque de temporada`.

### Task 5: Panel "Temporada" en Hoy

**Files:**
- Modify: `public/index.html:101-121` (`#campaign-banner`), `public/app.js:856` (`renderCampaign`), `public/app.js` (títulos de `#actions-title` y cabecera de `cycle_plan`), `public/styles.css`
- Modify: `public/sw.js` (subir versión de caché)
- Test: `scripts/test_season_panel.js` (Playwright con `page.route` sirviendo `public/` desde disco, sin servidor)

**Interfaces:**
- Consumes: `data.season_mode` (Task 4).
- Produces: `renderSeason(sm, data)`; `renderCampaign` llama a `renderSeason` cuando `sm && sm.status !== "unavailable" && sm.status !== "off"` y conserva el comportamiento actual de pretemporada en otro caso.

Contenido (boceto del spec §5), textos exactos:
- Cabecera: `Temporada · J{jornadas_jugadas} de {total}` y chip `PROTEGER` / `CONSOLIDAR` / `REMONTAR`.
- Línea 1: `{round(p_title*100)}% título` · `+{lead} pts al 2º ({name})` (si `lead < 0`: `{lead} pts con el 1º`).
- Línea 2: `stance_why`.
- Sparkline SVG inline de `series.me − series.second` (sin librerías; 120×28).
- Línea "Expuestos a cláusula" desde `data.season_mode.clause_exposure` (Task 8; ocultar si vacío).
- `Ingreso real por jornada: ~{expected_gw_cash en M con 1 decimal}` desde `data.league.rules.economy` si `source == "ledger_real"`.
- `status === "thin"`: `Historial corto ({n} jornadas): enfoque neutral`.
- `#actions-title`: proteger → `Movimientos para asegurar`; consolidar → `Movimientos de la jornada`; remontar → `Movimientos para acercarte` (texto actual).

- [ ] **Step 1: Failing test** `scripts/test_season_panel.js`: carga `index.html` con `latest_data.json` sustituido por un fixture con `season_mode` de `proteger` y comprueba: `#campaign-banner` visible, contiene `97% título`, `PROTEGER`, `Movimientos para asegurar`, y un `<svg>` dentro del banner; segunda carga con `status: "thin"` contiene `Historial corto`; tercera sin `season_mode` mantiene el texto de pretemporada/actual y no hay errores de consola.
- [ ] **Step 2:** `node scripts/test_season_panel.js` → falla.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** `node scripts/test_season_panel.js` → `OK`; `node --check public/app.js`.
- [ ] **Step 5:** Commit `feat: panel Temporada en Hoy`.

---

## Fase 2 — El enfoque cambia lo que recomienda el motor

### Task 6: Contexto de enfoque y once fiable

**Files:**
- Modify: `src/competitive_actions.py` (junto a `set_matchday_phase` ~2545; `build_recommended_gw_xi` sort ~1580)
- Modify: `src/data_engine.py` (llamar a `set_season_stance(season_mode)` justo después de calcularlo y **antes** de `build_recommended_gw_xi` / `build_action_plan`; mover el cálculo de Task 4 ahí si hace falta)
- Test: `scripts/test_season_knobs.py`

**Interfaces:**
- Produces (en `competitive_actions.py`):
  - `set_season_stance(season_mode: dict | None) -> None` (guarda `weights`, `stance`, ids/gaps de amenazas, `depth_need_positions: set[str]` vacío)
  - `season_weight(knob: str) -> float`
  - `season_context() -> dict` (lectura para Tasks 7–9)
  - `reliability_reorder(rows: list[dict], *, margin_xpts: float) -> list[dict]`: `rows` son las filas internas del once (`player`, `score`, `play`, `signal`, …). Greedy: mientras queden, cabeza = primera; grupo = filas con el mismo `is_xi_quality_starter`, `signal == "start"` y `xpts ≥ xpts_cabeza − margin`; elige la de mayor `xpts_floor`, luego mayor `play`; marca `player["season_adjust"] = "xi_reliability"` si no era la cabeza.
- En `build_recommended_gw_xi`, tras el sort por posición: si `season_weight("xi_reliability") > 0`, aplicar con `margin_xpts = 0.5 * season_weight("xi_reliability")`.

- [ ] **Step 1: Failing tests**

```python
def test_reliability_prefers_floor_within_margin():
    rows = [r("A", xpts=6.0, floor=2.0), r("B", xpts=5.7, floor=4.5), r("C", xpts=4.0, floor=4.0)]
    out = reliability_reorder(rows, margin_xpts=0.5)
    assert [x["player"]["id"] for x in out] == ["B", "A", "C"]

def test_reliability_never_picks_sit():
    rows = [r("A", 6.0, 2.0), r("B", 5.9, 5.0, signal="sit")]
    assert reliability_reorder(rows, margin_xpts=0.5)[0]["player"]["id"] == "A"

def test_weight_zero_keeps_current_xi():
    set_season_stance({"weights": {"xi_reliability": 0}}); xi_a = build_recommended_gw_xi(squad, ...)
    set_season_stance(None); xi_b = build_recommended_gw_xi(squad, ...)
    assert ids(xi_a) == ids(xi_b)
```

- [ ] **Step 2:** Ejecutar `python scripts/test_season_knobs.py` → falla.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Test → `OK`; `python scripts/test_matchday_engine.py`, `python scripts/test_gw_target_xi.py` → `OK`.
- [ ] **Step 5:** Commit `feat: once fiable cuando proteges la ventaja`.

### Task 7: Negar fichajes a las amenazas

**Files:**
- Modify: `src/competitive_actions.py` (`priority_score_buy` ~2554)
- Test: `scripts/test_season_knobs.py`

**Interfaces:**
- Consumes: `season_context()` de Task 6: `threat_gap_positions: set[str]` (unión de `position_gaps` de las amenazas) y `threat_target_ids: set[str]` (`player_id` de `rival_upgrades` cuya `position` está en `threat_gap_positions`).
- Produces: en `priority_score_buy`, si `season_weight("deny_threats") > 0` y (`item.position ∈ threat_gap_positions` o `player_id ∈ threat_target_ids`): `score += round(20 * w)` y `item["season_adjust"] = "deny_threats"`. No toca el término `rival_demand` existente.

`set_season_stance` necesita `rival_upgrades`: firma `set_season_stance(season_mode, *, rival_upgrades: list[dict] | None = None)`.

- [ ] **Step 1: Failing tests** `test_deny_bonus_applies_to_threat_gap` (mismo item, score con amenaza que tiene `GK` en gaps = score sin contexto + 20), `test_deny_half_in_consolidar` (+10), `test_deny_off_when_chasing` (+0).
- [ ] **Step 2–4:** Ejecutar → falla; implementar; `OK` y `python scripts/test_board_market_promote.py` → `OK`.
- [ ] **Step 5:** Commit `feat: prioriza fichajes que necesita tu perseguidor`.

### Task 8: Exposición a cláusula y profundidad

**Files:**
- Modify: `src/mister_client.py` (~2600: además de `missing_price`, pedir cláusula de toda la plantilla propia con `enrich_players_with_clauses(squad, max_lookups=25)`; copiar `clause`, `clause_known`, `shield`)
- Create: función en `src/season_mode.py`
- Modify: `src/data_engine.py` (añadir resultado a `season_mode["clause_exposure"]`, nota en `squad_notes`, y `depth_need_positions` al contexto antes de `build_action_plan`)
- Modify: `src/competitive_actions.py` (`priority_score_buy`: +`round(25 * w)` si `position ∈ depth_need_positions` e `is_xi_quality_starter(item)`; `season_adjust = "clause_depth"`)
- Test: `scripts/test_season_knobs.py`

**Interfaces:**
- Produces: `clause_exposure(squad: list[dict], threats: list[dict], xi_ids: set[str], clause_rules: dict) -> list[dict]` → `[{player_id, name, position, clause, xpts, threats: [nombres], line_left_without_starter: bool}]` ordenado por `xpts` desc. Un jugador está expuesto si `clause_known`, sin `shield`/`shielded`, `clause_rules.enabled` y `not clause_rules.block`, y `clause ≤ threat.bid_cap_est` de alguna amenaza (amenazas sin plantilla visible cuentan igual). `line_left_without_starter`: está en `xi_ids` y no hay otro jugador de su posición fuera del once con `is_xi_quality_starter`.
- Nota de `squad_notes` (tipo `season_clause`, prioridad `Alta` si algún `line_left_without_starter`): `"{nombre}: {amenaza} puede pagar su cláusula ({M}). Ten un titular de recambio en {línea}."` — nunca menciona blindar.

- [ ] **Step 1: Failing tests** `test_exposed_when_clause_below_threat_cap`, `test_shielded_not_exposed`, `test_hidden_squad_threat_counts` (amenaza con `position_gaps=[]` y `bid_cap_est=70e6`), `test_depth_need_bonus` (+25 en DF si DF en `depth_need_positions`), `test_note_never_mentions_blindar`.
- [ ] **Step 2–4:** Ejecutar → falla; implementar; `OK` y `python scripts/test_clause_eligibility.py` → `OK`.
- [ ] **Step 5:** Commit `feat: aviso de cláusula y fichaje de profundidad`.

### Task 9: Freno a la compraventa

**Files:**
- Modify: `src/competitive_actions.py` (después del re-rank final de la cola, ~7998)
- Modify: `src/flip_mode.py:680` (`build_flip_cycle(..., allow_new: bool = True)`) y su llamada en `src/data_engine.py:4531`
- Test: `scripts/test_season_knobs.py`, `scripts/test_flip_mode.py`

**Interfaces:**
- Produces:
  - `apply_churn_brake(plan: list[dict], *, weight: float, depth_need_positions: set[str], threshold: float = 1_000_000) -> tuple[list[dict], list[dict]]` → (plan filtrado, descartados). Con `weight ≥ 1.0` descarta `action == "buy_now"` con coste (`bid` o `price`) `< threshold` salvo `fills_need`, `fills_coverage_gap`, o `position ∈ depth_need_positions`. Los descartados se añaden con `action: "wait"`, `season_adjust: "churn_brake"`, `why: "Vas primero: no compensa mover jugadores de menos de 1 M que no tapan hueco del once."`
  - `build_flip_cycle(allow_new=False)`: no abre posiciones nuevas (las abiertas siguen su curso); cada candidata va a `flip_skipped` con `why: "modo proteger: sin reventa nueva"`. `data_engine` pasa `allow_new = season_weight("churn_brake") < 1.0`. **Cambio 4-dic:** `data_engine` pasa `allow_new=True`; proteger ya no frena la reventa (solo el plan normal).

- [ ] **Step 1: Failing tests** `test_brake_drops_cheap_non_need` (160k sin need → descartado), `test_brake_keeps_fills_need` (160k con `fills_need` → se queda), `test_brake_off_in_consolidar` (peso 0.5 → nada cambia), y en `test_flip_mode.py` `test_allow_new_false_opens_nothing`.
- [ ] **Step 2–4:** Ejecutar → falla; implementar; `OK` + `python scripts/test_flip_mode.py` + `python scripts/test_package_lines.py` → `OK`.
- [ ] **Step 5:** Commit `feat: freno a la compraventa cuando proteges la ventaja`.

### Task 10: Extremo a extremo y documentación

**Files:**
- Modify: `README.md` (sección "Motor competitivo": modo temporada), `docs/daily-playbook.md` (una sección corta), spec (nota sobre la ruta del ledger)

- [ ] **Step 1:** Ejecutar todos los tests: `for f in scripts/test_*.py; do python "$f" || echo "FAIL $f"; done` → ningún `FAIL`; `node scripts/test_season_panel.js` → `OK`.
- [ ] **Step 2:** Pipeline sin secrets (mock): `MISTER_TOKEN= python src/data_engine.py --league laliga-patio` en un directorio de trabajo temporal o restaurando `public/data` después (`git stash` / `git checkout -- public/data cache`). Esperado: termina con exit 0 y el payload tiene `season_mode.status ∈ {"unavailable","thin"}` y todos los pesos a 0.
- [ ] **Step 3:** Simulación sobre datos reales: script ad hoc que construye standings desde `public/data/leagues/laliga-patio/latest_data.json` (`me` + `rivals`) y un ledger sintético con las medias actuales (68 vs 52) → `stance == "proteger"`. Pegar la salida en el resumen al usuario.
- [ ] **Step 4:** `python src/performance_audit.py --league laliga-patio --markdown` sigue ejecutando (puede seguir en `fail` por `xi_vs_naive`, que no es de este trabajo).
- [ ] **Step 5:** Docs y commit `docs: modo temporada`. Push a `ccr-7435dc72-439xkp`.
