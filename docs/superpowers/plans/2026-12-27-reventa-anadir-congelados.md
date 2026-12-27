# Meter congelados en la reventa: plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Pasar congelados elegidos a la reventa sin apagar el modo.

**Architecture:** Orden `flip_add` (lista de ids) por el camino de `flip_release`: app → Worker → workflow → `flip_book.json` (`pending_adds`) → `build_flip_cycle`, que abre la posición con el VM del ciclo.

**Tech Stack:** Python 3.11, JS sin framework, Cloudflare Worker, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-27-reventa-anadir-congelados-design.md`

## Global Constraints

- Cupo único: `config.FLIP_MAX_OPEN` (5), contando posiciones abiertas y pujas en curso.
- `buy_price` = VM del día, `added_by_hand: true`; no suma beneficio en el diario.
- Lo que no entra sigue congelado y deja motivo en `flip_skipped`.

## Review Focus

- Cupo lleno por pujas en curso: no entra.
- Id que ya no está en plantilla o sin VM: sigue congelado, sin romper el ciclo.
- Jugador sacado antes con «Sacar» (`manual_ids`): al meterlo no se retira del mercado.
- Jugador ya listado al añadirlo: no se retira y puede aceptar su oferta en ese ciclo.
- Orden con el libro inactivo o ids no congelados: no escribe nada.

### Task 1: Libro y motor

**Files:** `src/flip_mode.py`, `src/behavior_log.py`, `scripts/test_flip_mode.py`

**Interfaces — Produces:** `apply_flip_add(league, raw, *, root=None) -> bool`; `plan["flip"]["frozen_players"]` con `player_id, name, position, team, team_id, photo_url, team_logo_url, market_value, starter`; `added_by_hand` en `plan["flip"]["players"]`.

- [x] Tests que fallan: alta y listado; cupo; Review Focus; diario sin beneficio ni `frozen_players`
- [x] Implementar hasta `flip mode ok`; commit

### Task 2: Transporte

**Files:** `workers/refresh-proxy/src/index.js`, `.github/workflows/daily_update.yml`

- [x] Worker valida y devuelve `flip_add` igual que `flip_release`; workflow llama a `apply_flip_add` y entra en el grupo de concurrencia `flip-…`
- [x] Probar el Worker con `fetch` simulado y el script del workflow con un evento de prueba; commit

### Task 3: Interfaz

**Files:** `public/app.js`, `public/styles.css`, `public/index.html`, `public/sw.js` (versiones)

- [x] Lista plegada con casillas, tope de plazas, aviso de titulares y botón «Meter en la reventa (N)»
- [x] Probar en Chromium con datos simulados: tope, confirmación y cuerpo enviado; commit
