(() => {
  "use strict";

  const ICON_PATHS = {
    ok: "M12 2a10 10 0 1 0 10 10A10 10 0 0 0 12 2Zm-1.2 14.2L6.6 12l1.4-1.4 2.8 2.8 5.2-5.2L17.4 9.6Z",
    warn: "M12 2 1 21h22Zm1 15h-2v-2h2Zm0-4h-2V9h2Z",
    err: "M12 2a10 10 0 1 0 10 10A10 10 0 0 0 12 2Zm3.7 12.3-1.4 1.4L12 13.4l-2.3 2.3-1.4-1.4L10.6 12 8.3 9.7l1.4-1.4L12 10.6l2.3-2.3 1.4 1.4L13.4 12Z",
    idle: "M12 2a10 10 0 1 0 10 10A10 10 0 0 0 12 2Zm0 18a8 8 0 1 1 8-8 8 8 0 0 1-8 8Zm.75-13h-1.5v5.31l4.28 2.57.75-1.23-3.53-2.12Z",
    live: "M12 4a8 8 0 0 1 7.45 5.1l-1.85.74A6 6 0 0 0 6.4 9.84l-1.85-.74A8 8 0 0 1 12 4Zm0 16a8 8 0 0 1-7.45-5.1l1.85-.74a6 6 0 0 0 11.2 0l1.85.74A8 8 0 0 1 12 20Zm0-10a2 2 0 1 1-2 2 2 2 0 0 1 2-2Z",
    ship: "M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5Z",
    pilot: "M12 4a4 4 0 1 1-4 4 4 4 0 0 1 4-4Zm0 10c4.42 0 8 1.79 8 4v2H4v-2c0-2.21 3.58-4 8-4Z",
  };

  const ENUM_LABELS = {
    UNSPECIFIED: "Unknown",
    ON_FOOT: "On foot",
    SEATED: "Seated",
    EVA: "In space (EVA)",
    PILOT: "Pilot",
    GUNNER: "Gunner",
    COPILOT: "Co-pilot",
    PASSENGER: "Passenger",
    CREW: "Crew",
    DEPLOYED: "Down",
    DEPLOYING: "Lowering",
    RETRACTED: "Up",
    RETRACTING: "Raising",
    OPENED: "Open",
    OPEN: "Open",
    CLOSED: "Closed",
    LOCKED: "Locked",
    UNLOCKED: "Unlocked",
    ALIGNING: "Aligning",
    TRAVELING: "Traveling",
    COOLDOWN: "Cooling down",
    IDLE: "Ready",
    OFF: "Off",
    SCM: "SCM",
    NAV: "NAV",
    NAVIGATION: "NAV",
    STEALTH: "Stealth",
  };

  const GROUP_LABELS = {
    game: "Game",
    "vehicle.state": "Ship",
    "vehicle.instruments": "Flight",
    weapons: "Weapons",
    events: "Events",
    "actor.vitals": "Vitals",
    "actor.state": "Pilot",
    "actor.environment": "Environment",
    force_feedback: "Feedback",
    turret: "Turret",
  };

  const state = {
    status: null,
    telemetry: null,
    history: [],
    selectedHistoryEntry: null,
    activeTab: "normalized",
    searchQuery: "",
    paused: false,
    pausedNewCount: 0,
    mock_running: false,
    wsConnected: false,
    ws: null,
    wsRetryMs: 1000,
    pollTimer: null,
    mockBusy: false,
  };

  function getBasePath() {
    const path = window.location.pathname || "/";
    return path.endsWith("/") ? path : `${path}/`;
  }

  const apiBase = `${getBasePath()}api/`;

  function apiUrl(relPath) {
    return `${apiBase}${relPath.replace(/^\.\/api\//, "")}`;
  }

  const el = {
    srAnnouncer: document.getElementById("srAnnouncer"),
    appVersionBadge: document.getElementById("appVersionBadge"),
    patchModeBadge: document.getElementById("patchModeBadge"),
    uiSocketBadge: document.getElementById("uiSocketBadge"),
    tileMqtt: document.getElementById("tileMqtt"),
    statMqtt: document.getElementById("statMqtt"),
    statMqttSub: document.getElementById("statMqttSub"),
    tileBridge: document.getElementById("tileBridge"),
    statBridge: document.getElementById("statBridge"),
    statBridgeSub: document.getElementById("statBridgeSub"),
    tileGame: document.getElementById("tileGame"),
    statGame: document.getElementById("statGame"),
    statGameSub: document.getElementById("statGameSub"),
    tileActions: document.getElementById("tileActions"),
    statActions: document.getElementById("statActions"),
    statActionsSub: document.getElementById("statActionsSub"),
    mockScenarioSelect: document.getElementById("mockScenarioSelect"),
    mockToggleBtn: document.getElementById("mockToggleBtn"),
    mockModeHint: document.getElementById("mockModeHint"),
    lastFrameMeta: document.getElementById("lastFrameMeta"),
    shipAvailPill: document.getElementById("shipAvailPill"),
    shipSummaryBody: document.getElementById("shipSummaryBody"),
    pilotAvailPill: document.getElementById("pilotAvailPill"),
    pilotSummaryBody: document.getElementById("pilotSummaryBody"),
    inspectorPausedPill: document.getElementById("inspectorPausedPill"),
    returnLiveBtn: document.getElementById("returnLiveBtn"),
    pauseInspectorBtn: document.getElementById("pauseInspectorBtn"),
    copyJsonBtn: document.getElementById("copyJsonBtn"),
    inspectorSearch: document.getElementById("inspectorSearch"),
    inspectorMeta: document.getElementById("inspectorMeta"),
    inspectorEmpty: document.getElementById("inspectorEmpty"),
    panelPayload: document.getElementById("panelPayload"),
    panelHistory: document.getElementById("panelHistory"),
    telemetryJson: document.getElementById("telemetryJson"),
    historyList: document.getElementById("historyList"),
    historyCountLabel: document.getElementById("historyCountLabel"),
    tabs: Array.from(document.querySelectorAll("[data-tab]")),
  };

  function announce(message) {
    if (!el.srAnnouncer) return;
    el.srAnnouncer.textContent = "";
    window.setTimeout(() => {
      el.srAnnouncer.textContent = message;
    }, 30);
  }

  function makeIcon(iconKey, size = 16) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "icon");
    svg.setAttribute("width", String(size));
    svg.setAttribute("height", String(size));
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", ICON_PATHS[iconKey] || ICON_PATHS.idle);
    svg.appendChild(path);
    return svg;
  }

  function setChip(node, tone, iconKey, label) {
    if (!node) return;
    node.className = `m3-chip chip-${tone}`;
    node.textContent = "";
    node.appendChild(makeIcon(iconKey));
    const span = document.createElement("span");
    span.className = "chip-label";
    span.textContent = label;
    node.appendChild(span);
  }

  function setTile(tileNode, valueNode, subNode, tone, valueText, subText) {
    if (tileNode) {
      tileNode.className = `ha-tile tile-${tone}`;
    }
    if (valueNode) {
      valueNode.textContent = valueText;
    }
    if (subNode) {
      subNode.textContent = subText;
    }
  }

  function parseColorLuminance(cssColor) {
    if (!cssColor) return null;
    const val = cssColor.trim().toLowerCase();
    let r;
    let g;
    let b;
    const rgbMatch = val.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
    if (rgbMatch) {
      r = Number(rgbMatch[1]);
      g = Number(rgbMatch[2]);
      b = Number(rgbMatch[3]);
    } else if (val.startsWith("#")) {
      const hex = val.slice(1);
      if (hex.length === 3) {
        r = parseInt(hex[0] + hex[0], 16);
        g = parseInt(hex[1] + hex[1], 16);
        b = parseInt(hex[2] + hex[2], 16);
      } else if (hex.length >= 6) {
        r = parseInt(hex.slice(0, 2), 16);
        g = parseInt(hex.slice(2, 4), 16);
        b = parseInt(hex.slice(4, 6), 16);
      } else {
        return null;
      }
    } else {
      return null;
    }
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  }

  function syncHomeAssistantTheme() {
    try {
      if (window.parent && window.parent !== window && window.parent.document) {
        const parentEl = window.parent.document.documentElement;
        const apply = () => {
          const styles = window.parent.getComputedStyle(parentEl);
          const bg =
            styles.getPropertyValue("--primary-background-color") ||
            styles.getPropertyValue("--card-background-color");
          const lum = parseColorLuminance(bg);
          if (lum !== null) {
            document.documentElement.dataset.theme = lum < 0.5 ? "dark" : "light";
          }
        };
        apply();
        const observer = new MutationObserver(apply);
        observer.observe(parentEl, { attributes: true, attributeFilter: ["class", "style", "data-theme"] });
      }
    } catch (_err) {
      // Cross-origin iframe; rely on CSS prefers-color-scheme automatically.
    }
  }

  function formatEnum(raw) {
    if (!raw || typeof raw !== "string") return "Unknown";
    if (ENUM_LABELS[raw]) return ENUM_LABELS[raw];
    const upper = raw.toUpperCase();
    if (ENUM_LABELS[upper]) return ENUM_LABELS[upper];
    const lower = raw.replace(/_/g, " ").toLowerCase();
    return lower.charAt(0).toUpperCase() + lower.slice(1);
  }

  function formatTime(isoStr) {
    if (!isoStr) return "";
    const dt = new Date(isoStr);
    if (Number.isNaN(dt.getTime())) return isoStr;
    return new Intl.DateTimeFormat(undefined, {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }).format(dt);
  }

  function formatPercentFromRatio(ratio) {
    if (typeof ratio !== "number" || Number.isNaN(ratio)) return null;
    return Math.max(0, Math.min(100, ratio * 100));
  }

  function formatNumber(val, digits, suffix) {
    if (typeof val !== "number" || Number.isNaN(val)) return "—";
    return `${val.toFixed(digits)}${suffix ? " " + suffix : ""}`;
  }

  function meterTone(pctVal) {
    if (pctVal === null || pctVal === undefined) return "ok";
    if (pctVal < 15) return "err";
    if (pctVal < 30) return "warn";
    return "ok";
  }

  function createMeterGrid(meters) {
    const grid = document.createElement("div");
    grid.className = "meter-grid";
    for (const { label, percent } of meters) {
      const item = document.createElement("div");
      item.className = "meter-item";

      const head = document.createElement("div");
      head.className = "meter-head";
      const lbl = document.createElement("span");
      lbl.className = "meter-label";
      lbl.textContent = label;
      const val = document.createElement("span");
      val.className = "meter-value";
      val.textContent = percent === null || percent === undefined ? "—" : `${Math.round(percent)}%`;
      head.appendChild(lbl);
      head.appendChild(val);

      const track = document.createElement("div");
      track.className = "meter-track";
      track.setAttribute("role", "progressbar");
      track.setAttribute("aria-label", label);
      track.setAttribute("aria-valuemin", "0");
      track.setAttribute("aria-valuemax", "100");
      const clamped = percent === null || percent === undefined ? 0 : Math.max(0, Math.min(100, Math.round(percent)));
      track.setAttribute("aria-valuenow", String(clamped));

      const fill = document.createElement("div");
      fill.className = `meter-fill tone-${meterTone(percent)}`;
      fill.style.width = `${clamped}%`;
      track.appendChild(fill);

      item.appendChild(head);
      item.appendChild(track);
      grid.appendChild(item);
    }
    return grid;
  }

  function createMetricList(items) {
    const dl = document.createElement("dl");
    dl.className = "metric-list";
    for (const [label, value] of items) {
      const row = document.createElement("div");
      row.className = "metric-row";
      const dt = document.createElement("dt");
      dt.textContent = label;
      const dd = document.createElement("dd");
      dd.textContent = value === null || value === undefined || value === "" ? "—" : String(value);
      row.appendChild(dt);
      row.appendChild(dd);
      dl.appendChild(row);
    }
    return dl;
  }

  function renderEmptyState(container, iconKey, message) {
    container.className = "empty-state";
    container.textContent = "";
    container.appendChild(makeIcon(iconKey, 20));
    const p = document.createElement("span");
    p.textContent = message;
    container.appendChild(p);
  }

  function renderStatus(st) {
    if (!st) return;
    state.status = st;

    if (el.appVersionBadge && st.app_version) {
      el.appVersionBadge.textContent = `· v${st.app_version}`;
    }

    const sdkVer = st.sdk_version || "sc-5.0.4";
    const connState = st.connection_state || "disconnected";
    if (connState === "auth_failed") {
      setChip(el.patchModeBadge, "err", "err", "Check passphrase");
    } else if (connState === "connected" || st.game_connected) {
      const text = st.actions_supported
        ? `Connected · Controls active`
        : `Connected · Telemetry only`;
      setChip(el.patchModeBadge, "ok", "ok", text);
    } else {
      setChip(el.patchModeBadge, "neutral", "idle", `Waiting for game · ${sdkVer}`);
    }

    // Tile 1: MQTT Broker
    setTile(
      el.tileMqtt,
      el.statMqtt,
      el.statMqttSub,
      st.mqtt_connected ? "ok" : "err",
      st.mqtt_connected ? "Connected" : "Offline",
      st.mqtt_connected ? "Publishing to Home Assistant" : "Check Mosquitto broker"
    );

    // Tile 2: Windows Bridge
    if (st.ws_connected) {
      setTile(
        el.tileBridge,
        el.statBridge,
        el.statBridgeSub,
        "ok",
        "Connected",
        `Source: ${formatEnum(st.source_mode || "live")}`
      );
    } else if (st.local_mock_running) {
      setTile(
        el.tileBridge,
        el.statBridge,
        el.statBridgeSub,
        "ok",
        "Test Simulator",
        "Running in Home Assistant"
      );
    } else {
      setTile(
        el.tileBridge,
        el.statBridge,
        el.statBridgeSub,
        "warn",
        "Disconnected",
        "Open the Windows app to connect"
      );
    }

    // Tile 3: Star Citizen
    if (connState === "auth_failed") {
      setTile(
        el.tileGame,
        el.statGame,
        el.statGameSub,
        "err",
        "Passphrase rejected",
        "Update it in Windows Bridge"
      );
    } else if (st.game_connected && st.game_spawned) {
      setTile(
        el.tileGame,
        el.statGame,
        el.statGameSub,
        "ok",
        "In game",
        "Receiving telemetry data"
      );
    } else if (st.game_connected) {
      setTile(
        el.tileGame,
        el.statGame,
        el.statGameSub,
        "warn",
        "Menu or loading",
        "Spawn to start telemetry"
      );
    } else {
      setTile(
        el.tileGame,
        el.statGame,
        el.statGameSub,
        "neutral",
        "Waiting",
        "Start Star Citizen 5.0 LIVE"
      );
    }

    // Tile 4: Ship Controls
    const actionsActive = Boolean(st.game_connected && st.actions_supported);
    setTile(
      el.tileActions,
      el.statActions,
      el.statActionsSub,
      actionsActive ? "ok" : "neutral",
      actionsActive ? "Active" : "Off",
      actionsActive ? "26 safe controls ready" : "Enable actions in game options"
    );

    // Last update meta
    const hz = typeof st.frame_rate_hz === "number" ? st.frame_rate_hz.toFixed(1) : "0.0";
    if (st.last_frame_ts) {
      el.lastFrameMeta.textContent = `Updated at ${formatTime(st.last_frame_ts)} · ${hz} frames/s`;
    } else {
      el.lastFrameMeta.textContent = "Waiting for telemetry data.";
    }

    // Test Simulator controls
    const mockRunning = Boolean(st.mock_running);
    state.mock_running = mockRunning;
    el.mockToggleBtn.textContent = mockRunning ? "Stop simulator" : "Start simulator";
    el.mockToggleBtn.classList.toggle("is-running", mockRunning);
    el.mockModeHint.textContent = st.ws_connected
      ? "Send sample telemetry through Windows Bridge."
      : "Send sample telemetry to Home Assistant without Star Citizen running.";

    if (
      st.mock_scenario &&
      !el.mockScenarioSelect.matches(":focus") &&
      Array.from(el.mockScenarioSelect.options).some((o) => o.value === st.mock_scenario)
    ) {
      el.mockScenarioSelect.value = st.mock_scenario;
    }

    if (typeof st.history_count === "number") {
      el.historyCountLabel.textContent = String(st.history_count);
    }

    renderSummaries(st, state.telemetry);
  }

  function renderSummaries(st, tel) {
    const spawned = Boolean(st && st.game_spawned);
    const ship = (st && st.ship_summary) || extractShipSummary(tel, spawned);
    const pilot = (st && st.pilot_summary) || extractPilotSummary(tel, spawned);

    if (ship && spawned) {
      setChip(el.shipAvailPill, "ok", "ok", "Online");
      el.shipSummaryBody.className = "";
      el.shipSummaryBody.textContent = "";

      const hero = document.createElement("div");
      hero.className = "hero-row";
      const heroText = document.createElement("div");
      const title = document.createElement("p");
      title.className = "hero-title";
      title.textContent = ship.name || ship.class_name || "Unknown ship";
      const sub = document.createElement("p");
      sub.className = "hero-sub";
      sub.textContent = ship.manufacturer || "Manufacturer unknown";
      heroText.appendChild(title);
      heroText.appendChild(sub);
      hero.appendChild(heroText);
      if (ship.master_mode) {
        const modeChip = document.createElement("span");
        modeChip.className = "m3-chip chip-accent";
        modeChip.textContent = formatEnum(ship.master_mode);
        hero.appendChild(modeChip);
      }
      el.shipSummaryBody.appendChild(hero);

      el.shipSummaryBody.appendChild(
        createMeterGrid([
          { label: "Shields", percent: formatPercentFromRatio(ship.shields_level) },
          { label: "Hull", percent: formatPercentFromRatio(ship.health) },
          { label: "Hydrogen fuel", percent: formatPercentFromRatio(ship.hydrogen_fuel) },
          { label: "Quantum fuel", percent: formatPercentFromRatio(ship.quantum_fuel) },
        ])
      );

      el.shipSummaryBody.appendChild(
        createMetricList([
          ["Speed", formatNumber(ship.speed, 1, "m/s")],
          ["Altitude", ship.altitude !== null && ship.altitude !== undefined ? formatNumber(ship.altitude, 0, "m") : "In space"],
          ["Quantum drive", ship.qt_state ? formatEnum(ship.qt_state) : "—"],
          ["Destination", ship.qt_destination || "—"],
          ["Landing gear", ship.gear ? formatEnum(ship.gear) : "—"],
          ["Lights", ship.lights_enabled === null || ship.lights_enabled === undefined ? "—" : ship.lights_enabled ? "On" : "Off"],
          ["Doors", ship.doors_open ? `${formatEnum(ship.doors_open)} · ${formatEnum(ship.doors_lock)}` : "—"],
        ])
      );
    } else {
      setChip(el.shipAvailPill, "neutral", "idle", spawned ? "On foot" : "Offline");
      renderEmptyState(
        el.shipSummaryBody,
        "ship",
        spawned
          ? "The pilot is on foot. Board a ship to view ship data."
          : "Board a ship in Star Citizen or start the Test Simulator to view ship data."
      );
    }

    if (pilot && spawned) {
      setChip(el.pilotAvailPill, "ok", "ok", formatEnum(pilot.locomotion || "Online"));
      el.pilotSummaryBody.className = "";
      el.pilotSummaryBody.textContent = "";

      el.pilotSummaryBody.appendChild(
        createMeterGrid([
          { label: "Health", percent: pilot.health_pct },
          { label: "Oxygen", percent: pilot.oxygen_pct },
          { label: "Food", percent: pilot.hunger_pct },
          { label: "Water", percent: pilot.thirst_pct },
        ])
      );

      el.pilotSummaryBody.appendChild(
        createMetricList([
          ["Activity", formatEnum(pilot.locomotion)],
          ["Role", formatEnum(pilot.crew_role)],
          ["Seat", pilot.seat_name || "None"],
          ["Location", pilot.location_zone || "—"],
          ["CrimeStat", pilot.crime_stat !== null && pilot.crime_stat !== undefined ? pilot.crime_stat : "—"],
          ["Heart rate", formatNumber(pilot.heart_rate, 0, "bpm")],
          ["Body temp", formatNumber(pilot.body_temperature, 1, "°C")],
          ["Gravity", formatNumber(pilot.gravity, 2, "G")],
          ["Atmosphere", pilot.breathable_atmosphere === true ? "Breathable" : pilot.breathable_atmosphere === false ? "Unbreathable" : "—"],
          ["Outside temp", pilot.external_temperature !== null && pilot.external_temperature !== undefined ? formatNumber(pilot.external_temperature, 1, "°C") : "Vacuum"],
        ])
      );
    } else {
      setChip(el.pilotAvailPill, "neutral", "idle", "Offline");
      renderEmptyState(
        el.pilotSummaryBody,
        "pilot",
        "Enter Star Citizen or start the Test Simulator to view pilot data."
      );
    }
  }

  function extractShipSummary(tel, spawned) {
    if (!spawned || !tel || !tel.vehicle || !tel.vehicle.state) return null;
    const vs = tel.vehicle.state;
    const flight = vs.flight || {};
    const fState = flight.state || {};
    const instr = flight.instruments || {};
    const doors = vs.doors || {};
    const shields = vs.shields || null;
    const mm = vs.master_mode || null;
    const qt = vs.quantum_travel || null;
    const qtDest = qt && qt.destination ? qt.destination : null;
    return {
      name: vs.name,
      class_name: vs.class_name,
      manufacturer: vs.manufacturer,
      master_mode: mm ? mm.mode : null,
      gear: fState.gear,
      lights_enabled: vs.lights_enabled,
      doors_open: doors.open_state,
      doors_lock: doors.lock_state,
      speed: instr.speed,
      altitude: instr.altitude,
      hydrogen_fuel: instr.hydrogen_fuel,
      quantum_fuel: instr.quantum_fuel,
      shields_level: shields ? shields.level : null,
      health: vs.health,
      qt_state: qt ? qt.state : null,
      qt_destination: qtDest ? (qtDest.display_name || qtDest.id) : null,
    };
  }

  function pct(gauge) {
    if (!gauge || typeof gauge.current !== "number" || typeof gauge.max !== "number" || gauge.max <= 0) {
      return null;
    }
    return Math.max(0, Math.min(100, (gauge.current / gauge.max) * 100));
  }

  function extractPilotSummary(tel, spawned) {
    if (!spawned || !tel || !tel.actor) return null;
    const v = tel.actor.vitals || {};
    const s = tel.actor.state || {};
    const e = tel.actor.environment || {};
    const loc = s.location || {};
    const hierarchy = Array.isArray(loc.hierarchy) ? loc.hierarchy : [];
    const leaf = hierarchy.length > 0 ? hierarchy[hierarchy.length - 1] : {};
    return {
      locomotion: s.locomotion,
      crew_role: s.crew_role,
      seat_name: s.seat_name,
      location_zone: leaf.display_name || leaf.id || null,
      crime_stat: s.crime_stat,
      health_pct: pct(v.health),
      oxygen_pct: pct(v.oxygen),
      hunger_pct: pct(v.hunger),
      thirst_pct: pct(v.thirst),
      body_temperature: v.body_temperature ? v.body_temperature.current : null,
      heart_rate: v.heart_rate,
      gravity: v.gravity,
      breathable_atmosphere: e.breathable_atmosphere,
      external_temperature: e.external_temperature,
    };
  }

  function filterJsonTree(node, query, keyName) {
    if (!query) return node;
    const q = query.toLowerCase();
    if (keyName && String(keyName).toLowerCase().includes(q)) {
      return node;
    }
    if (node === null || typeof node !== "object") {
      return String(node).toLowerCase().includes(q) ? node : undefined;
    }
    if (Array.isArray(node)) {
      const kept = [];
      for (const item of node) {
        const res = filterJsonTree(item, q, null);
        if (res !== undefined) kept.push(res);
      }
      return kept.length > 0 ? kept : undefined;
    }
    const out = {};
    let hasMatch = false;
    for (const [k, v] of Object.entries(node)) {
      const res = filterJsonTree(v, q, k);
      if (res !== undefined) {
        out[k] = res;
        hasMatch = true;
      }
    }
    return hasMatch ? out : undefined;
  }

  function getInspectedPayload() {
    const sourceFrame =
      state.selectedHistoryEntry !== null
        ? state.selectedHistoryEntry.payload
        : state.telemetry;

    if (!sourceFrame || Object.keys(sourceFrame).length === 0) {
      return null;
    }

    if (state.activeTab === "raw") {
      if (sourceFrame.raw !== null && sourceFrame.raw !== undefined) {
        return sourceFrame.raw;
      }
      return {
        notice: "No raw payload was attached to this frame. Select Formatted to inspect normalized data.",
        frame_seq: sourceFrame.frame_seq,
        source_mode: sourceFrame.source_mode,
      };
    }

    const copy = Object.assign({}, sourceFrame);
    if ("raw" in copy) {
      delete copy.raw;
    }
    return copy;
  }

  function renderInspector() {
    const showHistory = state.activeTab === "history";
    el.panelPayload.hidden = showHistory;
    el.panelHistory.hidden = !showHistory;
    el.returnLiveBtn.hidden = state.selectedHistoryEntry === null;

    if (!showHistory) {
      el.panelPayload.setAttribute(
        "aria-labelledby",
        state.activeTab === "raw" ? "tabRaw" : "tabNormalized"
      );
    }

    if (showHistory) {
      renderHistoryList();
      return;
    }

    const payload = getInspectedPayload();
    if (!payload) {
      el.inspectorMeta.textContent = "Waiting for telemetry data.";
      el.inspectorEmpty.hidden = false;
      el.inspectorEmpty.textContent = "No telemetry data received yet.";
      el.telemetryJson.hidden = true;
      el.telemetryJson.textContent = "";
      return;
    }

    const seq = payload.frame_seq !== undefined ? `Frame ${payload.frame_seq}` : "Frame";
    const src = state.selectedHistoryEntry
      ? `Saved snapshot from ${formatTime(state.selectedHistoryEntry.received_at)}`
      : "Live data";
    el.inspectorMeta.textContent =
      `${src} · ${seq}` + (state.searchQuery ? ` · Search: "${state.searchQuery}"` : "");

    const filtered = state.searchQuery ? filterJsonTree(payload, state.searchQuery, null) : payload;
    if (filtered === undefined) {
      el.inspectorEmpty.hidden = false;
      el.inspectorEmpty.textContent = `No fields matched "${state.searchQuery}".`;
      el.telemetryJson.hidden = true;
      el.telemetryJson.textContent = "";
      return;
    }

    el.inspectorEmpty.hidden = true;
    el.telemetryJson.hidden = false;
    el.telemetryJson.textContent = JSON.stringify(filtered, null, 2);
  }

  function renderHistoryList() {
    el.historyList.textContent = "";
    const query = state.searchQuery.trim().toLowerCase();
    const entries = state.history.slice().reverse().filter((entry) => {
      if (!query) return true;
      return JSON.stringify(entry).toLowerCase().includes(query);
    });

    el.inspectorMeta.textContent = `Showing ${entries.length} of ${state.history.length} recent frames.`;

    if (entries.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = state.history.length === 0
        ? "No recent frames recorded yet."
        : `No frames matched "${state.searchQuery}".`;
      el.historyList.appendChild(empty);
      return;
    }

    for (const entry of entries) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "history-row";

      const title = document.createElement("span");
      title.className = "history-row-title";
      const groups = (entry.changed_groups || [])
        .map((g) => GROUP_LABELS[g] || g)
        .join(", ") || "Full update";
      title.textContent = `Frame ${entry.frame_seq ?? "—"} · ${groups}`;

      const meta = document.createElement("span");
      meta.className = "history-row-meta";
      meta.textContent = `${formatEnum(entry.source_mode || "live")} · ${formatTime(entry.received_at)}`;

      btn.appendChild(title);
      btn.appendChild(meta);
      btn.addEventListener("click", () => {
        state.selectedHistoryEntry = entry;
        setActiveTab("normalized");
        announce(`Opened frame ${entry.frame_seq ?? ""}`);
      });
      el.historyList.appendChild(btn);
    }
  }

  function setActiveTab(tabName, moveFocus) {
    state.activeTab = tabName;
    for (const btn of el.tabs) {
      const active = btn.dataset.tab === tabName;
      btn.setAttribute("aria-selected", active ? "true" : "false");
      btn.tabIndex = active ? 0 : -1;
      if (active && moveFocus) {
        btn.focus();
      }
    }
    renderInspector();
  }

  function updatePausedUi() {
    el.pauseInspectorBtn.setAttribute("aria-pressed", state.paused ? "true" : "false");
    el.pauseInspectorBtn.textContent = state.paused ? "Resume" : "Pause";
    el.inspectorPausedPill.hidden = !state.paused;
    el.inspectorPausedPill.textContent =
      state.pausedNewCount > 0 ? `Paused · ${state.pausedNewCount} new` : "Paused";
  }

  function applyIncomingUpdate(msg) {
    if (msg.status) {
      renderStatus(msg.status);
    }
    if (Array.isArray(msg.history)) {
      state.history = msg.history;
      el.historyCountLabel.textContent = String(state.history.length);
    } else if (msg.history_entry) {
      state.history.push(msg.history_entry);
      if (state.history.length > 50) {
        state.history.shift();
      }
      el.historyCountLabel.textContent = String(state.history.length);
    }
    if (msg.telemetry && Object.keys(msg.telemetry).length > 0) {
      if (state.paused) {
        state.pausedNewCount += 1;
        updatePausedUi();
      } else {
        state.telemetry = msg.telemetry;
        if (state.selectedHistoryEntry === null) {
          renderInspector();
        }
        renderSummaries(state.status, state.telemetry);
      }
    }
  }

  async function pollFallback() {
    try {
      const [statusRes, telRes] = await Promise.all([
        fetch(apiUrl("./api/status"), { cache: "no-store" }),
        fetch(apiUrl("./api/telemetry"), { cache: "no-store" }),
      ]);
      if (statusRes.ok) {
        const st = await statusRes.json();
        renderStatus(st);
      }
      if (telRes.ok) {
        const tel = await telRes.json();
        if (tel && Object.keys(tel).length > 0 && !state.paused) {
          state.telemetry = tel;
          if (state.selectedHistoryEntry === null) {
            renderInspector();
          }
          renderSummaries(state.status, state.telemetry);
        }
      }
    } catch (err) {
      console.error("Polling fallback error:", err);
    }
  }

  async function fetchHistory() {
    try {
      const res = await fetch(apiUrl("./api/history"), { cache: "no-store" });
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data.frames)) {
          state.history = data.frames;
          el.historyCountLabel.textContent = String(state.history.length);
          if (state.activeTab === "history") {
            renderInspector();
          }
        }
      }
    } catch (err) {
      console.error("History fetch error:", err);
    }
  }

  function startPolling() {
    if (state.pollTimer !== null) return;
    state.pollTimer = window.setInterval(pollFallback, 1500);
  }

  function stopPolling() {
    if (state.pollTimer !== null) {
      window.clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  }

  function connectUiWebSocket() {
    const wsProto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${wsProto}//${window.location.host}${getBasePath()}ws-ui`;

    let socket;
    try {
      socket = new WebSocket(wsUrl);
    } catch (err) {
      console.error("WebSocket init failed:", err);
      startPolling();
      return;
    }

    state.ws = socket;
    socket.addEventListener("open", () => {
      state.wsConnected = true;
      state.wsRetryMs = 1000;
      setChip(el.uiSocketBadge, "ok", "live", "Live updates");
      stopPolling();
    });

    socket.addEventListener("message", (event) => {
      try {
        const data = JSON.parse(event.data);
        applyIncomingUpdate(data);
      } catch (err) {
        console.error("Invalid ws-ui message:", err);
      }
    });

    socket.addEventListener("close", () => {
      state.wsConnected = false;
      setChip(el.uiSocketBadge, "warn", "idle", "Auto refresh");
      startPolling();
      const delay = state.wsRetryMs;
      state.wsRetryMs = Math.min(15000, Math.round(state.wsRetryMs * 1.5));
      window.setTimeout(connectUiWebSocket, delay);
    });

    socket.addEventListener("error", () => {
      socket.close();
    });
  }

  el.mockToggleBtn.addEventListener("click", async () => {
    if (state.mockBusy) return;
    state.mockBusy = true;
    el.mockToggleBtn.disabled = true;
    const enabling = !state.mock_running;
    try {
      const scenario = el.mockScenarioSelect.value;
      const res = await fetch(apiUrl("./api/mock/toggle"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: enabling, scenario }),
      });
      if (res.ok) {
        await pollFallback();
        announce(enabling ? "Test Simulator started." : "Test Simulator stopped.");
      }
    } catch (err) {
      console.error("Mock toggle failed:", err);
      announce("Could not change Test Simulator state.");
    } finally {
      state.mockBusy = false;
      el.mockToggleBtn.disabled = false;
    }
  });

  el.returnLiveBtn.addEventListener("click", () => {
    state.selectedHistoryEntry = null;
    renderInspector();
    announce("Returned to live telemetry data.");
  });

  el.pauseInspectorBtn.addEventListener("click", async () => {
    state.paused = !state.paused;
    if (!state.paused) {
      state.pausedNewCount = 0;
      state.selectedHistoryEntry = null;
      await pollFallback();
      renderInspector();
      announce("Telemetry stream resumed.");
    } else {
      announce("Telemetry stream paused.");
    }
    updatePausedUi();
  });

  el.inspectorSearch.addEventListener("input", () => {
    state.searchQuery = el.inspectorSearch.value.trim();
    renderInspector();
  });

  el.copyJsonBtn.addEventListener("click", async () => {
    const text = el.telemetryJson.textContent;
    if (!text) {
      announce("No JSON data is available to copy.");
      return;
    }
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        el.copyJsonBtn.textContent = "Copied";
        announce("JSON copied to clipboard.");
        window.setTimeout(() => {
          el.copyJsonBtn.textContent = "Copy JSON";
        }, 1400);
      }
    } catch (err) {
      console.error("Copy failed:", err);
      announce("Could not copy JSON.");
    }
  });

  for (let i = 0; i < el.tabs.length; i += 1) {
    const btn = el.tabs[i];
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      if (tab !== "history") {
        state.selectedHistoryEntry = null;
      } else {
        fetchHistory();
      }
      setActiveTab(tab, false);
    });

    btn.addEventListener("keydown", (event) => {
      let targetIdx = null;
      if (event.key === "ArrowRight") {
        targetIdx = (i + 1) % el.tabs.length;
      } else if (event.key === "ArrowLeft") {
        targetIdx = (i - 1 + el.tabs.length) % el.tabs.length;
      } else if (event.key === "Home") {
        targetIdx = 0;
      } else if (event.key === "End") {
        targetIdx = el.tabs.length - 1;
      }
      if (targetIdx !== null) {
        event.preventDefault();
        const nextBtn = el.tabs[targetIdx];
        const nextTab = nextBtn.dataset.tab;
        if (nextTab === "history") {
          fetchHistory();
        } else {
          state.selectedHistoryEntry = null;
        }
        setActiveTab(nextTab, true);
      }
    });
  }

  syncHomeAssistantTheme();
  pollFallback();
  fetchHistory();
  connectUiWebSocket();
})();
