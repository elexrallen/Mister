/**
 * Mister Fantasy Advisor — frontend (ES6+)
 * Carga public/data/latest_data.json, renderiza KPIs / recomendaciones / tabs
 * y registra la PWA (service worker + prompt de instalación).
 */

(() => {
  "use strict";

  /** @type {any} */
  let DATA = null;
  /** @type {BeforeInstallPromptEvent | null} */
  let deferredPrompt = null;

  const POS_ORDER = { GK: 0, DF: 1, MF: 2, FW: 3 };
  const POS_META = {
    GK: { short: "POR", label: "Portería", cls: "pos-gk" },
    DF: { short: "DEF", label: "Defensa", cls: "pos-df" },
    MF: { short: "MED", label: "Medio", cls: "pos-mf" },
    FW: { short: "DEL", label: "Delantera", cls: "pos-fw" },
  };
  const PRIO_ORDER = { Alta: 0, Media: 1, Baja: 2 };

  function isFixedMarket(data) {
    const d = data || DATA;
    if (!d) return false;
    const mode =
      (d.league && d.league.market_mode) ||
      (d.sources && d.sources.market_mode) ||
      (d.daily_package && d.daily_package.market_mode) ||
      "auction";
    return String(mode).toLowerCase() === "fixed";
  }

  /** Hoy enseña tu once; el ideal de la liga es una comparación a demanda. */
  let MATCHDAY_MODE = "mine";

  /** Estado de ordenación por listado */
  const SORT = {
    market: { key: "priority", dir: "asc" },
    squad: { key: "position", dir: "asc" },
    upgrades: { key: "score", dir: "desc" },
    free: { key: "roi", dir: "desc" },
    rivals: { key: "rank", dir: "asc" },
    clauses: { key: "rank", dir: "asc" },
  };

  const SORT_OPTIONS = {
    market: [
      { key: "priority", label: "Prioridad" },
      { key: "xpts", label: "Puntos esperados" },
      { key: "price", label: "Precio" },
      { key: "bid", label: "Puja rec." },
      { key: "mister", label: "Media Mister" },
      { key: "fotmob", label: "FotMob" },
      { key: "delta", label: "Tendencia" },
      { key: "name", label: "Nombre" },
      { key: "position", label: "Posición" },
      { key: "category", label: "Categoría" },
    ],
    squad: [
      { key: "position", label: "Posición" },
      { key: "xpts", label: "Puntos esperados" },
      { key: "form", label: "Media" },
      { key: "price", label: "Valor" },
      { key: "delta", label: "Tendencia" },
      { key: "lineup", label: "Alineación" },
      { key: "name", label: "Nombre" },
    ],
    upgrades: [
      { key: "score", label: "Mejor upgrade" },
      { key: "clause", label: "Cláusula" },
      { key: "value", label: "Valor" },
      { key: "mister", label: "Media Mister" },
      { key: "name", label: "Nombre" },
      { key: "position", label: "Posición" },
      { key: "owner", label: "Dueño" },
      { key: "action", label: "Acción" },
    ],
    free: [
      { key: "roi", label: "ROI / M€" },
      { key: "ppg", label: "PPG" },
      { key: "price", label: "Precio" },
      { key: "reliability", label: "Fiabilidad" },
      { key: "name", label: "Nombre" },
      { key: "position", label: "Posición" },
    ],
    clauses: [
      { key: "rank", label: "Más robado" },
      { key: "name", label: "Nombre" },
      { key: "position", label: "Posición" },
      { key: "owner", label: "Dueño" },
      { key: "clause", label: "Cláusula" },
      { key: "value", label: "Valor" },
    ],
    rivals: [
      { key: "rank", label: "Clasificación" },
      { key: "points", label: "Puntos" },
      { key: "liquidity", label: "Caja est." },
      { key: "bid_cap", label: "Puja máx est." },
      { key: "team", label: "Equipo" },
      { key: "manager", label: "Manager" },
      { key: "activity", label: "Actividad" },
    ],
  };

  const SORT_GETTERS = {
    market: {
      name: (p) => String(p.name || "").toLowerCase(),
      position: (p) => POS_ORDER[p.position] ?? 9,
      price: (p) => Number(p.price) || 0,
      delta: (p) => {
        const now = lastPriceDelta(p);
        if (now != null) return now;
        return p.trend === "up" ? 1 : p.trend === "down" ? -1 : 0;
      },
      fotmob: (p) => {
        const fm = p.fotmob_stats || {};
        const v = fm.rating_promedio ?? (p.external || {}).recent_rating;
        return v != null ? Number(v) : -1;
      },
      bid: (p) => Number(p.puja_recomendada) || 0,
      priority: (p) => PRIO_ORDER[p.priority] ?? 9,
      mister: (p) => {
        const v = p.ff_mister_avg ?? (p.external || {}).ff_mister_avg;
        return v != null ? Number(v) : -1;
      },
      category: (p) => String(p.category_label || p.category || "").toLowerCase(),
      xpts: (p) => (p.xpts != null ? Number(p.xpts) : -1),
    },
    squad: {
      name: (p) => String(p.name || "").toLowerCase(),
      position: (p) => POS_ORDER[p.position] ?? 9,
      price: (p) => Number(p.price) || 0,
      delta: (p) => {
        const now = lastPriceDelta(p);
        if (now != null) return now;
        return p.trend === "up" ? 1 : p.trend === "down" ? -1 : 0;
      },
      form: (p) => {
        const mister = p.form != null ? Number(p.form) : p.mister_avg != null ? Number(p.mister_avg) : null;
        if (mister != null && mister > 0) return mister;
        const ff = p.ff_mister_avg ?? (p.external || {}).ff_mister_avg;
        return ff != null ? Number(ff) : -1;
      },
      lineup: (p) => (p.lineup_prob != null ? Number(p.lineup_prob) : -1),
      xpts: (p) => (p.xpts != null ? Number(p.xpts) : -1),
    },
    upgrades: {
      name: (p) => String(p.name || "").toLowerCase(),
      position: (p) => POS_ORDER[p.position] ?? 9,
      owner: (p) => String(p.owner_team || "").toLowerCase(),
      value: (p) => Number(p.market_value) || 0,
      mister: (p) => {
        const v = p.ff_mister_avg ?? p.mister_avg;
        return v != null ? Number(v) : -1;
      },
      clause: (p) => (p.clause_known && p.clause != null ? Number(p.clause) : Number.POSITIVE_INFINITY),
      action: (p) => (p.action === "clause_bid" ? 0 : 1),
      score: (p) => Number(p.upgrade_score ?? p.priority_score) || 0,
    },
    free: {
      name: (p) => String(p.name || "").toLowerCase(),
      position: (p) => POS_ORDER[p.position] ?? 9,
      price: (p) => Number(p.price) || 0,
      ppg: (p) => (p.avg_ppg != null ? Number(p.avg_ppg) : -1),
      reliability: (p) => (p.reliability != null ? Number(p.reliability) : -1),
      roi: (p) => (p.roi_ppg_per_million != null ? Number(p.roi_ppg_per_million) : -1),
    },
    clauses: {
      rank: (p) => Number(p.clause_rank) || 9999,
      name: (p) => String(p.name || "").toLowerCase(),
      position: (p) => POS_ORDER[p.position] ?? 9,
      owner: (p) => String(p.owner_name || p.owner_kind || "").toLowerCase(),
      clause: (p) => (p.clause_known && p.clause != null ? Number(p.clause) : Number.POSITIVE_INFINITY),
      value: (p) => Number(p.market_value || p.price) || 0,
    },
    rivals: {
      rank: (p) => Number(p.rank) || 99,
      team: (p) => String(p.team_name || "").toLowerCase(),
      manager: (p) => String(p.manager || "").toLowerCase(),
      points: (p) => Number(p.points) || 0,
      liquidity: (p) =>
        p.liquidity_estimated != null ? Number(p.liquidity_estimated) : Number.NEGATIVE_INFINITY,
      bid_cap: (p) =>
        p.bid_cap_estimated != null ? Number(p.bid_cap_estimated) : Number.NEGATIVE_INFINITY,
      activity: (p) => String(p.activity || "").toLowerCase(),
    },
  };

  function sortRows(listId, rows) {
    const state = SORT[listId] || { key: "name", dir: "asc" };
    const getter = (SORT_GETTERS[listId] || {})[state.key];
    if (!getter || !rows.length) return rows;
    const dir = state.dir === "desc" ? -1 : 1;
    return [...rows].sort((a, b) => {
      const va = getter(a);
      const vb = getter(b);
      if (va == null && vb == null) return 0;
      if (va == null) return 1;
      if (vb == null) return -1;
      if (typeof va === "string" || typeof vb === "string") {
        return String(va).localeCompare(String(vb), "es", { sensitivity: "base" }) * dir;
      }
      if (va === vb) {
        const na = String(a.name || a.team_name || "");
        const nb = String(b.name || b.team_name || "");
        return na.localeCompare(nb, "es", { sensitivity: "base" });
      }
      return va < vb ? -1 * dir : 1 * dir;
    });
  }

  function setSort(listId, key, { toggleDir = false, dir } = {}) {
    if (!SORT[listId]) return;
    if (key && SORT[listId].key === key && toggleDir) {
      SORT[listId].dir = SORT[listId].dir === "asc" ? "desc" : "asc";
    } else if (key) {
      const prev = SORT[listId].key;
      SORT[listId].key = key;
      if (dir) {
        SORT[listId].dir = dir;
      } else if (prev !== key) {
        const textKeys = new Set(["name", "team", "manager", "owner", "category", "activity", "position", "priority", "action", "rank"]);
        SORT[listId].dir = textKeys.has(key) ? "asc" : "desc";
      }
    } else if (toggleDir) {
      SORT[listId].dir = SORT[listId].dir === "asc" ? "desc" : "asc";
    }
    syncSortUI(listId);
    if (!DATA) return;
    if (listId === "market") renderMarket();
    else if (listId === "squad") renderSquad();
    else renderRadar();
  }

  function syncSortUI(listId) {
    const state = SORT[listId];
    if (!state) return;
    document.querySelectorAll(`.list-sort[data-list="${listId}"]`).forEach((bar) => {
      const sel = bar.querySelector(".sort-select");
      const btn = bar.querySelector(".sort-dir");
      if (sel) sel.value = state.key;
      if (btn) {
        btn.textContent = state.dir === "asc" ? "↑ Asc" : "↓ Desc";
        btn.setAttribute("aria-label", state.dir === "asc" ? "Orden ascendente" : "Orden descendente");
      }
    });
    document.querySelectorAll(`.th-sort[data-list="${listId}"]`).forEach((btn) => {
      const active = btn.getAttribute("data-key") === state.key;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-sort", active ? (state.dir === "asc" ? "ascending" : "descending") : "none");
      const mark = btn.querySelector(".sort-mark");
      if (mark) mark.textContent = active ? (state.dir === "asc" ? " ↑" : " ↓") : "";
    });
  }

  function buildSortBars() {
    document.querySelectorAll(".list-sort[data-list]").forEach((bar) => {
      const listId = bar.getAttribute("data-list");
      const opts = SORT_OPTIONS[listId] || [];
      const state = SORT[listId] || { key: opts[0]?.key, dir: "asc" };
      bar.innerHTML = `
        <label class="sort-label" for="sort-${listId}">Ordenar</label>
        <select id="sort-${listId}" class="sort-select" data-list="${listId}">
          ${opts
            .map(
              (o) =>
                `<option value="${escapeHtml(o.key)}" ${o.key === state.key ? "selected" : ""}>${escapeHtml(
                  o.label
                )}</option>`
            )
            .join("")}
        </select>
        <button type="button" class="sort-dir" data-list="${listId}">${
          state.dir === "asc" ? "↑ Asc" : "↓ Desc"
        }</button>`;
    });
    document.querySelectorAll(".th-sort").forEach((btn) => {
      if (btn.querySelector(".sort-mark")) return;
      const mark = document.createElement("span");
      mark.className = "sort-mark";
      mark.setAttribute("aria-hidden", "true");
      btn.appendChild(mark);
    });
    Object.keys(SORT).forEach(syncSortUI);
  }

  function initSortControls() {
    buildSortBars();
    document.addEventListener("change", (e) => {
      const t = e.target;
      if (!(t instanceof HTMLSelectElement) || !t.classList.contains("sort-select")) return;
      setSort(t.getAttribute("data-list"), t.value);
    });
    document.addEventListener("click", (e) => {
      const t = e.target;
      if (!(t instanceof Element)) return;
      const dirBtn = t.closest(".sort-dir");
      if (dirBtn) {
        setSort(dirBtn.getAttribute("data-list"), null, { toggleDir: true });
        return;
      }
      const thBtn = t.closest(".th-sort");
      if (thBtn) {
        setSort(thBtn.getAttribute("data-list"), thBtn.getAttribute("data-key"), { toggleDir: true });
      }
    });
  }

  const formatMoney = (n) => {
    if (n == null || Number.isNaN(Number(n))) return "—";
    const v = Number(n);
    if (Math.abs(v) >= 1_000_000) {
      return `${(v / 1_000_000).toFixed(v % 1_000_000 === 0 ? 0 : 1)} M€`;
    }
    return new Intl.NumberFormat("es-ES", {
      style: "currency",
      currency: "EUR",
      maximumFractionDigits: 0,
    }).format(v);
  };

  const vmPrice = (p) => {
    const mv = p && p.market_value != null ? Number(p.market_value) : 0;
    if (mv > 0) return mv;
    return p && p.price != null ? Number(p.price) : 0;
  };

  const pct = (n) => {
    if (n == null) return "—";
    const v = Number(n) * 100;
    const sign = v > 0 ? "+" : "";
    return `${sign}${v.toFixed(1)}%`;
  };

  /** Último cambio de VM (flecha Mister / ciclo), no el neto a 5 días. */
  const lastPriceDelta = (p) => {
    if (!p) return null;
    for (const key of ["price_delta_1d", "delta_cycle", "delta_1d"]) {
      if (p[key] == null || p[key] === "") continue;
      const n = Number(p[key]);
      if (Number.isNaN(n)) continue;
      if (key === "delta_cycle" && Math.abs(n) < 1e-6) continue;
      return n;
    }
    return null;
  };

  const trendDeltaClass = (p) => {
    const now = lastPriceDelta(p);
    if (now != null) return now >= 0 ? "delta-up" : "delta-down";
    if (p && p.trend === "up") return "delta-up";
    if (p && p.trend === "down") return "delta-down";
    const d5 = p && p.delta_5d != null ? Number(p.delta_5d) : null;
    if (d5 != null) return d5 >= 0 ? "delta-up" : "delta-down";
    return "";
  };

  const trendDeltaLabel = (p) => {
    const now = lastPriceDelta(p);
    const d5 = p && p.delta_5d != null ? Number(p.delta_5d) : null;
    if (now != null) {
      if (d5 != null && Math.abs(d5 - now) >= 0.03) {
        return `${pct(now)} · 5d ${pct(d5)}`;
      }
      return pct(now);
    }
    if (p && p.trend === "down") return "↓";
    if (p && p.trend === "up") return "↑";
    if (d5 != null) return pct(d5);
    return "—";
  };

  const fmtDate = (iso) => {
    try {
      return new Intl.DateTimeFormat("es-ES", {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: "Europe/Madrid",
      }).format(new Date(iso));
    } catch {
      return iso || "—";
    }
  };

  const priorityBadge = (p) => {
    const cls =
      p === "Alta" ? "badge-alta" : p === "Media" ? "badge-media" : "badge-baja";
    return `<span class="badge ${cls}">${p || "—"}</span>`;
  };

  const posChip = (pos) => {
    const key = String(pos || "").toUpperCase();
    const meta = POS_META[key];
    if (!meta) {
      return `<span class="pos-chip">${escapeHtml(pos || "—")}</span>`;
    }
    return `<span class="pos-chip ${meta.cls}" title="${escapeHtml(meta.label)}">${meta.short}</span>`;
  };

  const externalStatusBadge = (p) => {
    const ext = p.external || {};
    const avail = ext.availability || (p.injury ? "injured" : "unknown");
    const lineupExt =
      ext.lineup_prob_ext != null
        ? Number(ext.lineup_prob_ext)
        : p.lineup_prob != null
          ? Number(p.lineup_prob) * 100
          : null;
    const mins = Number((p.fotmob_stats || {}).minutos_ultimos_5);
    const hasMins = Number.isFinite(mins) && mins >= 0 && (p.fotmob_stats || {}).minutos_ultimos_5 != null;
    const lpSrc = String(ext.lineup_prob_source || p.lineup_prob_source || "");
    const lineupSrcLabel =
      lpSrc === "predicted11"
        ? "Predicted11"
        : lpSrc === "futbolfantasy_matchday"
          ? "Fútbol Fantasy (previa)"
          : lpSrc
            ? lpSrc
            : "";
    const fplBits = [];
    if (ext.fpl_chance != null && Number(ext.fpl_chance) < 100) {
      fplBits.push(`FPL ${Number(ext.fpl_chance)}%${ext.fpl_news ? ` (${ext.fpl_news})` : ""}`);
    }
    if (ext.fpl_start_share != null) {
      fplBits.push(`titular ${Math.round(Number(ext.fpl_start_share) * 100)}% de las jornadas (FPL)`);
    }
    if (ext.gw_prob_inferred) fplBits.push("% estimado: no sale en el once de Predicted11");
    const lineupTitleText = [lineupSrcLabel, ...fplBits].filter(Boolean).join(" · ");
    const lineupTitle = lineupTitleText
      ? ` title="${escapeHtml(lineupTitleText)}"`
      : "";
    let badge = `<span class="badge badge-baja">—</span>`;
    if (avail === "injured") {
      badge = `<span class="badge badge-baja-ext">Lesionado</span>`;
    } else if (avail === "suspended") {
      badge = `<span class="badge badge-baja-ext">Sancionado</span>`;
    } else if (avail === "doubt") {
      badge = `<span class="badge badge-duda">Duda</span>`;
    } else if (lineupExt != null && lineupExt >= 70) {
      badge = `<span class="badge badge-titular"${lineupTitle}>Titular ${Math.round(lineupExt)}%</span>`;
    } else if (lineupExt != null && lineupExt < 40) {
      badge = `<span class="badge badge-baja-ext"${lineupTitle}>Titular ${Math.round(lineupExt)}%</span>`;
    } else if (lineupExt != null) {
      badge = `<span class="badge badge-duda"${lineupTitle}>Titular ${Math.round(lineupExt)}%</span>`;
    } else if (avail === "available") {
      badge = `<span class="badge badge-mint">OK</span>`;
    }
    const extras = [];
    if (p.in_lineup) {
      extras.push(`<span class="badge badge-once">Once</span>`);
    }
    const lowMins = hasMins && mins < 90;
    const lowPct = lineupExt != null && lineupExt < 40 && !(hasMins && mins >= 180);
    if (lowMins || lowPct) {
      extras.push(`<span class="badge badge-baja-ext">Pocos min</span>`);
    }
    const link = ext.profile_url
      ? ` <a class="ext-link" href="${escapeHtml(ext.profile_url)}" target="_blank" rel="noopener noreferrer" title="Abrir ficha">Fuente</a>`
      : "";
    return `${badge}${extras.join(" ")}${link}`;
  };

  function clauseRankProtects(p) {
    const rank = Number(p && p.clause_rank);
    if (!Number.isFinite(rank) || rank < 1 || rank > 100) return false;
    const mult = p.clause_multiplier;
    if (mult != null && Number(mult) >= 4) return false;
    return true;
  }

  function clauseRankBadge(p) {
    if (!clauseRankProtects(p)) return "";
    return `<span class="badge badge-duda">Top ${Number(p.clause_rank)}</span>`;
  }

  function clausesOwnerLabel(p) {
    if (p.owner_kind === "mine") return p.owner_name ? `Tuyo · ${p.owner_name}` : "Tuyo";
    if (p.owner_kind === "free") return "Libre";
    return p.owner_name || "Rival";
  }

  function clausesOwnerBadge(p) {
    if (p.owner_kind === "mine") return `<span class="badge badge-alta">Tuyo</span>`;
    if (p.owner_kind === "free") return `<span class="badge badge-mint">Libre</span>`;
    return `<span class="badge badge-duda">Rival</span>`;
  }

  const fotmobCell = (p) => {
    const fm = p.fotmob_stats || {};
    let rating = fm.rating_promedio;
    if (rating == null && p.external && p.external.recent_rating != null) {
      rating = p.external.recent_rating;
    }
    if (rating == null) return "—";
    const mins = Number(fm.minutos_ultimos_5 || 0);
    const goals = Number(fm.goles_ultimos_5 || 0);
    const extra =
      mins > 0 || goals > 0
        ? `<div class="text-[10px] text-slate-500 leading-tight">${mins}' · ${goals}G</div>`
        : "";
    return `<div class="leading-tight"><span>${Number(rating).toFixed(1)}</span>${extra}</div>`;
  };

  /** Forma Mister; en pretemporada (0) cae a media FF. Incluye PJ si hay muestra. */
  const formCell = (p) => {
    const mister = p.form != null ? Number(p.form) : p.mister_avg != null ? Number(p.mister_avg) : null;
    const ff = p.ff_mister_avg ?? (p.external || {}).ff_mister_avg;
    const apps = p.ff_apps ?? (p.external || {}).ff_apps;
    const appsBit =
      apps != null && !Number.isNaN(Number(apps))
        ? ` <span class="text-[10px] text-slate-500">· ${Number(apps)} PJ</span>`
        : "";
    if (mister != null && !Number.isNaN(mister) && mister > 0) {
      return `<span>${Number(mister).toFixed(1)}${appsBit}</span>`;
    }
    if (ff != null && !Number.isNaN(Number(ff))) {
      return `<span title="Media FF (ponderada por partidos)">${Number(ff).toFixed(1)} <span class="text-[10px] text-slate-500">FF</span>${appsBit}</span>`;
    }
    return "—";
  };

  const formPlain = (p) => {
    const mister = p.form != null ? Number(p.form) : p.mister_avg != null ? Number(p.mister_avg) : null;
    const ff = p.ff_mister_avg ?? (p.external || {}).ff_mister_avg;
    if (mister != null && !Number.isNaN(mister) && mister > 0) return Number(mister).toFixed(1);
    if (ff != null && !Number.isNaN(Number(ff))) return Number(ff).toFixed(1);
    return "—";
  };

  const fotmobPlain = (p) => {
    const fm = p.fotmob_stats || {};
    const rating = fm.rating_promedio ?? (p.external && p.external.recent_rating);
    return rating == null ? "—" : Number(rating).toFixed(1);
  };

  const ffAvgAppsBadge = (p) => {
    const ext = p.external || {};
    const source = p.ff_display_source;
    const thin =
      p.current_sample_thin ||
      (p.ff_apps != null && Number(p.ff_apps) > 0 && Number(p.ff_apps) < 5);
    const priorAvg = p.ff_prior_avg ?? ext.ff_prior_avg ?? p.ff_display_avg;
    const priorApps = p.ff_prior_apps ?? ext.ff_prior_apps ?? p.ff_display_apps;
    const priorOk =
      source === "prior" ||
      p.prior_backed ||
      (thin && priorAvg != null && (priorApps == null || Number(priorApps) >= 5));
    if (p.ff_no_history || source === "none") {
      return `<span class="badge badge-baja-ext" title="Sin historial FF en esta liga — solo titularidad">Sin historial FF</span>`;
    }
    if (priorOk && priorAvg != null) {
      const appsTxt = priorApps != null ? ` · ${Number(priorApps)} PJ` : "";
      const cur = p.ff_apps ?? ext.ff_apps;
      const curTxt = cur != null ? `${Number(cur)} PJ esta temporada (aún no comparable). ` : "";
      return `<span class="badge badge-duda" title="${curTxt}Referencia: temporada pasada">Prev ${Number(priorAvg).toFixed(1)}${appsTxt}</span>`;
    }
    if (thin || p.sample_thin) {
      return `<span class="badge badge-baja-ext" title="Pocos partidos FF esta temporada">Muestra corta</span>`;
    }
    const ff = p.ff_display_avg ?? p.ff_mister_avg ?? ext.ff_mister_avg;
    if (ff == null) return "";
    const apps = p.ff_display_apps ?? p.ff_apps ?? ext.ff_apps;
    const appsTxt = apps != null ? ` · ${Number(apps)} PJ` : "";
    return `<span class="badge badge-duda" title="Media FF esta temporada">FF ${Number(ff).toFixed(1)}${appsTxt}</span>`;
  };

  const signalChips = (p) => {
    const ext = p.external || {};
    const chips = [];
    if (ext.is_chollo_ext) chips.push(`<span class="badge badge-mint">Chollo</span>`);
    if (ext.is_recommendation_ext) chips.push(`<span class="badge badge-titular">Reco</span>`);
    if ((p.is_top_ff || ext.is_top_ff) && !p.sample_thin) {
      chips.push(`<span class="badge badge-mint">TOP Mister</span>`);
    }
    if (p.listed_by_rival) {
      const who = p.listed_by_name ? ` · ${p.listed_by_name}` : "";
      chips.push(
        `<span class="badge badge-titular" title="Rival lo pone a la venta en el mercado (puja, no cláusula)">En venta${escapeHtml(who)}</span>`
      );
    }
    if (p.appreciation_play || (p.categories || []).includes("especulacion_trading")) {
      if (p.appreciation_play || p.trend === "up" || (p.delta_5d != null && Number(p.delta_5d) >= 0.04)) {
        chips.push(
          `<span class="badge badge-mint" title="Revalorización de mercado">↑ VM</span>`
        );
      }
    }
    if (p.target_tier === "aspirational" || p.budget_fit === "blocked") {
      chips.push(`<span class="badge badge-baja">Fuera de caja</span>`);
    } else if (p.target_tier === "stretch") {
      chips.push(`<span class="badge badge-duda">Al límite</span>`);
    }
    if (ext.points_streak === "up") chips.push(`<span class="badge badge-mint">Racha ↑</span>`);
    if (ext.points_streak === "down") chips.push(`<span class="badge badge-baja-ext">Racha ↓</span>`);
    if (p.fills_structural && p.structural_label) {
      chips.push(`<span class="badge badge-mint">${escapeHtml(p.structural_label)}</span>`);
    } else if (p.fills_need) {
      chips.push(`<span class="badge badge-duda">Carencia</span>`);
    }
    const cov = coverageChips(p);
    if (cov) chips.push(cov);
    if (p.affordable === false) chips.push(`<span class="badge badge-baja">Sin saldo</span>`);
    return chips.length ? chips.join(" ") : `<span class="text-slate-600 text-xs">—</span>`;
  };

  const ffAvgLine = (p) => {
    if (p.ff_no_history || p.ff_display_source === "none") {
      return `<span class="badge badge-baja-ext" title="Sin historial FF en esta liga">Sin historial FF</span>`;
    }
    if (p.ff_display_source === "prior" || p.prior_backed) {
      const avg = p.ff_display_avg ?? p.ff_prior_avg ?? (p.external && p.external.ff_prior_avg);
      if (avg == null) return "";
      const apps = p.ff_display_apps ?? p.ff_prior_apps ?? (p.external && p.external.ff_prior_apps);
      const appsTxt = apps != null ? ` · ${Number(apps)} PJ` : "";
      return `<span class="badge badge-duda" title="Referencia temporada pasada">Prev ${Number(avg).toFixed(1)}${appsTxt}</span>`;
    }
    if (p.ff_display_source === "thin" || p.current_sample_thin || p.sample_thin) {
      return `<span class="badge badge-baja-ext" title="Pocos partidos FF esta temporada">Muestra corta</span>`;
    }
    const avg = p.ff_display_avg ?? p.ff_mister_avg ?? (p.external && p.external.ff_mister_avg);
    if (avg == null) return "";
    return `<span class="badge badge-duda">FF ${Number(avg).toFixed(1)}</span>`;
  };

  const riskBadge = (risk) => {
    const cls =
      risk === "high" ? "badge-baja-ext" : risk === "medium" ? "badge-duda" : "badge-mint";
    const label = risk === "high" ? "Riesgo alto" : risk === "medium" ? "Riesgo medio" : "Riesgo bajo";
    return `<span class="badge ${cls}">${label}</span>`;
  };

  function selectTab(id) {
    const view = ["today", "market", "squad", "radar"].includes(id) ? id : "today";
    document.body.dataset.view = view;
    document.querySelectorAll(".tab, .mobile-nav-btn, .tactical-desktop-nav [data-tab]").forEach((t) => {
      const match = t.getAttribute("data-tab") === view;
      t.classList.toggle("active", match);
      if (t.classList.contains("tab")) {
        t.setAttribute("aria-selected", match ? "true" : "false");
      }
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      const match = panel.id === `tab-${view}`;
      panel.classList.toggle("active", match);
      panel.hidden = !match;
    });
    if (window.matchMedia("(max-width: 767px)").matches) {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
    if (typeof DATA !== "undefined" && DATA) renderMatchday(DATA);
  }

  function focusPlayer(playerId, tab, { openSource = true } = {}) {
    if (!playerId) return;
    // Click en jugador → abrir ficha FF / fuente; si no hay URL, resaltar en la app
    if (openSource && openPlayerSource(playerId)) return;
    selectTab(tab || "market");
    const sel = `.tactical-card[data-player-id="${CSS.escape(String(playerId))}"], .player-card[data-player-id="${CSS.escape(String(playerId))}"], tr[data-player-id="${CSS.escape(String(playerId))}"]`;
    const row = document.querySelector(sel);
    if (row) {
      row.classList.add("row-highlight");
      row.scrollIntoView({ behavior: "smooth", block: "center" });
      setTimeout(() => row.classList.remove("row-highlight"), 2500);
      return;
    }
    const q = document.getElementById("filter-q");
    const item =
      (DATA.action_plan || []).find((a) => String(a.player_id) === String(playerId)) ||
      (DATA.market_opportunities || []).find((p) => String(p.id) === String(playerId)) ||
      (DATA.rival_upgrades || []).find((p) => String(p.player_id) === String(playerId));
    if (item && q) {
      q.value = item.name || "";
      applyFilters();
      const retry = document.querySelector(sel);
      if (retry) {
        retry.classList.add("row-highlight");
        retry.scrollIntoView({ behavior: "smooth", block: "center" });
        setTimeout(() => retry.classList.remove("row-highlight"), 2500);
      }
    }
  }

  /** Busca el registro del jugador en los listados del payload. */
  function findPlayerRecord(playerId) {
    if (playerId == null || !DATA) return null;
    const id = String(playerId);
    const pools = [
      DATA.market_opportunities,
      DATA.free_agents_top,
      DATA.clauses_ranking,
      (DATA.me && DATA.me.squad) || [],
      DATA.rival_upgrades,
      DATA.action_plan,
      (DATA.gw_target_xi && DATA.gw_target_xi.xi) || [],
      (DATA.recommended_xi && DATA.recommended_xi.xi) || [],
      (DATA.target_board && DATA.target_board.perfect_squad) || [],
      (DATA.target_board && DATA.target_board.destination_15) || [],
      (DATA.target_board && DATA.target_board.watch_frees) || [],
    ];
    for (const list of pools) {
      if (!list || !list.length) continue;
      const hit = list.find(
        (p) => String(p.id || p.player_id || "") === id
      );
      if (hit) return hit;
    }
    // Rivales: el JSON público ya no trae plantilla completa
    for (const r of DATA.rivals || []) {
      const hit = (r.key_players || r.squad || []).find((p) => String(p.id || "") === id);
      if (hit) return hit;
    }
    return null;
  }

  /**
   * URL de ficha externa: FF jugadores > JP jugador > profile_url > Mister.
   */
  function playerSourceUrl(p) {
    if (!p) return null;
    const candidates = [];
    const ext = p.external || {};
    if (ext.profile_url) candidates.push(String(ext.profile_url));
    if (p.profile_url) candidates.push(String(p.profile_url));
    if (ext.ff_profile_url) candidates.push(String(ext.ff_profile_url));

    const score = (u) => {
      const s = String(u || "");
      if (!s) return -1;
      if (s.includes("futbolfantasy.com/jugadores/")) return 50;
      if (s.includes("jornadaperfecta.com/jugador/")) return 40;
      if (s.includes("/partido/")) return 5;
      if (s.startsWith("http")) return 20;
      return 10;
    };

    let best = null;
    let bestScore = -1;
    for (const u of candidates) {
      const sc = score(u);
      if (sc > bestScore) {
        bestScore = sc;
        best = u;
      }
    }
    if (best && bestScore >= 20) return best;

    // Fallback Mister
    const mid = p.id || p.player_id;
    if (mid) {
      const slug = String(p.name || "")
        .toLowerCase()
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "");
      return slug
        ? `https://mister.mundodeportivo.com/players/${mid}/${slug}`
        : `https://mister.mundodeportivo.com/players/${mid}`;
    }
    return best;
  }

  /** Abre la ficha en pestaña nueva. Devuelve true si abrió algo. */
  function openPlayerSource(playerIdOrRecord) {
    const rec =
      typeof playerIdOrRecord === "object" && playerIdOrRecord
        ? playerIdOrRecord
        : findPlayerRecord(playerIdOrRecord);
    const url = playerSourceUrl(rec);
    if (!url) return false;
    window.open(url, "_blank", "noopener,noreferrer");
    return true;
  }

  /** Click/teclado en filas y cards con data-player-id → ficha externa. */
  function bindPlayerOpenClicks(root, tab) {
    if (!root) return;
    root.querySelectorAll("[data-player-id]").forEach((el) => {
      if (el.dataset.boundOpen === "1") return;
      el.dataset.boundOpen = "1";
      const go = () => focusPlayer(el.getAttribute("data-player-id"), tab);
      el.addEventListener("click", (e) => {
        if (e.target.closest("a.ext-link")) return;
        go();
      });
      if (el.matches("[tabindex], button, [role='button'], [role='link']")) {
        el.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            go();
          }
        });
      }
    });
  }

  // ---- Filtros compartidos ----
  function getFilters() {
    return {
      q: (document.getElementById("filter-q").value || "").trim().toLowerCase(),
      pos: document.getElementById("filter-pos").value,
      priceMax: Number(document.getElementById("filter-price").value) || null,
      formMin: Number(document.getElementById("filter-form").value) || null,
      avail: document.getElementById("filter-avail").value,
    };
  }

  function matchPlayer(p, f) {
    if (f.q) {
      const hay = `${p.name || ""} ${p.team || ""}`.toLowerCase();
      if (!hay.includes(f.q)) return false;
    }
    if (f.pos && p.position !== f.pos) return false;
    if (f.priceMax != null && Number(p.price) > f.priceMax * 1_000_000) return false;
    if (f.formMin != null && Number(p.form || p.avg_ppg || 0) < f.formMin) return false;
    const extAvail = (p.external && p.external.availability) || null;
    const injured =
      p.injury ||
      extAvail === "injured" ||
      extAvail === "suspended";
    const lineupProb =
      p.external && p.external.lineup_prob_ext != null
        ? Number(p.external.lineup_prob_ext) / 100
        : Number(p.lineup_prob || 0);
    if (f.avail === "ok" && (injured || extAvail === "doubt")) return false;
    if (f.avail === "injury" && !injured) return false;
    if (f.avail === "titular" && lineupProb < 0.7) return false;
    return true;
  }

  // ---- Render ----
  function coverageChips(p) {
    if (!p) return "";
    const chips = [];
    if (p.fills_coverage_gap) {
      chips.push(`<span class="badge badge-alta">Cubre hueco</span>`);
    } else if (p.is_upgrade) {
      chips.push(`<span class="badge badge-mint">Upgrade</span>`);
    } else if (p.line_already_covered) {
      chips.push(`<span class="badge badge-duda">Ya cubierto</span>`);
    }
    if (p.on_daily_market) {
      chips.push(`<span class="badge badge-titular">Mercado hoy</span>`);
    }
    return chips.join(" ");
  }

  function phaseLabel(phase) {
    const map = {
      preseason: "Pretemporada",
      ramp: "Recta final a J1",
      active: "Liga en curso",
    };
    return map[phase] || phase || "—";
  }

  const STANCE_LABEL = { proteger: "PROTEGER", consolidar: "CONSOLIDAR", remontar: "REMONTAR" };
  const STANCE_ACTIONS_TITLE = {
    proteger: "Movimientos para asegurar",
    consolidar: "Movimientos de la jornada",
    remontar: "Movimientos para acercarte",
  };

  function seasonActive(sm) {
    return !!sm && sm.status !== "unavailable" && sm.status !== "off";
  }

  function seasonSparkline(series) {
    const me = (series && series.me) || [];
    const second = (series && series.second) || [];
    const n = Math.min(me.length, second.length);
    if (n < 2) return "";
    const diffs = [];
    for (let i = 0; i < n; i += 1) diffs.push(Number(me[i]) - Number(second[i]));
    const w = 120;
    const h = 28;
    const lo = Math.min(0, ...diffs);
    const hi = Math.max(0, ...diffs);
    const span = hi - lo || 1;
    const x = (i) => ((i / (n - 1)) * (w - 2) + 1).toFixed(1);
    const y = (v) => (h - 1 - ((v - lo) / span) * (h - 2)).toFixed(1);
    const pts = diffs.map((v, i) => `${x(i)},${y(v)}`).join(" ");
    return `<svg class="season-spark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="Ventaja sobre el 2º por jornada">
      <line x1="0" x2="${w}" y1="${y(0)}" y2="${y(0)}" class="season-spark-zero" />
      <polyline points="${pts}" class="season-spark-line" fill="none" />
    </svg>`;
  }

  function renderSeason(sm, data) {
    const el = document.getElementById("season-panel");
    if (!el) return false;
    if (!seasonActive(sm)) {
      el.hidden = true;
      el.innerHTML = "";
      return false;
    }
    const esc = escapeHtml;
    const total = sm.total_jornadas || 38;
    const stance = STANCE_LABEL[sm.stance] || "";
    const head = `<div class="season-head">
        <p class="campaign-kicker">Enfoque de temporada · J${esc(String(sm.jornadas_jugadas ?? "—"))} de ${esc(String(total))}</p>
        ${stance ? `<span class="season-chip season-chip--${esc(sm.stance)}">${stance}</span>` : ""}
      </div>`;
    let body;
    if (sm.status === "thin") {
      body = `<p class="campaign-phase">Historial corto (${esc(String(sm.jornadas_jugadas ?? 0))} jornadas): enfoque neutral</p>`;
    } else {
      const all = (sm.clause_exposure || []).slice().sort((a, b) => Number(b.xpts || 0) - Number(a.xpts || 0));
      const exposed = all
        .slice(0, 3)
        .map((x) => `${esc(x.name)}${x.threats && x.threats.length ? ` (${esc(x.threats.join(", "))})` : ""}`)
        .join(" · ");
      const more = all.length > 3 ? ` y ${all.length - 3} más` : "";
      const eco = ((data.league || {}).rules || {}).economy || {};
      const income =
        eco.source === "ledger_real" && eco.expected_gw_cash != null
          ? `<p class="season-line">Ingreso real por jornada: ~${esc(formatMoney(eco.expected_gw_cash))}</p>`
          : "";
      const spark = seasonSparkline(sm.series);
      body = `${sm.stance_why ? `<p class="season-why">${esc(sm.stance_why)}</p>` : ""}
        ${spark ? `<div class="season-spark-wrap">${spark}<span class="season-spark-label">Ventaja sobre el 2º por jornada</span></div>` : ""}
        ${exposed ? `<p class="season-line season-line--warn">Cláusulas a vigilar: ${exposed}${esc(more)}</p>` : ""}
        ${income}`;
    }
    el.innerHTML = head + body;
    el.hidden = false;
    return true;
  }

  function renderActionsTitle(sm) {
    const t = document.getElementById("actions-title");
    if (!t) return;
    const stance = seasonActive(sm) && sm.status === "ok" ? sm.stance : null;
    t.textContent = STANCE_ACTIONS_TITLE[stance] || STANCE_ACTIONS_TITLE.remontar;
  }

  function renderCampaign(data) {
    const banner = document.getElementById("campaign-banner");
    if (!banner) return;
    const sm = data.season_mode;
    renderActionsTitle(sm);
    const seasonShown = renderSeason(sm, data);
    banner.classList.toggle("campaign-banner--season", seasonShown);
    banner.querySelectorAll(".campaign-main, .campaign-stats").forEach((n) => {
      n.hidden = seasonShown;
    });
    if (seasonShown) {
      banner.hidden = false;
      return;
    }
    const k = data.kpis || {};
    const meta = data.meta || {};
    const days = k.days_to_kickoff ?? meta.days_to_kickoff;
    const phase = k.competition_phase || meta.competition_phase || "preseason";
    const season = k.season_start || meta.season_start || "2026-08-15";
    const linesOk = k.lines_ok;
    const gaps = k.depth_gaps;
    const daily = k.daily_market_count;
    const slots = k.market_day_slots;

    banner.hidden = false;
    const cd = document.getElementById("campaign-countdown");
    if (cd) {
      if (days == null) cd.textContent = `J1 ${season}`;
      else if (Number(days) > 0) cd.textContent = `J1 en ${days} días (15 ago)`;
      else if (Number(days) === 0) cd.textContent = `J1 hoy · ${season}`;
      else cd.textContent = `Liga en curso · arranque ${season}`;
    }
    const ph = document.getElementById("campaign-phase");
    if (ph) {
      const copy =
        phase === "active"
          ? "Prioriza puntos y formaciones de jornada."
          : "Prepara plantilla para el 15 ago · dobla líneas, no derroches en posiciones ya cubiertas.";
      ph.textContent = `${phaseLabel(phase)} · ${copy}`;
    }
    const linesEl = document.getElementById("campaign-lines");
    if (linesEl) linesEl.textContent = linesOk != null ? `${linesOk}/4` : "—";
    const gapsEl = document.getElementById("campaign-gaps");
    if (gapsEl) gapsEl.textContent = gaps != null ? String(gaps) : "—";
    const mkt = document.getElementById("campaign-market");
    if (mkt) {
      mkt.textContent =
        daily != null ? (slots != null ? `${daily}/${slots}` : String(daily)) : "—";
    }
  }

  function currentView() {
    return document.body.getAttribute("data-view") || "today";
  }

  function ownershipBadge(own) {
    if (own === "owned") return `<span class="badge badge-once">Tuyo</span>`;
    if (own === "daily_market") return `<span class="badge badge-mint">Mercado</span>`;
    if (own === "free") return `<span class="badge badge-mint">Libre</span>`;
    if (own === "rival") return `<span class="badge badge-duda">Rival</span>`;
    return "";
  }

  function footballFormation(raw) {
    if (!raw) return "";
    const nums = String(raw)
      .replace("–", "-")
      .split("-")
      .map((p) => parseInt(String(p).trim(), 10))
      .filter((n) => Number.isFinite(n));
    const sum = nums.reduce((a, b) => a + b, 0);
    if (nums.length === 4 && sum === 11) return `${nums[1]}-${nums[2]}-${nums[3]}`;
    if (nums.length === 3 && sum === 10) return nums.join("-");
    if (nums.length === 4 && sum === 10) {
      return `${nums[0]}-${nums[1] + nums[2]}-${nums[3]}`;
    }
    return String(raw);
  }

  function renderMatchday(data) {
    const panel = document.getElementById("matchday-panel");
    if (!panel) return;
    const md = data.matchday || {};
    const view = currentView();
    const target = data.gw_target_xi || {};
    const yours = data.recommended_xi || {};
    const hasTarget = view === "today" && Array.isArray(target.xi) && target.xi.length > 0;
    const useTarget = hasTarget && MATCHDAY_MODE === "target";
    const toggle = document.getElementById("matchday-mode-toggle");
    if (toggle) {
      toggle.hidden = !hasTarget;
      toggle.setAttribute("aria-pressed", useTarget ? "true" : "false");
      const tgap = (target.coverage || {}).xpts_gap;
      toggle.textContent = useTarget
        ? "Volver a mi once"
        : `Comparar con el once ideal${tgap != null ? ` (+${Number(tgap).toFixed(1)} xPts)` : ""}`;
      toggle.onclick = () => {
        MATCHDAY_MODE = MATCHDAY_MODE === "target" ? "mine" : "target";
        renderMatchday(data);
      };
    }
    const rec = useTarget ? target : yours;
    const xi = Array.isArray(rec.xi) ? rec.xi : [];
    const bench = Array.isArray(rec.bench) ? rec.bench : [];
    const squad = (data.me && data.me.squad) || [];
    if (!xi.length && !squad.length) {
      panel.hidden = true;
      return;
    }
    panel.hidden = false;
    panel.classList.toggle("is-target", Boolean(useTarget));
    const jNum = rec.jornada != null ? rec.jornada : md.jornada;
    const j = jNum != null ? `Jornada ${jNum}` : "Próxima jornada";
    const form = rec.formation || (data.me && data.me.formation) || "1-4-3-3";
    const kicker = document.getElementById("matchday-kicker");
    if (kicker) {
      kicker.textContent = useTarget
        ? "Once ideal de la liga · referencia"
        : "Tu jornada · once recomendado";
    }
    const title = document.getElementById("matchday-title");
    if (title) title.textContent = `${j} · ${form}`;
    const coverage = rec.coverage || {};
    const nearIds = new Set(
      (coverage.near_slots || []).map((s) => String(s.player_id || "")).filter(Boolean)
    );
    const summary = document.getElementById("matchday-summary");
    if (summary) {
      const n = xi.length;
      const gw = (rec.summary && rec.summary.with_gw_signal) || 0;
      const bits = useTarget
        ? [`Mejor once posible de toda la liga, sea de quien sea`]
        : [`Lo mejor que puedes alinear (${n}/11)`];
      if (useTarget && coverage.owned_count != null) {
        bits.unshift(`${coverage.owned_count}/${n} en plantilla`);
      }
      if (gw) bits.push(`${gw} con previa FF`);
      else bits.push("sin previa FF completa — usa titularidad habitual");
      summary.textContent = bits.join(" · ");
    }
    const hintEl = document.getElementById("matchday-form-hint");
    if (hintEl) {
      const recForm = footballFormation(form);
      const nowForm = footballFormation((data.me && data.me.formation) || "");
      if (!useTarget && recForm && nowForm && recForm !== nowForm) {
        hintEl.hidden = false;
        hintEl.textContent = `Cambia a ${recForm} en Mister (ahora tienes ${nowForm}).`;
      } else {
        hintEl.hidden = true;
        hintEl.textContent = "";
      }
    }
    const sum = rec.summary || {};
    const elForm = document.getElementById("matchday-formation");
    const elXpts = document.getElementById("matchday-xpts");
    const elRisk = document.getElementById("matchday-risk-count");
    const elStart = document.getElementById("matchday-start");
    const elOwned = document.getElementById("matchday-owned");
    const elGap = document.getElementById("matchday-gap");
    if (elForm) elForm.textContent = String(form);
    if (elXpts) {
      elXpts.textContent =
        sum.xpts_total != null ? Number(sum.xpts_total).toFixed(1) : "—";
    }
    const ownedWrap = document.getElementById("matchday-owned-wrap");
    if (ownedWrap) ownedWrap.hidden = !useTarget;
    if (elOwned) {
      elOwned.textContent = useTarget
        ? `${coverage.owned_count != null ? coverage.owned_count : 0}/${xi.length || 11}`
        : "—";
    }
    if (elGap) {
      const gap = (target.coverage || {}).xpts_gap;
      elGap.textContent = hasTarget && gap != null ? `−${Number(gap).toFixed(1)}` : "—";
      elGap.classList.remove("is-alert");
    }
    if (elRisk) {
      elRisk.textContent = String(sum.risk_slots || 0);
      elRisk.classList.toggle("is-alert", Number(sum.risk_slots || 0) > 0);
    }
    if (elStart) elStart.textContent = `${sum.with_gw_signal || 0}/${xi.length}`;

    const signalBadge = (sigName) => {
      if (sigName === "start") return `<span class="badge badge-mint">Titular</span>`;
      if (sigName === "doubt") return `<span class="badge badge-duda">Duda</span>`;
      if (sigName === "sit") return `<span class="badge badge-baja-ext">Bajo %</span>`;
      if (sigName === "out") return `<span class="badge badge-baja-ext">Fuera</span>`;
      return `<span class="badge badge-duda">Sin dato</span>`;
    };

    const bindPlayerClicks = (root) => {
      root.querySelectorAll("[data-player-id]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const id = btn.getAttribute("data-player-id");
          const p =
            squad.find((x) => String(x.id) === String(id)) ||
            findPlayerRecord(id) ||
            xi.find((x) => String(x.player_id) === String(id));
          if (p && typeof openPlayerSource === "function") openPlayerSource(p);
        });
      });
    };

    const capEl = document.getElementById("matchday-captain");
    if (capEl) {
      const cap = rec.captain;
      if (!rec.captain_enabled || !cap) {
        capEl.hidden = true;
        capEl.innerHTML = "";
      } else {
        capEl.hidden = false;
        const currentId = (rec.current && rec.current.captain_id) || null;
        const isSet = String(currentId || "") === String(cap.player_id || "");
        const alt = cap.alternative;
        const mult =
          cap.multiplier != null && cap.multiplier !== ""
            ? `x${cap.multiplier}`
            : "—";
        const gain =
          cap.expected_gain != null ? `+${Number(cap.expected_gain).toFixed(1)} pts` : "";
        const status = isSet
          ? `<span class="badge badge-mint">Ya puesto</span>`
          : `<span class="badge badge-warning">Cambiar en Mister</span>`;
        const altMult =
          alt && alt.multiplier != null && alt.multiplier !== ""
            ? ` · x${alt.multiplier}`
            : "";
        const altHtml = alt
          ? `<p class="matchday-captain-alt">Alternativa: <button type="button" class="player-link" data-player-id="${escapeHtml(
              String(alt.player_id || "")
            )}">${escapeHtml(alt.name || "—")}</button>${altMult}${
              alt.expected_gain != null
                ? ` · +${Number(alt.expected_gain).toFixed(1)} pts`
                : ""
            }</p>`
          : "";
        capEl.innerHTML = `<div class="matchday-captain-head">
            <span class="matchday-captain-kicker">Capitán ${escapeHtml(mult)}</span>
            ${status}
          </div>
          <p class="matchday-captain-name">
            <button type="button" class="player-link" data-player-id="${escapeHtml(
              String(cap.player_id || "")
            )}">${escapeHtml(cap.name || "—")}</button>
            <span class="matchday-captain-gain">${escapeHtml(gain)}</span>
          </p>
          <p class="matchday-captain-why">${escapeHtml(cap.why || "")}</p>
          ${altHtml}`;
        bindPlayerClicks(capEl);
      }
    }

    const riskEl = document.getElementById("matchday-risk");
    if (riskEl) {
      const risky = Array.isArray(rec.risky_slots) ? rec.risky_slots : [];
      if (!risky.length) {
        riskEl.hidden = true;
        riskEl.innerHTML = "";
      } else {
        riskEl.hidden = false;
        const switchInfo = rec.formation_switch;
        const items = risky
          .map(
            (r) => `<li>
              <span class="badge badge-baja-ext">${escapeHtml(r.position || "")}</span>
              <button type="button" class="player-link" data-player-id="${escapeHtml(
                String(r.player_id || "")
              )}">${escapeHtml(r.name || "—")}</button>
              <span class="matchday-why text-xs text-slate-400">${escapeHtml(
                r.reason || ""
              )}</span>
            </li>`
          )
          .join("");
        const switchHtml = switchInfo
          ? `<p class="matchday-risk-switch">${escapeHtml(switchInfo.why || "")}</p>`
          : "";
        riskEl.innerHTML = `<p class="matchday-risk-title">${risky.length} hueco(s) con cero probable</p>
          <ul class="matchday-risk-list">${items}</ul>
          ${switchHtml}`;
        bindPlayerClicks(riskEl);
      }
    }

    const xiEl = document.getElementById("matchday-xi");
    if (xiEl) {
      const byPos = { GK: [], DF: [], MF: [], FW: [] };
      for (const r of xi) {
        const pos = r.position || "MF";
        if (!byPos[pos]) byPos[pos] = [];
        byPos[pos].push(r);
      }
      const labels = { GK: "POR", DF: "DEF", MF: "MED", FW: "DEL" };
      xiEl.innerHTML = ["GK", "DF", "MF", "FW"]
        .map((pos) => {
          const rows = byPos[pos] || [];
          if (!rows.length) return "";
          const cards = rows
            .map((r) => {
              const prob =
                r.prob != null ? `${Math.round(Number(r.prob))}%` : "—";
              const src =
                r.prob_source === "gw" ? "FF" : r.prob_source === "season" ? "hab." : "";
              const capMark = r.is_captain
                ? `<span class="matchday-cap-mark" title="Capitán">C</span>`
                : "";
              const xptsChip =
                r.xpts != null
                  ? `<span class="matchday-xpts-chip">${Number(r.xpts).toFixed(1)} xPts</span>`
                  : "";
              const own = useTarget ? ownershipBadge(r.ownership) : "";
              const nearChip =
                useTarget && (r.near || nearIds.has(String(r.player_id || "")))
                  ? `<span class="badge badge-duda">Casi cubierto</span>`
                  : "";
              return `<div class="matchday-xi-card${r.slot_risk ? " is-risk" : ""}${
                r.ownership === "owned" ? " is-owned" : ""
              }" title="${escapeHtml(r.why || "")}">
                ${signalBadge(r.signal)}${own}${nearChip}
                <button type="button" class="player-link" data-player-id="${escapeHtml(
                  String(r.player_id || "")
                )}">${escapeHtml(r.name || "—")}</button>${capMark}
                <span class="matchday-metrics">${xptsChip}<span class="matchday-prob">${prob}${
                  src ? ` · ${src}` : ""
                }</span></span>
                ${fixtureChip(r)}
                <span class="matchday-why text-xs text-slate-400">${escapeHtml(
                  r.why || ""
                )}</span>
              </div>`;
            })
            .join("");
          return `<div class="matchday-xi-line">
            <p class="matchday-xi-pos">${labels[pos] || pos}</p>
            <div class="matchday-xi-rows">${cards}</div>
          </div>`;
        })
        .join("");
      if (!xi.length) {
        xiEl.innerHTML = `<p class="text-slate-500 text-sm">No hay once disponible con la plantilla actual.</p>`;
      }
      bindPlayerClicks(xiEl);
    }

    const benchEl = document.getElementById("matchday-bench");
    if (benchEl) {
      if (!bench.length) {
        benchEl.innerHTML = "";
      } else {
        benchEl.innerHTML =
          `<li class="matchday-bench-label">Alternativas</li>` +
          bench
            .slice(0, 5)
            .map((r) => {
              const prob = r.prob != null ? `${Math.round(Number(r.prob))}%` : "—";
              const xpts = r.xpts != null ? `${Number(r.xpts).toFixed(1)} xPts · ` : "";
              return `<li class="matchday-advice-item">
                <span class="badge badge-banca">${escapeHtml(r.position || "")}</span>
                <button type="button" class="player-link" data-player-id="${escapeHtml(
                  String(r.player_id || "")
                )}">${escapeHtml(r.name || "—")}</button>
                <span class="matchday-prob">${xpts}${prob}</span>
                <span class="matchday-why text-xs text-slate-400">${escapeHtml(
                  r.why || ""
                )}</span>
              </li>`;
            })
            .join("");
        bindPlayerClicks(benchEl);
      }
    }

    const yoursEl = document.getElementById("matchday-yours");
    const yoursXi = document.getElementById("matchday-yours-xi");
    const yoursSum = document.getElementById("matchday-yours-summary");
    if (yoursEl && yoursXi) {
      const yxi = Array.isArray(yours.xi) ? yours.xi : [];
      if (!useTarget || !yxi.length) {
        yoursEl.hidden = true;
        yoursXi.innerHTML = "";
      } else {
        yoursEl.hidden = false;
        const yForm = yours.formation || (data.me && data.me.formation) || form;
        const yXpts = yours.summary && yours.summary.xpts_total;
        if (yoursSum) {
          const recForm = footballFormation(yForm);
          const nowForm = footballFormation((data.me && data.me.formation) || "");
          const switchBit =
            recForm && nowForm && recForm !== nowForm
              ? ` · cambia a ${recForm} en Mister (ahora ${nowForm})`
              : "";
          yoursSum.textContent = `${yxi.length}/11 · ${yForm}${
            yXpts != null ? ` · ${Number(yXpts).toFixed(1)} xPts` : ""
          }${switchBit}`;
        }
        yoursXi.innerHTML = yxi
          .map((r) => {
            const cap = r.is_captain ? " C" : "";
            return `<button type="button" class="matchday-yours-chip" data-player-id="${escapeHtml(
              String(r.player_id || "")
            )}">${escapeHtml(r.position || "")} ${escapeHtml(r.name || "—")}${cap}</button>`;
          })
          .join("");
        bindPlayerClicks(yoursXi);
      }
    }
  }

  function hoursLabel(h) {
    const n = Number(h);
    if (!Number.isFinite(n)) return "";
    if (n <= 0) return "en juego";
    if (n < 1) return `en ${Math.max(1, Math.round(n * 60))} min`;
    if (n < 48) {
      const hh = Math.floor(n);
      const mm = Math.round((n - hh) * 60);
      return mm ? `en ${hh} h ${mm} min` : `en ${hh} h`;
    }
    return `en ${Math.round(n / 24)} días`;
  }

  /** Franja de estado: lo que importa al entrar (puesto, ventaja, título, caja). */
  function renderKpis(data) {
    const k = data.kpis || {};
    const me = data.me || {};
    const sm = data.season_mode || {};
    const smOk = seasonActive(sm) && sm.status === "ok";
    const set = (id, txt) => {
      const el = document.getElementById(id);
      if (el) el.textContent = txt;
    };
    const rank = k.rank ?? me.rank;
    set("kpi-rank", rank != null ? `${rank}º` : "—");
    set("kpi-rank-sub", me.points != null ? `${me.points} pts` : "");

    const lead = Number(sm.lead);
    const leadEl = document.getElementById("kpi-lead");
    if (smOk && Number.isFinite(lead)) {
      set("kpi-lead", lead >= 0 ? `+${lead}` : String(lead));
      set("kpi-lead-sub", sm.second_name ? (lead >= 0 ? `sobre ${sm.second_name}` : `con ${sm.second_name}`) : "pts");
      if (leadEl) leadEl.classList.toggle("is-negative", lead < 0);
    } else {
      set("kpi-lead", "—");
      set("kpi-lead-sub", "");
    }

    if (smOk && sm.p_title != null) {
      set("kpi-title", `${Math.round(Number(sm.p_title) * 100)}%`);
    } else {
      set("kpi-title", "—");
    }
    const total = sm.total_jornadas || 38;
    set(
      "kpi-title-sub",
      sm.jornadas_jugadas != null ? `J${sm.jornadas_jugadas} de ${total}` : ""
    );

    set("kpi-balance", formatMoney(k.balance));
    const gw = hoursLabel(k.hours_to_jornada ?? me.hours_to_jornada);
    set("kpi-balance-sub", gw ? `Jornada ${gw}` : `Plantilla ${formatMoney(k.squad_value)}`);

    renderCampaign(data);
    renderMatchday(data);
    renderObjectives(data);
  }

  function renderObjectives(data) {
    const panel = document.getElementById("objectives-panel");
    if (!panel) return;
    const collapse = document.getElementById("objectives-collapse");
    const board = data && data.target_board;
    const named = (board && (board.destination_15 || board.perfect_squad)) || [];
    const players = named.filter((r) => r && r.status !== "flex" && r.player_id);
    const flex = (board && board.flex_slots) || named.filter((r) => r && r.status === "flex");
    if (!board || !players.length) {
      panel.hidden = true;
      if (collapse) collapse.hidden = true;
      return;
    }
    panel.hidden = false;
    if (collapse) collapse.hidden = false;

    const totals = board.totals || {};
    const summary = board.summary || {};
    const cons = board.constraints || {};
    const finance = board.finance || {};
    const starters = players.filter((r) => r.role === "starter");
    const shapeCounts = { GK: 0, DF: 0, MF: 0, FW: 0 };
    for (const r of starters) {
      const pos = r.position || "MF";
      if (shapeCounts[pos] != null) shapeCounts[pos] += 1;
    }
    const fromXi =
      shapeCounts.DF + shapeCounts.MF + shapeCounts.FW === 10
        ? `${shapeCounts.DF}-${shapeCounts.MF}-${shapeCounts.FW}`
        : "";
    const sh = board.formation_shape || {};
    const fromShape =
      sh.DF != null && sh.MF != null && sh.FW != null ? `${sh.DF}-${sh.MF}-${sh.FW}` : "";
    const formation = fromXi || fromShape || summary.formation || board.formation || totals.formation || "";
    const k = cons.cycles_left != null ? Number(cons.cycles_left) : Number(summary.cycles_left || 0);

    const title = document.getElementById("objectives-title");
    if (title) title.textContent = formation ? `15 al KO · ${formation}` : "15 al KO";
    const kicker = document.getElementById("objectives-kicker") || panel.querySelector(".objectives-kicker");
    if (kicker) {
      kicker.textContent =
        k > 0
          ? `15 al KO · once por xPts · ${k} ciclo${k === 1 ? "" : "s"} de sorteo`
          : "15 al KO · once por xPts · último ciclo";
    }
    const sumEl = document.getElementById("objectives-summary");
    if (sumEl) {
      const keep = summary.keep != null ? summary.keep : players.filter((r) => r.status === "keep").length;
      const buy = summary.buy != null ? summary.buy : players.filter((r) => r.status === "buy").length;
      const incomplete = summary.incomplete ? " · once incompleto" : "";
      sumEl.textContent = `${players.length} nombrados · ${keep} keep · ${buy} fichar · ${flex.length} flex${incomplete}`;
    }

    const elCyc = document.getElementById("objectives-cycles");
    if (elCyc) elCyc.textContent = Number.isFinite(k) ? String(k) : "—";
    const elEp = document.getElementById("objectives-ep");
    if (elEp) {
      const dest = totals.xpts_starters != null ? Number(totals.xpts_starters) : Number(totals.ep_sum_starters);
      const ceil = totals.xpts_ceiling != null ? Number(totals.xpts_ceiling) : null;
      const yours = totals.xpts_yours != null ? Number(totals.xpts_yours) : null;
      if (!Number.isFinite(dest)) elEp.textContent = "—";
      else {
        const bits = [String(Math.round(dest * 10) / 10)];
        if (Number.isFinite(yours)) bits.push(`tú ${Math.round(yours * 10) / 10}`);
        if (Number.isFinite(ceil)) bits.push(`techo ${Math.round(ceil * 10) / 10}`);
        elEp.textContent = bits.join(" · ");
      }
    }
    const elFit = document.getElementById("objectives-balance-fit");
    if (elFit) {
      elFit.textContent = finance.covers_with_sales
        ? "cubre con ventas"
        : finance.ok
          ? "ok"
          : finance.reason === "no_recover"
            ? "faltan ventas"
            : finance.reason === "max_debt"
              ? "supera deuda"
              : "—";
    }
    const elFlex = document.getElementById("objectives-flex");
    if (elFlex) elFlex.textContent = String(flex.length);

    const statusBadge = (st, role, extra) => {
      const bits = [];
      if (st === "keep") bits.push(`<span class="badge badge-mint">Keep</span>`);
      else if (st === "buy") bits.push(`<span class="badge badge-alta">Fichar</span>`);
      else if (st === "flex") bits.push(`<span class="badge badge-duda">Flex</span>`);
      if (role === "starter") bits.push(`<span class="badge badge-titular">Titular</span>`);
      else if (role === "bench") bits.push(`<span class="badge badge-banca">Banquillo</span>`);
      if (extra && extra.gk_tandem) bits.push(`<span class="badge badge-once">Tándem</span>`);
      if (st === "buy" && extra && extra.acquisition === "clause") {
        bits.push(`<span class="badge badge-duda">Cláusula</span>`);
      } else if (st === "buy" && extra && extra.acquisition === "market") {
        bits.push(`<span class="badge badge-mint">Mercado</span>`);
      } else if (st === "buy" && extra && extra.acquisition === "free") {
        bits.push(`<span class="badge badge-mint">Libre</span>`);
      }
      return bits.join(" ");
    };

    const grid = document.getElementById("objectives-grid");
    if (grid) {
      const byPos = { GK: [], DF: [], MF: [], FW: [] };
      for (const row of players) {
        const pos = row.position || "MF";
        if (!byPos[pos]) byPos[pos] = [];
        byPos[pos].push(row);
      }
      for (const f of flex) {
        const pos = f.position || "MF";
        if (!byPos[pos]) byPos[pos] = [];
        byPos[pos].push({ ...f, status: "flex" });
      }
      const cols = ["GK", "DF", "MF", "FW"].map((pos) => {
        const rows = (byPos[pos] || [])
          .map((r) => {
            if (r.status === "flex") {
              const bar = r.xpts_bar != null ? Number(r.xpts_bar).toFixed(1) : null;
              return `<li class="objectives-player is-flex">
                <div class="objectives-player-head">${statusBadge("flex", r.role, r)}</div>
                <span class="objectives-flex-label">${escapeHtml(pos)} · listón ${bar != null ? bar : "—"} xPts</span>
                <span class="objectives-meta">esperar sorteo</span>
              </li>`;
            }
            const cost =
              r.acquisition === "clause" && r.clause != null ? r.clause : r.price;
            const who =
              r.acquisition === "clause" && r.owner_name
                ? ` · ${r.owner_name}`
                : r.acquisition === "market"
                  ? " · Mercado"
                  : r.acquisition === "free"
                    ? " · Libre"
                    : "";
            const xp = r.xpts != null ? Number(r.xpts) : null;
            return `<li class="objectives-player">
              <div class="objectives-player-head">${statusBadge(r.status, r.role, r)}</div>
              <button type="button" class="player-link" data-player-id="${escapeHtml(
                String(r.player_id || "")
              )}">${escapeHtml(r.name || "—")}</button>
              <span class="objectives-meta">${formatMoney(cost)}${escapeHtml(who)} · ${
                xp != null ? `${xp.toFixed(1)} xPts` : "—"
              }</span>
            </li>`;
          })
          .join("");
        return `<div class="objectives-col">
          <p class="objectives-col-title">${pos}</p>
          <ul class="objectives-col-list">${rows || `<li class="text-slate-500 text-xs">—</li>`}</ul>
        </div>`;
      });
      grid.innerHTML = cols.join("");
      grid.querySelectorAll("[data-player-id]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const id = btn.getAttribute("data-player-id");
          if (typeof openPlayerSource === "function") openPlayerSource(id);
        });
      });
    }

    const sells = ((board.moves || {}).sell || []).slice(0, 8);
    const sellEl = document.getElementById("objectives-sells");
    if (sellEl) {
      if (!sells.length) {
        sellEl.hidden = true;
        sellEl.textContent = "";
      } else {
        sellEl.hidden = false;
        sellEl.textContent = `Para equilibrar, lista: ${sells
          .map((s) => s.name)
          .filter(Boolean)
          .join(" · ")}`;
      }
    }

    const watch = board.watch_frees || [];
    const watchWrap = document.getElementById("objectives-watch-wrap");
    const watchList = document.getElementById("objectives-watch");
    if (watchWrap && watchList) {
      if (!watch.length || k <= 0) {
        watchWrap.hidden = true;
        watchList.innerHTML = "";
      } else {
        watchWrap.hidden = false;
        watchList.innerHTML = watch
          .map((w) => {
            const p = w.p_appear != null ? Math.round(Number(w.p_appear) * 100) : null;
            return `<li>
              <button type="button" class="player-link" data-player-id="${escapeHtml(
                String(w.player_id || "")
              )}">${escapeHtml(w.name || "—")}</button>
              <span class="objectives-meta">${escapeHtml(w.position || "")} · P≈${
                p != null ? p : "—"
              }% · ${w.xpts != null ? Number(w.xpts).toFixed(1) : "—"} xPts</span>
            </li>`;
          })
          .join("");
        watchList.querySelectorAll("[data-player-id]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const id = btn.getAttribute("data-player-id");
            if (typeof openPlayerSource === "function") openPlayerSource(id);
          });
        });
      }
    }

    const path = (board.path || []).filter((m) => Number(m.cycle) > 0);
    const pathWrap = document.getElementById("objectives-path-wrap");
    const pathList = document.getElementById("objectives-path");
    if (pathWrap && pathList) {
      if (!path.length || k <= 1) {
        pathWrap.hidden = true;
        pathList.innerHTML = "";
      } else {
        pathWrap.hidden = false;
        pathList.innerHTML = path
          .map(
            (m) => `<li>Ciclo ${Number(m.cycle) + 1}: ${escapeHtml(m.kind || "")} · ${escapeHtml(
              m.name || ""
            )} · ${escapeHtml(m.why || "")}</li>`
          )
          .join("");
      }
    }

    const destHint = document.getElementById("squad-dest-hint");
    if (destHint) {
      destHint.hidden = false;
      destHint.textContent = `Destino al KO: ${players.length}/15${flex.length ? ` · ${flex.length} flex` : ""} · ver Hoy`;
    }
  }

  function renderMeta(data) {

    document.getElementById("updated-at").textContent = fmtDate(data.generated_at);
  }

  const pointsTrendBadge = (trend) => {
    if (!trend || trend === "unknown") return `<span class="text-slate-600 text-xs">—</span>`;
    if (trend === "up") return `<span class="badge badge-mint">Pts ↑</span>`;
    if (trend === "down") return `<span class="badge badge-baja-ext">Pts ↓</span>`;
    return `<span class="badge badge-duda">Pts →</span>`;
  };

  const scoringLine = (u) => {
    const avg = u.mister_avg != null ? Number(u.mister_avg).toFixed(1) : "—";
    const pts = u.points != null ? String(Math.round(Number(u.points))) : "—";
    const phase = u.points_phase === "active" ? "" : " · pretemporada";
    return `<span class="text-xs text-slate-400">${avg} / ${pts}${phase}</span>`;
  };

  function cashLagHours() {
    const fp = (typeof DATA !== "undefined" && DATA && DATA.funding_plan) || {};
    if (fp.cash_lag_hours != null && Number.isFinite(Number(fp.cash_lag_hours))) {
      return Math.round(Number(fp.cash_lag_hours));
    }
    if (fp.cycle_hours != null && Number.isFinite(Number(fp.cycle_hours))) {
      return Math.round(Number(fp.cycle_hours) * 2);
    }
    return 48;
  }

  function cashLagText() {
    return `~${cashLagHours()}h`;
  }

  const budgetBadge = (bf) => {
    if (!bf) return "";
    const map = {
      comfortable: ["badge-mint", "Caja OK"],
      tight: ["badge-duda", "Ajusta"],
      stretch: ["badge-duda", "Al límite"],
      blocked: ["badge-baja-ext", "Sin saldo"],
      funding: ["badge-mint", `Caja ${cashLagText()}`],
    };
    const [cls, label] = map[bf] || ["badge-duda", bf];
    return `<span class="badge ${cls}">${label}</span>`;
  };

  const fundingChip = (a) => {
    if (!a) return "";
    if (a.action === "sell" && (a.sell_reason === "fund_buy" || a.sell_reason === "fund_target" || a.sell_reason === "free_slot" || a.budget_fit === "funding")) {
      return `<span class="badge badge-mint">${
        a.sell_reason === "free_slot"
          ? "Abre plaza"
          : a.sell_reason === "fund_target"
            ? `Financia en ${cashLagText()}`
            : "Caja diferida"
      }</span>`;
    }
    if ((a.spend_cap != null || a.gap_reserve != null) && a.crowds_out_gaps) {
      const cap =
        a.spend_cap != null ? formatMoney(a.spend_cap) : null;
      const res =
        a.gap_reserve != null
          ? formatMoney(a.gap_reserve)
          : a.other_gaps_min != null
            ? formatMoney(a.other_gaps_min)
            : null;
      const tip = [cap && `techo ${cap}`, res && `reserva ${res}`]
        .filter(Boolean)
        .join(" · ");
      return `<span class="badge badge-duda" title="${escapeHtml(tip || "Aprieta carencias")}">${
        tip ? `Techo ${cap || "—"}` : "Aprieta carencias"
      }</span>`;
    }
    if (a.leaves_gap_budget) {
      return `<span class="badge badge-mint">Deja caja</span>`;
    }
    if (a.crowds_out_gaps) {
      return `<span class="badge badge-duda">Aprieta carencias</span>`;
    }
    return "";
  };

  const sellSettlementBadge = (a) => {
    if (!a || !["sell", "accept_offer"].includes(a.action)) return "";
    if (a.queue_role === "already_listed" && a.action === "sell") {
      return `<span class="badge badge-mint">Ya en venta</span>`;
    }
    const lag = a.cash_lag_hours != null ? Number(a.cash_lag_hours) : 48;
    if (!Number.isFinite(lag) || lag <= 0) return "";
    return `<span class="badge badge-duda">~${lag}h a caja</span>`;
  };

  const sellInstantAltBadge = (a) => {
    if (!a || a.action !== "sell" || !a.instant_alt) return "";
    const alt = a.instant_alt;
    const note = alt.note || "Rescindir ≈ 80% VM al instante";
    return `<span class="badge badge-baja-ext" title="${escapeHtml(note)}">¿Urgente? Rescindir</span>`;
  };

  const sellReasonBadge = (reason) => {
    if (!reason) return "";
    const map = {
      expensive_bench: "Banquillo caro",
      low_minutes: "Pocos minutos",
      low_production: "Baja prod.",
      surplus_to_demand: "Excedente",
      fund_buy: `Financiar (${cashLagText()})`,
      fund_target: "Financia objetivo",
      free_slot: "Abre plaza",
      injured_covered: "Lesión",
      form_drop: "Forma",
    };
    return `<span class="badge badge-duda">${map[reason] || reason}</span>`;
  };

  let queueExpanded = false;
  const QUEUE_PREVIEW = 6;
  let marketScope = "today"; // today | all

  function isDailyMarketPlayer(p) {
    return Boolean(p && (p.on_daily_market || p.seller === "market"));
  }

  function marketUniverse() {
    const all = DATA.market_opportunities || [];
    if (marketScope === "all") return all;
    return all.filter(isDailyMarketPlayer);
  }

  function updateMarketScopeUi() {
    document.querySelectorAll("[data-market-scope]").forEach((btn) => {
      const on = btn.getAttribute("data-market-scope") === marketScope;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
    const hint = document.getElementById("market-scope-hint");
    if (!hint || !DATA) return;
    const daily = (DATA.market_opportunities || []).filter(isDailyMarketPlayer).length;
    const total = (DATA.market_opportunities || []).length;
    const slots = (DATA.kpis || {}).market_day_slots;
    if (marketScope === "today") {
      hint.textContent = isFixedMarket()
        ? daily > 0
          ? `Mercado del día · precio fijo · ${daily}${slots != null ? ` (ref. ${slots} plazas)` : ""}`
          : "Sin mercado del día en los datos — prueba «Todos los libres»"
        : daily > 0
          ? `Solo pujables ahora · ${daily}${slots != null ? ` (ref. ${slots} plazas)` : ""}`
          : "Sin mercado del día en los datos — prueba «Todos los libres»";
    } else {
      const faSrc = (DATA.sources || {}).free_agents;
      const poolSize = Number((DATA.sources || {}).pool_size || 0);
      if (faSrc === "unavailable" || (total > 0 && daily === total && poolSize === 0)) {
        hint.textContent = `Pool de libres no disponible · solo ${total} del mercado del día`;
      } else {
        hint.textContent = `Pool de libres enriquecido · ${total} jugadores`;
      }
    }
  }

  function syncMarketModeUi(data) {
    const fixed = isFixedMarket(data);
    const actionsHint = document.getElementById("actions-hint");
    if (actionsHint) {
      actionsHint.textContent = fixed
        ? "Primero lo que puedes hacer hoy (fichar/vender); abajo solo contexto (no fichar / vigilar)"
        : "Primero lo que puedes hacer hoy (pujar/vender); abajo solo contexto (no pujar / vigilar)";
    }
    const bidTh = document.getElementById("th-bid-label");
    if (bidTh) bidTh.textContent = fixed ? "Precio" : "Puja rec.";
    const techoTh = document.getElementById("th-techo");
    if (techoTh) {
      techoTh.hidden = fixed;
      techoTh.style.display = fixed ? "none" : "";
    }
    const radarPanel = document.getElementById("tab-radar");
    if (radarPanel) {
      const upgradesTitle = Array.from(radarPanel.querySelectorAll("h3")).find((h) =>
        /Objetivos en rivales/i.test(h.textContent || "")
      );
      const upgradeCards = document.getElementById("upgrade-cards");
      const upgradeTable = document.getElementById("table-rival-upgrades");
      const upgradeSort = radarPanel.querySelector('.list-sort[data-list="upgrades"]');
      const clausesPanel = document.getElementById("clauses-ranking-panel");
      [upgradesTitle, upgradeCards, upgradeTable && upgradeTable.closest(".table-wrap"), upgradeSort].forEach(
        (el) => {
          if (el) el.hidden = fixed;
        }
      );
      if (clausesPanel && fixed) clausesPanel.hidden = true;
    }
  }

  function tacticalActions(data) {
    const fixed = isFixedMarket(data);
    return {
      buy_now: { label: "Fichar", verb: fixed ? "Ficha a" : "Puja por", cls: "is-buy" },
      lineup: { label: "Once", verb: "Mete a", cls: "is-buy" },
      clause_bid: { label: "Cláusula", verb: "Ve a por", cls: "is-buy" },
      sell: fixed
        ? { label: "Vender", verb: "Vende a", cls: "is-sell" }
        : { label: "Poner en venta", verb: "Pon en venta a", cls: "is-sell" },
      accept_offer: { label: "Aceptar oferta", verb: "Acepta oferta por", cls: "is-sell" },
      renew_offer: { label: "Renovar venta", verb: "Renueva la venta de", cls: "is-wait" },
      decline_offer: { label: "Rechazar oferta", verb: "Rechaza oferta por", cls: "is-wait" },
      hold_offer: { label: "Oferta en cartera", verb: "Deja la oferta de", cls: "is-wait" },
      avoid: { label: "Evitar", verb: "Descarta a", cls: "is-avoid" },
      wait: { label: fixed ? "No fichar" : "Esperar", verb: "Espera con", cls: "is-wait" },
      scout: { label: "Vigilar", verb: "Sigue a", cls: "is-scout" },
    };
  }

  function tacticalRecord(item) {
    const source = findPlayerRecord(item && (item.player_id || item.id)) || {};
    return {
      ...source,
      ...item,
      team: item.team || source.team,
      team_id: item.team_id || source.team_id,
      photo_url: item.photo_url || source.photo_url,
      team_logo_url: item.team_logo_url || source.team_logo_url,
    };
  }

  function playerPhotoUrl(player) {
    if (player && player.photo_url) return String(player.photo_url);
    const id = player && (player.id || player.player_id);
    return id
      ? `https://cdn-mister.mundodeportivo.com/file/cdn-common/players/${encodeURIComponent(String(id))}.png`
      : "";
  }

  function teamLogoUrl(player) {
    if (player && player.team_logo_url) return String(player.team_logo_url);
    const id = player && player.team_id;
    return id
      ? `https://cdn-mister.mundodeportivo.com/file/cdn-common/teams/${encodeURIComponent(String(id))}.png`
      : "";
  }

  function playerMedia(player, variant = "") {
    const photo = playerPhotoUrl(player);
    const logo = teamLogoUrl(player);
    return `<span class="tactical-player-media ${escapeHtml(variant)}">
      <span class="tactical-player-fallback" aria-hidden="true">${playerMonogram(player && player.name)}</span>
      ${photo ? `<img class="tactical-player-photo" src="${escapeHtml(photo)}" alt="" loading="lazy" decoding="async" />` : ""}
      ${logo ? `<img class="tactical-team-logo" src="${escapeHtml(logo)}" alt="" loading="lazy" decoding="async" />` : ""}
    </span>`;
  }

  function tacticalStat(label, value, cls = "") {
    return `<div><span>${escapeHtml(label)}</span><strong class="${escapeHtml(cls)}">${value}</strong></div>`;
  }

  function tacticalCard(player, opts = {}) {
    const rec = tacticalRecord(player);
    const id = rec.id || rec.player_id || "";
    const clickable = Boolean(id) && opts.clickable !== false;
    return `<article class="tactical-card ${opts.cls || ""} ${clickable ? "is-clickable" : ""}"${
      clickable
        ? ` data-player-id="${escapeHtml(id)}" role="button" tabindex="0" title="Abrir ficha FF / fuente"`
        : ""
    }>
      ${opts.media || playerMedia(rec, "is-card")}
      <div class="tactical-card-body">
        <div class="tactical-card-head">
          <span class="tactical-card-kicker">${opts.kicker || escapeHtml(rec.position || "")}</span>
          ${opts.badge || ""}
        </div>
        <strong class="tactical-card-name">${escapeHtml(opts.name || rec.name || "")}</strong>
        <small class="tactical-card-sub">${opts.sub || escapeHtml(rec.team || "")}</small>
        ${opts.meta ? `<div class="tactical-card-meta">${opts.meta}</div>` : ""}
        ${opts.stats ? `<div class="tactical-card-stats">${opts.stats}</div>` : ""}
        ${opts.note ? `<p class="tactical-card-note">${opts.note}</p>` : ""}
      </div>
    </article>`;
  }

  function tacticalRankMedia(rank) {
    return `<span class="tactical-rank-media" aria-hidden="true">${escapeHtml(String(rank ?? "—"))}</span>`;
  }

  function bindAssetFallbacks(root) {
    if (!root) return;
    root.querySelectorAll(".tactical-player-photo, .tactical-team-logo").forEach((img) => {
      if (img.dataset.boundError === "1") return;
      img.dataset.boundError = "1";
      img.addEventListener("error", () => {
        img.classList.add("is-missing");
        img.setAttribute("aria-hidden", "true");
      });
    });
  }

  function actionAmount(action) {
    if (!action) return null;
    if (action.action === "sell") {
      return action.list_at ?? action.expected_proceeds ?? action.price;
    }
    if (
      action.action === "accept_offer" ||
      action.action === "renew_offer" ||
      action.action === "decline_offer" ||
      action.action === "hold_offer"
    ) {
      return action.bid ?? action.amount ?? action.price;
    }
    if (action.action === "clause_bid") return action.clause ?? action.acquisition_cost;
    return action.bid ?? action.puja_recomendada ?? action.price;
  }

  function actionConfidence(action) {
    const priority = Number(action && action.priority_score);
    if (Number.isFinite(priority) && priority > 0) {
      return Math.round(Math.max(42, Math.min(97, priority)));
    }
    const lineup = Number(action && (action.lineup_pct ?? action.lineup_prob));
    if (Number.isFinite(lineup) && lineup > 0) {
      return Math.round(Math.max(38, Math.min(95, lineup)));
    }
    const risk = action && (action.wait_risk || action.sell_risk);
    return risk === "low" ? 82 : risk === "high" ? 48 : 66;
  }

  /** @type {any | null} */
  let actionDetailItem = null;
  /** @type {string} */
  let actionDetailTab = "market";

  function actionDetailFocusTab(item) {
    if (!item) return "market";
    if (item.action === "sell" || item.action === "lineup") return "squad";
    if (
      item.action === "accept_offer" ||
      item.action === "decline_offer" ||
      item.action === "hold_offer"
    ) {
      return "squad";
    }
    if (item.action === "clause_bid" || item.action === "scout") return "radar";
    return "market";
  }

  function closeActionDetail() {
    const modal = document.getElementById("action-detail-modal");
    if (!modal) return;
    modal.hidden = true;
    modal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("action-detail-open");
    actionDetailItem = null;
  }

  function openActionDetail(item) {
    const modal = document.getElementById("action-detail-modal");
    if (!modal || !item) return;
    const rec = tacticalRecord(item);
    actionDetailItem = rec;
    actionDetailTab = actionDetailFocusTab(rec);
    const ACTIONS = tacticalActions(DATA);
    const meta = ACTIONS[rec.action] || ACTIONS.wait;
    const confidence = actionConfidence(rec);
    const money = actionAmount(rec);
    const risk = rec.wait_risk || rec.sell_risk;
    const riskLabel = risk === "high" ? "Alto" : risk === "low" ? "Bajo" : risk === "medium" ? "Medio" : null;

    const mediaEl = document.getElementById("action-detail-media");
    const kickerEl = document.getElementById("action-detail-kicker");
    const titleEl = document.getElementById("action-detail-title");
    const subEl = document.getElementById("action-detail-sub");
    const metaEl = document.getElementById("action-detail-meta");
    const statsEl = document.getElementById("action-detail-stats");
    const whyEl = document.getElementById("action-detail-why");
    const ffBtn = document.getElementById("action-detail-ff");

    if (mediaEl) {
      mediaEl.innerHTML = playerMedia(rec, "is-detail");
      bindAssetFallbacks(mediaEl);
    }
    if (kickerEl) kickerEl.textContent = meta.label || "Acción";
    if (titleEl) titleEl.textContent = rec.name || "Jugador";
    if (subEl) {
      const bits = [rec.position, rec.team].filter(Boolean);
      subEl.textContent = bits.join(" · ") || "—";
    }
    if (metaEl) {
      const urgLabel =
        rec.urgency === "high"
          ? "Urgente"
          : rec.urgency === "medium"
            ? "Media"
            : rec.urgency === "low"
              ? "Baja"
              : rec.urgency
                ? String(rec.urgency)
                : "";
      metaEl.innerHTML = [
        sellReasonBadge(rec.sell_reason),
        urgLabel ? `<span class="badge badge-duda">${escapeHtml(urgLabel)}</span>` : "",
        riskLabel ? `<span class="badge badge-baja">Riesgo ${riskLabel}</span>` : "",
        sellSettlementBadge(rec),
      ]
        .filter(Boolean)
        .join("");
    }
    if (statsEl) {
      statsEl.innerHTML =
        `<div><span>Confianza</span><strong>${confidence}%</strong></div>` +
        (money != null ? `<div><span>Importe</span><strong class="is-acid">${formatMoney(money)}</strong></div>` : "") +
        (rec.priority_score != null
          ? `<div><span>Score</span><strong>${Math.round(Number(rec.priority_score))}</strong></div>`
          : "");
    }
    if (whyEl) {
      whyEl.textContent =
        rec.why || rec.package_note || "Movimiento recomendado por el motor competitivo.";
    }
    if (ffBtn) {
      const hasSource = Boolean(playerSourceUrl(rec) || playerSourceUrl(findPlayerRecord(rec.player_id || rec.id)));
      ffBtn.disabled = !hasSource;
      ffBtn.title = hasSource ? "Abrir ficha en Futbol Fantasy / fuente" : "Sin ficha externa disponible";
    }

    modal.hidden = false;
    modal.setAttribute("aria-hidden", "false");
    document.body.classList.add("action-detail-open");
    const closeBtn = modal.querySelector("[data-action-detail-close]");
    if (closeBtn) closeBtn.focus();
  }

  function initActionDetailModal() {
    const modal = document.getElementById("action-detail-modal");
    if (!modal || modal.dataset.bound === "1") return;
    modal.dataset.bound = "1";
    modal.querySelectorAll("[data-action-detail-close]").forEach((el) => {
      el.addEventListener("click", () => closeActionDetail());
    });
    const ffBtn = document.getElementById("action-detail-ff");
    const appBtn = document.getElementById("action-detail-app");
    if (ffBtn) {
      ffBtn.addEventListener("click", () => {
        if (!actionDetailItem) return;
        const opened =
          openPlayerSource(actionDetailItem) ||
          openPlayerSource(actionDetailItem.player_id || actionDetailItem.id);
        if (!opened) {
          ffBtn.disabled = true;
          ffBtn.title = "Sin ficha externa disponible";
        }
      });
    }
    if (appBtn) {
      appBtn.addEventListener("click", () => {
        if (!actionDetailItem) return;
        const id = actionDetailItem.player_id || actionDetailItem.id;
        const tab = actionDetailTab;
        closeActionDetail();
        focusPlayer(id, tab, { openSource: false });
      });
    }
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && modal && !modal.hidden) closeActionDetail();
    });
  }

  function cycleClockLabel(data) {
    const cycle =
      (data.cycle_plan && data.cycle_plan.cycle) ||
      ((data.diagnostico_plantilla || {}).market_cycle) ||
      {};
    const hours = cycle.hours_to_end != null ? Number(cycle.hours_to_end) : null;
    if (hours == null || Number.isNaN(hours)) return "";
    if (hours < 1) {
      const mins = Math.max(1, Math.round(hours * 60));
      return `${mins} min para el cierre de ciclo`;
    }
    return `${hours.toFixed(1).replace(".0", "")} h para el cierre de ciclo`;
  }

  function renderCyclePlan(data) {
    const heroRoot = document.getElementById("today-hero");
    const listRoot = document.getElementById("action-queue");
    const countRoot = document.getElementById("today-action-count");
    const hint = document.getElementById("actions-hint");
    if (!heroRoot || !listRoot) return;

    const plan = data.cycle_plan;
    if (!plan) {
      heroRoot.innerHTML = `<article class="cycle-plan-copy">
        <div class="cycle-plan-head">
          <p class="command-label">Ciclo de mercado</p>
          <button type="button" class="flip-toggle" id="flip-mode-toggle" aria-pressed="false">Activar reventa</button>
        </div>
        <h3>Plan de este ciclo</h3>
        <p class="cycle-plan-narrative">Regenera los datos para ver el plan de este ciclo (ventas, listados y pujas).</p>
      </article>`;
      listRoot.innerHTML = "";
      if (countRoot) countRoot.textContent = "—";
      bindFlipToggle(false);
      return;
    }
    const allMoves = Array.isArray(plan.moves) ? plan.moves : [];
    const holds = allMoves.filter((m) => m.kind === "hold_offer");
    const actionable = allMoves.filter((m) => m.kind !== "hold_offer");
    const urgent = actionable.filter(
      (m) => m.kind === "accept_offer" || m.kind === "renew_offer" || m.kind === "decline_offer"
    );
    const toward = actionable.filter((m) => m.closes_gw_target && !urgent.includes(m));
    const rest = actionable.filter((m) => !urgent.includes(m) && !toward.includes(m));
    const flip = plan.flip || {};
    const flipOn = Boolean(flip.enabled);
    const ordered = [...urgent, ...toward, ...rest];
    const moves = flipOn ? ordered : ordered.slice(0, 4);
    const clock = cycleClockLabel(data);
    if (hint) {
      hint.textContent = flipOn
        ? "Reventa: la plantilla congelada no se toca, salvo que metas a alguien a mano. Solo se acepta una oferta si llega al valor de mercado actual más un 3%."
        : clock
          ? `${clock}. Listas ahora; el siguiente ciclo aceptas (≈ VM) y el dinero llega al instante.`
          : "Solo movimientos de este ciclo. Listas ahora; el siguiente aceptas y cobra al instante.";
    }

    const headline = plan.headline || "Plan de este ciclo";
    const narrative =
      plan.narrative ||
      "Este ciclo no hay movimientos de mercado. Plantilla y listados no ofrecen un intercambio rentable ahora.";
    const cons = plan.constraints || {};
    const squadVm = plan.squad_value || (data.kpis || {}).squad_value_trend || {};
    const squadDelta =
      squadVm.delta_5d != null ? pct(Number(squadVm.delta_5d)) : null;

    const flipLabel = flipOn ? "Reventa activa" : "Activar reventa";
    const frozenNote =
      flip.frozen_count != null
        ? `<span>Congelados ${Number(flip.frozen_count)}</span>`
        : "";
    const maxOpen = Number(flip.max_open);
    const openNote =
      Number(flip.open_count) > 0
        ? `<span>En reventa ${Number(flip.open_count)}${maxOpen > 0 ? `/${maxOpen}` : ""}</span>`
        : "";
    heroRoot.innerHTML = `<article class="cycle-plan-copy">
      <div class="cycle-plan-head">
        <p class="command-label">${escapeHtml(clock || "Ciclo de mercado")}</p>
        <button type="button" class="flip-toggle${flipOn ? " is-on" : ""}" id="flip-mode-toggle" aria-pressed="${flipOn ? "true" : "false"}">${escapeHtml(flipLabel)}</button>
      </div>
      <h3>${escapeHtml(headline)}</h3>
      <p class="cycle-plan-narrative">${escapeHtml(narrative)}</p>
      <div class="cycle-plan-meta">
        <span>Plantilla ${Number(cons.squad_size || 0)}/${Number(cons.max_squad || 0)}</span>
        <span>En venta ${Number(cons.listed_count || 0)}/${Number(cons.sale_limit || 0)}</span>
        ${frozenNote}
        ${openNote}
        ${
          Number(cons.holds_count || holds.length)
            ? `<span>Ofertas en cartera ${Number(cons.holds_count || holds.length)}</span>`
            : ""
        }
        ${squadDelta ? `<span class="${Number(squadVm.delta_5d) >= 0 ? "delta-up" : "delta-down"}">VM ${escapeHtml(squadDelta)}</span>` : ""}
      </div>
      ${flipRosterHtml(flipOn ? flip.players : [])}
      ${flipFrozenHtml(flipOn ? flip : {})}
    </article>`;

    const groups = [
      { kinds: ["accept_offer"], label: "Vender", cls: "is-sell" },
      { kinds: ["list_for_sale"], label: "Poner en venta", cls: "is-sell" },
      { kinds: ["unlist"], label: "Quitar de la venta", cls: "is-avoid" },
      { kinds: ["bid"], label: isFixedMarket(data) ? "Fichar" : "Pujar", cls: "is-buy" },
      { kinds: ["clause_bid"], label: "Cláusula", cls: "is-buy" },
      { kinds: ["renew_offer"], label: "Renovar", cls: "is-wait" },
      { kinds: ["decline_offer"], label: "No cerrar", cls: "is-avoid" },
    ];
    const sections = groups
      .map((g) => {
        const items = moves.filter((m) => g.kinds.includes(m.kind || m.action));
        if (!items.length) return "";
        const chips = items
          .map((item) => {
            const rec = tacticalRecord(item);
            const money = item.amount ?? item.bid ?? item.expected_proceeds ?? item.price;
            const dLabel = trendDeltaLabel(item);
            return `<button type="button" class="cycle-move-chip ${g.cls}" data-player-id="${escapeHtml(
              rec.player_id || rec.id || ""
            )}" data-focus-tab="${item.kind === "list_for_sale" || item.kind === "unlist" || item.kind === "accept_offer" || item.kind === "renew_offer" ? "squad" : "market"}">
              ${playerMedia(rec, "is-row")}
              <span class="cycle-move-main">
                <strong>${escapeHtml(item.name || "")}</strong>
                <small>${escapeHtml(item.why || g.label)}</small>
              </span>
              <span class="cycle-move-score">
                ${money != null ? `<span>${formatMoney(money)}</span>` : ""}
                <span class="${trendDeltaClass(item)}">${escapeHtml(dLabel)}</span>
              </span>
            </button>`;
          })
          .join("");
        return `<section class="cycle-move-group">
          <h4>${escapeHtml(g.label)}</h4>
          ${chips}
        </section>`;
      })
      .join("");

    listRoot.innerHTML = sections
      ? sections
      : `<p class="queue-empty">Este ciclo no hay movimientos de mercado.</p>`;
    if (countRoot) {
      const n = moves.length;
      const total = actionable.length;
      if (!n && holds.length) countRoot.textContent = "Ofertas en cartera";
      else if (!n) countRoot.textContent = "Sin movimientos";
      else if (total > n) countRoot.textContent = `${n} de ${total}`;
      else countRoot.textContent = `${n} ${n === 1 ? "movimiento" : "movimientos"}`;
    }
    bindAssetFallbacks(heroRoot);
    bindAssetFallbacks(listRoot);
    bindFlipToggle(flipOn);
    bindFlipRoster();
    bindFlipFrozen();
    listRoot.querySelectorAll(".cycle-move-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-player-id");
        const tab = btn.getAttribute("data-focus-tab") || "market";
        if (!id) return;
        focusPlayer(id, tab);
      });
    });
  }

  function renderTacticalPlan(data) {
    renderCyclePlan(data);
  }

  function renderTodayOpportunities(data) {
    const root = document.getElementById("today-opportunities");
    if (!root) return;
    const priorityOrder = { Alta: 0, Media: 1, Baja: 2 };
    const all = (data.market_opportunities || []).filter(isDailyMarketPlayer);
    const source = all.length ? all : data.market_opportunities || [];
    const picks = [...source]
      .sort((a, b) => {
        const priority = (priorityOrder[a.priority] ?? 9) - (priorityOrder[b.priority] ?? 9);
        if (priority !== 0) return priority;
        return Number(b.priority_score || b.delta_5d || 0) - Number(a.priority_score || a.delta_5d || 0);
      })
      .slice(0, 2);

    if (!picks.length) {
      root.innerHTML = `<p class="queue-empty">${
        isFixedMarket() ? "No hay oportunidades de fichaje ahora." : "No hay oportunidades pujables ahora."
      }</p>`;
      return;
    }

    root.innerHTML = picks
      .map((raw) => {
        const player = tacticalRecord(raw);
        const now = lastPriceDelta(player);
        const delta = now != null ? now : player.delta_5d != null ? Number(player.delta_5d) : null;
        const direction = delta != null ? (delta >= 0 ? "up" : "down") : player.trend || "flat";
        const trendText = trendDeltaLabel(player);
        return `<article class="opportunity-card" data-player-id="${escapeHtml(player.id || player.player_id)}" tabindex="0" role="button">
          <div class="opportunity-top">
            ${playerMedia(player, "is-opportunity")}
            <span class="opportunity-priority">${escapeHtml(player.priority || "Radar")}</span>
          </div>
          <div class="opportunity-identity">
            <span>${escapeHtml(player.position || "—")}</span>
            <h3>${escapeHtml(player.name || "")}</h3>
            <p>${escapeHtml(player.team || "")}</p>
          </div>
          <div class="opportunity-values">
            <div><span>Precio actual</span><strong>${formatMoney(vmPrice(player))}</strong></div>
            <div class="trend-${escapeHtml(direction)}"><span>Tendencia 5d</span><strong>${escapeHtml(trendText)}</strong></div>
          </div>
          <div class="trend-track ${escapeHtml(direction)}" aria-hidden="true"><span></span></div>
        </article>`;
      })
      .join("");
    bindAssetFallbacks(root);
    bindPlayerOpenClicks(root, "market");
  }

  function renderPlaybook(playbook) {
    if (!playbook || !playbook.phase) return "";
    const prioCls = {
      Alta: "badge-alta",
      Media: "badge-duda",
      Baja: "badge-baja",
    };
    const items = (playbook.checklist || [])
      .map((c) => {
        const done = c.status === "done";
        const links = (c.related_player_ids || [])
          .map((id) => {
            const p = findPlayerRecord(id);
            if (!p) return "";
            return `<button type="button" class="player-link playbook-link" data-player-id="${escapeHtml(
              String(id)
            )}">${escapeHtml(p.name || String(id))}</button>`;
          })
          .filter(Boolean)
          .join("");
        return `<li class="playbook-task${done ? " is-done" : ""}">
          <span class="badge ${prioCls[c.priority] || "badge-duda"}">${escapeHtml(
            c.priority || ""
          )}</span>
          <div>
            <strong>${escapeHtml(c.title || "")}</strong>
            ${c.detail ? `<p>${escapeHtml(c.detail)}</p>` : ""}
            ${links ? `<p class="playbook-links">${links}</p>` : ""}
          </div>
        </li>`;
      })
      .join("");
    const warnings = (playbook.warnings || [])
      .map((w) => `<p class="playbook-warning">${escapeHtml(w)}</p>`)
      .join("");
    const jornada =
      playbook.jornada != null
        ? `<span class="playbook-gw">J${escapeHtml(String(playbook.jornada))}</span>`
        : "";
    const mc = playbook.market_cycle || {};
    const mcEnd =
      mc.hours_to_end != null
        ? `<span class="playbook-market-cycle">Mercado: ${escapeHtml(
            String(Math.round(Number(mc.hours_to_end)))
          )}h restantes</span>`
        : "";
    return `<section class="playbook" aria-label="Fase del día">
      <header class="playbook-head">
        ${jornada}
        <h3>${escapeHtml(playbook.phase_label || "")}</h3>
        <span class="playbook-countdown">${escapeHtml(
          playbook.countdown_label || ""
        )} para la jornada</span>
        ${mcEnd}
      </header>
      ${playbook.focus ? `<p class="playbook-focus">${escapeHtml(playbook.focus)}</p>` : ""}
      ${warnings}
      ${items ? `<ul class="playbook-tasks">${items}</ul>` : ""}
    </section>`;
  }

  function renderActionQueue(data) {
    const box = document.getElementById("action-queue");
    if (!box) return;
    const plan = data.action_plan || [];
    const pkg = data.daily_package || {};
    const fixed = isFixedMarket(data);
    const labels = {
      buy_now: { title: fixed ? "Fichar" : "Pujar", cls: "act-buy" },
      lineup: { title: "Once", cls: "act-lineup" },
      clause_bid: { title: "Cláusula", cls: "act-clause" },
      sell: { title: "Vender", cls: "act-sell" },
      avoid: { title: "Evitar", cls: "act-avoid" },
      wait: { title: fixed ? "No fichar hoy" : "No pujar hoy", cls: "act-wait" },
      scout: { title: "Solo vigilar", cls: "act-scout" },
    };
    const roleChip = (role, a) => {
      if (role === "primary_target" || (a && a.is_key_market && role !== "hedge"))
        return `<span class="badge badge-mint">Clave</span>`;
      if (role === "primary") return `<span class="badge badge-mint">Carencia</span>`;
      if (role === "secondary") return `<span class="badge badge-titular">2ª línea</span>`;
      if (role === "hedge")
        return `<span class="badge badge-alta">Hedge</span><span class="badge badge-duda">Si ambos → vende</span>`;
      if (role === "lineup_swap") return `<span class="badge badge-mint">Cambia el once</span>`;
      if (role === "free_slot") return `<span class="badge badge-mint">Abre plaza</span>`;
      if (role === "sell_now") return `<span class="badge badge-titular">Listar ya</span>`;
      if (role === "alt_unfunded") return `<span class="badge badge-baja">Sin caja hedge</span>`;
      if (role === "alt_no_slot") return `<span class="badge badge-baja">Sin plaza</span>`;
      if (role === "alt_if_lost") return `<span class="badge badge-duda">Alt</span>`;
      if (role === "also_good") return `<span class="badge badge-duda">También</span>`;
      if (role === "out_of_budget") return `<span class="badge badge-baja">Fuera de caja</span>`;
      return "";
    };
    const contextNote = (a) => {
      if (a.package_note) return a.package_note;
      if (a.action === "wait") return fixed
        ? "No requiere acción — alternativa o sin urgencia de fichaje"
        : "No requiere acción — alternativa o sin urgencia de puja";
      if (a.action === "scout") return "Solo contexto — mirar, no comprar aún";
      if (a.action === "lineup") return a.package_note || "Cambia el once Mister";
      if (a.action === "avoid") return "No fichar — lesión/sanción u otra alerta";
      return "";
    };

    const playbookHtml = renderPlaybook(data.daily_playbook);

    if (!plan.length) {
      box.innerHTML =
        playbookHtml + `<p class="queue-empty">Sin acciones de mercado claras hoy.</p>`;
      bindPlayerOpenClicks(box.querySelector(".playbook"), "market");
      return;
    }

    const fp = data.funding_plan || {};
    const nBuys = Number(pkg.n_buys != null ? pkg.n_buys : (pkg.hedges || []).length + (pkg.primary ? 1 : 0) + (pkg.secondary ? 1 : 0));
    const cupoChip =
      pkg.max_squad != null
        ? ` · cupo <strong>${escapeHtml(
            String(pkg.squad_size != null ? pkg.squad_size : "?")
          )}/${escapeHtml(String(pkg.max_squad))}</strong>${
            pkg.free_slots != null ? ` (${escapeHtml(String(pkg.free_slots))} libres)` : ""
          }`
        : "";
    const hedgeNames = (pkg.hedges || [])
      .map((h) => h && h.name)
      .filter(Boolean)
      .slice(0, 2);
    const slotSellNames = (pkg.slot_sells || [])
      .map((s) => s && s.name)
      .filter(Boolean)
      .slice(0, 2);
    const packageHint =
      pkg.primary || (pkg.slot_sells || []).length || nBuys
        ? `<p class="queue-package-hint">${
            nBuys ? `<strong>${escapeHtml(String(nBuys))}</strong> fichaje(s)` : "Hoy"
          }${cupoChip}${
            slotSellNames.length
              ? ` · vender ${slotSellNames
                  .map((n) => `<strong>${escapeHtml(n)}</strong>`)
                  .join(", ")}`
              : ""
          }${
            hedgeNames.length
              ? ` · hedge ${hedgeNames.map((n) => `<strong>${escapeHtml(n)}</strong>`).join(", ")}`
              : ""
          } · gasto ~${formatMoney(pkg.spend_cap)} · queda ~${formatMoney(
            pkg.residual_after
          )}</p>`
        : pkg.note
          ? `<p class="queue-package-hint">${escapeHtml(pkg.note)}${cupoChip ? cupoChip.replace(/^ · /, " · ") : ""}</p>`
          : "";
    const fundingHint =
      fp.shortfall != null && Number(fp.shortfall) > 0
        ? `<p class="queue-funding-hint">Faltan ~${formatMoney(fp.shortfall)} para los fichajes de hoy${
            (fp.primary_targets || []).length
              ? ` · ${(fp.primary_targets || [])
                  .slice(0, 2)
                  .map((t) => escapeHtml(t.name || ""))
                  .join(", ")}`
              : ""
          }${
            ` · ventas: caja en ~${fp.cash_lag_hours != null ? Number(fp.cash_lag_hours) : 48}h (no hoy)`
          }</p>`
        : "";
    const liquidityNote =
      fp.liquidity_note && fp.shortfall != null && Number(fp.shortfall) > 0
        ? `<p class="queue-funding-hint queue-liquidity-note">${escapeHtml(fp.liquidity_note)}</p>`
        : "";

    const lineupMoves = plan.filter((a) => a.action === "lineup");
    const buyRoles = ["primary", "primary_target", "secondary", "hedge"];
    const slotSells = plan.filter((a) => a.queue_role === "free_slot" && a.action === "sell");
    const packageBuys = plan.filter(
      (a) =>
        buyRoles.includes(a.queue_role) ||
        (a.action === "buy_now" && a.alt_for && a.package_note && /hedge/i.test(a.package_note))
    );
    const otherSells = plan.filter(
      (a) => a.action === "sell" && a.queue_role !== "free_slot"
    );
    const clauses = plan.filter(
      (a) => a.action === "clause_bid" && a.affordable !== false
    );
    // Haz esto hoy: cupo → pujas → ventas → cláusulas
    const doToday = [...lineupMoves, ...slotSells, ...packageBuys, ...otherSells, ...clauses];
    const doTodayIds = new Set(
      doToday.map((a) => String(a.player_id || "") + ":" + (a.action || ""))
    );
    const contextAll = plan.filter((a) => {
      const key = String(a.player_id || "") + ":" + (a.action || "");
      if (doTodayIds.has(key)) return false;
      return ["wait", "scout", "avoid"].includes(a.action) || a.queue_role === "aspirational_watch";
    });
    // Siempre visibles: waits del mercado ligados a la cola (alts / sin caja / sin plaza)
    const relatedWaits = contextAll
      .filter((a) => {
        if (a.action !== "wait" || !a.on_daily_market) return false;
        return ["alt_if_lost", "alt_unfunded", "alt_no_slot"].includes(a.queue_role);
      })
      .slice(0, 5);
    const relatedIds = new Set(
      relatedWaits.map((a) => String(a.player_id || "") + ":" + (a.action || ""))
    );
    const context = contextAll.filter((a) => {
      const key = String(a.player_id || "") + ":" + (a.action || "");
      return !relatedIds.has(key);
    });

    const renderItem = (a, rankLabel, opts = {}) => {
      const meta = labels[a.action] || { title: a.action || "Acción", cls: "act-wait" };
      const tab =
        a.action === "sell" || a.action === "lineup"
          ? "squad"
          : a.action === "clause_bid" || a.action === "scout"
            ? "radar"
            : "market";
      const rivals = (a.rival_targets || [])
        .map((t) => t.team_name)
        .filter(Boolean)
        .slice(0, 2)
        .join(", ");
      const money =
        a.action === "clause_bid" && a.clause != null
          ? formatMoney(a.clause)
          : a.action === "sell"
            ? formatMoney(
                a.list_at != null
                  ? a.list_at
                  : a.expected_proceeds != null
                    ? a.expected_proceeds
                    : a.price
              )
            : a.bid != null
              ? formatMoney(a.bid)
              : "";
      const noteText = opts.muted ? contextNote(a) : a.package_note || "";
      const primaryChips = [
        roleChip(a.queue_role, a),
        riskBadge(a.wait_risk || a.sell_risk),
        budgetBadge(a.budget_fit),
        fundingChip(a),
        sellSettlementBadge(a),
        sellInstantAltBadge(a),
        coverageChips(a),
        a.action === "scout" ? `<span class="badge badge-duda">Ver cláusula</span>` : "",
        a.is_key_market ? `<span class="badge badge-alta">Mercado clave</span>` : "",
        a.listed_by_rival
          ? `<span class="badge badge-titular" title="Rival lo pone a la venta (puja de mercado, no cláusula)">En venta${
              a.listed_by_name ? " · " + escapeHtml(a.listed_by_name) : ""
            }</span>`
          : "",
        a.trade_asset_score != null && Number(a.trade_asset_score) >= 12
          ? `<span class="badge badge-titular">Trueque</span>`
          : "",
        a.appreciation_play
          ? `<span class="badge badge-mint" title="Sube de valor con perspectiva de minutos — flip / activo oportunidad">Revalorización</span>`
          : "",
      ]
        .filter(Boolean)
        .join("");
      const secondaryChips = [
        sellReasonBadge(a.sell_reason),
        a.fills_structural && a.structural_label
          ? `<span class="badge badge-mint">${escapeHtml(a.structural_label)}</span>`
          : a.fills_need
            ? `<span class="badge badge-duda">Carencia</span>`
            : "",
        a.in_lineup ? `<span class="badge badge-once">Once</span>` : "",
        a.plays_little || (a.lineup_pct != null && Number(a.lineup_pct) < 40)
          ? `<span class="badge badge-baja-ext">Pocos min</span>`
          : a.lineup_pct != null
            ? `<span class="badge badge-duda">Titular ${Math.round(Number(a.lineup_pct))}%</span>`
            : "",
        a.mister_avg != null || a.points != null ? scoringLine(a) : "",
        ffAvgAppsBadge(a),
        a.value_note
          ? `<span class="badge badge-duda" title="${escapeHtml(a.value_note)}">VM</span>`
          : "",
        a.target_tier === "aspirational" || a.budget_fit === "blocked"
          ? `<span class="badge badge-baja">Fuera de caja</span>`
          : "",
        pointsTrendBadge(a.points_trend),
      ]
        .filter(Boolean)
        .join("");
      const muted = Boolean(opts.muted);
      const topCls = ["primary", "primary_target", "secondary", "hedge", "free_slot", "sell_now", "lineup_swap"].includes(
        a.queue_role
      )
        ? " is-top"
        : a.action === "sell" || a.action === "buy_now" || a.action === "clause_bid" || a.action === "lineup"
          ? " is-top"
          : "";
      const rankDisplay = rankLabel != null ? String(rankLabel) : "·";
      return `<button type="button" class="queue-item ${meta.cls}${topCls}${
        muted ? " is-covered" : ""
      }${opts.hidden ? " is-collapsed-extra" : ""}" role="listitem" data-focus-id="${escapeHtml(
        a.player_id
      )}" data-focus-tab="${tab}" ${opts.hidden ? "hidden" : ""} aria-label="${escapeHtml(
        meta.title
      )} ${escapeHtml(a.name || "")}">
          <span class="queue-rank" aria-hidden="true">${escapeHtml(rankDisplay)}</span>
          <span class="player-monogram queue-monogram" aria-hidden="true">${playerMonogram(a.name)}</span>
          <div class="queue-body">
            <div class="queue-primary">
              <div class="queue-headline">
                <span class="queue-action">${escapeHtml(meta.title)}</span>
                <span class="queue-name">${escapeHtml(a.name || "")}</span>
              </div>
              ${money ? `<span class="queue-money">${money}</span>` : ""}
            </div>
            ${noteText ? `<p class="queue-package-note">${escapeHtml(noteText)}</p>` : ""}
            ${a.why ? `<p class="queue-why">${escapeHtml(a.why)}</p>` : ""}
            ${
              a.action === "sell" && a.instant_alt && a.instant_alt.note
                ? `<p class="queue-meta">${escapeHtml(a.instant_alt.note)}</p>`
                : ""
            }
            ${
              (!fixed && rivals) || a.compared_to
                ? `<p class="queue-meta">${[
                    a.compared_to ? `Mejora a ${escapeHtml(a.compared_to)}` : "",
                    !fixed && rivals ? `Interesados: ${escapeHtml(rivals)}` : "",
                  ]
                    .filter(Boolean)
                    .join(" · ")}</p>`
                : ""
            }
            ${
              primaryChips || secondaryChips
                ? `<div class="queue-chips">
              <span class="queue-chips-main">${primaryChips}</span>
              ${secondaryChips ? `<span class="queue-chips-more">${secondaryChips}</span>` : ""}
            </div>`
                : ""
            }
          </div>
        </button>`;
    };

    const section = (title, items, rankMode, subtitle) => {
      if (!items.length) return "";
      let n = 0;
      const body = items
        .map((a) => {
          if (rankMode === "numbered") {
            n += 1;
            return renderItem(a, n);
          }
          return renderItem(a, null, { muted: rankMode === "muted" });
        })
        .join("");
      return `<div class="queue-section">
        <h3 class="queue-section-title">${escapeHtml(title)}</h3>
        ${
          subtitle
            ? `<p class="queue-section-hint">${escapeHtml(subtitle)}</p>`
            : ""
        }
        ${body}
      </div>`;
    };

    const CONTEXT_PREVIEW = 0; // colapsado por defecto
    const hasMore = context.length > CONTEXT_PREVIEW;
    const expanded = queueExpanded || !hasMore;
    const contextVisible = expanded ? context : context.slice(0, CONTEXT_PREVIEW);
    const contextHidden = expanded ? [] : context.slice(CONTEXT_PREVIEW);

    const toggleHtml = hasMore
      ? `<button type="button" class="queue-expand-btn" id="queue-expand-btn" aria-expanded="${
          expanded ? "true" : "false"
        }">${
          expanded
            ? `Ocultar contexto`
            : `Ver contexto del mercado (${context.length}: ${
                fixed ? "no fichar" : "no pujar"
              } / vigilar / evitar)`
        }</button>`
      : "";

    box.className = "action-queue-list" + (expanded ? " is-expanded" : "");
    box.setAttribute("role", "list");
    box.innerHTML =
      playbookHtml +
      packageHint +
      fundingHint +
      liquidityNote +
      section(
        "Haz esto hoy",
        doToday,
        "numbered",
        fixed
          ? "Fichajes, ventas y cláusulas que puedes ejecutar en Mister ahora"
          : "Pujas, ventas y cláusulas que puedes ejecutar en Mister ahora"
      ) +
      section(
        fixed ? "No fichar hoy (relacionados)" : "No pujar hoy (relacionados)",
        relatedWaits,
        "muted",
        fixed
          ? "Alts del mismo puesto / sin caja / sin plaza — no fichar ahora"
          : "Alts del mismo puesto / sin caja / sin plaza — no pujar ahora"
      ) +
      (expanded
        ? section(
            "Contexto del mercado",
            contextVisible,
            "muted",
            "No requiere acción hoy — vigilantes, evitar, u otras alternativas"
          )
        : "") +
      contextHidden.map((a) => renderItem(a, null, { muted: true, hidden: true })).join("") +
      toggleHtml;

    box.querySelectorAll("[data-focus-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        focusPlayer(btn.getAttribute("data-focus-id"), btn.getAttribute("data-focus-tab") || "market");
      });
    });
    bindPlayerOpenClicks(box.querySelector(".playbook"), "market");

    const expandBtn = document.getElementById("queue-expand-btn");
    if (expandBtn) {
      expandBtn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        queueExpanded = !queueExpanded;
        renderActionQueue(data);
        const again = document.getElementById("queue-expand-btn");
        if (again) again.focus();
      });
    }
  }

  function renderMarket() {
    updateMarketScopeUi();
    const tbody = document.querySelector("#table-market tbody");
    const cards = document.getElementById("market-cards");
    const f = getFilters();
    const rows = sortRows("market", marketUniverse().filter((p) => matchPlayer(p, f)));
    const emptyMsg =
      marketScope === "today"
        ? "Sin jugadores en el mercado de hoy con estos filtros."
        : "Sin resultados con estos filtros.";
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="${isFixedMarket() ? 11 : 12}" class="text-slate-500">${emptyMsg}</td></tr>`;
      if (cards) cards.innerHTML = `<p class="empty-state">${emptyMsg}</p>`;
      return;
    }
    tbody.innerHTML = rows
      .map((p) => {
        return `<tr data-player-id="${escapeHtml(p.id)}" class="player-row is-clickable" title="Abrir ficha FF / fuente" role="link" tabindex="0">
          <td>
            <div class="font-medium text-white player-name-link">${escapeHtml(p.name)}</div>
            <div class="text-xs text-slate-500">${escapeHtml(p.team || "")}</div>
          </td>
          <td>${posChip(p.position)}</td>
          <td>${externalStatusBadge(p)}</td>
          <td>${signalChips(p)} ${ffAvgLine(p)}</td>
          <td>${gameweekCell(p)}</td>
          <td class="text-slate-300 text-xs">${escapeHtml(p.category_label || p.category || "")}</td>
          <td>${formatMoney(vmPrice(p))}</td>
          <td class="${trendDeltaClass(p)}">${escapeHtml(trendDeltaLabel(p))}</td>
          <td>${fotmobCell(p)}</td>
          <td class="text-mint-400 font-medium">${formatMoney(p.puja_recomendada)}</td>
          ${isFixedMarket() ? "" : `<td>${formatMoney(p.puja_techo)}</td>`}
          <td>${priorityBadge(p.priority)}</td>
        </tr>`;
      })
      .join("");
    if (cards) {
      cards.innerHTML = rows
        .map((p) => {
          const rec = tacticalRecord(p);
          return tacticalCard(rec, {
            kicker: escapeHtml(p.position || "—"),
            badge: priorityBadge(p.priority),
            sub: escapeHtml(p.team || ""),
            meta: `${externalStatusBadge(p)}${ffAvgLine(p)}${signalChips(p)}${fixtureChip(p)}`,
            stats:
              tacticalStat("Precio", formatMoney(vmPrice(p))) +
              tacticalStat(isFixedMarket() ? "Fichaje" : "Puja", formatMoney(p.puja_recomendada), "is-acid") +
              tacticalStat("Δ", trendDeltaLabel(p), trendDeltaClass(p)) +
              tacticalStat("xPts", p.xpts != null ? Number(p.xpts).toFixed(1) : "—"),
          });
        })
        .join("");
      bindAssetFallbacks(cards);
    }
    bindPlayerOpenClicks(tbody, "market");
    bindPlayerOpenClicks(cards, "market");
  }

  function renderSquadHealth() {
    const diag = DATA.diagnostico_plantilla;
    const scoreEl = document.getElementById("health-score");
    const barsEl = document.getElementById("budget-bars");
    const linesEl = document.getElementById("line-status");
    const tipsEl = document.getElementById("health-tips");
    if (!scoreEl || !barsEl || !linesEl || !tipsEl) return;

    if (!diag) {
      scoreEl.textContent = "—";
      barsEl.innerHTML = "";
      linesEl.innerHTML = "";
      tipsEl.innerHTML = `<p class="text-slate-500 text-sm">Sin diagnóstico estructural todavía. Regenera los datos.</p>`;
      return;
    }

    const score = Number(diag.salud_score ?? 0);
    scoreEl.textContent = String(score);
    scoreEl.className = `health-score ${
      score >= 75 ? "health-good" : score >= 50 ? "health-mid" : "health-bad"
    }`;
    const preseason = (diag.points_phase || "") === "preseason";
    const breakdown = Array.isArray(diag.salud_breakdown) ? diag.salud_breakdown : [];
    let bdEl = document.getElementById("health-breakdown");
    if (!bdEl) {
      bdEl = document.createElement("div");
      bdEl.id = "health-breakdown";
      bdEl.className = "health-breakdown";
      barsEl.parentNode.insertBefore(bdEl, barsEl);
    }
    bdEl.innerHTML = breakdown.length
      ? breakdown
          .map((b) => {
            const max = Number(b.max) || 1;
            const val = Math.max(0, Math.min(max, Number(b.score) || 0));
            const ratio = val / max;
            const tone = ratio >= 0.8 ? "good" : ratio >= 0.5 ? "mid" : "bad";
            return `<div class="health-bd-row">
              <span class="health-bd-label">${escapeHtml(b.label || "")}</span>
              <span class="health-bd-track"><span class="health-bd-fill is-${tone}" style="width:${Math.round(
                ratio * 100
              )}%"></span></span>
              <span class="health-bd-score">${val}/${max}</span>
              <span class="health-bd-why">${escapeHtml(b.why || "")}</span>
            </div>`;
          })
          .join("")
      : "";

    const fin = diag.financiero || {};
    const dist = fin.budget_distribution || {};
    const segments = [
      ["estrellas_top", "var(--mint)", dist.estrellas_top],
      ["titulares_medios", "#38bdf8", dist.titulares_medios],
      ["banquillo_parches", "#fb923c", dist.banquillo_parches],
    ];
    barsEl.innerHTML = `
      <div class="budget-meta">
        <span>Plantilla ${formatMoney(fin.valor_plantilla)} · Saldo ${formatMoney(fin.saldo)}${
          (() => {
            const trend = (DATA.cycle_plan && DATA.cycle_plan.squad_value) || (DATA.kpis || {}).squad_value_trend || {};
            if (trend.delta_5d == null) return "";
            const d = Number(trend.delta_5d);
            return ` · <span class="${d >= 0 ? "delta-up" : "delta-down"}">Δ5d ${pct(d)}</span>`;
          })()
        }</span>
        <span class="text-mint-400">Total equipo ${formatMoney(fin.valor_total_equipo)}</span>
      </div>
      <div class="budget-track" role="img" aria-label="Distribución del valor de plantilla">
        ${segments
          .map(([, color, seg]) => {
            const pct = Math.max(0, Number(seg?.pct) || 0);
            if (pct <= 0) return "";
            return `<div class="budget-seg" style="width:${pct}%;background:${color}" title="${escapeHtml(
              seg?.label || ""
            )}: ${pct}%"></div>`;
          })
          .join("")}
      </div>
      <ul class="budget-legend">
        ${segments
          .map(
            ([, color, seg]) => `<li>
            <span class="legend-dot" style="background:${color}"></span>
            <span>${escapeHtml(seg?.label || "—")}</span>
            <strong>${Number(seg?.pct) || 0}%</strong>
            <span class="text-slate-500">${formatMoney(seg?.value)}</span>
          </li>`
          )
          .join("")}
      </ul>
      ${
        fin.top_check && preseason
          ? `<p class="budget-note">${escapeHtml(fin.top_check.message || "")}${
              fin.top_check.basis === "ff_mister_mixto" ? " · Base: FF Mister Mixto" : ""
            }</p>`
          : ""
      }
      ${
        (fin.top_players || []).length && preseason
          ? `<ul class="top-players-list">${(fin.top_players || [])
              .slice(0, 6)
              .map((tp) => {
                const avg = tp.ff_mister_avg != null ? Number(tp.ff_mister_avg).toFixed(1) : "—";
                const why = tp.top_reason ? ` · ${escapeHtml(tp.top_reason)}` : "";
                return `<li><strong>${escapeHtml(tp.name || "")}</strong> · FF ${avg}${why}</li>`;
              })
              .join("")}</ul>`
          : ""
      }
    `;

    const lineas = diag.lineas || {};
    const labels = { GK: "Portería", DF: "Defensa", MF: "Medio", FW: "Delantera" };
    const covBadge = (cov) => {
      if (cov === "critical") return ["badge-alta", "critical", "Crítica"];
      if (cov === "thin") return ["badge-media", "thin", "Justa"];
      return ["badge-mint", "ok", "OK"];
    };
    linesEl.innerHTML = ["GK", "DF", "MF", "FW"]
      .map((pos) => {
        const L = lineas[pos] || {};
        const cov = L.coverage || (L.status === "critical" ? "critical" : L.status === "warning" ? "thin" : "ok");
        const [badgeCls, covKey, covLabel] = covBadge(cov);
        const starters = L.starters_real ?? L.starters ?? 0;
        const starterTgt = L.starters_target ?? { GK: 1, DF: 3, MF: 3, FW: 2 }[pos];
        const alts = L.alternates || [];
        const ideal = L.ideal_count ?? { GK: 2, DF: 5, MF: 5, FW: 3 }[pos];
        const usable = L.usable_count ?? starters + (L.alternates_count || alts.length);
        const altHtml = alts.length
          ? `<ul class="line-alts">${alts
              .slice(0, 3)
              .map((a) => {
                const pct =
                  a.lineup_pct != null
                    ? `${Math.round(Number(a.lineup_pct))}%`
                    : a.lineup_prob != null
                      ? `${Math.round(Number(a.lineup_prob) * 100)}%`
                      : "—";
                return `<li><span>${escapeHtml(a.name || "")}</span><span>${pct} · ${formatMoney(
                  a.price
                )}</span></li>`;
              })
              .join("")}</ul>`
          : `<p class="line-depth">Sin alternativas usables</p>`;
        return `<div class="line-chip status-${covKey}">
          <div class="line-chip-top">
            <span>${labels[pos]}</span>
            <span class="badge ${badgeCls}">${covLabel}</span>
          </div>
          <p>${escapeHtml(L.xi_slot_message || L.message || "—")}</p>
          <p class="line-depth">Titulares ${starters}/${starterTgt} · útiles ${usable}/${ideal}</p>
          ${altHtml}
        </div>`;
      })
      .join("");

    const parches = diag.parches || {};
    const allTips = diag.consejos || [];
    const okTips = allTips.filter((t) => (t.level || "suggestion") === "ok");
    const tips = allTips.filter((t) => (t.level || "suggestion") !== "ok").slice(0, 4);
    const levelClass = { ok: "tip-ok", suggestion: "tip-suggestion", alert: "tip-alert" };
    const levelIcon = { ok: "Acierto", suggestion: "Sugerencia", alert: "Alerta" };
    const patchTone =
      parches.status === "ok" ? "ok" : parches.status === "critical" ? "alert" : "suggestion";
    tipsEl.innerHTML =
      (parches.message && parches.status === "critical"
        ? `<div class="tip-card tip-${patchTone}">
            <div class="tip-label">Parches · ${parches.count ?? 0}/${parches.ideal ?? 3}</div>
            <p>${escapeHtml(parches.message)}</p>
          </div>`
        : "") +
      (tips.length
        ? tips
            .map((t) => {
              const lv = t.level || "suggestion";
              return `<article class="tip-card ${levelClass[lv] || "tip-suggestion"}" ${
                (t.related_player_ids || [])[0]
                  ? `data-focus-id="${escapeHtml((t.related_player_ids || [])[0])}" role="button" tabindex="0"`
                  : ""
              }>
            <div class="tip-label">${levelIcon[lv] || "Nota"} · ${escapeHtml(t.title || "")}</div>
            <p>${escapeHtml(t.message || "")}</p>
          </article>`;
            })
            .join("")
        : `<p class="text-slate-500 text-sm">Sin carencias: nada que corregir.</p>`) +
      (okTips.length
        ? `<p class="tip-ok-summary">Bien: ${okTips.map((t) => escapeHtml(t.title || "")).join(" · ")}</p>`
        : "");

    tipsEl.querySelectorAll("[data-focus-id]").forEach((el) => {
      const go = () => focusPlayer(el.getAttribute("data-focus-id"), "squad");
      el.addEventListener("click", go);
      el.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") go();
      });
    });
  }

  function renderSquad() {
    renderSquadHealth();
    const diagnosis = DATA.squad_diagnosis || {};
    const alertsBox = document.getElementById("squad-alerts");
    // Las alertas estructurales ya están en el panel de salud: aquí solo bajas y avisos propios.
    const seenAlert = new Set();
    const alerts = (diagnosis.alerts || []).filter((a) => {
      if (a.source === "structural" || seenAlert.has(a.message)) return false;
      seenAlert.add(a.message);
      return true;
    });
    alertsBox.innerHTML = alerts.length
      ? alerts
          .map(
            (a) => `<div class="badge ${a.level === "critical" ? "badge-critical" : "badge-warning"} !text-xs !normal-case !tracking-normal !px-3 !py-2 !rounded-lg">
              ${escapeHtml(a.message)}
            </div>`
          )
          .join("")
      : "";

    const f = getFilters();
    const tbody = document.querySelector("#table-squad tbody");
    const cards = document.getElementById("squad-cards");
    const rows = sortRows(
      "squad",
      (DATA.me?.squad || []).filter((p) => matchPlayer(p, f))
    );
    tbody.innerHTML = rows.length
      ? rows
          .map(
            (p) => `<tr data-player-id="${escapeHtml(p.id)}" class="player-row is-clickable" title="Abrir ficha FF / fuente" role="link" tabindex="0">
              <td>
                <div class="font-medium text-white player-name-link">${escapeHtml(p.name)} ${clauseRankBadge(p)}</div>
                <div class="text-xs text-slate-500">${escapeHtml(p.team || "")}</div>
              </td>
              <td>${posChip(p.position)}</td>
              <td>${formatMoney(p.price)}</td>
              <td class="${trendDeltaClass(p)}">${escapeHtml(trendDeltaLabel(p))}${
                p.decelerating ? ` <span class="text-xs text-amber-400">frena</span>` : ""
              }</td>
              <td>${formCell(p)}</td>
              <td>${p.xpts != null ? Number(p.xpts).toFixed(1) : "—"}</td>
              <td>${p.lineup_prob != null ? `${Math.round(Number(p.lineup_prob) * 100)}%` : "—"}</td>
              <td>${externalStatusBadge(p)} ${signalChips(p)}</td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="8" class="text-slate-500">Sin resultados.</td></tr>`;
    if (cards) {
      const lineLabels = { GK: "Portería", DF: "Defensa", MF: "Medio", FW: "Delantera" };
      const grouped = { GK: [], DF: [], MF: [], FW: [] };
      rows.forEach((p) => {
        (grouped[p.position] || grouped.MF).push(p);
      });
      const sections = ["GK", "DF", "MF", "FW"].filter((pos) => grouped[pos].length);
      cards.innerHTML = sections.length
        ? sections
            .map((pos) => {
              const list = grouped[pos];
              return `<section class="tactical-line-group">
                <header class="tactical-line-head">
                  <h3>${lineLabels[pos]}</h3>
                  <span>${list.length}</span>
                </header>
                <div class="tactical-card-grid">${list
                  .map((p) => {
                    const rec = tacticalRecord(p);
                    return tacticalCard(rec, {
                      kicker: escapeHtml(p.position || "—"),
                      badge: `${externalStatusBadge(p)} ${clauseRankBadge(p)}`,
                      sub: escapeHtml(p.team || ""),
                      meta: `${signalChips(p)}`,
                      stats:
                        tacticalStat("Valor", formatMoney(p.price)) +
                        tacticalStat("Media", formPlain(p)) +
                        tacticalStat("xPts", p.xpts != null ? Number(p.xpts).toFixed(1) : "—") +
                        tacticalStat(
                          "Once",
                          p.lineup_prob != null ? `${Math.round(Number(p.lineup_prob) * 100)}%` : "—"
                        ),
                    });
                  })
                  .join("")}</div>
              </section>`;
            })
            .join("")
        : `<p class="empty-state">Sin resultados.</p>`;
      bindAssetFallbacks(cards);
      bindPlayerOpenClicks(cards, "squad");
    }
    bindPlayerOpenClicks(tbody, "squad");
  }

  function renderRadar() {
    const f = getFilters();
    const clausesOn = ((DATA.league || {}).rules || {}).clauses !== false && !isFixedMarket(DATA);
    const clausePanel = document.getElementById("clauses-ranking-panel");
    const clauseBody = document.querySelector("#table-clauses-ranking tbody");
    const clauseCards = document.getElementById("clauses-ranking-cards");
    const stolen = clausesOn
      ? sortRows(
          "clauses",
          (DATA.clauses_ranking || []).filter((p) => matchPlayer(p, f))
        )
      : [];
    if (clausePanel) clausePanel.hidden = !clausesOn || !(DATA.clauses_ranking || []).length;
    if (clauseBody) {
      clauseBody.innerHTML = stolen.length
        ? stolen
            .map(
              (p) => `<tr data-player-id="${escapeHtml(p.id || p.player_id)}" class="player-row is-clickable" title="Abrir ficha FF / fuente" role="link" tabindex="0">
            <td class="text-slate-400">${p.clause_rank ?? "—"}</td>
            <td>
              <div class="font-medium text-white player-name-link">${escapeHtml(p.name)}</div>
              <div class="text-xs text-slate-500">${escapeHtml(p.team || "")}</div>
            </td>
            <td>${posChip(p.position)}</td>
            <td>${clausesOwnerBadge(p)} <span class="text-slate-400 text-xs">${escapeHtml(clausesOwnerLabel(p))}</span></td>
            <td>${p.clause_known && p.clause != null ? formatMoney(p.clause) : "—"}</td>
            <td>${formatMoney(p.market_value || p.price)}</td>
          </tr>`
            )
            .join("")
        : `<tr><td colspan="6" class="text-slate-500">Sin ranking de cláusulas con estos filtros.</td></tr>`;
    }
    if (clauseCards) {
      clauseCards.innerHTML = stolen.length
        ? stolen
            .map((p) => {
              const rec = tacticalRecord(p);
              const mineNote =
                p.owner_kind === "mine" && clauseRankProtects(p)
                  ? "Protégelo: sube la cláusula o usa el blindaje."
                  : "";
              return tacticalCard(rec, {
                kicker: `Top ${p.clause_rank ?? "—"}`,
                badge: `<span class="tactical-card-badges">${posChip(p.position)}${clausesOwnerBadge(p)}</span>`,
                sub: escapeHtml(`${p.team || "—"} · ${clausesOwnerLabel(p)}`),
                stats:
                  tacticalStat(
                    "Cláusula",
                    p.clause_known && p.clause != null ? formatMoney(p.clause) : "—",
                    "is-acid"
                  ) + tacticalStat("Valor", formatMoney(p.market_value || p.price)),
                note: mineNote,
              });
            })
            .join("")
        : `<p class="empty-state">Sin ranking de cláusulas con estos filtros.</p>`;
      bindAssetFallbacks(clauseCards);
    }

    const upBody = document.querySelector("#table-rival-upgrades tbody");
    const upCards = document.getElementById("upgrade-cards");
    const ups = sortRows(
      "upgrades",
      (DATA.rival_upgrades || []).filter((p) => {
        const fake = { name: p.name, position: p.position, team: p.owner_team, price: p.market_value };
        return matchPlayer(fake, f);
      })
    );
    if (upBody) {
      upBody.innerHTML = ups.length
        ? ups
            .map(
              (u) => `<tr data-player-id="${escapeHtml(u.player_id)}" class="player-row is-clickable" title="Abrir ficha FF / fuente" role="link" tabindex="0">
            <td>
              <div class="font-medium text-white player-name-link">${escapeHtml(u.name)}</div>
              ${u.compared_to ? `<div class="text-xs text-mint-500/80">Mejora a ${escapeHtml(u.compared_to)}</div>` : ""}
            </td>
            <td>${posChip(u.position)}</td>
            <td>${escapeHtml(u.owner_team || "")} <span class="text-slate-500">#${u.owner_rank ?? "—"}</span></td>
            <td>${formatMoney(u.market_value)}</td>
            <td>${scoringLine(u)}</td>
            <td>${pointsTrendBadge(u.points_trend)}</td>
            <td>${u.clause_known && u.clause != null ? formatMoney(u.clause) : "—"}</td>
            <td><span class="badge ${u.action === "clause_bid" ? "badge-mint" : "badge-duda"}">${escapeHtml(
              u.action === "clause_bid" ? "Cláusula" : "Vigilar"
            )}</span></td>
            <td class="text-xs text-slate-400">${escapeHtml(u.why || "")}</td>
          </tr>`
            )
            .join("")
        : `<tr><td colspan="9" class="text-slate-500">Sin upgrades claros en rivales hoy.</td></tr>`;
    }
    if (upCards) {
      upCards.innerHTML = ups.length
        ? ups
            .map((u) => {
              const rec = tacticalRecord({ ...u, id: u.player_id, team: u.owner_team });
              return tacticalCard(rec, {
                kicker: escapeHtml(u.position || "—"),
                badge: `<span class="badge ${u.action === "clause_bid" ? "badge-mint" : "badge-duda"}">${
                  u.action === "clause_bid" ? "Cláusula" : "Vigilar"
                }</span>`,
                sub: escapeHtml(`${u.owner_team || "Rival"} · #${u.owner_rank ?? "—"}`),
                meta: `${scoringLine(u)}${pointsTrendBadge(u.points_trend)}${
                  u.compared_to ? `<span class="tactical-card-compare">Mejora a ${escapeHtml(u.compared_to)}</span>` : ""
                }`,
                stats:
                  tacticalStat("Valor", formatMoney(u.market_value)) +
                  tacticalStat(
                    "Cláusula",
                    u.clause_known && u.clause != null ? formatMoney(u.clause) : "—",
                    "is-acid"
                  ),
                note: u.why ? escapeHtml(u.why) : "",
              });
            })
            .join("")
        : `<p class="empty-state">Sin upgrades claros en rivales hoy.</p>`;
      bindAssetFallbacks(upCards);
    }

    const freeBody = document.querySelector("#table-free tbody");
    const freeCards = document.getElementById("free-cards");
    const free = sortRows(
      "free",
      (DATA.free_agents_top || []).filter((p) => matchPlayer(p, f))
    );
    const freeNote = (DATA.meta && DATA.meta.free_agents_note) || null;
    const freeEmpty = escapeHtml(freeNote || "Sin libres TOP con estos filtros.");
    if (freeBody) {
      freeBody.innerHTML = free.length
        ? free
            .map(
              (p) => `<tr data-player-id="${escapeHtml(p.id)}" class="player-row is-clickable" title="Abrir ficha FF / fuente" role="link" tabindex="0">
          <td>
            <div class="font-medium text-white player-name-link">${escapeHtml(p.name)}</div>
            <div class="text-xs text-slate-500">${escapeHtml(p.team || "")}</div>
          </td>
          <td>${posChip(p.position)}</td>
          <td>${formatMoney(p.price)}</td>
          <td>${p.avg_ppg != null ? Number(p.avg_ppg).toFixed(1) : "—"}</td>
          <td>${p.reliability != null ? Number(p.reliability).toFixed(2) : "—"}</td>
          <td class="text-mint-400">${p.roi_ppg_per_million != null ? Number(p.roi_ppg_per_million).toFixed(2) : "—"}</td>
        </tr>`
            )
            .join("")
        : `<tr><td colspan="6" class="text-slate-500">${freeEmpty}</td></tr>`;
    }
    if (freeCards) {
      freeCards.innerHTML = free.length
        ? free
            .map((p) => {
              const rec = tacticalRecord(p);
              return tacticalCard(rec, {
                kicker: escapeHtml(p.position || "—"),
                badge: `<span class="badge badge-mint">Libre</span>`,
                sub: escapeHtml(p.team || ""),
                stats:
                  tacticalStat("Precio", formatMoney(p.price)) +
                  tacticalStat("PPG", p.avg_ppg != null ? Number(p.avg_ppg).toFixed(1) : "—") +
                  tacticalStat("Fiab.", p.reliability != null ? Number(p.reliability).toFixed(2) : "—") +
                  tacticalStat(
                    "ROI / M€",
                    p.roi_ppg_per_million != null ? Number(p.roi_ppg_per_million).toFixed(2) : "—",
                    "is-acid"
                  ),
              });
            })
            .join("")
        : `<p class="empty-state">${freeEmpty}</p>`;
      bindAssetFallbacks(freeCards);
    }

    bindPlayerOpenClicks(clauseBody, "radar");
    bindPlayerOpenClicks(clauseCards, "radar");
    bindPlayerOpenClicks(upBody, "radar");
    bindPlayerOpenClicks(upCards, "radar");
    bindPlayerOpenClicks(freeBody, "radar");
    bindPlayerOpenClicks(freeCards, "radar");

    const rivalsBody = document.querySelector("#table-rivals tbody");
    const rivalsCards = document.getElementById("rivals-cards");
    const rivals = sortRows("rivals", [...(DATA.rivals || [])]);
    if (rivalsBody) {
      rivalsBody.innerHTML = rivals
        .map(
          (r) => `<tr>
        <td class="text-slate-400">${r.rank ?? "—"}</td>
        <td class="font-medium text-white">${escapeHtml(r.team_name || "")}</td>
        <td>${escapeHtml(r.manager || "")}</td>
        <td>${r.points ?? "—"}</td>
        <td class="text-mint-400">${
          r.liquidity_estimated != null ? formatMoney(r.liquidity_estimated) : "—"
        }</td>
        <td class="text-mint-400">${
          r.bid_cap_estimated != null ? formatMoney(r.bid_cap_estimated) : "—"
        }</td>
        <td><span class="badge badge-baja">${escapeHtml(r.activity || "—")}</span></td>
        <td>${
          (r.position_gaps || []).length
            ? (r.position_gaps || []).map(posChip).join(" ")
            : '<span class="text-slate-600">—</span>'
        }</td>
      </tr>`
        )
        .join("");
    }
    if (rivalsCards) {
      rivalsCards.innerHTML = rivals.length
        ? rivals
            .map((r) => {
              const gaps = r.position_gaps || [];
              return tacticalCard(
                { name: r.team_name || r.manager, id: r.player_id },
                {
                  cls: "is-manager",
                  clickable: Boolean(r.player_id),
                  media: tacticalRankMedia(r.rank),
                  name: r.team_name || "Equipo",
                  kicker: "Manager",
                  badge: `<span class="badge badge-baja">${escapeHtml(r.activity || "—")}</span>`,
                  sub: escapeHtml(r.manager || ""),
                  meta: gaps.length
                    ? gaps.map(posChip).join("")
                    : `<span class="tactical-card-empty-gaps">Sin carencias</span>`,
                  stats:
                    tacticalStat("Puntos", r.points ?? "—") +
                    tacticalStat(
                      "Caja",
                      r.liquidity_estimated != null
                        ? formatMoney(r.liquidity_estimated)
                        : "—",
                      "is-acid"
                    ) +
                    tacticalStat(
                      "Puja máx",
                      r.bid_cap_estimated != null
                        ? formatMoney(r.bid_cap_estimated)
                        : "—"
                    ),
                }
              );
            })
            .join("")
        : `<p class="empty-state">Sin datos de rivales.</p>`;
    }
  }

  function renderAll() {
    if (!DATA) return;
    syncMarketModeUi(DATA);
    renderMeta(DATA);
    renderKpis(DATA);
    renderTacticalPlan(DATA);
    renderTodayOpportunities(DATA);
    renderMarket();
    renderSquad();
    renderRadar();
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // "vs Barcelona · fuera · FDR 4.8": el partido concreto, no un número suelto
  function fixtureChip(row) {
    const r = row || {};
    const played = Boolean(r.gw_played);
    const gwRival = r.gw_opponent;
    const nextRival = r.opponent_name || r.opponent;
    const sameRival =
      gwRival &&
      nextRival &&
      String(gwRival).trim().toLowerCase() === String(nextRival).trim().toLowerCase();
    const showNextAfterPlayed =
      played && nextRival && (r.fdr_applies_to_current_gw === false || !sameRival);

    if (played && gwRival) {
      const done = [`Ya vs ${gwRival}`];
      if (r.gw_points != null && r.gw_points !== "") done.push(`${r.gw_points} pts`);
      const doneHtml = `<span class="fixture-chip is-played" title="${escapeHtml(
        r.fdr_why || ""
      )}">${escapeHtml(done.join(" · "))}</span>`;
      if (!showNextAfterPlayed) return doneHtml;
      const fdr = r.fdr != null ? Number(r.fdr) : null;
      const where = r.is_home === true ? "casa" : r.is_home === false ? "fuera" : "";
      const tone = fdr == null ? "" : fdr <= 2.3 ? " is-easy" : fdr >= 3.7 ? " is-hard" : "";
      const nextBits = [`Próximo vs ${nextRival}`];
      if (where) nextBits.push(where);
      if (fdr != null && Number.isFinite(fdr)) nextBits.push(`FDR ${fdr.toFixed(1)}`);
      return `${doneHtml}<span class="fixture-chip${tone}">${escapeHtml(nextBits.join(" · "))}</span>`;
    }

    const rival = nextRival || gwRival;
    const fdr = r.fdr != null ? Number(r.fdr) : null;
    if (!rival && fdr == null) return "";
    const where = r.is_home === true ? "casa" : r.is_home === false ? "fuera" : "";
    const tone = fdr == null ? "" : fdr <= 2.3 ? " is-easy" : fdr >= 3.7 ? " is-hard" : "";
    const bits = [];
    if (rival) bits.push(`vs ${rival}`);
    if (where) bits.push(where);
    if (fdr != null && Number.isFinite(fdr)) bits.push(`FDR ${fdr.toFixed(1)}`);
    return `<span class="fixture-chip${tone}" title="${escapeHtml(
      r.fdr_why || ""
    )}">${escapeHtml(bits.join(" · "))}</span>`;
  }

  // Celda de jornada: cuánto se espera de él y contra quién juega
  function gameweekCell(p) {
    const xpts =
      p && p.xpts != null
        ? `<span class="matchday-xpts-chip">${Number(p.xpts).toFixed(1)} xPts</span>`
        : "";
    const chip = fixtureChip(p);
    if (!xpts && !chip) return `<span class="text-slate-600">—</span>`;
    return `<div class="gw-cell">${xpts}${chip}</div>`;
  }

  function playerMonogram(name) {
    const parts = String(name || "?")
      .replace(/[.]/g, " ")
      .trim()
      .split(/\s+/)
      .filter(Boolean);
    const letters = parts.length > 1 ? `${parts[0][0]}${parts[parts.length - 1][0]}` : (parts[0] || "?").slice(0, 2);
    return escapeHtml(letters.toUpperCase());
  }

  // ---- Tabs + móvil ----
  function initTabs() {
    document.querySelectorAll(".tab, .mobile-nav-btn, .tactical-desktop-nav [data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-tab");
        if (id) selectTab(id);
      });
    });
    document.querySelectorAll("[data-go-view]").forEach((btn) => {
      btn.addEventListener("click", () => selectTab(btn.getAttribute("data-go-view") || "today"));
    });
    const viewParam = new URLSearchParams(window.location.search).get("view");
    selectTab(viewParam || document.body.dataset.view || "today");
  }

  function updateFiltersSummary() {
    const f = getFilters();
    const parts = [];
    if (f.q) parts.push(`«${f.q}»`);
    if (f.pos) parts.push(f.pos);
    if (f.priceMax != null) parts.push(`≤${f.priceMax} M€`);
    if (f.formMin != null) parts.push(`forma ≥${f.formMin}`);
    if (f.avail) parts.push(f.avail);
    const el = document.getElementById("filters-summary");
    if (el) el.textContent = parts.length ? parts.join(" · ") : "Sin filtros activos";
  }

  function applyFilters() {
    updateFiltersSummary();
    if (!DATA) return;
    renderMarket();
    renderSquad();
    renderRadar();
  }

  function setExpanded(btn, panel, open) {
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    panel.hidden = !open;
    panel.classList.toggle("is-collapsed", !open);
  }

  function initCollapses() {
    const isMobile = () => window.matchMedia("(max-width: 767px)").matches;

    const filtersBtn = document.getElementById("filters-toggle");
    const filtersBody = document.getElementById("filters-body");
    if (filtersBtn && filtersBody) {
      setExpanded(filtersBtn, filtersBody, !isMobile());
      filtersBtn.addEventListener("click", () => {
        setExpanded(filtersBtn, filtersBody, filtersBtn.getAttribute("aria-expanded") !== "true");
      });
    }
  }

  // ---- PWA ----
  function isIos() {
    return /iphone|ipad|ipod/i.test(navigator.userAgent);
  }

  function isStandalone() {
    return (
      window.matchMedia("(display-mode: standalone)").matches ||
      window.navigator.standalone === true
    );
  }

  function showInstallBanner({ title, text, showButton }) {
    const banner = document.getElementById("install-banner");
    document.getElementById("install-title").textContent = title;
    document.getElementById("install-text").textContent = text;
    document.getElementById("install-btn").classList.toggle("hidden", !showButton);
    banner.classList.remove("hidden");
  }

  function initPwa() {
    if ("serviceWorker" in navigator) {
      const isSecure =
        location.protocol === "https:" ||
        location.hostname === "localhost" ||
        location.hostname === "127.0.0.1";
      if (isSecure) {
        navigator.serviceWorker.register("./sw.js").catch((err) => {
          console.warn("SW register failed", err);
        });
      }
    }

    window.addEventListener("beforeinstallprompt", (e) => {
      e.preventDefault();
      deferredPrompt = e;
      if (!isStandalone()) {
        showInstallBanner({
          title: "Instalar app",
          text: "Añade Mister Advisor a tu pantalla de inicio.",
          showButton: true,
        });
      }
    });

    document.getElementById("install-btn").addEventListener("click", async () => {
      if (!deferredPrompt) return;
      deferredPrompt.prompt();
      await deferredPrompt.userChoice;
      deferredPrompt = null;
      document.getElementById("install-banner").classList.add("hidden");
    });

    document.getElementById("install-dismiss").addEventListener("click", () => {
      document.getElementById("install-banner").classList.add("hidden");
    });

    // Tip iOS (no hay beforeinstallprompt)
    if (isIos() && !isStandalone()) {
      showInstallBanner({
        title: "Añadir a inicio",
        text: "En Safari: Compartir → Añadir a pantalla de inicio.",
        showButton: false,
      });
    }
  }

  // ---- Boot ----
  const LEAGUE_STORAGE_KEY = "mfa_league_slug";
  let LEAGUES_INDEX = null;
  let currentLeagueSlug = null;

  function dataUrlForSlug(slug) {
    if (!slug) return "./data/latest_data.json";
    return `./data/leagues/${encodeURIComponent(slug)}/latest_data.json`;
  }

  function fillLeagueSelect(index, selectedSlug) {
    const sel = document.getElementById("league-select");
    if (!sel) return;
    const leagues = (index && index.leagues) || [];
    if (!leagues.length) {
      sel.innerHTML = `<option value="">Liga actual</option>`;
      return;
    }
    sel.innerHTML = leagues
      .map((L) => {
        // Un <option> no admite marcado, así que el distintivo va en el texto
        const auto = L.automated ? (L.automation_dry_run ? " · auto (sim)" : " · auto") : "";
        const flip = L.flip_mode ? " · reventa" : "";
        const label = `${L.name || L.slug}${L.competition ? ` · ${L.competition}` : ""}${auto}${flip}`;
        const selAttr = L.slug === selectedSlug ? " selected" : "";
        return `<option value="${escapeHtml(L.slug)}"${selAttr}>${escapeHtml(label)}</option>`;
      })
      .join("");
  }

  function leagueIndexEntry(slug) {
    const leagues = (LEAGUES_INDEX && LEAGUES_INDEX.leagues) || [];
    return leagues.find((L) => L.slug === slug) || null;
  }

  function updateLeagueChrome(data) {
    const league = (data && data.league) || {};
    const sources = (data && data.sources) || {};
    const rules = league.rules || {};
    const comp =
      league.competition || sources.competition || (LEAGUES_INDEX && LEAGUES_INDEX.leagues
        ? (LEAGUES_INDEX.leagues.find((L) => L.slug === currentLeagueSlug) || {}).competition
        : null);
    const label = document.getElementById("league-competition-label");
    if (label) label.textContent = comp || league.name || "Liga privada";

    const rulesEl = document.getElementById("league-rules-summary");
    if (rulesEl) {
      const mode = rules.market_mode || league.market_mode || "";
      const provider = rules.provider_label || rules.provider || league.provider_label || "";
      const maxSquad = rules.max_squad || league.max_squad;
      const bits = [];
      if (provider) bits.push(provider);
      if (mode === "fixed") bits.push("precio fijo");
      else if (mode === "auction") bits.push("subasta");
      if (maxSquad) bits.push(`plantilla ${maxSquad}`);
      if (rules.clauses === false) bits.push("sin cláusulas");
      else if (rules.clauses === true) bits.push("cláusulas");
      if (rules.loans === true) bits.push("cesiones");
      const entry = leagueIndexEntry(currentLeagueSlug);
      if (entry && entry.automated) {
        bits.push(entry.automation_dry_run ? "automatizada (simulación)" : "automatizada");
      }
      const flipOn =
        (entry && entry.flip_mode) ||
        (data && data.cycle_plan && data.cycle_plan.flip && data.cycle_plan.flip.enabled);
      if (flipOn) bits.push("reventa");
      if (bits.length) {
        rulesEl.textContent = bits.join(" · ");
        rulesEl.hidden = false;
        rulesEl.title = (rules.factors || []).join(", ");
      } else {
        rulesEl.textContent = "";
        rulesEl.hidden = true;
      }
    }
  }

  const AUTOMATION_KIND_LABEL = {
    bid: "Puja",
    offer: "Oferta a rival",
    withdraw_offer: "Oferta retirada",
    clause_bid: "Cláusula",
    list_for_sale: "Puesto en venta",
    unlist: "Retirado del mercado",
    accept_offer: "Oferta aceptada",
    renew_offer: "Venta renovada",
    decline_offer: "Oferta rechazada",
    sell_to_system: "Rescisión",
  };

  const AUTOMATION_STATUS_LABEL = {
    ok: "ejecutada",
    dry_run: "simulada",
    error: "falló",
    blocked_unverified: "bloqueada",
    planned: "planificada",
  };

  function exchangeText(value) {
    if (value == null || value === "") return "";
    if (typeof value === "string") return value;
    try {
      return JSON.stringify(value, null, 2);
    } catch {
      return String(value);
    }
  }

  function exchangeHtml(op) {
    const request = op && op.request;
    const response = op && op.response;
    if (!request && response == null) return "";
    const sent = request
      ? `${request.path || "POST"}\n${exchangeText(request.data || {})}`
      : "";
    const replied = response != null ? exchangeText(response) : "";
    return `<details class="automation-exchange">
      <summary>Petición y respuesta</summary>
      <pre>${escapeHtml(sent)}${replied ? `\n\n${escapeHtml(replied)}` : ""}</pre>
    </details>`;
  }

  function automationHistoryHtml(cycles) {
    const recent = (cycles || []).slice(-10).reverse();
    if (!recent.length) {
      return `<p class="automation-empty">Aún no hay ciclos registrados.</p>`;
    }
    return recent
      .filter((cycle, index) => index === 0 || (cycle.operations || []).length)
      .map((cycle, index) => {
        const inner = automationCycleHtml(cycle);
        if (index === 0) return `<div class="automation-cycle">${inner}</div>`;
        const when = cycle.at ? new Date(cycle.at) : null;
        const stamp =
          when && !Number.isNaN(when.getTime())
            ? when.toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short" })
            : "sin fecha";
        const failed = (cycle.counts && cycle.counts.failed) || 0;
        const done = (cycle.operations || []).length;
        const noun = done === 1 ? "acción" : "acciones";
        const failNote = failed ? ` · ${failed} fallida${failed === 1 ? "" : "s"}` : "";
        const opened = failed ? " open" : "";
        return `<details class="automation-past"${opened}>
          <summary>${escapeHtml(stamp)} · ${done} ${noun}${escapeHtml(failNote)}</summary>
          ${inner}
        </details>`;
      })
      .join("");
  }

  function automationCycleHtml(cycle) {
    const ops = cycle.operations || [];
    const skipped = cycle.skipped || [];
    const when = cycle.at ? new Date(cycle.at) : null;
    const stamp = when && !Number.isNaN(when.getTime())
      ? when.toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short" })
      : "sin fecha";
    const mode = cycle.dry_run ? "simulación" : "en vivo";

    if (!cycle.enabled) {
      return `<p class="automation-empty">${escapeHtml(stamp)} — sin actuar: ${escapeHtml(
        cycle.reason || "automatización inactiva"
      )}.</p>`;
    }

    const opRows = ops
      .map((op) => {
        const label = AUTOMATION_KIND_LABEL[op.kind] || op.kind || "Operación";
        const status = AUTOMATION_STATUS_LABEL[op.status] || op.status || "—";
        const amount = op.amount ? ` · ${formatMoney(op.amount)}` : "";
        const err = op.error ? ` <span class="automation-error">${escapeHtml(op.error)}</span>` : "";
        return `<li class="automation-op automation-op-${escapeHtml(op.status || "planned")}">
          <span class="automation-op-kind">${escapeHtml(label)}</span>
          <span class="automation-op-name">${escapeHtml(op.name || op.player_id || "")}${escapeHtml(amount)}</span>
          <span class="automation-op-status">${escapeHtml(status)}</span>${err}
          ${exchangeHtml(op)}
        </li>`;
      })
      .join("");

    const skipRows = skipped
      .map((sk) => {
        const label = AUTOMATION_KIND_LABEL[sk.kind] || sk.kind || "Operación";
        return `<li class="automation-skip">
          <span class="automation-op-kind">${escapeHtml(label)}</span>
          <span class="automation-op-name">${escapeHtml(sk.name || sk.player_id || "")}</span>
          <span class="automation-op-reason">${escapeHtml(sk.reason || "")}</span>
        </li>`;
      })
      .join("");

    const budget = cycle.budget || {};
    const spent = budget.spent ? formatMoney(budget.spent) : formatMoney(0);
    const left = budget.projected_cash != null ? formatMoney(budget.projected_cash) : "—";

    return `
      <p class="automation-meta">${escapeHtml(stamp)} · ${escapeHtml(mode)} · gastado ${escapeHtml(
        spent
      )} · caja tras el ciclo ${escapeHtml(left)}</p>
      ${
        opRows
          ? `<ul class="automation-ops">${opRows}</ul>`
          : `<p class="automation-empty">No se ejecutó nada este ciclo.</p>`
      }
      ${
        skipRows
          ? `<details class="automation-skipped"><summary>${skipped.length} descartada${
              skipped.length === 1 ? "" : "s"
            } y por qué</summary><ul>${skipRows}</ul></details>`
          : ""
      }
    `;
  }

  function behaviorSummaryHtml(summary) {
    const block = (label, row) => {
      if (!row) return "";
      const skips = (row.top_skips || [])
        .map((item) => `${item.count}× ${item.why}`)
        .join(" · ");
      return `<article class="behavior-window">
        <h4>${escapeHtml(label)}</h4>
        <p>${row.bids} pujas · ${row.won} ganadas · ${row.lost} perdidas · ${row.lists} listados · ${row.accepts} aceptadas</p>
        <p>Beneficio ${escapeHtml(formatMoney(row.profit || 0))} · ofertas cortas de margen ${row.short_offers || 0}</p>
        ${skips ? `<p class="behavior-skips">${escapeHtml(skips)}</p>` : ""}
      </article>`;
    };
    return `<div class="behavior-summary">
      ${block("7 días", summary.d7)}
      ${block("14 días", summary.d14)}
    </div>`;
  }

  function behaviorCyclesHtml(cycles) {
    const recent = (cycles || []).slice(-12).reverse();
    if (!recent.length) return "";
    const rows = recent
      .map((cycle) => {
        const when = cycle.at ? new Date(cycle.at) : null;
        const stamp =
          when && !Number.isNaN(when.getTime())
            ? when.toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short" })
            : "sin fecha";
        const decisions = cycle.decisions || [];
        const lines = decisions
          .slice(0, 8)
          .map((decision) => {
            const flag =
              decision.status === "bloqueada" ||
              decision.status === "error" ||
              decision.list_state === "pendiente_listar"
                ? " is-alert"
                : "";
            const amount = decision.amount ? ` · ${formatMoney(decision.amount)}` : "";
            const result = decision.result ? ` · ${decision.result}` : "";
            const state = decision.list_state ? ` · ${decision.list_state}` : "";
            return `<li class="behavior-line${flag}">
              <span>${escapeHtml(decision.kind || "")}</span>
              <span>${escapeHtml(decision.name || decision.player_id || "")}${escapeHtml(amount)}</span>
              <span>${escapeHtml(decision.status || "")}${escapeHtml(result)}${escapeHtml(state)}</span>
              ${exchangeHtml(decision)}
            </li>`;
          })
          .join("");
        return `<details class="behavior-cycle">
          <summary>${escapeHtml(stamp)} · ${escapeHtml(cycle.mode || "normal")} · ${decisions.length}</summary>
          <ul>${lines || "<li>Sin decisiones</li>"}</ul>
        </details>`;
      })
      .join("");
    return `<div class="behavior-cycles">${rows}</div>`;
  }

  async function renderAutomationLog(slug) {
    const panel = document.getElementById("automation-panel");
    const body = document.getElementById("automation-log");
    if (!panel || !body) return;
    const entry = leagueIndexEntry(slug);
    const flipOn =
      (entry && entry.flip_mode) ||
      (DATA && DATA.cycle_plan && DATA.cycle_plan.flip && DATA.cycle_plan.flip.enabled);
    let behaviorHtml = "";
    let actionHtml = "";
    let hasActions = false;
    if (entry) {
      try {
        const behaviorRes = await fetch(
          `./data/leagues/${encodeURIComponent(slug)}/behavior_log.json`,
          { cache: "no-store" }
        );
        if (behaviorRes.ok) {
          const behavior = await behaviorRes.json();
          behaviorHtml =
            behaviorSummaryHtml(behavior.summary || {}) + behaviorCyclesHtml(behavior.cycles || []);
        }
      } catch {
        behaviorHtml = "";
      }
      try {
        const res = await fetch(
          `./data/leagues/${encodeURIComponent(slug)}/automation_log.json`,
          { cache: "no-store" }
        );
        if (res.ok) {
          const log = await res.json();
          const cycles = log.cycles || [];
          hasActions = cycles.some((cycle) => (cycle.operations || []).length);
          actionHtml = automationHistoryHtml(cycles);
        }
      } catch {
        actionHtml = "";
      }
    }
    if (!entry || (!entry.automated && !flipOn && !hasActions)) {
      panel.hidden = true;
      return;
    }
    panel.hidden = false;
    if (!hasActions) {
      body.innerHTML =
        behaviorHtml ||
        `<p class="automation-empty">Todavía no hay acciones enviadas a Mister.</p>`;
      return;
    }
    body.innerHTML =
      behaviorHtml +
      actionHtml;
  }

  async function loadLeaguesIndex() {
    try {
      const res = await fetch("./data/leagues.json", { cache: "no-cache" });
      if (!res.ok) return null;
      return await res.json();
    } catch {
      return null;
    }
  }

  async function loadData(slugOverride, { bustCache = false } = {}) {
    const errEl = document.getElementById("load-error");
    try {
      if (!LEAGUES_INDEX) LEAGUES_INDEX = await loadLeaguesIndex();
      const indexLeagues = (LEAGUES_INDEX && LEAGUES_INDEX.leagues) || [];
      const knownSlugs = new Set(indexLeagues.map((L) => L.slug).filter(Boolean));
      const defaultSlug =
        (LEAGUES_INDEX && LEAGUES_INDEX.default_slug) ||
        indexLeagues.find((L) => L.default)?.slug ||
        indexLeagues[0]?.slug ||
        "laliga-patio";
      const stored = localStorage.getItem(LEAGUE_STORAGE_KEY);
      // Si la liga guardada ya no está en el índice (abandonada), usar default
      const storedOk = stored && (!knownSlugs.size || knownSlugs.has(stored));
      const slug =
        (slugOverride && (!knownSlugs.size || knownSlugs.has(slugOverride)) && slugOverride) ||
        (storedOk && stored) ||
        defaultSlug;
      currentLeagueSlug = slug;
      fillLeagueSelect(LEAGUES_INDEX, slug);

      const bust = bustCache ? `?t=${Date.now()}` : "";
      let res = await fetch(`${dataUrlForSlug(slug)}${bust}`, { cache: "no-store" });
      if (!res.ok && slug) {
        res = await fetch(`./data/latest_data.json${bust}`, { cache: "no-store" });
      }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      DATA = await res.json();
      localStorage.setItem(LEAGUE_STORAGE_KEY, slug);
      updateLeagueChrome(DATA);
      errEl.classList.add("hidden");
      renderAll();
      renderAutomationLog(slug);
      return DATA;
    } catch (err) {
      console.error(err);
      errEl.textContent =
        "No se pudo cargar los datos de la liga. Sirve public/ por HTTP y ejecuta el data engine (--league all).";
      errEl.classList.remove("hidden");
      return null;
    }
  }

  let refreshInFlight = false;

  function setRefreshUi(state, message) {
    const wrap = document.querySelector(".update-chip-wrap");
    const btn = document.getElementById("btn-refresh");
    const status = document.getElementById("refresh-status");
    if (wrap) wrap.classList.toggle("is-refreshing", state === "busy");
    if (btn) {
      btn.disabled = state === "busy";
      const label = btn.querySelector("span");
      if (label) label.textContent = state === "busy" ? "Actualizando…" : "Actualizar";
    }
    if (status) {
      if (!message) {
        status.hidden = true;
        status.textContent = "";
        status.classList.remove("is-error", "is-ok");
      } else {
        status.hidden = false;
        status.textContent = message;
        status.classList.toggle("is-error", state === "error");
        status.classList.toggle("is-ok", state === "ok");
      }
    }
  }

  async function loadRefreshConfig() {
    try {
      const res = await fetch("./refresh-config.json", { cache: "no-cache" });
      if (!res.ok) return null;
      const cfg = await res.json();
      if (!cfg || !cfg.url) return null;
      return cfg;
    } catch {
      return null;
    }
  }

  async function pollUntilUpdated(prevGeneratedAt, { timeoutMs = 18 * 60 * 1000, intervalMs = 15000 } = {}) {
    const started = Date.now();
    while (Date.now() - started < timeoutMs) {
      await new Promise((r) => setTimeout(r, intervalMs));
      const data = await loadData(currentLeagueSlug, { bustCache: true });
      const next = data && data.generated_at;
      if (next && String(next) !== String(prevGeneratedAt || "")) {
        return true;
      }
      const elapsedMs = Date.now() - started;
      const elapsedMin = Math.floor(elapsedMs / 60000);
      let message = "Workflow en marcha…";
      if (elapsedMin >= 10) {
        message = `Sigue sin publicarse. Puede seguir en cola o desplegando (${elapsedMin} min).`;
      } else if (elapsedMin >= 5) {
        message = `GitHub Actions sigue procesando o esperando turno (${elapsedMin} min).`;
      } else if (elapsedMin >= 1) {
        message = `Esperando snapshot nuevo… (~${elapsedMin} min)`;
      }
      setRefreshUi("busy", message);
    }
    return false;
  }

  function flipRosterHtml(players) {
    const rows = Array.isArray(players) ? players : [];
    if (!rows.length) return "";
    const statusLabel = {
      owned: "En plantilla",
      listed: "En venta",
      bid: "Puja en curso",
    };
    const items = rows
      .map((player) => {
        const rec = tacticalRecord(player);
        const id = rec.player_id || rec.id || "";
        const status = statusLabel[player.status] || "En reventa";
        const price = player.buy_price != null ? formatMoney(player.buy_price) : "";
        // El añadido guarda el valor del día en que entró, no lo que costó.
        const paid = player.added_by_hand && price ? `Añadido a mano a ${price}` : price;
        const detail = [status, paid].filter(Boolean).join(" · ");
        return `<div class="flip-roster-row">
          ${playerMedia(rec, "is-row")}
          <span class="flip-roster-main">
            <strong>${escapeHtml(player.name || rec.name || "Jugador")}</strong>
            <small>${escapeHtml(detail)}</small>
          </span>
          <button type="button" class="flip-release" data-player-id="${escapeHtml(id)}" data-player-name="${escapeHtml(player.name || rec.name || "este jugador")}" data-player-status="${escapeHtml(player.status || "")}">Sacar</button>
        </div>`;
      })
      .join("");
    return `<section class="flip-roster">
      <h4>Dentro de la reventa</h4>
      ${items}
    </section>`;
  }

  function bindFlipRoster() {
    document.querySelectorAll(".flip-release").forEach((btn) => {
      btn.addEventListener("click", () => {
        requestFlipRelease(
          btn.getAttribute("data-player-id") || "",
          btn.getAttribute("data-player-name") || "este jugador",
          btn.getAttribute("data-player-status") || ""
        );
      });
    });
  }

  function flipFrozenHtml(flip) {
    const rows = Array.isArray(flip.frozen_players) ? flip.frozen_players : [];
    if (!rows.length) return "";
    const used = Array.isArray(flip.players) ? flip.players.length : 0;
    const max = Number(flip.max_open) || 0;
    const free = Math.max(0, max - used);
    const items = rows
      .map((player) => {
        const rec = tacticalRecord(player);
        const value = player.market_value ? formatMoney(player.market_value) : "Sin valor";
        const detail = [player.position, value, player.starter ? "Titular" : ""].filter(Boolean).join(" · ");
        const off = !free || !player.market_value;
        return `<label class="flip-roster-row flip-frozen-row">
          ${playerMedia(rec, "is-row")}
          <span class="flip-roster-main">
            <strong>${escapeHtml(player.name || "Jugador")}</strong>
            <small>${escapeHtml(detail)}</small>
          </span>
          <input type="checkbox" class="flip-add-check" data-player-id="${escapeHtml(player.player_id || "")}" data-player-name="${escapeHtml(player.name || "este jugador")}" data-starter="${player.starter ? "1" : ""}" data-no-value="${player.market_value ? "" : "1"}"${off ? " disabled" : ""} />
        </label>`;
      })
      .join("");
    const note = free
      ? `${free === 1 ? "Queda 1 plaza" : `Quedan ${free} plazas`} de ${max}. Cada jugador que metas ocupa una hasta que se venda.`
      : `Las ${max} plazas están ocupadas. Saca a alguien o espera a que se venda.`;
    return `<details class="flip-frozen" data-free="${free}">
      <summary>Plantilla congelada (${rows.length})</summary>
      <p>${escapeHtml(note)}</p>
      <div class="flip-frozen-list">${items}</div>
      <button type="button" class="flip-add" disabled>Meter en la reventa</button>
    </details>`;
  }

  function bindFlipFrozen() {
    const root = document.querySelector(".flip-frozen");
    if (!root) return;
    const free = Number(root.getAttribute("data-free")) || 0;
    const btn = root.querySelector(".flip-add");
    const checks = [...root.querySelectorAll(".flip-add-check")];
    const picked = () => checks.filter((c) => c.checked);
    const sync = () => {
      const n = picked().length;
      checks.forEach((c) => {
        c.disabled = Boolean(c.getAttribute("data-no-value")) || (!c.checked && n >= free);
      });
      btn.disabled = !n;
      btn.textContent = n ? `Meter en la reventa (${n})` : "Meter en la reventa";
    };
    checks.forEach((c) => c.addEventListener("change", sync));
    btn.addEventListener("click", () => {
      requestFlipAdd(
        picked().map((c) => ({
          id: c.getAttribute("data-player-id") || "",
          name: c.getAttribute("data-player-name") || "este jugador",
          starter: Boolean(c.getAttribute("data-starter")),
        }))
      );
    });
    sync();
  }

  async function requestFlipAdd(players) {
    const rows = players.filter((p) => p.id);
    if (!rows.length) return;
    const names = rows.map((p) => p.name).join(", ");
    const starters = rows.filter((p) => p.starter).map((p) => p.name);
    const message = [
      `¿Meter en la reventa a ${names}? Se ponen en venta y se acepta una oferta según el valor de mercado, aunque pagaras más.`,
      starters.length ? `Ojo, en tu once ahora: ${starters.join(", ")}.` : "",
    ]
      .filter(Boolean)
      .join("\n\n");
    if (!window.confirm(message)) return;
    const league = currentLeagueSlug || "";
    if (!league) {
      setRefreshUi("error", "Elige una liga antes de meter jugadores en la reventa.");
      return;
    }
    await postRefresh(
      { league, flip_add: rows.map((p) => p.id) },
      `Metiendo en la reventa a ${names}…`
    );
  }

  async function requestFlipRelease(playerId, name, status) {
    if (!playerId) return;
    const message =
      status === "bid"
        ? `¿Sacar a ${name} de la reventa? Se deja de pujar por él y, si entra, queda en la plantilla congelada.`
        : `¿Sacar a ${name} de la reventa? Deja de venderse por este modo y pasa a la plantilla congelada.`;
    if (!window.confirm(message)) return;
    const league = currentLeagueSlug || "";
    if (!league) {
      setRefreshUi("error", "Elige una liga antes de sacar a un jugador de la reventa.");
      return;
    }
    await postRefresh(
      { league, flip_release: [playerId] },
      `Sacando a ${name} de la reventa…`
    );
  }

  function bindFlipToggle(enabled) {
    const btn = document.getElementById("flip-mode-toggle");
    if (!btn) return;
    btn.addEventListener("click", () => {
      requestFlipMode(!enabled);
    });
  }

  async function requestFlipMode(enabled) {
    const message = enabled
      ? "Congela la plantilla actual de esta liga y solo busca reventas. ¿Activar?"
      : "Desactiva la reventa y olvida las compras de esta tanda. La plantilla vuelve al plan normal. Si la vuelves a activar, se congela la plantilla de ese momento.";
    if (!window.confirm(message)) return;
    const league = currentLeagueSlug || "";
    if (!league) {
      setRefreshUi("error", "Elige una liga antes de cambiar la reventa.");
      return;
    }
    await postRefresh(
      { league, flip_mode: enabled },
      enabled ? "Activando reventa…" : "Desactivando reventa…"
    );
  }

  async function postRefresh(body, busyMessage) {
    if (refreshInFlight) return;
    refreshInFlight = true;
    const prev = DATA && DATA.generated_at;
    const league = (body && body.league) || currentLeagueSlug || "all";
    try {
      setRefreshUi("busy", busyMessage || "Disparando actualización…");
      const cfg = await loadRefreshConfig();
      if (!cfg || !cfg.url) {
        await loadData(league);
        setRefreshUi(
          "error",
          "Actualización no configurada. Falta el Worker de refresh."
        );
        return;
      }

      const res = await fetch(cfg.url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Refresh-Key": cfg.key || "",
        },
        body: JSON.stringify(body),
      });
      let payload = null;
      try {
        payload = await res.json();
      } catch {
        payload = null;
      }

      if (res.status === 429) {
        const sec = (payload && payload.retry_after_seconds) || 120;
        setRefreshUi("error", `Espera ${sec}s antes de volver a actualizar.`);
        return;
      }
      if (!res.ok || (payload && payload.ok === false)) {
        const err = (payload && payload.error) || `HTTP ${res.status}`;
        setRefreshUi("error", `No se pudo disparar: ${err}`);
        return;
      }
      const askedFlip = body && typeof body.flip_mode === "boolean";
      if (askedFlip && !(payload && typeof payload.flip_mode === "boolean")) {
        setRefreshUi(
          "error",
          "El Worker desplegado no reenvía la reventa. Redesplega workers/refresh-proxy (npx wrangler deploy)."
        );
        return;
      }
      const askedRelease = body && Array.isArray(body.flip_release);
      if (askedRelease && !(payload && Array.isArray(payload.flip_release))) {
        setRefreshUi(
          "error",
          "El Worker desplegado no reenvía la salida de reventa. Redesplega workers/refresh-proxy (npx wrangler deploy)."
        );
        return;
      }
      const askedAdd = body && Array.isArray(body.flip_add);
      if (askedAdd && !(payload && Array.isArray(payload.flip_add))) {
        setRefreshUi(
          "error",
          "El Worker desplegado no reenvía la entrada en reventa. Redesplega workers/refresh-proxy (npx wrangler deploy)."
        );
        return;
      }

      const refreshMessage =
        (payload && payload.message) ||
        "Workflow encolado. Esperando a que GitHub Actions publique el snapshot…";
      setRefreshUi("busy", refreshMessage);
      const ok = await pollUntilUpdated(prev);
      if (ok) {
        setRefreshUi("ok", "Datos actualizados.");
        setTimeout(() => setRefreshUi("idle", ""), 5000);
      } else {
        setRefreshUi(
          "error",
          "Aun no se ve el snapshot nuevo. Puede seguir en cola o desplegandose en Pages; revisa Actions y vuelve a probar en unos minutos."
        );
      }
    } catch (err) {
      console.error(err);
      setRefreshUi("error", "Error de red al actualizar.");
    } finally {
      refreshInFlight = false;
      const btn = document.getElementById("btn-refresh");
      const wrap = document.querySelector(".update-chip-wrap");
      if (wrap) wrap.classList.remove("is-refreshing");
      if (btn) {
        btn.disabled = false;
        const label = btn.querySelector("span");
        if (label) label.textContent = "Actualizar";
      }
    }
  }

  function refreshData() {
    return postRefresh({ league: currentLeagueSlug || "all" }, "Disparando actualización…");
  }

  function initRefreshButton() {
    const btn = document.getElementById("btn-refresh");
    if (!btn) return;
    btn.addEventListener("click", () => refreshData());
  }

  function initLeagueSwitcher() {
    const sel = document.getElementById("league-select");
    if (!sel) return;
    sel.addEventListener("change", () => {
      const slug = sel.value;
      if (!slug || slug === currentLeagueSlug) return;
      loadData(slug);
    });
  }

  function initFilters() {
    ["filter-q", "filter-pos", "filter-price", "filter-form", "filter-avail"].forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.addEventListener("input", applyFilters);
      el.addEventListener("change", applyFilters);
    });
    const clearBtn = document.getElementById("filters-clear");
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        ["filter-q", "filter-pos", "filter-price", "filter-form", "filter-avail"].forEach((id) => {
          const el = document.getElementById(id);
          if (el) el.value = "";
        });
        applyFilters();
      });
    }
    document.querySelectorAll("[data-market-scope]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const scope = btn.getAttribute("data-market-scope");
        if (!scope || scope === marketScope) return;
        marketScope = scope;
        renderMarket();
      });
    });
    updateFiltersSummary();
  }

  document.addEventListener("DOMContentLoaded", () => {
    initTabs();
    initCollapses();
    initFilters();
    initLeagueSwitcher();
    initSortControls();
    initRefreshButton();
    initActionDetailModal();
    initPwa();
    loadData();
  });
})();
