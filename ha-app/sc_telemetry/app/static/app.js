(() => {
  "use strict";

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
    appVersionBadge: document.getElementById("appVersionBadge"),
    patchModeBadge: document.getElementById("patchModeBadge"),
    uiSocketBadge: document.getElementById("uiSocketBadge"),
    statMqtt: document.getElementById("statMqtt"),
    statBridge: document.getElementById("statBridge"),
    statGame: document.getElementById("statGame"),
    statSource: document.getElementById("statSource"),
    statActions: document.getElementById("statActions"),
    statRate: document.getElementById("statRate"),
    mockScenarioSelect: document.getElementById("mockScenarioSelect"),
    mockToggleBtn: document.getElementById("mockToggleBtn"),
    mockModeHint: document.getElementById("mockModeHint"),
    lastFrameMeta: document.getElementById("lastFrameMeta"),
    shipAvailPill: document.getElementById("shipAvailPill"),
    shipSummaryBody: document.getElementById("shipSummaryBody"),
    pilotAvailPill: document.getElementById("pilotAvailPill"),
    pilotSummaryBody: document.getElementById("pilotSummaryBody"),
    inspectorPausedPill: document.getElementById("inspectorPausedPill"),
    pauseInspectorBtn: document.getElementById("pauseInspectorBtn"),
    copyJsonBtn: document.getElementById("copyJsonBtn"),
    inspectorSearch: document.getElementById("inspectorSearch"),
    inspectorMeta: document.getElementById("inspectorMeta"),
    telemetryJson: document.getElementById("telemetryJson"),
    historyList: document.getElementById("historyList"),
    historyCountLabel: document.getElementById("historyCountLabel"),
    tabs: Array.from(document.querySelectorAll("[data-tab]")),
  };

  function setStatusValue(node, label, dotClass) {
    if (!node) return;
    node.textContent = "";
    if (dotClass !== null) {
      const dot = document.createElement("span");
      dot.className = "dot" + (dotClass ? " " + dotClass : "");
      node.appendChild(dot);
    }
    node.appendChild(document.createTextNode(label));
  }

  function formatPercent(ratio) {
    if (typeof ratio !== "number" || Number.isNaN(ratio)) return "--";
    return `${(ratio * 100).toFixed(1)}%`;
  }

  function formatNumber(val, digits, suffix) {
    if (typeof val !== "number" || Number.isNaN(val)) return "--";
    return `${val.toFixed(digits)}${suffix ? " " + suffix : ""}`;
  }

  function buildKvGrid(container, items) {
    container.className = "kv-grid";
    container.textContent = "";
    for (const [label, value] of items) {
      const cell = document.createElement("div");
      cell.className = "kv-item";
      const k = document.createElement("div");
      k.className = "k";
      k.textContent = label;
      const v = document.createElement("div");
      v.className = "v";
      v.textContent = value === null || value === undefined || value === "" ? "--" : String(value);
      cell.appendChild(k);
      cell.appendChild(v);
      container.appendChild(cell);
    }
  }

  function renderStatus(st) {
    if (!st) return;
    state.status = st;

    if (el.appVersionBadge && st.app_version) {
      el.appVersionBadge.textContent = `· v${st.app_version}`;
    }

    // SDK / connection badge
    const sdkVer = st.sdk_version || "sc-5.0.4";
    const connState = st.connection_state || "disconnected";
    if (connState === "auth_failed") {
      el.patchModeBadge.className = "patch-badge patch-4x";
      el.patchModeBadge.textContent = `Auth Failed · Check Passphrase`;
    } else if (connState === "connected" || st.game_connected) {
      el.patchModeBadge.className = "patch-badge patch-5x";
      el.patchModeBadge.textContent = st.actions_supported
        ? `SC 5.0 LIVE (${sdkVer}) · Controls On`
        : `SC 5.0 LIVE (${sdkVer}) · Telemetry Only`;
    } else {
      el.patchModeBadge.className = "patch-badge patch-unknown";
      el.patchModeBadge.textContent = `SC 5.0 LIVE (${sdkVer})`;
    }

    // Status tiles
    setStatusValue(
      el.statMqtt,
      st.mqtt_connected ? "Connected" : "Offline",
      st.mqtt_connected ? "ok" : "err"
    );

    if (st.ws_connected) {
      setStatusValue(el.statBridge, "PC Bridge Online", "ok");
    } else if (st.local_mock_running) {
      setStatusValue(el.statBridge, "Local Mock Active", "ok");
    } else {
      setStatusValue(el.statBridge, "Disconnected", "warn");
    }

    if (connState === "auth_failed") {
      setStatusValue(el.statGame, "Auth Failed (Invalid Passphrase)", "err");
    } else if (st.game_connected && st.game_spawned) {
      setStatusValue(el.statGame, "In-Game (Spawned)", "ok");
    } else if (st.game_connected) {
      setStatusValue(el.statGame, "Connected (Menu / Idle)", "warn");
    } else {
      const errMsg = st.last_status && st.last_status.error_code
        ? `Waiting (${st.last_status.error_code})`
        : connState && connState !== "disconnected"
          ? connState.replace(/_/g, " ")
          : "Disconnected";
      setStatusValue(el.statGame, errMsg, "err");
    }

    el.statSource.textContent = (st.source_mode || "--").toUpperCase();

    const actionsActive = Boolean(st.game_connected && st.actions_supported);
    setStatusValue(
      el.statActions,
      actionsActive ? "Enabled (26 safe)" : "Offline",
      actionsActive ? "ok" : "warn"
    );

    const hz = typeof st.frame_rate_hz === "number" ? st.frame_rate_hz.toFixed(1) : "0.0";
    el.statRate.textContent = `${hz} Hz`;

    el.lastFrameMeta.textContent = st.last_frame_ts
      ? `Last frame: ${st.last_frame_ts}`
      : "No frames received yet";

    // Mock controls
    const mockRunning = Boolean(st.mock_running);
    state.mock_running = mockRunning;
    el.mockToggleBtn.textContent = mockRunning ? "Stop Mock Simulator" : "Start Mock Simulator";
    el.mockToggleBtn.classList.toggle("active", mockRunning);
    el.mockModeHint.textContent = st.ws_connected
      ? "Target: PC Bridge (WS)"
      : "Target: Local App Fallback";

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
      el.shipAvailPill.className = "pill ok";
      el.shipAvailPill.textContent = "Online (Seated)";
      buildKvGrid(el.shipSummaryBody, [
        ["Ship", ship.name || ship.class_name],
        ["Manufacturer", ship.manufacturer],
        ["Master Mode", ship.master_mode || "--"],
        ["Speed", formatNumber(ship.speed, 1, "m/s")],
        ["Altitude", ship.altitude !== null && ship.altitude !== undefined ? formatNumber(ship.altitude, 0, "m") : "Space / OOR"],
        ["Hydrogen Fuel", formatPercent(ship.hydrogen_fuel)],
        ["Quantum Fuel", formatPercent(ship.quantum_fuel)],
        ["Quantum State", ship.qt_state || "--"],
        ["QT Destination", ship.qt_destination || "--"],
        ["Shields", ship.shields_level !== null && ship.shields_level !== undefined ? formatPercent(ship.shields_level) : "--"],
        ["Hull Health", ship.health !== null && ship.health !== undefined ? formatPercent(ship.health) : "--"],
        ["Landing Gear", ship.gear],
        ["Lights", ship.lights_enabled === null || ship.lights_enabled === undefined ? "--" : ship.lights_enabled ? "ON" : "OFF"],
        ["Doors", ship.doors_open ? `${ship.doors_open} / ${ship.doors_lock || "--"}` : "--"],
      ]);
    } else {
      el.shipAvailPill.className = "pill warn";
      el.shipAvailPill.textContent = spawned ? "Offline (On Foot)" : "Offline (Menu)";
      el.shipSummaryBody.className = "empty-state";
      el.shipSummaryBody.textContent = spawned
        ? "Pilot is currently on foot or EVA (no active vehicle)."
        : "No active ship telemetry. Board a ship or start the Mock Simulator.";
    }

    if (pilot && spawned) {
      el.pilotAvailPill.className = "pill ok";
      el.pilotAvailPill.textContent = pilot.locomotion || "Online";
      buildKvGrid(el.pilotSummaryBody, [
        ["Locomotion", pilot.locomotion],
        ["Crew Role", pilot.crew_role],
        ["Seat", pilot.seat_name || "None"],
        ["Location", pilot.location_zone || "--"],
        ["CrimeStat", pilot.crime_stat !== null && pilot.crime_stat !== undefined ? pilot.crime_stat : "--"],
        ["Health", pilot.health_pct !== null && pilot.health_pct !== undefined ? `${pilot.health_pct.toFixed(1)}%` : "--"],
        ["Oxygen", pilot.oxygen_pct !== null && pilot.oxygen_pct !== undefined ? `${pilot.oxygen_pct.toFixed(1)}%` : "--"],
        ["Hunger", pilot.hunger_pct !== null && pilot.hunger_pct !== undefined ? `${pilot.hunger_pct.toFixed(1)}%` : "--"],
        ["Thirst", pilot.thirst_pct !== null && pilot.thirst_pct !== undefined ? `${pilot.thirst_pct.toFixed(1)}%` : "--"],
        ["Body Temp", formatNumber(pilot.body_temperature, 1, "°C")],
        ["Heart Rate", formatNumber(pilot.heart_rate, 0, "bpm")],
        ["Gravity", formatNumber(pilot.gravity, 2, "G")],
        ["Atmosphere", pilot.breathable_atmosphere === true ? "Breathable" : pilot.breathable_atmosphere === false ? "Non-Breathable" : "--"],
        ["Ext Temp", pilot.external_temperature !== null && pilot.external_temperature !== undefined ? formatNumber(pilot.external_temperature, 1, "°C") : "Vacuum"],
      ]);
    } else {
      el.pilotAvailPill.className = "pill warn";
      el.pilotAvailPill.textContent = "Offline (Menu)";
      el.pilotSummaryBody.className = "empty-state";
      el.pilotSummaryBody.textContent =
        "No active pilot telemetry. Spawn into the universe or start the Mock Simulator.";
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
        notice: "raw capture is null on this frame (normalized payload shown below when Normalized tab is selected)",
        frame_seq: sourceFrame.frame_seq,
        source_mode: sourceFrame.source_mode,
        patch_mode: sourceFrame.patch_mode,
        raw: null,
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
    el.telemetryJson.hidden = showHistory;
    el.historyList.hidden = !showHistory;

    if (showHistory) {
      renderHistoryList();
      return;
    }

    const payload = getInspectedPayload();
    if (!payload) {
      el.inspectorMeta.textContent = "Waiting for telemetry frames...";
      el.telemetryJson.textContent = "{}";
      return;
    }

    const seq = payload.frame_seq !== undefined ? `seq #${payload.frame_seq}` : "frame";
    const src = state.selectedHistoryEntry
      ? `History snapshot (${state.selectedHistoryEntry.received_at})`
      : "Live stream";
    el.inspectorMeta.textContent = `${src} · ${seq}` + (state.searchQuery ? ` · filter="${state.searchQuery}"` : "");

    const filtered = state.searchQuery ? filterJsonTree(payload, state.searchQuery, null) : payload;
    if (filtered === undefined) {
      el.telemetryJson.textContent = `// No keys or values matched "${state.searchQuery}"`;
      return;
    }
    el.telemetryJson.textContent = JSON.stringify(filtered, null, 2);
  }

  function renderHistoryList() {
    el.historyList.textContent = "";
    const query = state.searchQuery.trim().toLowerCase();
    const entries = state.history.slice().reverse().filter((entry) => {
      if (!query) return true;
      return JSON.stringify(entry).toLowerCase().includes(query);
    });

    el.inspectorMeta.textContent = `Showing ${entries.length} of ${state.history.length} recent frames`;

    if (entries.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No recorded frames match the current filter.";
      el.historyList.appendChild(empty);
      return;
    }

    for (const entry of entries) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "history-row";
      const left = document.createElement("span");
      const groups = (entry.changed_groups || []).join(", ") || "full";
      left.textContent = `#${entry.frame_seq ?? "?"} · ${entry.patch_mode || "unknown"} · ${entry.source_mode || "live"} · ${groups}`;
      const right = document.createElement("span");
      right.className = "subtitle";
      right.textContent = entry.received_at || "";
      btn.appendChild(left);
      btn.appendChild(right);
      btn.addEventListener("click", () => {
        state.selectedHistoryEntry = entry;
        setActiveTab("normalized");
      });
      el.historyList.appendChild(btn);
    }
  }

  function setActiveTab(tabName) {
    state.activeTab = tabName;
    if (tabName !== "history" && state.selectedHistoryEntry === null) {
      // keep live
    }
    for (const btn of el.tabs) {
      const active = btn.dataset.tab === tabName;
      btn.setAttribute("aria-selected", active ? "true" : "false");
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    }
    renderInspector();
  }

  function updatePausedUi() {
    el.pauseInspectorBtn.setAttribute("aria-pressed", state.paused ? "true" : "false");
    el.pauseInspectorBtn.textContent = state.paused ? "Resume Stream" : "Pause Stream";
    el.inspectorPausedPill.hidden = !state.paused;
    el.inspectorPausedPill.textContent =
      state.pausedNewCount > 0 ? `Paused (${state.pausedNewCount} new)` : "Paused";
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
      el.uiSocketBadge.className = "pill ok";
      el.uiSocketBadge.textContent = "UI Push: Live";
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
      el.uiSocketBadge.className = "pill warn";
      el.uiSocketBadge.textContent = "UI Push: Polling Fallback";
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
    try {
      const scenario = el.mockScenarioSelect.value;
      const res = await fetch(apiUrl("./api/mock/toggle"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: !state.mock_running, scenario }),
      });
      if (res.ok) {
        await pollFallback();
      }
    } catch (err) {
      console.error("Mock toggle failed:", err);
    } finally {
      state.mockBusy = false;
      el.mockToggleBtn.disabled = false;
    }
  });

  el.pauseInspectorBtn.addEventListener("click", async () => {
    state.paused = !state.paused;
    if (!state.paused) {
      state.pausedNewCount = 0;
      state.selectedHistoryEntry = null;
      await pollFallback();
      renderInspector();
    }
    updatePausedUi();
  });

  el.inspectorSearch.addEventListener("input", () => {
    state.searchQuery = el.inspectorSearch.value.trim();
    renderInspector();
  });

  el.copyJsonBtn.addEventListener("click", async () => {
    const text = el.telemetryJson.textContent || "{}";
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        el.copyJsonBtn.textContent = "Copied!";
        window.setTimeout(() => {
          el.copyJsonBtn.textContent = "Copy JSON";
        }, 1200);
      }
    } catch (err) {
      console.error("Copy failed:", err);
    }
  });

  for (const btn of el.tabs) {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      if (tab !== "history") {
        state.selectedHistoryEntry = null;
      } else {
        fetchHistory();
      }
      setActiveTab(tab);
    });
  }

  // Initial load & live WS connection
  pollFallback();
  fetchHistory();
  connectUiWebSocket();
})();
