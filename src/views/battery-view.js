import { stateVal, attr, isOn, isLive, numVal, kwVal, kwhVal } from "../utils/state.js";
import { escHtml, escAttr } from "../utils/html.js";
import { evccDate, fmtPrice } from "../utils/format.js";
import { AXIS_FONT } from "../components/chart-px.js";

const HOUR = 3600 * 1000;
const DAY  = 24 * HOUR;
// How far the history can be paged back, as in evcc's battery view.
const HIST_MIN_OFFSET = -30;
// The history is drawn from means over this step (see _battDownsample).
const HIST_STEP = 5 * 60 * 1000;
// The reading line of the chart snaps to quarter hours, as evcc's slots do.
const SLOT = 15 * 60 * 1000;
const BAND_COLOR = { charge: "var(--evcc-green)", discharge: "var(--evcc-amber)" };

// The optimizer's actions for the current slot, as evcc names them
// (core/site_optimizer.go, currentSlotSuggestion). evcc 0.320 renames `hold`
// to `holddischarge` (evcc #36103); both read the same.
const SUGGESTION_ACTIONS = ["normal", "hold", "holddischarge", "charge", "holdcharge", "discharge"];

// ha-evcc keeps evcc's optimizer result in memory, as evcc pushes it, so
// asking again costs evcc nothing. Since 0.317 evcc runs the optimizer at once
// when the grid charge limit or grid discharging changed, before only on its
// next scheduled run; the card asks again a few seconds after its own write.
// evcc's "optimize" button starts a run at once; its icon turns until a new
// result is in, at most FORECAST_BUSY.
const FORECAST_RECHECK = [3000, 10000];
const FORECAST_BUSY    = 15 * 1000;
// Without a change in HA the card renders once a minute: now moves on, and a
// new plan is asked for (_battScheduleRefresh).
const REFRESH = 60 * 1000;

// The settings tab last picked, per ha-evcc instance (prefix), so a card that
// is opened again shows it. Storage that fails (private mode, full) only means
// the view starts at the first tab, as it did before.
const TAB_STORE = "evcc-card-battery-tab";
function readTab(prefix) {
  try { return (JSON.parse(localStorage.getItem(TAB_STORE)) || {})[prefix] ?? null; } catch (e) { return null; }
}
function rememberTab(prefix, key) {
  try {
    const all = JSON.parse(localStorage.getItem(TAB_STORE)) || {};
    all[prefix] = key;
    localStorage.setItem(TAB_STORE, JSON.stringify(all));
  } catch (e) { /* the tab still works, only not on the next visit */ }
}

// MDI paths (Material Design Icons, as used by HA).
const MDI = {
  battery:   "M16,20H8V6H16M16.67,4H15V2H9V4H7.33A1.33,1.33 0 0,0 6,5.33V20.67C6,21.4 6.6,22 7.33,22H16.67A1.33,1.33 0 0,0 18,20.67V5.33C18,4.6 17.4,4 16.67,4Z",
  car:       "M16,6L19,10H5L8,6H16M16,4H8L3,10V16H5V18H8V16H16V18H19V16H21V10L16,4M7,12A1,1 0 0,1 8,11A1,1 0 0,1 9,12A1,1 0 0,1 8,13A1,1 0 0,1 7,12M15,12A1,1 0 0,1 16,11A1,1 0 0,1 17,12A1,1 0 0,1 16,13A1,1 0 0,1 15,12Z",
  home:      "M10,20V14H14V20H19V12H22L12,3L2,12H5V20H10Z",
  bolt:      "M11 15H6L13 1V9H18L11 23V15Z",
  sun:       "M12,7A5,5 0 0,1 17,12A5,5 0 0,1 12,17A5,5 0 0,1 7,12A5,5 0 0,1 12,7M12,9A3,3 0 0,0 9,12A3,3 0 0,0 12,15A3,3 0 0,0 15,12A3,3 0 0,0 12,9M12,2L14.39,5.42C13.65,5.15 12.84,5 12,5C11.16,5 10.35,5.15 9.61,5.42L12,2M3.34,7L7.5,6.65C6.9,7.16 6.36,7.78 5.94,8.5C5.5,9.24 5.25,10 5.11,10.79L3.34,7M3.36,17L5.12,13.23C5.26,14 5.53,14.78 5.95,15.5C6.37,16.24 6.91,16.86 7.5,17.37L3.36,17M20.65,7L18.88,10.79C18.74,10 18.47,9.23 18.05,8.5C17.63,7.78 17.1,7.15 16.5,6.64L20.65,7M20.64,17L16.5,17.36C17.09,16.85 17.62,16.22 18.04,15.5C18.46,14.77 18.73,14 18.87,13.21L20.64,17M12,22L9.59,18.56C10.33,18.83 11.14,19 12,19C12.82,19 13.63,18.83 14.37,18.56L12,22Z",
  refresh:   "M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z",
  // mdi:auto-fix, evcc's automatic control (ha-evcc's icon of optimizer_automatic)
  autoFix:   "M7.5,5.6L5,7L6.4,4.5L5,2L7.5,3.4L10,2L8.6,4.5L10,7L7.5,5.6M19.5,15.4L22,14L20.6,16.5L22,19L19.5,17.6L17,19L18.4,16.5L17,14L19.5,15.4M22,2L20.6,4.5L22,7L19.5,5.6L17,7L18.4,4.5L17,2L19.5,3.4L22,2M13.34,12.78L15.78,10.34L13.66,8.22L11.22,10.66L13.34,12.78M14.37,7.29L16.71,9.63C17.1,10 17.1,10.65 16.71,11.04L5.04,22.71C4.65,23.1 4,23.1 3.63,22.71L1.29,20.37C0.9,20 0.9,19.35 1.29,18.96L12.96,7.29C13.35,6.9 14,6.9 14.37,7.29Z",
  lightbulb: "M12,2A7,7 0 0,0 5,9C5,11.38 6.19,13.47 8,14.74V17A1,1 0 0,0 9,18H15A1,1 0 0,0 16,17V14.74C17.81,13.47 19,11.38 19,9A7,7 0 0,0 12,2M9,21A1,1 0 0,0 10,22H14A1,1 0 0,0 15,21V20H9V21Z",
  grid:      "M8.28,5.45L6.5,4.55L7.76,2H16.23L17.5,4.55L15.72,5.44L15,4H9L8.28,5.45M18.62,8H14.09L13.3,5H10.7L9.91,8H5.38L4.1,10.55L5.89,11.44L6.62,10H17.38L18.1,11.45L19.89,10.56L18.62,8M17.77,22H15.7L15.46,21.1L12,15.9L8.53,21.1L8.3,22H6.23L9.12,11H11.19L10.83,12.35L12,14.1L13.16,12.35L12.81,11H14.88L17.77,22M11.4,15L10.5,13.65L9.32,18.13L11.4,15M14.68,18.12L13.5,13.64L12.6,15L14.68,18.12Z",
};

// Opens HA's more-info dialog of the entity on a click, as at the loadpoint
// (listeners.js makes the element focusable and wires the click).
const moreInfo = (entityId) => entityId ? ` data-more-info="${escAttr(entityId)}"` : "";

const icon = (path, size = 18, color = "currentColor") =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${size}" height="${size}" style="fill:${color}"><path d="${path}"/></svg>`;

// Battery mode. Methods are mixed into EvccCard.prototype.
//
// Everything the view shows comes from entities and the HA recorder, so it
// works for every evcc setup. What the optimizer adds (the suggestion per
// battery, the SoC forecast, highest/lowest) shows up on its own once the data
// is there; there is no option for it, and without data nothing hints at it.
// `hide_soc_chart: true` leaves the chart out, and with it the recorder query;
// highest/lowest and the recompute button stay in the status.
export const batteryView = {
  _renderBatteryBlock(site) {
    if (!site.battery_soc) return this._renderBattMissing(site);
    this._battScheduleRefresh();
    const forecast = this._battForecast();
    return `
      <div class="battery-block">
        <div class="lp-header">
          ${this._renderSiteDisabledWarn(site)}
          <span class="lp-name">${escHtml(this._config.title || this._t("homeBattery"))}</span>
        </div>
        ${this._renderBattStatus(site, forecast)}
        ${this._config.hide_soc_chart === true ? "" : this._renderBattHistory(site, forecast)}
        ${this._renderBattSettings(site)}
      </div>`;
  },

  _battScheduleRefresh() {
    if (this._battRefreshTimer) return;
    this._battRefreshTimer = setTimeout(() => {
      this._battRefreshTimer = null;
      if (this._config.mode === "battery") this._render();
    }, this._battRefreshMs ?? REFRESH);
  },

  // Without the state of charge there is no battery to show: instead of an
  // empty frame the header, with the triangle when the SoC sensor is disabled
  // (one of the entities it points at), a note on why, and the way into the
  // debug view.
  _renderBattMissing(site) {
    const socId = `sensor.${this._getPrefix()}battery_soc`;
    const off   = this._isEntityDisabled(socId);
    // Renamed in HA: ha-evcc's unique_id still names the id it created.
    const now   = !off && !this._hass.states[socId] ? this._renamedEntities?.[socId] : null;
    return `
      <div class="battery-block">
        <div class="lp-header">
          ${this._renderSiteDisabledWarn(site)}
          <span class="lp-name">${escHtml(this._config.title || this._t("homeBattery"))}</span>
        </div>
        <div class="empty">
          <p>${this._t(off ? "battSocDisabled" : now ? "battSocRenamed" : "noBattery", { id: `<code>${escHtml(socId)}</code>`, now: `<code>${escHtml(now ?? "")}</code>` })}</p>
          <p class="empty-debug-hint">
            ${this._t("emptyTryDebug")}
            <button class="debug-link" data-action="open-debug">${this._t("openDebugMode")}</button>
          </p>
        </div>
      </div>`;
  },

  // ── Status ──────────────────────────────────────────────────────────────

  // The batteries evcc reports one by one (battery_0 … battery_3). An index
  // without a SoC (ha-evcc creates the entities up front) does not count.
  _battDevices(site) {
    const out = [];
    for (let i = 0; i < 4; i++) {
      const socId = site[`battery_${i}_soc`];
      const soc   = socId ? parseFloat(stateVal(this._hass, socId)) : NaN;
      if (isNaN(soc)) continue;
      const pId   = site[`battery_${i}_power`];
      const power = kwVal(this._hass, pId);
      out.push({ index: i, socId, powerId: pId, soc, power, suggestion: this._battSuggestion(socId) });
    }
    return out;
  },

  // The optimizer's suggestion for the current slot, an attribute of the
  // per-battery SoC sensor. Like evcc, the card only shows it when it differs
  // from what the battery does anyway (actionable).
  _battSuggestion(socId) {
    const s = attr(this._hass, socId, "suggestion");
    if (!s || !s.actionable || !SUGGESTION_ACTIONS.includes(s.action)) return null;
    return s;
  },

  // A number in the HA language ("2,9" in German), at most `d` decimals.
  _battNum(v, d = 1) {
    return Number(v).toLocaleString(this._lang(), { maximumFractionDigits: d });
  },

  // A power in kW. evcc's power sign: positive discharges, negative charges.
  _battPowerText(power) {
    if (power == null) return "";
    if (Math.abs(power) < 0.05) return this._t("battIdle");
    const kw = `${this._battNum(Math.abs(power))} kW`;
    return power > 0 ? this._t("battDischarging", { power: kw }) : this._t("battCharging", { power: kw });
  },

  _battSocColor(soc) {
    return soc > 80 ? "var(--evcc-green)" : soc > 30 ? "var(--evcc-blue)" : "var(--evcc-amber)";
  },

  _renderBattStatus(site, forecast) {
    // While HA has no charge level (evcc not reached) the status says so with
    // a dash instead of an empty battery at 0 %.
    const socRaw  = numVal(this._hass, site.battery_soc);
    const soc     = socRaw ?? 0;
    const power   = kwVal(this._hass, site.battery_power);
    const cap     = kwhVal(this._hass, site.battery_capacity);
    const devices = this._battDevices(site);
    const color   = socRaw === null ? "var(--secondary-text-color)" : this._battSocColor(soc);

    const energy = cap > 0 && socRaw !== null
      ? `<div class="batt-stat"${moreInfo(site.battery_capacity)}><span class="batt-stat-label">${this._t("battEnergy")}</span><span class="batt-stat-val">${this._t("battOfTotal", { val: this._battNum(soc / 100 * cap), total: `${this._battNum(cap)} kWh` })}</span></div>`
      : "";
    const powerHtml = power !== null
      ? `<div class="batt-stat"${moreInfo(site.battery_power)}><span class="batt-stat-label">${this._t("battPower")}</span><span class="batt-stat-val">${this._battPowerText(power)}</span></div>`
      : "";

    // One battery: its suggestion goes into the summary. Several: each row
    // carries its own, the summary only the combined values.
    const single     = devices.length <= 1;
    const suggestion = single ? devices[0]?.suggestion : null;
    const suggestionId = single ? devices[0]?.socId : null;
    const rows = !single ? devices.map(d => `
        <div class="batt-dev-row">
          <span class="batt-dev-name"${moreInfo(d.socId)}>${this._t("battDevice", { n: d.index + 1 })}</span>
          <span class="batt-dev-bar"><span style="width:${Math.min(d.soc, 100)}%;background:${this._battSocColor(d.soc)}"></span></span>
          <span class="batt-dev-soc"${moreInfo(d.socId)}>${Math.round(d.soc)} %</span>
          <span class="batt-dev-power"${moreInfo(d.powerId)}>${this._battPowerText(d.power)}</span>
          ${d.suggestion ? this._renderBattSuggestion(d.suggestion, d.socId) : ""}
        </div>`).join("") : "";

    return `
      <div class="batt-status">
        <div class="batt-status-main">
          <span class="batt-status-icon" aria-label="${escAttr(this._t("homeBattery"))}" style="color:${color}"${moreInfo(site.battery_soc)}>${icon(MDI.battery, 32, color)}</span>
          <span class="batt-status-soc" style="color:${color}"${moreInfo(site.battery_soc)}>${socRaw === null ? "–" : `${Math.round(soc)} %`}</span>
          <div class="batt-status-stats">${energy}${powerHtml}</div>
        </div>
        <div class="batt-soc-bar"><span style="width:${Math.min(soc, 100)}%;background:${color}"></span></div>
        ${suggestion || forecast ? `<div class="batt-optimizer">
          ${suggestion ? this._renderBattSuggestion(suggestion, suggestionId) : ""}
          ${this._renderBattExtremes(forecast)}
          ${forecast ? this._renderBattRecompute(site) : ""}
        </div>` : ""}
        ${rows ? `<div class="batt-devs">${rows}</div>` : ""}
      </div>`;
  },

  // The suggestion is an attribute of the battery's SoC sensor, its more-info
  // dialog shows it.
  _renderBattSuggestion(s, socId) {
    return `<span class="batt-suggestion" data-suggestion="${s.action}" title="${this._t("battSuggestion")}"${moreInfo(socId)}>
        ${icon(MDI.lightbulb, 14)}<span>${this._t(`battAction_${s.action}`)}</span>
      </span>`;
  },

  // evcc's "optimize" button (ha-evcc 2026.10.2+); turns while evcc computes.
  // The optimizer mode shows it too, under its own label.
  _renderBattRecompute(site, labelKey = "battRecompute") {
    if (!isLive(this._hass, site.optimize)) return "";
    const busy  = this._battOptimizeBusy();
    const label = escAttr(this._t(labelKey));
    return `<button type="button" class="batt-recompute${busy ? " busy" : ""}" data-entity="${escAttr(site.optimize)}"
        title="${label}" aria-label="${label}"${busy ? ` aria-busy="true" disabled` : ""}>${icon(MDI.refresh, 16)}</button>`;
  },

  // "Highest / lowest" from the forecast; past points are left out.
  _renderBattExtremes(forecast) {
    if (!forecast) return "";
    const now = Date.now();
    const point = (p, high) => {
      const t = evccDate(p?.time);
      if (!t || t.getTime() < now) return "";
      const val = p.limit ? this._t(high ? "battFull" : "battEmpty") : `${Math.round(p.soc)} %`;
      return `<span class="batt-extreme">${this._t(high ? "battHighest" : "battLowest", { val })} · ${this._battTimeLabel(t)}</span>`;
    };
    return point(forecast.highest, true) + point(forecast.lowest, false);
  },

  // "14:30", "morgen 06:15" or "Fr 06:15" relative to today.
  _battTimeLabel(d) {
    const lang  = this._lang();
    const clock = d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
    const day   = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
    const diff  = Math.round((day(d) - day(new Date())) / DAY);
    if (diff === 0) return clock;
    if (diff === 1) return `${this._t("battTomorrow")} ${clock}`;
    return `${d.toLocaleDateString(lang, { weekday: "short" })} ${clock}`;
  },

  // ── Optimizer forecast ─────────────────────────────────────────────────
  // ha-evcc command evcc_intg/optimizer passes evcc's data through as it is:
  //   { evopt: <evcc's optimizer result>, batteryForecast: { highest, lowest } }
  // both null while the optimizer is off. The card converts it the way evcc's
  // own battery view does (assets/js/components/Battery/history.ts). Null while
  // the command is missing, pending, failed or there is nothing to show.
  // Switched off in evcc there is no plan either: ha-evcc keeps the last one.
  _battForecast() {
    if (this._optSwitchedOff(this._cachedEntities?.site)) return null;
    const data = this._wsOptimizer()?.data;
    if (!data) return null;
    const series = this._battForecastSeries(data.evopt);
    const bf     = data.batteryForecast;
    if (!series.length && !bf?.highest && !bf?.lowest) return null;
    return { series, highest: bf?.highest ?? null, lowest: bf?.lowest ?? null };
  },

  // Called by every write (actions.js). After an accepted write of the grid
  // charge limit or grid discharging, evcc's "optimize" button is pressed when
  // there is one (evcc before 0.317 does not compute again on its own, a later
  // one starts a second run that only repeats its own), and the forecast is
  // asked for again; an answer that has not changed draws nothing (_wsFetch).
  // The optimizer switched on, in the battery and the optimizer mode alike,
  // computes its first plan the same way, instead of the card serving the
  // answer from when it was off until the next refresh.
  _battForecastWritten(entityId, call) {
    const site = this._cachedEntities?.site;
    if (!site || !this._hasCmd("optimizer")) return;
    if (entityId === site.optimizer && this._expected[entityId]?.value === "on"
        && (this._config.mode === "battery" || this._config.mode === "optimizer")) {
      Promise.resolve(call).then(() => {
        if (isLive(this._hass, site.optimize)) this._battOptimize(site.optimize);
        else this._battForecastRecheck();
      }, () => {});
      return;
    }
    if (this._config.mode !== "battery") return;
    if (entityId !== site.battery_grid_charge_limit && entityId !== site.battery_grid_discharge) return;
    Promise.resolve(call).then(() => {
      if (this._battForecast() && isLive(this._hass, site.optimize)) this._battOptimize(site.optimize);
      else this._battForecastRecheck();
    }, () => {});
  },

  _battForecastRecheck() {
    for (const ms of FORECAST_RECHECK) {
      setTimeout(() => {
        if (this.isConnected) this._wsFetch("evcc_intg/optimizer", {}, "optimizer", 0);
      }, ms);
    }
  },

  // Starts an optimizer run in evcc. The button turns from the press until an
  // answer differs from the one before it, at most FORECAST_BUSY; a refused
  // press stops it at once.
  _battOptimize(buttonId) {
    const run = { json: this._wsCache.optimizer?.json, until: Date.now() + FORECAST_BUSY };
    this._battOptimizing = run;
    const end = () => {
      if (this._battOptimizing !== run) return;
      this._battOptimizing = null;
      if (this.isConnected) this._render();
    };
    Promise.resolve(this._pressButton(buttonId)).then(() => this._battForecastRecheck(), end);
    setTimeout(end, FORECAST_BUSY + 50);
    this._render();
  },

  _battOptimizeBusy() {
    const run = this._battOptimizing;
    if (!run) return false;
    if (Date.now() > run.until || this._wsCache.optimizer?.json !== run.json) {
      this._battOptimizing = null;
      return false;
    }
    return true;
  },

  // The combined SoC curve of the home batteries in percent. evcc lists
  // vehicles among the batteries too (type "vehicle"); the details at the same
  // index say which is which. The SoC comes in Wh: summed over the batteries
  // and divided by their summed capacity (kWh), as evcc's combined view does.
  _battForecastSeries(evopt) {
    const bats = evopt?.res?.batteries;
    const ts   = evopt?.details?.timestamp;
    if (!Array.isArray(bats) || !Array.isArray(ts)) return [];
    const homes = bats
      .map((b, i) => ({ soc: b?.state_of_charge, det: evopt.details.batteryDetails?.[i] }))
      .filter(h => h.det?.type === "battery" && h.det.capacity > 0 && Array.isArray(h.soc));
    if (!homes.length) return [];
    const capWh = homes.reduce((a, h) => a + h.det.capacity * 1000, 0);
    const out = [];
    ts.forEach((iso, j) => {
      const t = evccDate(iso)?.getTime();
      if (t == null || homes.some(h => typeof h.soc[j] !== "number")) return;
      out.push({ t, v: homes.reduce((a, h) => a + h.soc[j], 0) / capWh * 100 });
    });
    return out;
  },

  // ── History chart ──────────────────────────────────────────────────────

  // The window of the chart. Without a forecast it ends at "now" and spans two
  // days back; with one it runs from a day back to a day ahead. Paging moves it
  // by a day.
  _battWindow(hasForecast) {
    const offset = this._battHistOffset ?? 0;
    const now    = Date.now();
    const end    = now + offset * DAY + (hasForecast ? DAY : 0);
    return { start: end - 2 * DAY, end, now, offset };
  },

  // The SoC history from the HA recorder, cached per window (by its start
  // hour, so a window that moves with the clock or with the forecast fetches
  // anew). Every window moves with the clock, a paged one too (it ends a day
  // or more before now); the one reaching "now" is refetched every five
  // minutes, a past one every hour. When a window moves on at the full hour,
  // the hour before stands in while the new one loads, so the chart does not
  // blink.
  // `convert` turns the recorder's states ({ t, s }) into what is cached; the
  // default makes the SoC curve of them.
  _battHistory(entityId, start, end, convert = null) {
    const key    = `${entityId}|${Math.floor(start / HOUR)}`;
    this._battHistCache    ??= {};
    this._battHistInflight ??= {};
    const cached = this._battHistCache[key];
    const ttl    = end >= Date.now() - HOUR ? 5 * 60 * 1000 : 60 * 60 * 1000;
    if ((!cached || Date.now() - cached.ts > ttl) && !this._battHistInflight[key] && this._hass?.callWS) {
      this._battHistInflight[key] = this._hass.callWS({
        type: "history/history_during_period",
        start_time: new Date(start).toISOString(),
        end_time:   new Date(end).toISOString(),
        entity_ids: [entityId],
        minimal_response: true,
        no_attributes: true,
        significant_changes_only: false,
      }).then(res => {
        const states = (res?.[entityId] ?? []).map(s => ({ t: (s.lu ?? s.lc ?? 0) * 1000, s: s.s }));
        const pts = convert ? convert(states, end) : this._battDownsample(states
          .map(p => ({ t: p.t, v: parseFloat(p.s) }))
          .filter(p => !isNaN(p.v)), HIST_STEP);
        // Keep the cache bounded: paging through 30 days leaves 30 windows.
        // The ones fetched longest ago go first, never one that reaches "now"
        // (the chart comes back to it), and a refetched window counts as new.
        const cache = this._battHistCache;
        delete cache[key];
        const old = Object.keys(cache).filter(k => !(cache[k].end >= Date.now() - HOUR)).sort((a, b) => cache[a].ts - cache[b].ts);
        const over = Object.keys(cache).length + 1 - 40;
        for (const k of old.slice(0, Math.max(0, over))) delete cache[k];
        cache[key] = { ts: Date.now(), points: pts, end };
      }).catch(e => {
        console.warn("[evcc-card] history failed:", e?.message || e);
        this._battHistCache[key] = { ts: Date.now(), points: [], end };
      }).finally(() => {
        delete this._battHistInflight[key];
        this._render();
      });
    }
    if (cached) return cached.points;
    return this._battHistCache[`${entityId}|${Math.floor(start / HOUR) - 1}`]?.points || null;
  },

  // Time-weighted means per `step`: each state holds until the next one. A
  // sensor that reports every few seconds would otherwise put tens of thousands
  // of points into the SVG, and a state held for seconds (a reconnect that
  // reports 0 %) would draw a spike. The last state is kept as it is.
  _battDownsample(pts, step) {
    if (pts.length < 2) return pts;
    const out = [];
    let b0 = Math.floor(pts[0].t / step) * step, acc = 0, dur = 0;
    for (let i = 0; i < pts.length - 1; i++) {
      const v = pts[i].v, next = pts[i + 1].t;
      let t = pts[i].t;
      while (t < next) {
        const seg = Math.min(next, b0 + step) - t;
        acc += v * seg; dur += seg; t += seg;
        if (t >= b0 + step) {
          if (dur > 0) out.push({ t: b0, v: acc / dur });
          b0 += step; acc = 0; dur = 0;
        }
      }
    }
    if (dur > 0) out.push({ t: b0, v: acc / dur });
    out.push(pts[pts.length - 1]);
    return out;
  },

  // ── Grid charging and discharging in the chart ─────────────────────────
  // Behind the SoC curve, as bands: green while the battery charges from the
  // grid, amber while it discharges into it. The past comes from the recorder
  // (ha-evcc's active sensors), the future from the tariff against the limit,
  // the comparison evcc makes slot by slot and the tariff chart below shows.
  // evcc's own chart has neither; the card adds them so the SoC's rise and
  // fall can be read against them.

  // The intervals ({ s, e }) in which a binary sensor was on, from its states.
  // The last state holds on (e: Infinity): the cache is fetched again only
  // every few minutes, the band runs on to "now" in between.
  _battOnIntervals(states) {
    const out = [];
    states.forEach((p, i) => {
      if (p.s !== "on") return;
      const e = i + 1 < states.length ? states[i + 1].t : Infinity;
      if (e > p.t) out.push({ s: p.t, e });
    });
    return out;
  },

  // The bands of the window: [{ s, e, kind: "charge" | "discharge", future }].
  _battGridBands(site, win) {
    const bands = [];
    const histEnd = Math.min(win.end, win.now);
    for (const [kind, id] of [["charge", site.battery_grid_charge_active], ["discharge", site.battery_grid_discharge_active]]) {
      if (!id || !isLive(this._hass, id)) continue;
      const past = this._battHistory(id, win.start, histEnd, states => this._battOnIntervals(states)) ?? [];
      for (const b of past) bands.push({ s: b.s, e: Math.min(b.e, histEnd), kind, future: false });
    }
    // Under evcc's automatic control the optimizer decides in place of both
    // limits (core/site_battery.go): the tariff against a limit says nothing
    // about the future then, only the past stays.
    if (win.end > win.now && !this._optAutomatic(site)) {
      const future = (kind, rateKind, limitId, hit) => {
        const limit = limitId ? parseFloat(stateVal(this._hass, limitId)) : NaN;
        if (isNaN(limit)) return;
        for (const r of this._wsForecast(rateKind)?.data?.rates ?? []) {
          const s = evccDate(r.start)?.getTime(), e = evccDate(r.end)?.getTime();
          if (s == null || e == null || typeof r.value !== "number" || !hit(r.value, limit)) continue;
          if (e > win.now && s < win.end) bands.push({ s: Math.max(s, win.now), e: Math.min(e, win.end), kind, future: true });
        }
      };
      future("charge", "planner", site.battery_grid_charge_limit, (v, limit) => v <= limit);
      // evcc takes a feed-in limit only while discharging into the grid is allowed.
      if (isOn(this._hass, site.battery_grid_discharge)) {
        future("discharge", "feedin", site.battery_grid_discharge_limit, (v, limit) => v >= limit);
      }
      // Both at once: evcc charges, "to avoid buying and immediately selling"
      // (core/site_battery.go), so a future discharge band gives way where a
      // future charge band lies.
      const charge = bands.filter(b => b.future && b.kind === "charge");
      for (const d of bands.filter(b => b.future && b.kind === "discharge")) {
        let parts = [{ s: d.s, e: d.e }];
        for (const c of charge) {
          parts = parts.flatMap(p => c.e <= p.s || c.s >= p.e ? [p]
            : [{ s: p.s, e: c.s }, { s: c.e, e: p.e }].filter(q => q.e > q.s));
        }
        bands.splice(bands.indexOf(d), 1, ...parts.map(p => ({ ...d, ...p })));
      }
    }
    return bands.filter(b => b.e > win.start && b.s < win.end);
  },

  _renderBattHistory(site, forecast) {
    const fSeries = forecast?.series ?? [];
    const win     = this._battWindow(fSeries.length > 0);
    const histEnd = Math.min(win.end, win.now);
    const hist    = this._battHistory(site.battery_soc, win.start, histEnd);

    // Clip to the window: the cache may hold a wider range (fetched before
    // the forecast arrived). The last state before the window holds at its
    // left edge.
    const inWin  = hist ? hist.filter(p => p.t >= win.start && p.t <= histEnd) : [];
    const before = hist ? hist.filter(p => p.t < win.start).pop() : null;
    let points = before ? [{ t: win.start, v: before.v }, ...inWin] : inWin;
    // The live state closes the line at "now"; the recorder may lag behind.
    // A window in the past ends with the state that held at its end: the
    // recorder only lists changes, the last one inside the window holds on.
    if (win.offset === 0) {
      const live = parseFloat(stateVal(this._hass, site.battery_soc));
      if (!isNaN(live)) points.push({ t: win.now, v: live });
    } else if (points.length && points[points.length - 1].t < histEnd) {
      points.push({ t: histEnd, v: points[points.length - 1].v });
    }
    // The forecast continues from there; the slot that is running already is
    // covered by the live value.
    const fut = fSeries.filter(p => p.t > win.now && p.t <= win.end);
    if (fut.length && points.length) fut.unshift(points[points.length - 1]);

    // In pixels, in the width the chart has on screen (src/components/chart-px.js).
    const W = this._chartW("battery"), H = 130, ML = this._chartMargin(3), MR = 4, MT = 8, MB = 24;
    const CW = W - ML - MR, CH = H - MT - MB;
    const x = t => ML + (t - win.start) / (win.end - win.start) * CW;
    const y = v => MT + (1 - Math.max(0, Math.min(100, v)) / 100) * CH;
    const path = pts => pts.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join("");
    const area = pts => pts.length ? `${path(pts)}L${x(pts[pts.length - 1].t).toFixed(1)},${y(0)}L${x(pts[0].t).toFixed(1)},${y(0)}Z` : "";

    const grid = [0, 25, 50, 75, 100].map(v =>
      `<line x1="${ML}" x2="${W - MR}" y1="${y(v)}" y2="${y(v)}" stroke="var(--divider-color,#444)" stroke-width="0.5"/>` +
      `<text x="${ML - 5}" y="${(y(v) + AXIS_FONT * 0.35).toFixed(1)}" text-anchor="end" font-size="${AXIS_FONT}" fill="var(--secondary-text-color,#888)">${v}</text>`).join("");

    // Hour ticks every six hours; midnight carries the weekday, bold and in the
    // text colour, as the days are what the eye finds its way by.
    const lang = this._lang();
    let ticks = "";
    const first = new Date(win.start); first.setMinutes(0, 0, 0);
    for (let t = first.getTime() + HOUR; t < win.end; t += HOUR) {
      const d = new Date(t);
      if (d.getHours() % 6) continue;
      const midnight = d.getHours() === 0;
      const lbl  = midnight ? d.toLocaleDateString(lang, { weekday: "short" }) : `${d.getHours()}`;
      const font = midnight ? `font-weight="600" fill="var(--primary-text-color,#fff)"` : `fill="var(--secondary-text-color,#888)"`;
      ticks += `<line x1="${x(t)}" x2="${x(t)}" y1="${MT}" y2="${MT + CH}" stroke="var(--divider-color,#444)" stroke-width="${midnight ? 0.8 : 0.3}"/>` +
        `<text x="${x(t)}" y="${H - 7}" text-anchor="middle" font-size="${AXIS_FONT}" ${font}>${lbl}</text>`;
    }

    // Priority and buffer SoC as reference lines, in the colours their values
    // carry in the settings below (_battRefLine), which is what explains them.
    // The priority line is dotted, the buffer line dashed, so the two differ
    // without telling the colours apart.
    const dash = { priority: `stroke-dasharray="1.5 3" stroke-linecap="round"`, buffer: `stroke-dasharray="6 4"` };
    const ref = (id, kind) => {
      const v = id ? parseFloat(stateVal(this._hass, id)) : NaN;
      return this._battRefLine(v) ? `<line class="batt-ref ${kind}" x1="${ML}" x2="${W - MR}" y1="${y(v)}" y2="${y(v)}" stroke="var(--batt-${kind})"
          stroke-width="1.2" ${dash[kind]} vector-effect="non-scaling-stroke" opacity="0.9"/>` : "";
    };

    // Bands behind everything else, the future ones fainter, as the forecast
    // is drawn fainter than the history.
    const gridBands = this._battGridBands(site, win);
    const bands = gridBands.map(b => {
      const x0 = x(Math.max(b.s, win.start)), x1 = x(Math.min(b.e, win.end));
      return `<rect class="batt-band ${b.kind}${b.future ? " future" : ""}" x="${x0.toFixed(1)}" y="${MT}" width="${Math.max(0.5, x1 - x0).toFixed(1)}" height="${CH}"
          fill="${BAND_COLOR[b.kind]}" opacity="${b.future ? 0.12 : 0.22}"/>`;
    }).join("");
    // Always there, empty while there are no bands: the line it reserves in
    // CSS keeps the card the same height when the first band shows up.
    const kinds = ["charge", "discharge"].filter(k => gridBands.some(b => b.kind === k));
    const legend = `<div class="batt-band-legend">${kinds.map(k =>
      `<span><span class="batt-band-swatch ${k}"></span>${this._t(k === "charge" ? "battTabGridCharge" : "battTabGridDischarge")}</span>`).join("")}</div>`;

    const nowLine = win.now > win.start && win.now < win.end
      ? `<line x1="${x(win.now)}" x2="${x(win.now)}" y1="${MT}" y2="${MT + CH}" stroke="var(--primary-text-color,#fff)" stroke-width="1" opacity="0.6"/>` : "";

    // The reading line: the mouse moves it, a tap or the arrow keys set it,
    // the box under the chart shows the values at its time (_battSelect).
    this._battLast = { win, points, fut, bands: gridBands, kinds, x, y, W, ML, CW };
    const cur = this._battCursor(this._battSelected(win));
    const cursor = `<line class="batt-cursor" x1="${cur.cx}" x2="${cur.cx}" y1="${MT}" y2="${MT + CH}" stroke="var(--primary-text-color,#fff)" stroke-width="1" opacity="0.9"/>` +
      `<circle class="batt-cursor-dot" cx="${cur.cx}" cy="${cur.cy ?? MT}" r="3" fill="var(--evcc-blue)" stroke="var(--card-background-color,#fff)" stroke-width="1" visibility="${cur.cy == null ? "hidden" : "visible"}"/>`;

    const loading = hist === null;
    const svg = `
      <svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" class="batt-chart-svg" role="img" aria-label="${this._t("battHistory")}">
        <defs>
          <pattern id="batt-stripes" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="4" stroke="var(--evcc-blue)" stroke-width="1.5" opacity="0.35"/>
          </pattern>
        </defs>
        ${bands}${grid}${ticks}
        ${ref(site.priority_soc, "priority")}${ref(site.buffer_soc, "buffer")}
        ${points.length > 1 ? `<path d="${area(points)}" fill="var(--evcc-blue)" opacity="0.15"/><path d="${path(points)}" fill="none" stroke="var(--evcc-blue)" stroke-width="1.5" stroke-linejoin="round"/>` : ""}
        ${fut.length > 1 ? `<path d="${area(fut)}" fill="url(#batt-stripes)"/><path d="${path(fut)}" fill="none" stroke="var(--evcc-blue)" stroke-width="1.5" stroke-dasharray="4 3"/>` : ""}
        ${nowLine}${cursor}
      </svg>`;

    const canPrev = win.offset > HIST_MIN_OFFSET;
    const canNext = win.offset < 0;
    return `
      <div class="batt-section">
        <div class="batt-section-head">
          <span class="batt-section-title"${moreInfo(site.battery_soc)}>${this._t("battHistory")}</span>
          <span class="batt-stepper">
            <button class="batt-step" data-batt-step="-1" ${canPrev ? "" : "disabled"} aria-label="${this._t("battPrevDay")}">‹</button>
            <span class="batt-step-label">${win.offset === 0 ? this._t("battNow") : this._t("battDaysAgo", { n: -win.offset })}</span>
            <button class="batt-step" data-batt-step="1" ${canNext ? "" : "disabled"} aria-label="${this._t("battNextDay")}">›</button>
          </span>
        </div>
        <div class="batt-chart${loading ? " loading" : ""}" tabindex="0" role="group" aria-label="${escAttr(this._t("battChartLabel"))}">${svg}</div>${legend}
        <div class="opt-detail batt-detail" aria-live="polite">${this._renderBattDetail(this._battSelected(win))}</div>
      </div>`;
  },

  // The time the reading line stands at: the one picked while it lies in the
  // window, else now (or the end of a day in the past). Unpicked it follows now.
  _battSelected(win) {
    const t = this._battSel;
    return t != null && t >= win.start && t <= win.end ? t : Math.min(win.now, win.end);
  },

  // The value of a curve at time t, along its straight pieces as drawn; null
  // outside of it.
  _battValueAt(pts, t) {
    if (!pts.length || t < pts[0].t || t > pts[pts.length - 1].t) return null;
    let i = 0;
    while (pts[i].t < t) i++;
    if (i === 0 || pts[i].t === t) return pts[i].v;
    const a = pts[i - 1], b = pts[i];
    return a.v + (b.v - a.v) * (t - a.t) / (b.t - a.t);
  },

  // The state of charge at t: the history up to now, the forecast after it.
  _battSocAt(t) {
    const { win, points, fut } = this._battLast;
    return this._battValueAt(t > win.now ? fut : points, t);
  },

  // Where the line and its dot stand for time t, in the chart's pixels.
  _battCursor(t) {
    const { x, y } = this._battLast;
    const soc = this._battSocAt(t);
    return { cx: x(t).toFixed(1), cy: soc == null ? null : y(soc).toFixed(1) };
  },

  // The values at time t, under the chart: when, how far from now, the state
  // of charge (the forecast after now) and whether grid charging or
  // discharging was on or is planned, for the kinds the legend names.
  _renderBattDetail(t) {
    const last = this._battLast;
    if (!last) return "";
    const lang   = this._lang();
    const future = t > last.win.now;
    const now    = Date.now();
    const rel    = Math.floor(t / SLOT) === Math.floor(now / SLOT) ? this._t("battActiveNow")
      : this._t(t > now ? "fcIn" : "battAgo", { dur: this._fcDuration(Math.abs(t - now)) });
    const when   = `${new Date(t).toLocaleDateString(lang, { weekday: "short" })} ${this._optClock(t)}`;
    const row = (label, val, swatch) =>
      `<span class="opt-dk">${swatch}${escHtml(label)}</span><span class="opt-dv">${escHtml(val)}</span>`;
    const soc = this._battSocAt(t);
    let h = `<span class="opt-dt fc-dt"><span>${escHtml(when)}</span><span class="fc-rel">${escHtml(rel)}</span></span>`;
    h += row(this._t(future ? "battSocForecast" : "battHistory"), soc == null ? "–" : `${this._battNum(soc, 0)} %`,
      `<i class="opt-swatch line${future ? " batt-dash" : ""}" style="--sw:var(--evcc-blue)"></i>`);
    for (const kind of last.kinds) {
      // What runs right now ends at now in the chart, and is still on.
      const on   = last.bands.find(b => b.kind === kind && !b.future && b.s <= t && t === last.win.now && b.e === t);
      const band = on ?? last.bands.find(b => b.kind === kind && b.s <= t && t < b.e);
      h += row(this._t(kind === "charge" ? "battTabGridCharge" : "battTabGridDischarge"),
        band ? this._t(band.future ? "battPlanned" : "battActive") : "–",
        `<i class="opt-swatch band" style="--sw:${BAND_COLOR[kind]}"></i>`);
    }
    return h;
  },

  // Sets the reading line to time t: the line and the values right away,
  // without a render, as a pointer crossing the chart would otherwise render
  // the card at every step. The next render draws it from _battSel.
  _battSelect(t) {
    const last = this._battLast;
    if (!last || t == null) return;
    const { win } = last;
    t = Math.max(win.start, Math.min(win.end, t));
    // Picked at now, the line follows now: nothing picked (_battSelected).
    this._battSel = t === win.now ? null : t;
    const cur  = this._battCursor(t);
    const root = this.shadowRoot;
    const line = root.querySelector(".batt-cursor");
    if (line) { line.setAttribute("x1", cur.cx); line.setAttribute("x2", cur.cx); }
    const dot = root.querySelector(".batt-cursor-dot");
    if (dot) {
      dot.setAttribute("cx", cur.cx);
      if (cur.cy != null) dot.setAttribute("cy", cur.cy);
      dot.setAttribute("visibility", cur.cy == null ? "hidden" : "visible");
    }
    const det = root.querySelector(".batt-detail");
    if (det) det.innerHTML = this._renderBattDetail(t);
  },

  // The time under the pointer, on a quarter hour; close to now it is now,
  // where the history ends and the live value stands.
  _battTimeAt(el, clientX) {
    const last = this._battLast;
    if (!last) return null;
    const { win, W, ML, CW } = last;
    const r = el.getBoundingClientRect();
    if (!r.width) return null;
    const vx = (clientX - r.left) / r.width * W;
    const t  = win.start + (vx - ML) / CW * (win.end - win.start);
    if (win.now >= win.start && win.now <= win.end && Math.abs(t - win.now) < SLOT / 2) return win.now;
    return Math.round(t / SLOT) * SLOT;
  },

  // One step of the arrow keys: a quarter hour, with Shift an hour, landing
  // on the grid of quarter hours.
  _battStep(t, dir, big) {
    const step = big ? HOUR : SLOT;
    return dir < 0 ? Math.ceil(t / step) * step - step : Math.floor(t / step) * step + step;
  },

  // ── Settings ───────────────────────────────────────────────────────────
  // As in evcc's battery settings: one tab each for the battery usage, grid
  // charging and grid discharging, every switch in a row with the sentence
  // that says what it does. A tab whose entities ha-evcc does not provide is
  // left out; grid discharging (experimental in evcc) mostly is.

  _battTabs(site) {
    const has = id => isLive(this._hass, id);
    return [
      { key: "usage",     label: this._t("battTabUsage"),         show: has(site.priority_soc) || has(site.buffer_soc) || has(site.battery_discharge_control) },
      { key: "charge",    label: this._t("battTabGridCharge"),    show: has(site.battery_grid_charge_limit) },
      { key: "discharge", label: this._t("battTabGridDischarge"), show: has(site.battery_grid_discharge) },
    ].filter(tab => tab.show);
  },

  _renderBattSettings(site) {
    const tabs = this._battTabs(site);
    if (!tabs.length) return "";
    if (this._battTab === undefined) this._battTab = readTab(this._getPrefix());
    const cur  = tabs.find(tab => tab.key === this._battTab) ? this._battTab : tabs[0].key;
    const body = cur === "charge" ? this._renderBattGridCharge(site)
      : cur === "discharge" ? this._renderBattGridDischarge(site)
      : this._renderBattUsage(site);
    const head = tabs.length > 1
      ? `<div class="batt-tabs" role="tablist">${tabs.map(tab =>
          `<button class="batt-tab${tab.key === cur ? " active" : ""}" role="tab" aria-selected="${tab.key === cur}" data-batt-tab="${tab.key}">${tab.label}</button>`).join("")}</div>`
      : `<div class="batt-section-head"><span class="batt-section-title">${tabs[0].label}</span></div>`;
    return `<div class="batt-section">${head}<div class="batt-tab-body">${body}</div></div>`;
  },

  // A switch on the right of the sentence that says what it does. `locked`:
  // evcc refuses the setting (automatic control), the switch shows off and
  // takes no click.
  _battSwitchRow(desc, attrs, on, infoId, locked = false) {
    return `
      <div class="batt-switch-row${locked ? " locked" : ""}">
        <span class="batt-switch-desc"${moreInfo(infoId)}>${desc}</span>
        <button class="batt-discharge-toggle ${on ? "on" : ""}" role="switch" aria-checked="${on}"${/aria-label=/.test(attrs) ? "" : ` aria-label="${escAttr(String(desc).replace(/<[^>]*>/g, ""))}"`} data-on="${on}" ${attrs}${locked ? " disabled" : ""}>
          <span class="batt-toggle-knob"></span>
        </button>
      </div>`;
  },

  // Whether a priority or buffer SoC draws as a line in the chart: 0 and 100
  // mean none.
  _battRefLine(v) {
    return v > 0 && v < 100;
  },

  // evcc's note under a setting its automatic control takes over: "Disabled
  // by automatic control. The optimizer decides instead." It opens the
  // automatic control's more-info, where it is switched.
  _renderBattAutoHint(site) {
    return `<div class="batt-auto-hint"${moreInfo(site.optimizer_automatic)}>${icon(MDI.autoFix, 16)}<span>${this._t("battAutoControlled")}</span></div>`;
  },

  _renderBattUsage(site) {
    const val = id => {
      if (!id) return null;
      const v = parseFloat(stateVal(this._hass, id));
      return isNaN(v) ? null : v;
    };
    const opts = id => id ? (attr(this._hass, id, "options") ?? [])
      .map(o => parseFloat(o)).filter(o => !isNaN(o)).sort((a, b) => a - b) : [];

    const priorityVal    = val(site.priority_soc);
    // evcc reads a buffer SoC of 0 as 100, i.e. no buffer; ha-evcc then
    // reports no value at all.
    const bufferVal      = isLive(this._hass, site.buffer_soc) ? (val(site.buffer_soc) || 100) : null;
    const bufferStartVal = val(site.buffer_start_soc);

    const bufferOpts      = opts(site.buffer_soc).filter(o => (priorityVal === null || o >= priorityVal) && (bufferStartVal === null || bufferStartVal === 0 || o <= bufferStartVal));
    const bufferStartOpts = opts(site.buffer_start_soc).filter(o => o === 0 || bufferVal === null || o >= bufferVal);
    const priorityOpts    = opts(site.priority_soc).filter(o => bufferVal === null || o <= bufferVal);
    const bufferStartLabel = o => o === 0 ? this._t("battBufferStartNever")
      : o === 100 ? this._t("battBufferStartFull") : this._t("battBufferStartAbove", { soc: `${o} %` });

    // `line`: the value has a line in the chart and takes its colour.
    const inlineSelect = (entityId, v, filtered, labelFn, name, line = null) => {
      if (!entityId || v === null || !filtered.length) return "";
      const options = filtered.map(o =>
        `<option value="${o}"${o === v ? " selected" : ""}>${labelFn ? labelFn(o) : `${o} %`}</option>`).join("");
      const cls = line && this._battRefLine(v) ? ` ${line}` : "";
      return `<select class="batt-inline-select${cls}" data-entity="${entityId}" aria-label="${escAttr(name)}">${options}</select>`;
    };

    const item = (path, title, text, id) => `
      <div class="batt-text-item">
        <span class="batt-text-icon">${icon(path, 18, "var(--primary-color)")}</span>
        <div><div class="batt-text-title"${moreInfo(id)}>${title}</div><div class="batt-text-desc">${text}</div></div>
      </div>`;

    const items = [];
    if (site.priority_soc && priorityVal !== null) {
      const sel = inlineSelect(site.priority_soc, priorityVal, priorityOpts, null, this._t("battPriorityTitle"), "priority");
      items.push(item(MDI.sun, this._t("battPriorityTitle"),
        this._t(priorityVal > 0 ? "battPriority" : "battPriorityNone", { soc: sel }), site.priority_soc));
    }
    if (site.buffer_soc && bufferVal !== null) {
      const sel   = inlineSelect(site.buffer_soc, bufferVal, bufferOpts, null, this._t("battBufferTitle"), "buffer");
      const start = inlineSelect(site.buffer_start_soc, bufferStartVal, bufferStartOpts, bufferStartLabel, this._t("battBufferTitle"));
      items.push(item(MDI.bolt, this._t("battBufferTitle"),
        this._t(bufferVal < 100 ? "battBuffer" : "battBufferNone", { soc: sel, start }), site.buffer_soc));
    }
    // Under automatic control evcc refuses the setting and shows it off, as
    // a stored "on" no longer applies (BatteryConfigCard.vue).
    const auto = !!this._optAutomatic(site);
    const lock = isLive(this._hass, site.battery_discharge_control)
      ? this._battSwitchRow(this._t("battDischargeLock"),
          `data-entity="${site.battery_discharge_control}" data-domain="switch"`,
          !auto && isOn(this._hass, site.battery_discharge_control), site.battery_discharge_control, auto)
        + (auto ? this._renderBattAutoHint(site) : "")
      : "";
    return `<div class="batt-text-col">${items.join("")}</div>${lock}`;
  },

  // ── Grid charging and discharging ──────────────────────────────────────
  // evcc compares a tariff with a limit; the limit is switched on by setting
  // it and off by removing it (ha-evcc's clear button). Without the button the
  // limit can only be changed, so its switch is left out.

  _renderBattGridCharge(site) {
    const limitId = site.battery_grid_charge_limit;
    // Under automatic control evcc refuses the limit (409) and the optimizer
    // decides when to charge from the grid: the sentence, the note and the
    // tariff without a limit, no switch, no slider, no selector. ha-evcc after
    // 2026.11.2 also reports the limit unavailable then (an AvailableRule on
    // optimizerAutomatic), which is all the card sees while the select is
    // disabled: the same without the note, as the card cannot say why.
    const auto = this._optAutomatic(site);
    if (auto || stateVal(this._hass, limitId) === "unavailable") {
      return `<div class="batt-switch-row locked"><span class="batt-switch-desc"${moreInfo(limitId)}>${this._t("battGridChargeDesc")}</span></div>
        ${auto ? this._renderBattAutoHint(site) : ""}
        ${this._battSlots("planner", null, () => false)?.html ?? ""}`;
    }
    const isCo2   = (attr(this._hass, limitId, "unit_of_measurement") ?? "") === "g/kWh";
    return this._renderBattLimit({
      key: "charge", limitId, activeId: site.battery_grid_charge_active,
      desc: this._t("battGridChargeDesc"), label: this._t(isCo2 ? "battCo2Limit" : "battPriceLimit"),
      kind: "planner", hit: (v, limit) => v <= limit,
    });
  },

  // One switch for the whole of it: on allows discharging into the grid and
  // sets the limit to the feed-in rate of the moment, off disallows it and evcc
  // drops the limit itself. evcc refuses a limit while discharging is not
  // allowed, so the limit shows only while it is; the feed-in rates always do,
  // as the grid rates do on the grid charging tab.
  _renderBattGridDischarge(site) {
    const allowId = site.battery_grid_discharge;
    const allowed = isOn(this._hass, allowId);
    const limitId = isLive(this._hass, site.battery_grid_discharge_limit) ? site.battery_grid_discharge_limit : null;
    const row = this._battSwitchRow(
      `${this._t("battGridDischargeDesc")} <span class="batt-experimental">${this._t("battExperimental")}</span>`,
      `data-batt-discharge="${allowId}" data-limit="${limitId ?? ""}"`, allowed, allowId);
    if (!allowed || !limitId) return row + (this._battSlots("feedin", null, () => false)?.html ?? "");
    return row + this._renderBattLimit({
      limitId, activeId: site.battery_grid_discharge_active, label: this._t("battFeedInLimit"),
      kind: "feedin", hit: (v, limit) => v >= limit, noSwitch: true,
    });
  },

  // `noSwitch`: the limit is switched with something else (grid discharging),
  // only its slider shows.
  _renderBattLimit({ key, limitId, activeId, desc, label, kind, hit, noSwitch = false }) {
    const limit   = parseFloat(stateVal(this._hass, limitId));
    const set     = !isNaN(limit);
    const clearId = noSwitch ? null : this._limitClear(limitId);
    const active  = activeId ? isOn(this._hass, activeId) : false;
    const row = noSwitch ? ""
      : clearId
      ? this._battSwitchRow(desc, `aria-label="${escAttr(label)}" data-batt-limit="${key}" data-entity="${limitId}" data-clear="${clearId}" data-kind="${kind}"`, set, limitId)
      : `<div class="batt-switch-row"><span class="batt-switch-desc"${moreInfo(limitId)}>${desc}</span></div>`;
    const slots = this._battSlots(kind, set ? limit : null, hit, this._battPick(limitId, kind));
    const time  = set ? `
        <div class="batt-active-row">
          <span>${this._t("battActiveTime")}</span>
          <span class="batt-active-val">
            ${active ? `<span class="batt-chip active"${moreInfo(activeId)}>${icon(MDI.grid, 12)} ${this._t("battActiveNow")}</span>` : ""}
            ${slots ? this._t("battActiveHours", { active: `${this._battNum(slots.hours)} h`, total: "24 h" }) : ""}
          </span>
        </div>` : "";
    return `
      ${row}
      ${set || !clearId ? this._sliderRow(limitId, label, null, false, this._t("battNoLimit")) : ""}
      ${time}
      ${slots ? slots.html : ""}`;
  },

  // The tariff slots of the next 24 hours, the ones that meet the limit
  // highlighted: when evcc would charge from or discharge into the grid. A set
  // limit draws as a line at its level. `pick` ({ id, dir } of the limit
  // entity, _battPick) makes the columns the selector of that limit.
  // { html, hours } or null without a forecast.
  _battSlots(kind, limit, hit, pick = null) {
    const res   = this._wsForecast(kind);
    const rates = res?.data?.rates;
    if (!Array.isArray(rates) || !rates.length) return null;
    const now = Date.now();
    const end = now + DAY;
    const slots = rates.map(r => ({ s: evccDate(r.start)?.getTime(), e: evccDate(r.end)?.getTime(), v: r.value }))
      .filter(r => r.s != null && r.e != null && r.e > now && r.s < end && typeof r.v === "number");
    if (!slots.length) return null;

    // The feed-in tariff is always a price; the planner follows the cost type.
    // A price reads in ct as in evcc (fmtPrice), a CO₂ intensity in g/kWh.
    const isCo2 = kind === "planner" && res.data.smartCostType === "co2";
    const lang  = this._lang();
    const fmt   = v => isCo2 ? `${this._battNum(v, 0)} g/kWh` : fmtPrice(v, res.data.currency, lang);
    const vals  = slots.map(r => r.v);
    const min   = Math.min(...vals), max = Math.max(...vals);
    // The range with the unit once: "10,0 – 28,1 ct/kWh".
    const range = isCo2 ? `${this._battNum(min, 0)} – ${fmt(max)}`
      : `${fmtPrice(min, res.data.currency, lang, { unit: false })} – ${fmt(max)}`;
    const lo    = Math.min(min, 0);
    const span  = (max - lo) || 1;

    // Tall enough that the limit line is a thin mark next to the columns. In
    // pixels, in the width the chart has on screen (src/components/chart-px.js).
    const W = this._chartW("batterySlots"), H = 72, MB = 16;
    const bw = W / slots.length;
    let activeMs = 0;
    // Charging green, discharging amber, as evcc tells the two apart.
    const hitColor = kind === "feedin" ? "var(--evcc-amber)" : "var(--evcc-green)";
    const bars = slots.map((r, i) => {
      const on = limit !== null && hit(r.v, limit);
      if (on) activeMs += Math.min(r.e, end) - Math.max(r.s, now);
      const h = Math.max(2, (r.v - lo) / span * (H - MB - 2));
      const d = new Date(r.s);
      const tick = d.getMinutes() === 0 && d.getHours() % 6 === 0
        ? `<text x="${(i * bw + bw / 2).toFixed(1)}" y="${H - 3}" text-anchor="middle" font-size="${AXIS_FONT}" fill="var(--secondary-text-color,#888)">${d.getHours()}</text>` : "";
      const x = (i * bw + 0.3).toFixed(1), w = Math.max(0.5, bw - 0.6).toFixed(1);
      const label = `${d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" })} · ${fmt(r.v)}`;
      const bar = `<rect class="batt-slot-bar" x="${x}" y="${(H - MB - h).toFixed(1)}" width="${w}" height="${h.toFixed(1)}" rx="0.5"
          fill="${on ? hitColor : "var(--secondary-text-color,#888)"}" opacity="${on ? 0.9 : 0.3}"/>`;
      // A transparent rect over the whole column, drawn last so it catches the
      // pointer: a two pixel bar is no hover or click target. Where the column
      // is not the selector it carries the browser's own tooltip, otherwise the
      // legend shows the value (_battPickShow), which needs no hover delay.
      const hitbox = `<rect class="batt-slot-hit" x="${x}" y="0" width="${w}" height="${H - MB}" fill="transparent">${pick ? "" : `<title>${escHtml(label)}</title>`}</rect>`;
      // A column of the selector is a button for the keyboard too, out of the
      // tab order: the chart itself is the one tab stop, the arrow keys walk
      // the columns from there (_attachBatteryListeners).
      const keys = pick ? ` role="button" tabindex="-1" aria-label="${escAttr(label)}"` : "";
      return `<g class="batt-slot"${pick ? ` data-slot="${i}" data-v="${r.v}" data-label="${escAttr(label)}"` : ""}${keys}>${bar}${hitbox}</g>${tick}`;
    }).join("");
    // The limit at its level, clamped to the chart; outside the drawn range it
    // sits on the edge, where it still tells on which side the columns are.
    // Drawn behind the columns: those that meet a charge limit stay below it,
    // the ones that cross it are faint, so the line shows without covering.
    const ly   = limit !== null ? H - MB - Math.max(0, Math.min(H - MB, (limit - lo) / span * (H - MB - 2))) : null;
    const line = ly !== null ? `<line class="batt-slots-limit" x1="0" x2="${W}" y1="${ly.toFixed(1)}" y2="${ly.toFixed(1)}" stroke="var(--primary-text-color,#fff)"
          stroke-width="1" stroke-dasharray="4 3" vector-effect="non-scaling-stroke" opacity="0.6" pointer-events="none"/>` : "";

    const title = this._t(kind === "feedin" ? "battFeedInRate" : isCo2 ? "battCo2Rate" : "battGridRate");
    // A chart of another rate or limit, or one that stops being the selector,
    // is a new element for the morph (data-key): the picked column of the
    // legend (data-morph-keep) and the tab stop and button roles the morph
    // leaves on an element stay with the chart they belong to.
    return {
      hours: activeMs / HOUR,
      html: `
      <div class="batt-slots${pick ? " pick" : ""}" data-key="batt-slots:${kind}:${pick ? escAttr(pick.id) : "-"}"${pick ? ` data-pick-id="${pick.id}" data-pick-dir="${pick.dir}" tabindex="0" aria-label="${escAttr(title)}"` : ""}>
        <svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" class="batt-slots-svg">${line}${bars}</svg>
        <div class="batt-slots-legend"><span>${escHtml(title)}</span>${pick ? `<span class="batt-slots-pick" data-morph-keep></span>` : ""}<span>${escHtml(range)}</span></div>
      </div>`,
    };
  },

  // The value a limit starts with when it is switched on: one step clear of the
  // tariff right now, so nothing happens until the price moves; within the
  // entity's range. evcc charges from the grid while the rate is at or below
  // the limit and discharges while the feed-in rate is at or above it
  // (site_battery.go), so a limit on the rate itself would act at once.
  _battLimitStart(limitId, kind) {
    const now   = Date.now();
    const rate  = this._wsForecast(kind)?.data?.rates?.find(r =>
      evccDate(r.start)?.getTime() <= now && evccDate(r.end)?.getTime() > now);
    const unit  = attr(this._hass, limitId, "unit_of_measurement") ?? "";
    const sensor = `sensor.${this._getPrefix()}${kind === "feedin" ? "tariff_feed_in" : unit === "g/kWh" ? "tariff_co2" : "tariff_grid"}`;
    let v = typeof rate?.value === "number" ? rate.value : parseFloat(stateVal(this._hass, sensor));
    const min  = attr(this._hass, limitId, "min") ?? 0;
    const max  = attr(this._hass, limitId, "max") ?? 1;
    // The step the slider walks, `slider_steps` included, so the start sits on it.
    const step = this._sliderStepOverride(limitId) ?? attr(this._hass, limitId, "step") ?? 0.005;
    if (isNaN(v)) v = Math.max(min, 0);
    else {
      const n = v / step;
      v = (kind === "feedin" ? Math.floor(n + 1e-9) + 1 : Math.ceil(n - 1e-9) - 1) * step;
    }
    v = Math.min(max, Math.max(min, v));
    return Number(v.toFixed(6));
  },

  // ── The tariff chart as the limit selector ─────────────────────────────
  // evcc lets a click on a column of its price chart set the limit to that
  // column's price. The card does the same in both charts, the one of grid
  // charging and the one of grid discharging.

  _battPick(limitId, kind) {
    if (!limitId || !this._hass?.states?.[limitId]) return null;
    // evcc charges below the limit and discharges above it.
    return { id: limitId, dir: kind === "feedin" ? "down" : "up" };
  },

  // The value a clicked column writes: its price on the entity's step, rounded
  // away from the column (up for charging, down for discharging), so the
  // column that was clicked ends up on the side that charges or discharges.
  // Within the entity's range.
  _battPickValue(limitId, v, dir) {
    if (!limitId || !isFinite(v)) return null;
    const min  = attr(this._hass, limitId, "min") ?? 0;
    const max  = attr(this._hass, limitId, "max") ?? 1;
    const step = this._sliderStepOverride(limitId) ?? (attr(this._hass, limitId, "step") ?? 0.005);
    const n    = (v - min) / step;
    // The epsilon leaves a price that already sits on a step where it is: the
    // division puts it a hair above or below the whole number.
    const k    = dir === "down" ? Math.floor(n + 1e-9) : Math.ceil(n - 1e-9);
    return Number(Math.min(max, Math.max(min, min + k * step)).toFixed(6));
  },

  // Time and price of the column under the pointer, in the legend of its own
  // chart: the browser's tooltip takes a moment, goes away on its own and
  // never shows on a touch screen. `armed` notes the column for the second
  // tap, which a touch needs because it has no hover to show the value first.
  _battPickShow(slot, armed) {
    const info = slot.closest(".batt-slots")?.querySelector(".batt-slots-pick");
    if (!info) return;
    info.textContent = slot.dataset.label ?? "";
    info.dataset.armed = armed ? slot.dataset.slot : "";
  },

  _battPickClear(box) {
    const info = box?.querySelector(".batt-slots-pick");
    if (!info) return;
    info.textContent = "";
    info.dataset.armed = "";
  },

  // Listeners of the battery view: the discharge toggle, the inline selects
  // and the history stepper. Called by _attachListeners() after every render.
  _attachBatteryListeners() {
    this._fresh(".batt-chart").forEach(el => {
      this._observeChart(el, "battery");
      const pick = ev => this._battSelect(this._battTimeAt(el, ev.clientX));
      el.addEventListener("pointermove", ev => { if (ev.pointerType === "mouse") pick(ev); });
      el.addEventListener("pointerdown", pick);
      el.addEventListener("keydown", ev => {
        const last = this._battLast;
        if (!last) return;
        const { win } = last;
        const t   = this._battSelected(win);
        const dir = { ArrowLeft: -1, ArrowRight: 1 }[ev.key];
        let to = { Home: win.start, End: win.end }[ev.key];
        if (dir) {
          to = this._battStep(t, dir, ev.shiftKey);
          // An arrow crossing now lands on it, where the live value stands.
          if ((t - win.now) * (to - win.now) < 0) to = win.now;
        }
        if (to === undefined) return;
        ev.preventDefault();
        this._battSelect(to);
      });
    });
    this._fresh(".batt-slots").forEach(el => this._observeChart(el, "batterySlots"));
    // One listener for every switch of the view, deciding by the element's
    // attributes at the time of the click: a render morphs one tab into the
    // next, and a button that was the discharge lock a moment ago may be the
    // grid charging switch now, with the listener it was given back then.
    this._fresh("button.batt-discharge-toggle").forEach(btn => {
      btn.addEventListener("click", () => {
        const on = btn.dataset.on === "true";
        const d  = btn.dataset;
        if (d.battLimit) {
          if (on) this._clearLimit(d.clear, d.entity);
          else    this._setNumberValue(d.entity, this._battLimitStart(d.entity, d.kind));
        } else if (d.battDischarge) {
          const limit = d.limit || null;
          this._setGridDischarge(d.battDischarge, limit, !on, limit ? this._battLimitStart(limit, "feedin") : null);
        } else if (d.entity) {
          this._toggleEntity(d.domain, d.entity, on);
        }
        this._render();
      });
    });

    // The tariff charts as the limit selector. Bound to the block, which
    // outlives the morph; the columns inside do not.
    this._fresh(".battery-block").forEach(block => {
      const slotOf = e => e.target?.closest?.(".batt-slots.pick .batt-slot");
      // A touch fires pointerover with every tap, before the click; showing
      // the column there would drop the note of the first tap.
      block.addEventListener("pointerover", e => {
        const slot = slotOf(e);
        if (slot && e.pointerType !== "touch") this._battPickShow(slot, false);
      });
      // Only a mouse leaves: after a tap the value has to stay in the legend,
      // it is what the second tap confirms.
      block.addEventListener("pointerout", e => {
        if (e.pointerType !== "mouse") return;
        const box = e.target?.closest?.(".batt-slots.pick");
        if (box && !box.contains(e.relatedTarget)) this._battPickClear(box);
      });
      block.addEventListener("pointerdown", e => { this._battTouch = e.pointerType !== "mouse"; });
      // What hover does for the mouse, focus does for the keyboard: the
      // column under the focus shows its time and price, Enter writes it
      // (the shared handler clicks every role="button").
      block.addEventListener("focusin", e => {
        const slot = slotOf(e);
        if (slot) this._battPickShow(slot, false);
      });
      block.addEventListener("focusout", e => {
        const box = e.target?.closest?.(".batt-slots.pick");
        if (box && !box.contains(e.relatedTarget)) this._battPickClear(box);
      });
      // The chart is one tab stop; from there the arrow keys walk the columns,
      // Escape steps back out to it. Enter and Space on a column are left to
      // the shared keyboard handler, which clicks it.
      block.addEventListener("keydown", e => {
        const box = e.target?.closest?.(".batt-slots.pick");
        if (!box) return;
        // A key is no tap: Enter and Space write the column in focus at once,
        // the value is in the legend since the focus landed on it.
        if (e.key === "Enter" || e.key === " ") this._battTouch = false;
        const slots = [...box.querySelectorAll(".batt-slot")];
        if (!slots.length) return;
        const at = slots.indexOf(e.target.closest(".batt-slot"));
        if (e.key === "Escape" && at >= 0) {
          this._battPickClear(box);
          box.focus();
        } else if (e.key === "ArrowRight" || (at < 0 && (e.key === "Enter" || e.key === " "))) {
          slots[at < 0 ? 0 : Math.min(at + 1, slots.length - 1)].focus({ preventScroll: true });
        } else if (e.key === "ArrowLeft") {
          slots[at < 0 ? slots.length - 1 : Math.max(at - 1, 0)].focus({ preventScroll: true });
        } else if (e.key === "Home" || e.key === "End") {
          slots[e.key === "Home" ? 0 : slots.length - 1].focus({ preventScroll: true });
        } else return;
        e.preventDefault();
      });
      block.addEventListener("click", e => {
        const slot = slotOf(e);
        if (!slot) return;
        const box  = slot.closest(".batt-slots");
        const info = box.querySelector(".batt-slots-pick");
        // First tap shows the price, second tap writes it: without a hover
        // nobody would see what a column costs before it becomes the limit.
        if (this._battTouch && info?.dataset.armed !== slot.dataset.slot) {
          this._battPickShow(slot, true);
          return;
        }
        const v = this._battPickValue(box.dataset.pickId, Number(slot.dataset.v), box.dataset.pickDir);
        if (v === null) return;
        this._battPickClear(box);
        this._setNumberValue(box.dataset.pickId, v);
        this._render();
      });
    });

    this._fresh("button.batt-recompute").forEach(btn => {
      btn.addEventListener("click", () => { if (!btn.disabled) this._battOptimize(btn.dataset.entity); });
    });

    this._fresh(".batt-inline-select").forEach(sel => {
      sel.addEventListener("change", () => {
        this._setSelectOption(sel.dataset.entity, sel.value);
      });
      sel.addEventListener("click", e => e.stopPropagation());
    });

    this._fresh("button.batt-tab").forEach(btn => {
      btn.addEventListener("click", () => {
        this._battTab = btn.dataset.battTab;
        rememberTab(this._getPrefix(), this._battTab);
        this._render();
      });
    });

    this._fresh("button.batt-step").forEach(btn => {
      btn.addEventListener("click", () => {
        const next = (this._battHistOffset ?? 0) + Number(btn.dataset.battStep);
        this._battHistOffset = Math.max(HIST_MIN_OFFSET, Math.min(0, next));
        this._battSel = null;
        this._render();
      });
    });
  },
};

// Battery mode.
// Part of the card stylesheet, see src/styles.js.
export const batteryCss = `
      .battery-block { padding: 0; display: flex; flex-direction: column; gap: 14px;
        /* Priority and buffer SoC: their lines in the chart and their values in
           the settings. Neither the blue of the curve nor the green and amber
           of grid charging and discharging. */
        --batt-priority: #a855f7; --batt-buffer: var(--evcc-bolt); }
      .battery-block [data-more-info] { cursor: pointer; }
      .battery-block [data-more-info]:hover { opacity: .75; }
      .battery-block .lp-header { margin-bottom: 0; }
      .batt-status { display: flex; flex-direction: column; gap: 8px; }
      .batt-status-main { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
      .batt-status-icon { display: flex; }
      .batt-status-soc { font-size: 1.9rem; font-weight: 700; line-height: 1; }
      .batt-status-stats { display: flex; gap: 16px; margin-left: auto; flex-wrap: wrap; }
      .batt-stat { display: flex; flex-direction: column; gap: 1px; }
      .batt-stat-label { font-size: .7rem; color: var(--secondary-text-color); }
      .batt-stat-val { font-size: .84rem; font-weight: 600; white-space: nowrap; }
      .batt-soc-bar, .batt-dev-bar { display: block; height: 6px; border-radius: 3px; background: var(--divider-color, #333); overflow: hidden; }
      .batt-soc-bar > span, .batt-dev-bar > span { display: block; height: 100%; border-radius: 3px; transition: width .4s; }
      .batt-optimizer { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; font-size: .76rem; color: var(--secondary-text-color); }
      .batt-suggestion { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 10px; background: color-mix(in srgb, var(--evcc-bolt) 18%, transparent); color: var(--primary-text-color); font-size: .74rem; }
      .batt-extreme { white-space: nowrap; }
      .batt-recompute { margin-left: auto; display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; padding: 0; border: none; border-radius: 50%; background: none; color: var(--secondary-text-color); cursor: pointer; }
      .batt-recompute:hover { color: var(--primary-text-color); background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
      .batt-recompute:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
      .batt-recompute.busy { cursor: progress; }
      .batt-recompute.busy svg { animation: batt-spin 1s linear infinite; }
      @keyframes batt-spin { to { transform: rotate(360deg); } }
      .batt-devs { display: flex; flex-direction: column; gap: 6px; }
      .batt-dev-row { display: grid; grid-template-columns: auto 1fr auto; gap: 4px 10px; align-items: center; font-size: .78rem; }
      .batt-dev-power { grid-column: 1 / -1; color: var(--secondary-text-color); font-size: .72rem; }
      .batt-dev-row .batt-suggestion { grid-column: 1 / -1; justify-self: start; }
      .batt-dev-soc { font-weight: 600; }
      .batt-section { display: flex; flex-direction: column; gap: 8px; padding-top: 10px; border-top: 1px solid var(--divider-color, #333); }
      .batt-section-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
      .batt-section-title { font-size: .82rem; font-weight: 600; }
      .batt-stepper { display: inline-flex; align-items: center; gap: 4px; font-size: .82rem; font-weight: 600; color: var(--primary-text-color); }
      .batt-step { background: none; border: none; color: var(--primary-text-color); font-size: 1rem; line-height: 1; padding: 2px 6px; cursor: pointer; border-radius: 4px; }
      .batt-step:disabled { opacity: .3; cursor: default; }
      .batt-step-label { min-width: 64px; text-align: center; }
      .batt-chart-svg, .batt-slots-svg { width: 100%; height: auto; display: block; }
      .batt-chart.loading { opacity: .5; }
      .batt-chart { touch-action: pan-y; cursor: crosshair; border-radius: 4px; }
      .batt-chart:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
      .opt-swatch.line.batt-dash { background: repeating-linear-gradient(90deg, var(--sw) 0 4px, transparent 4px 6px); }
      .batt-band-legend { display: flex; gap: 12px; flex-wrap: wrap; min-height: 1.25em; font-size: .72rem; color: var(--secondary-text-color); }
      .batt-band-legend > span { display: inline-flex; align-items: center; gap: 5px; }
      .batt-band-swatch { width: 10px; height: 10px; border-radius: 2px; opacity: .45; }
      .batt-band-swatch.charge { background: var(--evcc-green); }
      .batt-band-swatch.discharge { background: var(--evcc-amber); }
      .batt-tabs { display: flex; gap: 6px; flex-wrap: wrap; }
      .batt-tab { padding: 3px 12px; border-radius: 999px; border: 1px solid var(--divider-color, #e5e7eb); background: transparent; color: var(--secondary-text-color); cursor: pointer; font-size: .76rem; font-weight: 600; font-family: inherit; }
      .batt-tab.active { background: var(--primary-color); color: #fff; border-color: var(--primary-color); }
      .batt-tab-body { display: flex; flex-direction: column; gap: 12px; padding-top: 4px; }
      .batt-switch-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; font-size: .8rem; line-height: 1.4; }
      .batt-switch-desc { flex: 1; min-width: 0; }
      .batt-active-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: .76rem; color: var(--secondary-text-color); }
      .batt-active-val { display: inline-flex; align-items: center; gap: 8px; color: var(--primary-text-color); font-weight: 600; }
      .batt-experimental { font-size: .7rem; color: var(--secondary-text-color); }
      .batt-chip { display: inline-flex; align-items: center; gap: 4px; font-size: .72rem; padding: 2px 8px; border-radius: 10px; background: var(--divider-color, #333); }
      .batt-chip.active { background: color-mix(in srgb, var(--evcc-green) 22%, transparent); }
      .batt-slots-legend { display: flex; justify-content: space-between; gap: 8px; font-size: .72rem; color: var(--secondary-text-color); margin-top: 2px; }
      .batt-slots-pick { color: var(--primary-text-color); font-weight: 600; white-space: nowrap; }
      .batt-slots.pick .batt-slot { cursor: pointer; }
      .batt-slots.pick .batt-slot:hover .batt-slot-bar { opacity: 1; }
      .batt-slots.pick:focus-visible { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 2px; border-radius: 4px; }
      .batt-slots.pick .batt-slot:focus-visible { outline: none; }
      .batt-slots.pick .batt-slot:focus-visible .batt-slot-bar { opacity: 1; stroke: var(--primary-text-color, #fff); stroke-width: .5; }
      .batt-text-col { display: flex; flex-direction: column; gap: 12px; overflow-wrap: anywhere; }
      .batt-text-item { display: flex; gap: 8px; align-items: flex-start; }
      .batt-text-icon { display: flex; align-items: center; justify-content: center; width: 18px; height: 18px; flex-shrink: 0; margin-top: 1px; }
      .batt-text-title { font-size: .82rem; font-weight: 600; margin-bottom: 2px; }
      .batt-text-desc  { font-size: .76rem; color: var(--secondary-text-color); line-height: 1.4; }
      /* Mixed with the text colour: readable on a light and a dark theme. */
      .batt-inline-select.priority { color: color-mix(in srgb, var(--batt-priority) 80%, var(--primary-text-color)); border-bottom-color: currentColor; }
      .batt-inline-select.buffer   { color: color-mix(in srgb, var(--batt-buffer) 65%, var(--primary-text-color)); border-bottom-color: currentColor; }
      .batt-auto-hint { display: flex; align-items: flex-start; gap: 8px; margin: 4px 0 8px; color: var(--secondary-text-color); font-size: .76rem; line-height: 1.35; }
      .batt-auto-hint svg { flex: 0 0 auto; margin-top: 1px; fill: currentColor; }
      .batt-switch-row.locked .batt-switch-desc { color: var(--secondary-text-color); }
      .batt-discharge-toggle:disabled { opacity: .4; cursor: default; }
      .batt-inline-select { color: var(--primary-color, #00b4d8); font-weight: 600; font-size: .76rem; font-family: inherit; background: transparent; border: none; border-bottom: 1px dotted var(--primary-color, #00b4d8); cursor: pointer; padding: 0 2px; outline: none; appearance: none; -webkit-appearance: none; }
      .batt-discharge-toggle { width: 42px; height: 24px; border-radius: 12px; border: none; background: var(--divider-color, #444); position: relative; cursor: pointer; flex-shrink: 0; transition: background .2s; }
      .batt-discharge-toggle.on { background: var(--primary-color, #00b4d8); }
      .batt-toggle-knob { position: absolute; width: 18px; height: 18px; border-radius: 50%; background: white; top: 3px; left: 3px; transition: left .2s; }
      .batt-discharge-toggle.on .batt-toggle-knob { left: 21px; }
`;
