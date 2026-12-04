# Modo temporada, historial de clasificación y premios reales

Fecha: 2026-12-04 · Estado: aprobado

## Intención

El advisor recomienda lo mismo vayas 1º o 9º. El objetivo del usuario es
**asegurar el título** (no hay bote final; los premios de jornada solo importan
como caja para fichar). Cuando "más puntos esperados" y "más probabilidad de
ganar la liga" chocan, manda la segunda.

Situación que lo motiva (J15, Liga del patio): 949 pts vs 727 del 2º, ~68 vs
~52 pts/jornada, 24 jornadas por delante. Hoy la herramienta titula el plan
"Reventa" y "Movimientos para acercarte", y en víspera propone pujas de 160k.

## Objetivos

1. **Historial de liga** jornada a jornada para todos los mánagers: puntos,
   puesto, valor de plantilla, premio cobrado y porra.
2. **Premios reales**: el ingreso esperado por jornada sale de lo cobrado de
   verdad, no de una fórmula incompleta.
3. **Probabilidad de título** por simulación y un **enfoque**
   (`proteger` / `consolidar` / `remontar`) con su porqué.
4. **El enfoque cambia lo que recomienda el motor** en cuatro puntos
   (once, fichajes, protección, compraventa), cada uno con interruptor.
5. **Panel "Temporada"** en Hoy.

## No objetivos

- Optimizar cada decisión simulando su efecto en P(título) (opción C,
  descartada: el modelo de xPts aún falla ~2,3 pts de MAE).
- Arreglar el sesgo del xPts o la auditoría `xi_vs_naive` (trabajo aparte).
- Recomendar o ejecutar blindajes o subidas de cláusula: cuestan créditos y el usuario no los usa.
- Rediseñar la pestaña Hoy entera; solo se añade el panel.

## Anti-objetivos (sería un fracaso aunque funcione)

- Que el modo proteger deje un hueco del once sin titular por "no mover".
- Que un enfoque se active con datos pobres sin decirlo (p. ej. 2 jornadas
  de historial) y sesgue el motor.
- Que se rompa el pipeline si el feed no trae tarjetas de fin de jornada.
- Cambiar el comportamiento de Premier / Serie A sin que esas ligas tengan
  historial propio (cada liga calcula su enfoque con sus datos).

## Restricciones y hechos verificados

- **Fuente del historial**: tarjetas `category=gameweek_end` de `POST /ajax/feed`.
  Cada una trae `data.id_gameweek`, `data.gameweek` (nº de jornada) y
  `ranking.ranking.positions[]` con `idUc`, `points`, `rank`, `teamValue`,
  `payment` (ver `cache/probe/feed_admin_cards.json`). Las de
  `gameweek_end_pools` traen `table[]` con `id` y `amount` (porra).
  Hoy `rival_finances.parse_feed_ajax_cards()` ya las recorre pero solo
  acumula `prizes_by_uc`; descarta puntos y puesto.
- **Premios reales**: `prizes_by_uc` del Patio suma ~53 M para el usuario
  (~3,8 M/jornada). `league_rules.resolve_economy()` estima 450k porque solo
  suma `goals` y `best_xi` (y da el mejor once por seguro). El premio por
  puesto no va por puesto de la jornada: en J3 el 1º de jornada cobró 2,25 M y
  el 3º 2,7 M. Se asume reparto por clasificación general inversa más
  goles/mejor once; **no se modela la fórmula**: se usa lo cobrado.
- **Propiedad exclusiva** (`type=comunio`): un jugador solo es de un mánager.
  "Copiar" al perseguidor no existe; el equivalente es **negarle** los
  jugadores que quiere (fichar antes lo que él persigue).
- **Blindajes y subidas de cláusula se pagan con créditos** (`shield_t*`,
  `clause_t*` en `_FG_cfg`). El motor no los ejecuta.
- Jornadas aplazadas: el feed numera por `gameweek`; la J23 jugada en
  diciembre cuenta como una jornada cerrada más. "Jornadas restantes" =
  38 − jornadas distintas cerradas en el historial (o en el calendario de
  Mister si está disponible).
- Persistencia: `public/data/leagues/<slug>/` ya se commitea en el job diario.
- Tests: scripts `scripts/test_*.py` ejecutables con `python`, sin red.

## Enfoques considerados

| | Qué | Coste | Por qué sí / no |
|--|--|--|--|
| A | Solo panel informativo | Bajo | El panel diría "protege" y la cola seguiría proponiendo compraventa de 160k: contradicción visible |
| **B** | **Panel + 4 ajustes del motor con interruptor** | **Medio** | **Elegido por el usuario.** Cambia lo que se recomienda, medible y reversible |
| C | Cada decisión maximiza P(título) por simulación | Alto | Necesita varianza fiable por jugador; hoy no la hay |

Se construye en dos fases: (1) historial + premios + simulación + panel,
(2) los cuatro ajustes.

## Diseño

### 1. Historial de liga — `src/season_ledger.py` (nuevo)

Archivo: `cache/season_ledger/<id_community>.json` (cambio en el plan: el
cliente solo conoce el id de comunidad; los workflows lo commitean como
`cache/rival_finances/`).

```json
{
  "version": 1,
  "community_id": "2500716",
  "updated_at": "…",
  "managers": {"15399168": {"name": "Emilio"}},
  "gameweeks": {
    "4044": {
      "jornada": 3, "closed_at": "2026-09-01T10:45:05",
      "rows": {"15399168": {"points": 65, "rank": 1, "team_value": 80261000,
                             "payment": 2250000, "pool_amount": 1200000}}
    }
  },
  "backfill": {"oldest_jornada": 3, "complete": false}
}
```

- `ingest_feed_cards(ledger, cards)`: idempotente por `id_gameweek`; una
  tarjeta posterior del mismo gameweek sobrescribe (corrige puntos tardíos).
- Gancho: donde `mister_client` ya pagina `/ajax/feed` para finanzas, se
  pasan también las tarjetas a `ingest_feed_cards`. **Backfill**: en la
  primera ejecución se pagina el feed hacia atrás hasta no encontrar más
  tarjetas o llegar a 40 páginas; se anota la jornada más antigua alcanzada.
  Si no se llega a J1, el historial empieza donde empiece y el panel lo dice.
- Fallback sin tarjetas: se guarda una fila sintética por jornada a partir de
  la diferencia de `points` de `/standings` entre ejecuciones (marcada
  `source: "standings_diff"`).

### 2. Premios reales — `league_rules.resolve_economy()`

- Nueva entrada `ledger` opcional. Si hay ≥3 jornadas con `payment` del
  usuario: `expected_gw_cash = media(payment + pool_amount)` de las últimas 5,
  `source: "ledger_real"`, `confidence: "high"`.
- También `expected_gw_cash_by_uc` para cada rival (alimenta la amenaza de
  cláusula: la caja de un rival crece cada jornada).
- Fallback sin historial: fórmula actual **sin** sumar `best_xi` como seguro
  (se pondera por la tasa histórica o, sin ella, se excluye), y se añade el
  premio medio por puesto (`prizes.positions`) como estimación
  `confidence: "low"`.

### 3. Probabilidad de título y enfoque — `src/season_mode.py` (nuevo)

Entrada: ledger + standings actuales + jornadas restantes.

- Por mánager: media y desviación de puntos por jornada. Media encogida hacia
  la media de liga con k=6 jornadas (`(n·m + 6·m_liga)/(n+6)`); desviación
  con suelo en la desviación de liga si n<6.
- Monte Carlo 10.000 temporadas, semilla fija (resultado estable entre
  ejecuciones con los mismos datos), normal por jornada.
- Salida `season_mode` en el payload:

```json
{
  "status": "ok|thin|unavailable",
  "jornadas_jugadas": 15, "jornadas_restantes": 23,
  "p_title": 0.97, "p_top3": 1.0,
  "lead": 222, "lead_per_gw_needed": 9.6,
  "stance": "proteger",
  "stance_why": "222 pts de ventaja con 23 jornadas: Francisco necesitaría +9,6/jornada",
  "threats": [{"uc": "15399113", "name": "Francisco", "p_title": 0.03,
               "gap": -222, "avg": 51.9, "cash_est": -7343984,
               "expected_gw_cash": 3400000}],
  "series": {"jornadas": [1, 2, 3], "me": [60, 118, 183], "second": [55, 110, 159]},
  "knobs": {"xi_reliability": true, "deny_threats": true,
            "clause_exposure": true, "churn_brake": true}
}
```

- Enfoque: `p_title ≥ 0.80` → `proteger`; `0.35–0.80` → `consolidar`;
  `< 0.35` → `remontar`. Con menos de 4 jornadas en el ledger:
  `status: "thin"` y enfoque `consolidar` (neutral: ningún ajuste activo).
- **Amenazas** = rivales con `p_title ≥ 1%`, o los dos más cercanos si
  ninguno llega.
- Config: `config/season_mode.json` (umbrales, k, nº simulaciones,
  interruptor por ajuste y global). `MISTER_SEASON_MODE_OFF=1` lo apaga.

### 4. Ajustes del motor (fase 2)

Patrón: igual que `set_matchday_phase()` en `competitive_actions.py`, un
`set_season_stance(season_mode)` de módulo que los puntos de puntuación leen.
En `consolidar` los ajustes valen la mitad; en `remontar` 1 y 2 no actúan
(v1 no añade "más riesgo"); 3 sigue y 4 no actúa (el freno solo al proteger).

1. **Once fiable** (`_xi_play_score` / `build_recommended_gw_xi`): entre
   candidatos del mismo hueco con xPts a ≤0,5 del mejor, gana mayor
   `xpts_floor` y luego mayor `p_play`. Nunca elige a uno con señal
   `sit/out` por fiabilidad.
2. **Negar a las amenazas** (`priority_score_buy`): +20 si el jugador está en
   `rival_upgrades` / huecos de posición de una amenaza o tiene puja de una
   amenaza; reemplaza al actual `rival_demand` solo para amenazas (el resto
   de rivales mantiene el peso actual).
3. **Exposición a cláusula** (nuevo bloque en `squad_notes` + panel): por cada
   jugador propio clausulable ahora (sin escudo, reglas de cláusula
   permitidas), si `cláusula ≤ bid_cap_estimated` de una amenaza → riesgo,
   ordenado por xPts que perderías en el once. El usuario no usa créditos:
   no se sugiere blindar. La protección es **profundidad**: si un robo dejaría
   la línea sin titular, el motor marca `depth_need` en esa línea y sube la
   prioridad de un fichaje titular para ella (+25 en `priority_score_buy`),
   con el porqué ("cubre a Mbappé, clausulable por Francisco").
4. **Freno a la compraventa**: en `proteger`, no se abren posiciones nuevas
   de flip y se descartan `buy_now` < 1 M que no cubran hueco del once ni
   profundidad marcada por el punto 3 (motivo visible en `flip_skipped` /
   cola). Ventas de banquillo siguen igual.

Cada ajuste deja rastro: el item afectado lleva `season_adjust: "<knob>"` y
el snapshot de `history/` guarda `stance` y knobs activos para que la
auditoría pueda comparar jornadas con y sin ellos más adelante.

### 5. Panel "Temporada" en Hoy

Reutiliza el hueco de `#campaign-banner` (hoy solo pretemporada) cuando
`season_mode.status != "unavailable"`:

```
┌ TEMPORADA · J15 de 38 ─────────────── PROTEGER ┐
│ 97% título      +222 pts al 2º (Francisco)       │
│ Necesita +9,6 pts/jornada para alcanzarte        │
│ ▁▂▃▄▅▆▇  ventaja por jornada (sparkline SVG)     │
│ Expuestos a cláusula: Mbappé (Francisco puede)   │
│ Ingreso real por jornada: ~3,8 M                 │
└──────────────────────────────────────────────────┘
```

Si `status = thin`: "Historial corto (N jornadas): enfoque neutral".
Los títulos "Movimientos para acercarte" / "Reventa" cambian según enfoque
(`proteger` → "Movimientos para asegurar").

## Pruebas

- `scripts/test_season_ledger.py`: ingesta de tarjetas de ejemplo
  (fixture desde `cache/probe/feed_admin_cards.json`), idempotencia,
  sobrescritura, jornadas aplazadas.
- `scripts/test_season_mode.py`: casos de ventaja amplia / ajustada / detrás,
  semilla estable, `thin`.
- `scripts/test_economy_ledger.py`: premios reales vs fallback.
- Por ajuste: un test que muestre la recomendación con y sin el interruptor.
- Ejecutar el pipeline en modo mock y comprobar que el payload valida.

## Decidido por el usuario

- Enfoque B, en dos fases.
- Cuando chocan, manda asegurar el título. No hay bote final.
- No usa créditos: la protección frente a cláusulas es profundidad, no blindaje.

## Decisiones mías (corregibles)

- Umbrales 0,80 / 0,35, k=6, 10.000 simulaciones, normal por jornada.
- Un enfoque con datos pobres es neutral, no proteger.
- `remontar` v1 no añade riesgo extra al once (no hay métrica de techo fiable).
- Freno de compraventa en 1 M.

## Abierto para el constructor

- Nombres internos, estructura de funciones y estilos del panel.
- Límite exacto de páginas del backfill si Mister pagina distinto.
