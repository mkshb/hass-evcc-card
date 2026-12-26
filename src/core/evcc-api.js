import { discoverEntities } from "./entity-discovery.js";
import { HA_EVCC_MIN_VERSION } from "./constants.js";
import { versionBelow } from "../utils/version.js";
import { stateVal } from "../utils/state.js";
import { evccDate } from "../utils/format.js";

// ha-evcc WebSocket data API (capabilities, forecast, sessions, plan_preview). Methods are mixed into EvccCard.prototype.
export const evccApi = {
  // ── ha-evcc WebSocket data API ──────────────────────────────────────────
  // On-demand request/response commands served by evcc_intg. They return data
  // that does not map to entities (forecast curves, raw session history, plan
  // previews). Reads are slow-changing, so results are cached with a TTL.

  _hasCmd(name) {
    return Array.isArray(this._caps?.commands) && this._caps.commands.includes(name);
  },

  // ha-evcc older than HA_EVCC_MIN_VERSION: the capabilities probe is done and
  // brought no command (before 2026.6.3) or an older version (2026.6.3, which
  // lacks the loadpoint list). False while it runs, so nothing flashes on page load.
  _haEvccTooOld() {
    if (!this._capsLoaded) return false;
    return !this._caps?.commands?.length || versionBelow(this._caps.version, HA_EVCC_MIN_VERSION);
  },

  // Probe capabilities, once per entry and again while the loadpoint list is
  // missing (`force` asks although an answer is held, see _scheduleCapsRetry).
  // Older ha-evcc versions lack the command and the callWS rejects: a first
  // probe then marks the feature set empty so the UI degrades.
  _loadCapabilities(force = false) {
    if ((this._capsLoaded && !force) || this._capsLoading || !this._hass) return this._capsLoading;
    // A prefix change swaps the entry while this is in flight; the answer for
    // the old entry is then dropped and the new one's probe is already running.
    const entryId = this._entryId;
    const stale   = () => entryId !== this._entryId;
    // ha-evcc takes `entry_id` as an optional string: null would fail its
    // schema, and the card would take ha-evcc for too old.
    this._capsLoading = this._hass
      .callWS({ type: "evcc_intg/capabilities", ...(entryId ? { entry_id: entryId } : {}) })
      .then(res => {
        if (stale()) return;
        this._caps = {
          version:  res?.version ?? null,
          commands: Array.isArray(res?.commands) ? res.commands : [],
        };
        // ha-evcc answers before its entry is set up (evcc not reached yet,
        // or still starting) but without the loadpoint list then. An ha-evcc
        // that has the list at all (HA_EVCC_MIN_VERSION) is asked again.
        this._capsIncomplete = !!entryId && !Array.isArray(res?.loadpoints)
          && !versionBelow(this._caps.version, HA_EVCC_MIN_VERSION);
        // Build the loadpoint slug -> evcc API index map (ha-evcc 2026.6.x+),
        // so the plan preview targets the right loadpoint without guessing.
        // The same list carries evcc's title of each loadpoint, the name the
        // card shows wherever it names a loadpoint (_loadpointTitle).
        // `heating` marks the loadpoints the statistics count as heating
        // (energy history) instead of as charging (sessions).
        this._lpIndexMap = {};
        this._lpTitleMap = {};
        this._lpHeatingMap = {};
        for (const lp of (Array.isArray(res?.loadpoints) ? res.loadpoints : [])) {
          if (lp && lp.id != null && lp.index != null) this._lpIndexMap[lp.id] = Number(lp.index);
          if (lp && lp.id != null && lp.name) this._lpTitleMap[lp.id] = String(lp.name);
          if (lp && lp.id != null) this._lpHeatingMap[lp.id] = lp.heating === true;
        }
      })
      .catch(e => {
        if (stale()) return;
        // A probe asked again (`force`) that fails says nothing about ha-evcc:
        // the answer held stays, and so does _capsIncomplete, so the next
        // probe is scheduled. Only a first probe that fails marks the
        // feature set empty.
        if (force && this._caps?.commands?.length) {
          console.warn("[evcc-card] evcc_intg/capabilities: probe failed, keeping the answer held:", e?.message || e);
          return;
        }
        console.warn("[evcc-card] evcc_intg/capabilities not available:", e?.message || e);
        this._caps = { version: null, commands: [] };
      })
      .then(() => {
        if (stale()) return;
        this._capsLoaded  = true;
        this._capsLoading = null;
        if (this._capsIncomplete) this._scheduleCapsRetry();
        this._render();
      });
    return this._capsLoading;
  },

  // While the loadpoint list is missing, ask again every 15 s, only while the
  // card is on screen; connectedCallback picks it up again after a detach.
  _scheduleCapsRetry() {
    if (this._capsRetryTimer || !this._capsIncomplete || !this.isConnected) return;
    this._capsRetryTimer = setTimeout(() => {
      this._capsRetryTimer = null;
      if (this.isConnected && this._capsIncomplete) this._loadCapabilities(true);
    }, this._capsRetryMs ?? 15000);
  },

  // The probes the debug block and report show, asked for by the debug block
  // itself: every card asking for them would put forecast kinds into ha-evcc's
  // refresh that no shown block needs. Results arrive asynchronously;
  // _wsFetch.finally() triggers a re-render, the TTL keeps it at one request.
  _prefetchDebugProbes() {
    if (this._hasCmd("forecast"))     this._wsForecast("grid");
    if (this._hasCmd("sessions"))     this._wsSessions();
    if (this._hasCmd("energy_history")) this._statsHeatHistory(null);
    // plan_preview needs a loadpoint — skip here, probe only in debug report.
  },

  // Generic cached WS fetch. Returns fresh cached data synchronously; otherwise
  // kicks off the request (de-duplicated per cacheKey) and triggers a re-render
  // when it lands with something new. An answer equal to the cached one only
  // renews the TTL: the render drew it already. Returns null while data is
  // pending or on error.
  // Returns: null (pending/no hass), { data } on success, { error } on failure.
  _wsFetch(type, params, cacheKey, ttlMs) {
    if (!this._hass || !this._entryId) return null;

    const cached = this._wsCache[cacheKey];
    const now = Date.now();
    if (cached && (now - cached.ts) < ttlMs) return cached.result;

    if (!this._wsInflight[cacheKey]) {
      const entryId = this._entryId;
      const stale   = () => entryId !== this._entryId;   // entry swapped meanwhile, see _syncIntegrationInstance
      let changed = true;
      // Stores the answer, keeping the cached object when it is the same.
      const store = (result) => {
        const json = JSON.stringify(result);
        const prev = this._wsCache[cacheKey];
        changed = !prev || prev.json !== json;
        this._wsCache[cacheKey] = { ts: Date.now(), result: changed ? result : prev.result, json };
      };
      this._wsInflight[cacheKey] = this._hass
        .callWS({ type, entry_id: entryId, ...params })
        .then(data => {
          if (stale()) return;
          store({ data });
        })
        .catch(e => {
          if (stale()) return;
          const msg = e?.message || (typeof e === "object" ? JSON.stringify(e) : String(e));
          console.warn(`[evcc-card] ${type} failed:`, msg);
          store({ error: msg });
        })
        .finally(() => {
          if (stale()) return;
          delete this._wsInflight[cacheKey];
          if (!changed) return;
          // Throttle the re-render to avoid rapid DOM replacements.
          if (!this._wsRenderTimer) {
            this._wsRenderTimer = setTimeout(() => {
              this._wsRenderTimer = null;
              this._render();
            }, 500);
          }
        });
    }
    // Serve stale result while a refresh is in flight, else null (pending).
    return cached ? cached.result : null;
  },

  // kind: grid | feedin | co2 | solar | planner  →  { kind, rates[], smartCostType?, currency? }
  // capabilities + the "planner" kind ship in the same ha-evcc release, so
  // _hasCmd("forecast") already implies planner is accepted - no kind-level probe needed.
  _wsForecast(kind) {
    if (!this._hasCmd("forecast")) return null;
    return this._wsFetch("evcc_intg/forecast", { kind }, `forecast:${kind}`, 5 * 60 * 1000);
  },

  // evcc's optimizer result, passed through by ha-evcc (2026.10.1+) as evcc
  // pushes it:  { evopt, batteryForecast }, both null while the optimizer is
  // off. ha-evcc holds it in memory, so asking again costs evcc nothing.
  _wsOptimizer() {
    if (!this._hasCmd("optimizer")) return null;
    return this._wsFetch("evcc_intg/optimizer", {}, "optimizer", 30 * 1000);
  },

  // year/month optional  →  { sessions[] }
  _wsSessions(year, month) {
    if (!this._hasCmd("sessions")) return null;
    const params = {};
    if (year  != null) params.year  = year;
    if (month != null) params.month = month;
    return this._wsFetch("evcc_intg/sessions", params, `sessions:${year ?? ""}:${month ?? ""}`, 5 * 60 * 1000);
  },

  // evcc's energy history of the loadpoints (ha-evcc with energy_history):
  // { series: [{ title, group, isTemp?, data: [{ start, end, energy, ... }] }], currency }.
  // `from`/`to` are RFC3339, `aggregate` day or month. ha-evcc keeps an answer
  // until evcc has written its next 15 min slot, so the TTL only bounds how
  // long the current period on screen may lag behind.
  _wsEnergyHistory(from, to, aggregate) {
    if (!this._hasCmd("energy_history")) return null;
    return this._wsFetch("evcc_intg/energy_history", { from, to, aggregate, group: "loadpoint" },
      this._energyHistoryKey(from, to, aggregate), 5 * 60 * 1000);
  },

  _energyHistoryKey(from, to, aggregate) { return `energy_history:${aggregate}:${from}:${to}`; },

  // Canonical params + cache key for a plan_preview request. Shared by every
  // call site so the cached-read, the fetch and the invalidation all agree.
  _planPreviewParams(opts) {
    return {
      loadpoint: opts.loadpoint,
      kind:      opts.kind,
      value:     String(opts.value),
      timestamp: opts.timestamp,
    };
  },

  // The key carries the plan settings on top of the request parameters: the
  // static preview takes neither the precondition nor the continuous flag,
  // evcc applies the vehicle's current settings itself, so a cached preview is
  // only good for the settings it was computed with. Once HA reports a changed
  // setting, the render path finds nothing under the new key and fetches.
  _planPreviewKey(opts) {
    return "plan:" + JSON.stringify(this._planPreviewParams(opts)) + "|" + (opts.settings ?? "");
  },

  // The plan settings of a loadpoint as HA reports them, for the preview key,
  // and the vehicle at it: evcc computes the preview for that vehicle, so the
  // same target and time of another one is another preview.
  _planSettingsKey(lpName) {
    const ents = this._cachedEntities?.loadpoints?.[lpName]
      || discoverEntities(this._hass, this._getPrefix()).loadpoints[lpName] || {};
    const pre  = ents.plan_strategy_precondition ? stateVal(this._hass, ents.plan_strategy_precondition) : "";
    const cont = ents.plan_strategy_continuous   ? stateVal(this._hass, ents.plan_strategy_continuous)   : "";
    const veh  = ents.vehicle_name               ? stateVal(this._hass, ents.vehicle_name)               : "";
    return `${pre}|${cont}|${veh}`;
  },

  // opts: { loadpoint:int, kind:"soc"|"energy", value, timestamp }  →
  //       { duration, power, rates[], smartCostType, currency }
  // The ha-evcc 'plan_preview' command (2026.6.x) requires all four params; it is
  // a static, read-only preview (no 'repeating' kind, timestamp is mandatory).
  // Initiates a backend call (subject to _wsFetch TTL + in-flight coalescing).
  _wsPlanPreview(opts) {
    if (!this._hasCmd("plan_preview")) return null;
    const params = this._planPreviewParams(opts);
    return this._wsFetch("evcc_intg/plan_preview", params, this._planPreviewKey(opts), 60 * 1000);
  },

  // Render-path read: serve the cached preview regardless of age, and prime
  // exactly one fetch if nothing is cached or in flight. Unlike _wsPlanPreview,
  // this never re-hits the backend on TTL expiry — a result, once cached, is
  // served until the user changes an input (which re-fetches via
  // _requestPlanPreview). That keeps an idle plan card at zero backend calls,
  // as agreed with ha-evcc (marq24/ha-evcc#298): plan_preview is uncached
  // server-side, so the card must not generate background/idle traffic.
  // `prime: false` reads the cache only: an input change whose debounced
  // fetch is still pending asks for nothing here, or every render in between
  // would ask for the value of that moment.
  _wsPlanPreviewCached(opts, prime = true) {
    if (!this._hasCmd("plan_preview")) return null;
    const cacheKey = this._planPreviewKey(opts);
    const cached = this._wsCache[cacheKey];
    if (cached) return cached.result;
    if (prime && !this._wsInflight[cacheKey]) this._wsPlanPreview(opts);
    return null;
  },

  // A preview without a plan because the target lies beyond the known prices:
  // asked for again once the forecast reaches far enough for evcc to plan
  // (planner.go puts the plan off while the time after the last price covers
  // the whole charging duration). At most once per end of the prices, so an
  // evcc that still has no plan is not asked in a loop, and an idle card asks
  // for nothing.
  _refreshWaitingPreview(lpName, opts, preview, targetTs) {
    const rates = this._wsForecast(preview.smartCostType === "co2" ? "planner" : "grid")?.data?.rates;
    if (!rates?.length) return;
    const last = Math.max(...rates.map(r => evccDate(r.end)?.getTime() ?? 0));
    if (targetTs - last >= preview.duration * 1000) return;
    const cacheKey = this._planPreviewKey(opts);
    const asked    = `${cacheKey}|${last}`;
    if (this._planPreviewAsked[lpName] === asked) return;
    this._planPreviewAsked[lpName] = asked;
    // TTL 0: the answer held may be younger than its usual minute.
    this._wsFetch("evcc_intg/plan_preview", this._planPreviewParams(opts), cacheKey, 0);
  },

  // The evcc loadpoint index (1-based) that plan_preview and the loadpoint plan
  // services expect, while the card keys loadpoints by name slug. Only the list
  // from evcc_intg/capabilities knows it; guessing would show or write the plan
  // of another loadpoint. Returns null if the loadpoint is not in that list.
  _lpIndex(lpName) {
    return this._lpIndexMap?.[lpName] ?? null;
  },

  // Debounced plan preview fetch — called after SOC/time/vehicle changes.
  _requestPlanPreview(lpName) {
    const state  = this._planState[lpName];
    const target = this._planTarget(state);
    if (!target || !state.time || !this._hasCmd("plan_preview")) return;
    const lpIdx = this._lpIndex(lpName);
    if (lpIdx == null) return;

    clearTimeout(this._planPreviewDebounce[lpName]);
    this._planPreviewDebounce[lpName] = setTimeout(() => {
      // Pending no more: from here the render path may prime again (it reads
      // the cache only while this is set, see _renderPlanPreview).
      delete this._planPreviewDebounce[lpName];
      // What the inputs say now, not when the timer was set: a reset or
      // another vehicle in between can have emptied them (new Date(null)
      // would ask for a plan in 1970).
      const now = this._planTarget(state);
      if (!now || !state.time) return;
      // Convert datetime-local value to ISO 8601 with timezone offset
      const d = new Date(state.time);
      if (isNaN(d.getTime())) return;
      const ts = d.toISOString();
      const opts = { loadpoint: lpIdx, kind: now.kind, value: now.value, timestamp: ts, settings: this._planSettingsKey(lpName) };
      const cacheKey = this._planPreviewKey(opts);
      // Drop previews for OTHER inputs of this loadpoint (bounds the cache), but
      // keep the current one — refetching what we already have wastes a backend call.
      const pfx = `plan:{"loadpoint":${lpIdx},`;
      for (const key of Object.keys(this._wsCache)) {
        if (key.startsWith(pfx) && key !== cacheKey) delete this._wsCache[key];
      }
      // Already cached (e.g. primed by the render path) or in flight → no refetch.
      if (this._wsCache[cacheKey] || this._wsInflight[cacheKey]) return;
      this._wsPlanPreview(opts);
    }, 500);
  },
};
