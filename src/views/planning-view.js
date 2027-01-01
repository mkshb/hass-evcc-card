import { discoverEntities, discoverVehicles } from "../core/entity-discovery.js";
import { repeatPlanFilter, HA_EVCC_MIN_VERSION } from "../core/constants.js";
import { stateVal, isOn, unitStr } from "../utils/state.js";
import { evccDate, fmtDuration, fmtNum, fmtPrice, priceScale, wallTimeIn } from "../utils/format.js";
import { escHtml, escAttr } from "../utils/html.js";

// How long the badge a save or delete sets holds at most, should evcc not
// take the change (see the badge in _renderPlanBlock).
const PLAN_BADGE_MS = 90000;

// Charge plan block with preview chart, plan mode and repeating plans. Methods are mixed into EvccCard.prototype.
export const planningView = {
  // Whether the loadpoint and compact modes draw the plan block: it needs the
  // plan SoC entity, an EV loadpoint and a vehicle with a SoC or a running
  // plan. The plan chip under the header asks the same, as it jumps there.
  // `force` (the plan mode) drops the last condition.
  _hasPlanBlock(ents, force = false) {
    if (!ents.effective_plan_soc || !this._hass.states[ents.effective_plan_soc]) return false;
    // Heating loadpoints (ha-evcc 'is_heating') are not EV charge points — their
    // "SOC" is a target temperature. The EV charge-plan UI/preview does not apply.
    if (this._isHeatingLoadpoint(ents)) return false;
    const planActive = ents.plan_active ? isOn(this._hass, ents.plan_active) : false;
    return force || !!ents.vehicle_soc || planActive;
  },

  // `vehicleSelect: false` leaves out the vehicle select: the vehicle mode is
  // about one vehicle and must not put another one on the loadpoint, the
  // loadpoint and compact modes pick the vehicle in the header.
  _renderPlanBlock(lpName, ents, force = false, { vehicleSelect = true } = {}) {
    const planActive = ents.plan_active ? isOn(this._hass, ents.plan_active) : false;
    const planTime   = ents.effective_plan_time
      ? stateVal(this._hass, ents.effective_plan_time) : null;
    const planSoc    = ents.effective_plan_soc
      ? stateVal(this._hass, ents.effective_plan_soc) : null;
    const projStart  = ents.plan_projected_start
      ? stateVal(this._hass, ents.plan_projected_start) : null;
    const projEnd    = ents.plan_projected_end
      ? stateVal(this._hass, ents.plan_projected_end) : null;

    if (!this._hasPlanBlock(ents, force)) return "";

    const vehicleEntityId    = ents.vehicle_name || null;
    const vehicleAttrs       = vehicleEntityId ? (this._hass.states[vehicleEntityId]?.attributes ?? {}) : {};
    const allOptions         = vehicleAttrs.options ?? [];
    const vehicleAttr        = vehicleAttrs.vehicle ?? null;

    if (!this._planState[lpName]) {
      this._planState[lpName] = { soc: null, energy: null, kind: null, time: null, vehicle: null, src: null, dirty: false };
    }
    const planState = this._planState[lpName];
    // A vehicle picked in the card (header or plan select) that HA has not
    // reported yet: the select shows it, while the vehicle's attributes, the
    // plan sensors of the loadpoint and evcc's preview still belong to the
    // vehicle before. Up to HA's answer the block keeps what it shows, kind
    // included, is locked and asks for no preview; then it takes the new
    // vehicle in one step below. Without an answer (the note expires, the
    // call fails) it is the block from before again.
    const picking   = this._vehiclePicking(vehicleEntityId);
    // evcc plans a vehicle with a SoC and a capacity in percent, everything
    // else (guest vehicle, a vehicle without SoC) on the loadpoint in kWh.
    const kind      = picking && planState.kind ? planState.kind : this._planKind(ents);
    const maxEnergy = this._planMaxEnergy(ents);
    // Another vehicle at the loadpoint (as HA reports it): the inputs are
    // filled anew below in this same render.
    const currentVehicleId = vehicleEntityId ? this._hass.states[vehicleEntityId]?.state : null;
    if (!picking && allOptions.includes(currentVehicleId)) {
      if (planState.vehicle && planState.vehicle !== currentVehicleId) {
        Object.assign(planState, { soc: null, time: null, dirty: false, badge: null, error: null });
      }
      planState.vehicle = currentVehicleId;
    }
    if (planState.kind !== kind) { planState.kind = kind; planState.energy = null; }
    // The badge names what HA reports. A save or delete sets its own
    // (`planState.badge`) while HA still reports the plan before it: it holds
    // until HA reports anything else on the plan than it did then (`from`:
    // active, plan time, the plan of the vehicle's own, the kWh target; a
    // delete can leave a repeating plan, which keeps the badge at planned),
    // and at most 90 s, should evcc not have taken the change (a timer ends it
    // on a card that does not render, _planBadgeHeld). Plan state, so a render
    // in between keeps it (morph.js leaves nothing the card wrote). Decided
    // before the inputs are filled, which follow it after a delete.
    const haBadge = planActive ? "active"
      : planTime && planTime !== "unknown" && planTime !== "unavailable" ? "planned" : "none";
    const haPlan = [planActive, planTime, ents.vehicle_plans_time ? stateVal(this._hass, ents.vehicle_plans_time) : "",
      ents.plan_energy ? stateVal(this._hass, ents.plan_energy) : ""].join("|");
    const held = planState.badge;
    if (held && (held.from !== haPlan || Date.now() - held.ts >= (this._planBadgeMs ?? PLAN_BADGE_MS))) this._planBadgeEnd(planState);
    Object.assign(planState, { haBadge, haPlan });
    // Deleted here, while HA still reports the plan before (the badge the
    // delete set holds): the inputs fill as for no plan, and the preview shows
    // that, not the plan just deleted. When that badge ends (_planBadgeEnd),
    // the inputs follow HA again; a save in between replaces it and keeps them.
    const deleted = planState.badge?.value === "none";
    // The inputs follow what HA reports until the user changes one (`dirty`).
    // A save makes them follow again; HA may report the new plan up to a
    // minute later (ha-evcc polls evcc), and up to then the values typed stay.
    // A delete fills them anew at once (the plan reset). `src` is what HA
    // reported at the last render, so only a change after that point fills
    // the inputs anew.
    // A value HA has lost (unavailable: ha-evcc reconnecting, or an entity HA
    // keeps after ha-evcc stopped creating it) counts as the last one known:
    // the inputs stay, the same value coming back fills nothing anew, and the
    // other values still do. A block that starts without one fills once it is there.
    // An open vehicle pick leaves `src` as it was: HA's answer is compared
    // against what HA reported before the pick. A block rendered for the
    // first time during a pick has nothing to compare against: it takes
    // `src` at once, so that HA's answer fills it anew all the same.
    if (!picking || planState.src == null) {
      const srcParts = [planTime, planSoc, ents.plan_energy ? stateVal(this._hass, ents.plan_energy) : "",
        vehicleEntityId ? stateVal(this._hass, vehicleEntityId) : "", vehicleAttr?.limitSoc ?? "",
        ents.effective_limit_soc ? stateVal(this._hass, ents.effective_limit_soc) : ""];
      const known = srcParts.map((v, i) => v === "unavailable" ? (planState.srcParts?.[i] ?? v) : v);
      const src = known.join("|");
      if (!planState.dirty && planState.src != null && planState.src !== src) {
        planState.soc = null; planState.time = null; planState.energy = null;
      }
      Object.assign(planState, { src, srcParts: known });
    }
    if (kind === "energy" && planState.energy == null) {
      // The saved target from ha-evcc; while its sensor is off (ha-evcc creates
      // it disabled) the value this card sent last, rather than 10 kWh (#207).
      const planned = !deleted && ents.plan_energy ? parseFloat(stateVal(this._hass, ents.plan_energy)) : NaN;
      planState.energy = Math.min(maxEnergy, planned > 0 ? Math.round(planned) : (this._planEnergySent[lpName] ?? 10));
    }

    if (this._planState[lpName].soc == null) {
      const vehicleLimitSoc = vehicleAttr?.limitSoc > 0 ? vehicleAttr.limitSoc : null;
      const entityLimitSoc  = ents.effective_limit_soc
        ? Math.round(parseFloat(stateVal(this._hass, ents.effective_limit_soc))) : null;
      const parsedPlanSoc = deleted ? NaN : parseFloat(planSoc);
      this._planState[lpName].soc = (parsedPlanSoc > 0)
        ? Math.round(parsedPlanSoc)
        : vehicleLimitSoc ?? (entityLimitSoc > 0 ? entityLimitSoc : 80);
    }

    // A time the card filled in passes while nobody looks (tomorrow 07:00 is
    // this morning on the next day): it is filled anew, rather than lock the
    // plan button with a note about a time nobody picked. A time typed stays.
    if (planState.time != null && planState.time === planState.timeFilled && this._planTimePast(planState.time)) {
      planState.time = null;
    }
    if (this._planState[lpName].time == null) {
      let initDt = "";
      if (!deleted && planTime && planTime !== "unknown" && planTime !== "unavailable") {
        try {
          const d = new Date(planTime);
          const offset = d.getTimezoneOffset() * 60000;
          initDt = new Date(d - offset).toISOString().slice(0, 16);
        } catch(e) {}
      }
      if (!initDt) {
        const tomorrow = new Date();
        tomorrow.setDate(tomorrow.getDate() + 1);
        tomorrow.setHours(7, 0, 0, 0);
        const offset = tomorrow.getTimezoneOffset() * 60000;
        initDt = new Date(tomorrow - offset).toISOString().slice(0, 16);
      }
      this._planState[lpName].time = initDt;
      this._planState[lpName].timeFilled = initDt;
    }

    const defaultSoc     = this._planState[lpName].soc;
    const defaultDt      = this._planState[lpName].time;
    const timePast       = this._planTimePast(defaultDt);
    // Locked while a vehicle pick is open, see `picking` above.
    const lock           = picking ? " disabled" : "";

    const choices = vehicleSelect ? this._vehicleChoices(ents) : null;
    const vehicleSelectHtml = choices ? `
      <div class="plan-row">
        <label>${this._t("vehicle")}</label>
        <select class="plan-vehicle-select" aria-label="${escAttr(this._t("vehicle"))}" data-lp="${escAttr(lpName)}" data-entity="${vehicleEntityId ?? ""}">
          ${choices.options.map(o => `
            <option value="${escAttr(o.id)}" ${o.id === choices.current ? "selected" : ""}>${escHtml(o.name)}</option>
          `).join("")}
        </select>
      </div>` : "";

    const fmtDt = (iso) => {
      if (!iso || iso === "unknown" || iso === "unavailable") return null;
      try {
        return new Date(iso).toLocaleString(this._lang(), {
          weekday: "short", day: "2-digit", month: "2-digit",
          hour: "2-digit", minute: "2-digit"
        });
      } catch(e) { return null; }
    };

    const startStr = fmtDt(projStart);
    const endStr   = fmtDt(projEnd);

    const contEntityId = ents.plan_strategy_continuous;
    const contState    = contEntityId ? this._hass.states[contEntityId] : null;
    const contOn       = contState ? isOn(this._hass, contEntityId) : false;
    const contHtml     = contState ? `
      <div class="plan-row">
        <label>${this._t("planStrategyContinuous")}</label>
        <button class="toggle ${contOn ? "on" : ""}" aria-pressed="${contOn}" aria-label="${escAttr(this._t("planStrategyContinuous"))}"
                data-entity="${contEntityId}"
                data-domain="switch"
                data-on="${contOn}"
                data-lp="${escAttr(lpName)}"${lock}>
          ${contOn ? this._t("toggleOn") : this._t("toggleOff")}
        </button>
      </div>` : "";

    const preEntityId  = ents.plan_strategy_precondition;
    const preState     = preEntityId ? this._hass.states[preEntityId] : null;
    const preOptions   = preState?.attributes?.options ?? [];
    const preCurrent   = preState?.state ?? "0";
    const fmtPre = (sec) => {
      const n = parseInt(sec, 10);
      if (n === 0)      return this._t("preconditionOff");
      if (n >= 604800)  return this._t("preconditionAll");
      if (n < 3600)     return this._t("preconditionMin",  { val: Math.round(n / 60) });
      return this._t("preconditionHour", { val: Math.round(n / 3600) });
    };
    const preHtml = (preState && preOptions.length) ? `
      <div class="plan-row">
        <label>${this._t("planStrategyPrecondition")}</label>
        <select class="plan-precondition-select" aria-label="${escAttr(this._t("planStrategyPrecondition"))}" data-entity="${preEntityId}" data-lp="${escAttr(lpName)}"${lock}>
          ${preOptions.map(opt => `
            <option value="${escAttr(opt)}" ${opt === preCurrent ? "selected" : ""}>${fmtPre(opt)}</option>
          `).join("")}
        </select>
      </div>` : "";

    const badge = planState.badge?.value ?? haBadge;
    const planBadge = badge === "active"
      ? `<span class="plan-badge active">${this._t("chargingByPlan")}</span>`
      : badge === "planned"
        ? `<span class="plan-badge planned">${this._t("planned")}</span>`
        : `<span class="plan-badge">${this._t("noPlan")}</span>`;

    const projectionHtml = (startStr || endStr) ? `
      <div class="plan-projection">
        ${startStr ? `<span style="display:flex;align-items:center;gap:4px"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="13" height="13" fill="currentColor"><path d="M16.06,3.5L17.5,2.08L18.92,3.5L17.5,4.92L16.06,3.5M7.06,3.5L5.64,2.08L4.22,3.5L5.64,4.92L7.06,3.5M12,6A4,4 0 0,1 16,10V16H13V22H11V16H8V10A4,4 0 0,1 12,6Z"/></svg> ${this._t("planStart")}: <strong>${startStr}</strong></span>` : ""}
        ${endStr   ? `<span>✅ ${this._t("planEnd")}: <strong>${endStr}</strong></span>`      : ""}
      </div>` : "";

    return `
      <div class="plan-block" data-lp="${escAttr(lpName)}">
        <div class="plan-header">
          <span class="session-title">${this._t("chargePlan")}</span>
          ${planBadge}
        </div>
        ${projectionHtml}
        ${this._renderPlanVehicleLimitWarn(ents)}
        <div class="plan-inputs">
          ${vehicleSelectHtml}
          <div class="plan-row">
            <label>${this._t("finishBy")}</label>
            <input type="datetime-local" class="plan-time-input" aria-label="${escAttr(this._t("finishBy"))}"
                   value="${defaultDt}" data-lp="${escAttr(lpName)}"${lock} />
          </div>
          <div class="plan-row">
            <label>${this._t(kind === "energy" ? "planTargetEnergy" : "targetSoc")}</label>
            <div class="plan-soc-control">
              ${kind === "energy" ? `
              <input type="range" class="plan-soc-range" data-kind="energy" aria-label="${escAttr(this._t("planTargetEnergy"))}" aria-valuetext="${planState.energy} kWh"
                     min="1" max="${maxEnergy}" step="1" value="${planState.energy}"
                     data-lp="${escAttr(lpName)}"${lock} />
              <button type="button" class="slider-val plan-soc-val" data-plan-soc-edit
                      title="${this._t("sliderEditHint")}"${lock}>${planState.energy} kWh</button>` : `
              <input type="range" class="plan-soc-range" data-kind="soc" aria-label="${escAttr(this._t("targetSoc"))}" aria-valuetext="${defaultSoc} %"
                     min="5" max="100" step="5" value="${defaultSoc}"
                     data-lp="${escAttr(lpName)}"${lock} />
              <button type="button" class="slider-val plan-soc-val" data-plan-soc-edit
                      title="${this._t("sliderEditHint")}"${lock}>${defaultSoc} %</button>`}
            </div>
          </div>
          ${contHtml}
          ${preHtml}
        </div>
        ${timePast ? `<div class="plan-past">${escHtml(this._t("planTimeInPast"))}</div>` : ""}
        ${this._renderPlanPreview(lpName, picking)}
        <div class="plan-actions">
          <button class="plan-btn save" data-lp="${escAttr(lpName)}"${timePast || picking ? " disabled" : ""}>${this._t("setPlan")}</button>
          ${this._planDeletable(ents, kind, planActive, planTime)
            ? `<button class="plan-btn delete" data-lp="${escAttr(lpName)}"${lock}>${this._t("deletePlan")}</button>`
            : ""}
        </div>
        ${planState.error ? `<div class="plan-error">${escHtml(planState.error)}</div>` : ""}
      </div>
    `;
  },

  // The end of a held badge. A delete's ("none") ends with HA reporting the
  // change or with evcc keeping the plan (90 s): the inputs, filled as for no
  // plan meanwhile, fill from what HA reports, unless the user typed since.
  _planBadgeEnd(st) {
    const held = st.badge;
    st.badge = null;
    if (held?.value === "none" && !st.dirty) Object.assign(st, { soc: null, time: null, energy: null });
  },

  // The badge a save or delete holds while HA still reports the plan before
  // it; none when HA already names it so. Its end after PLAN_BADGE_MS is read
  // in a render, and a card whose entities do not move renders nothing, so
  // the end asks for a render of its own while the badge is still this one
  // (as _expect does). A detached card renders when it is mounted again.
  _planBadgeHeld(lpName, value) {
    const { haBadge, haPlan } = this._planState[lpName] ?? {};
    if (haBadge == null) return null;
    if (value === "planned" ? haBadge !== "none" : haBadge === "none") return null;
    const held = { value, from: haPlan, ts: Date.now() };
    setTimeout(() => {
      const st = this._planState[lpName];
      if (st?.badge !== held) return;
      this._planBadgeEnd(st);
      this._lastRenderKey = null;
      if (this.isConnected && this._hass) this._render();
    }, this._planBadgeMs ?? PLAN_BADGE_MS);
    return held;
  },

  // The vehicles of a loadpoint's vehicle select, named as evcc names them, for
  // the plan block and the loadpoint header: { entityId, current, options:
  // [{ id, name }] }. Null without the select, without a vehicle in evcc, or
  // while the select reports none of its options. "null" is ha-evcc's "no
  // vehicle assigned": the guest vehicle while a car is plugged in, no vehicle
  // otherwise (evcc's Vehicles/Title.vue).
  _vehicleChoices(ents) {
    const entityId = ents.vehicle_name;
    const st       = entityId ? this._hass.states[entityId] : null;
    const ids      = st?.attributes?.options ?? [];
    const current  = st?.state;
    if (!ids.some(id => id !== "null") || !ids.includes(current)) return null;
    const vehicle   = st.attributes.vehicle ?? null;
    const connected = !!ents.connected && isOn(this._hass, ents.connected);
    // Right after a pick the state is the new vehicle while the attributes
    // still describe the one before (the noted value, actions.js): its name
    // counts only for the vehicle it belongs to (evccName).
    const own  = vehicle && (!vehicle.evccName || vehicle.evccName === current);
    const name = id => id === "null" ? this._t(connected ? "vehicleGuest" : "vehicleNone")
      : id === current && own && vehicle?.name && vehicle.name !== "null" ? vehicle.name
      : this._hass.localize(`component.evcc_intg.entity.select.vehiclename.state.${String(id).toLowerCase()}`) || id;
    return { entityId, current, options: ids.map(id => ({ id, name: name(id) })) };
  },

  // Whether a vehicle picked in the card waits for HA: the render shows the
  // noted value (actions.js) in place of what HA reports. Good inside a render
  // only, past a read of the select's state through the render's proxy: that
  // read drops a note HA has answered or that expired (_expectedState), so a
  // note still there is one HA has not answered yet.
  _vehiclePicking(entityId) {
    return !!entityId && this._hass.states[entityId] != null && !!this._expected[entityId];
  },

  // Drops a preview of the loadpoint still waiting for its debounce: picked
  // after an input change, it would ask evcc for the inputs of the vehicle
  // before while evcc already has the new one.
  _cancelPlanPreview(lpName) {
    if (!lpName) return;
    clearTimeout(this._planPreviewDebounce[lpName]);
    delete this._planPreviewDebounce[lpName];
  },

  // Whether there is a plan to delete. evcc's effective plan time names the
  // next repeating plan too, which the delete services do not touch: a SoC
  // plan of its own reads from the vehicle's plan time, a kWh plan from its
  // energy. Without those sensors, the effective plan as before.
  _planDeletable(ents, kind, planActive, planTime) {
    const set = v => !!v && v !== "unknown" && v !== "unavailable" && new Date(v).getFullYear() > 2000;
    if (kind === "soc" && ents.vehicle_plans_time) return set(stateVal(this._hass, ents.vehicle_plans_time));
    if (kind === "energy" && ents.plan_energy) return parseFloat(stateVal(this._hass, ents.plan_energy)) > 0;
    return planActive || set(planTime);
  },

  // A target time that is not ahead of now: evcc refuses such a plan ("timestamp
  // is in the past"), and ha-evcc reports that only in a service response, so
  // the card would show a plan evcc never took. Like evcc's targetIsInThePast
  // (PlanStaticSettings.vue) the plan cannot be set then.
  _planTimePast(time) {
    const t = time ? new Date(time).getTime() : NaN;
    return !isNaN(t) && t <= Date.now();
  },

  // evcc's targetIsAboveVehicleLimit (ChargingPlans/Warnings.vue): the plan
  // aims above the limit set in the vehicle, so it will not be reached.
  _renderPlanVehicleLimitWarn(ents) {
    const limit   = this._vehicleLimit(ents);
    const planSoc = ents.effective_plan_soc ? parseFloat(stateVal(this._hass, ents.effective_plan_soc)) : NaN;
    if (limit === null || !(planSoc > limit)) return "";
    const unit = unitStr(this._hass, ents.vehicle_limit_soc) || "%";
    return `<div class="plan-warning">${escHtml(this._t("vehicleLimitBelowPlan", { val: `${Math.round(limit)} ${unit}` }))}</div>`;
  },

  // "soc" or "energy", the way evcc decides it (socBasedPlanning in core and in
  // the UI's uiLoadpoints.ts): an assigned vehicle that reports a SoC (no
  // "Offline" feature, or a SoC above zero) and has a capacity is planned in
  // percent, anything else on the loadpoint in kWh. The static preview refuses
  // the other kind, so this has to match evcc exactly.
  _planKind(ents) {
    const vehicleId = ents.vehicle_name ? stateVal(this._hass, ents.vehicle_name) : null;
    const vehicle   = vehicleId && vehicleId !== "null"
      ? (this._hass.states[ents.vehicle_name]?.attributes?.vehicle ?? null) : null;
    const capacity  = parseFloat(vehicle?.capacity ?? vehicle?.originObject?.capacity ?? 0) || 0;
    return this._socBasedCharging(ents) && capacity > 0 ? "soc" : "energy";
  },

  // Upper end of the kWh target: the vehicle's capacity when evcc knows it, as
  // in evcc's own plan dialog, else 100 kWh.
  _planMaxEnergy(ents) {
    const vehicleId = ents.vehicle_name ? stateVal(this._hass, ents.vehicle_name) : null;
    const vehicle   = vehicleId && vehicleId !== "null"
      ? (this._hass.states[ents.vehicle_name]?.attributes?.vehicle ?? null) : null;
    const capacity  = parseFloat(vehicle?.capacity ?? vehicle?.originObject?.capacity ?? 0) || 0;
    return capacity > 0 ? Math.ceil(capacity) : 100;
  },

  // The target the plan block collects: { kind, value } or null while unset.
  _planTarget(state) {
    if (!state) return null;
    const value = state.kind === "energy" ? state.energy : state.soc;
    return value ? { kind: state.kind === "energy" ? "energy" : "soc", value } : null;
  },

  // Plan preview: shows charging slot chart + summary when SOC and time are set.
  // `hold`: a vehicle pick is open, evcc would compute the preview for a
  // vehicle the inputs do not belong to; the block waits and asks for nothing.
  _renderPlanPreview(lpName, hold = false) {
    if (this._haEvccTooOld()) {
      return `<div class="plan-preview"><div class="plan-preview-info">${escHtml(this._t("planPreviewTooOld", { ver: HA_EVCC_MIN_VERSION }))}</div></div>`;
    }
    if (!this._hasCmd("plan_preview")) return "";
    const state = this._planState[lpName];
    const target = this._planTarget(state);
    if (!target || !state.time) return "";
    const lpIdx = this._lpIndex(lpName);
    if (lpIdx == null) return "";

    const d = new Date(state.time);
    if (isNaN(d.getTime())) return "";
    const ts = d.toISOString();
    if (hold) return this._renderPlanPreviewLoading(lpName);
    // Cache-only read: serve the cached preview, prime one fetch if absent.
    // Never refetches on its own → an idle plan card makes zero backend calls.
    // While an input change waits for its debounced fetch (_requestPlanPreview),
    // nothing is primed: that fetch asks for the value the input ends on.
    const opts = { loadpoint: lpIdx, kind: target.kind, value: target.value, timestamp: ts, settings: this._planSettingsKey(lpName) };
    const settled = !this._planPreviewDebounce[lpName];
    const res = this._wsPlanPreviewCached(opts, settled);
    if (!res) {
      return this._renderPlanPreviewLoading(lpName);
    }
    // Kept for the time the next answer takes (_renderPlanPreviewLoading).
    const shown = (html) => {
      this._planPreviewShown[lpName] = html;
      return `<div class="plan-preview">${html}</div>`;
    };
    if (res.error) return shown(`<div class="plan-preview-error">${this._t("planPreviewError")}</div>`);
    const preview = res.data;
    // Without a plan the duration says why, as in evcc's own UI: 0 is a target
    // already reached, more is a plan evcc puts off because the target lies
    // beyond the known prices (#226). ha-evcc answers without a duration when
    // it could not ask evcc.
    if (!Array.isArray(preview?.plan) || preview.plan.length === 0) {
      if (preview?.duration > 0) {
        if (settled) this._refreshWaitingPreview(lpName, opts, preview, d.getTime());
        return shown(`${this._renderPlanPreviewSummary(preview)}<div class="plan-preview-info">${this._t("planPreviewWaiting")}</div>`);
      }
      return shown(preview?.duration === 0
        ? `<div class="plan-preview-info">${this._t("planPreviewNoCharge")}</div>`
        : `<div class="plan-preview-error">${this._t("planPreviewError")}</div>`);
    }

    // Fetch matching forecast for background bars.
    // CO2 plans use "planner" forecast (tariff API), price plans use "grid".
    const isCo2 = preview.smartCostType === "co2";
    let forecastRates = null;
    if (this._hasCmd("forecast")) {
      const primary = this._wsForecast(isCo2 ? "planner" : "grid");
      if (primary && !primary.error && primary.data?.rates?.length) {
        forecastRates = primary.data.rates;
      }
    }
    const unit = isCo2 ? "g CO₂/kWh" : escHtml(priceScale(preview.currency, this._lang()).unit);

    const chart = this._renderPlanPreviewChart(forecastRates, preview.plan, preview, unit);
    const summary = this._renderPlanPreviewSummary(preview, unit);
    return shown(`${summary}${chart}`);
  },

  // The note while evcc computes a preview, over the space of what stood there
  // before, or of a chart when there was nothing yet. Save and delete sit right
  // below: a note lower than the chart moved them up and, with the answer, down
  // again, and a click whose press and release fell on either side of that move
  // was lost. The space is invisible and hidden from screen readers, so what it
  // still says about the plan before does not matter.
  _renderPlanPreviewLoading(lpName) {
    const space = this._planPreviewShown[lpName]
      ?? `${this._renderPlanPreviewSummary({ duration: 5400, power: 11000 })}<svg viewBox="0 0 400 80" style="width:100%;height:auto;display:block"></svg>`;
    return `<div class="plan-preview"><div class="plan-preview-loading">${this._t("planPreviewLoading")}</div><div class="plan-preview-space" aria-hidden="true">${space}</div></div>`;
  },

  _renderPlanPreviewChart(forecastRates, planRates, preview, unit) {
    const now = Date.now();

    // Determine display time range: from now to planTime + 2h buffer, capped at 36h
    const targetTs = preview.planTime ? (evccDate(preview.planTime)?.getTime() ?? null) : null;
    const planEndTimes = planRates.map(r => evccDate(r.end)?.getTime()).filter(t => t != null);
    const planEnd = planEndTimes.length > 0 ? Math.max(...planEndTimes) : now;
    const rangeEnd = targetTs
      ? Math.max(targetTs, planEnd) + 2 * 3600000
      : planEnd + 2 * 3600000;
    const maxRange = 36 * 3600000;
    const displayStart = now;
    const displayEnd = Math.min(rangeEnd, now + maxRange);

    // Build charging time ranges for overlap detection
    const chargingRanges = planRates
      .map(r => ({ start: evccDate(r.start)?.getTime(), end: evccDate(r.end)?.getTime() }))
      .filter(cr => cr.start != null && cr.end != null);
    const isCharging = (s, e) =>
      chargingRanges.some(cr => s < cr.end && e > cr.start);

    // Build slots from forecast, clipped to display range
    const slots = [];
    if (forecastRates && forecastRates.length > 0) {
      for (const r of forecastRates) {
        const s = evccDate(r.start)?.getTime();
        const e = evccDate(r.end)?.getTime();
        if (s == null || e == null) continue;
        if (e <= displayStart || s >= displayEnd) continue;
        slots.push({ start: Math.max(s, displayStart), end: Math.min(e, displayEnd), value: r.value ?? 0, charging: isCharging(s, e) });
      }
    } else {
      for (const r of planRates) {
        const s = evccDate(r.start)?.getTime();
        const e = evccDate(r.end)?.getTime();
        if (s == null || e == null) continue;
        if (e <= displayStart || s >= displayEnd) continue;
        slots.push({ start: Math.max(s, displayStart), end: Math.min(e, displayEnd), value: r.value ?? 0, charging: true });
      }
    }

    if (slots.length === 0) return "";

    // SVG dimensions
    const ML = 4, MR = 4, MT = 2, MB = 26;
    const W = 400, H = 80;
    const CW = W - ML - MR, CH = H - MT - MB;
    const n = slots.length;
    const GAP = 1;
    const bw = Math.max(2, Math.floor((CW - GAP * Math.max(0, n - 1)) / n));
    const totalBarW = bw * n + GAP * (n - 1);
    const xOffset = Math.round((CW - totalBarW) / 2);
    const barX0 = i => ML + xOffset + i * (bw + GAP);

    // One scale for all slots: the plan charges in the cheapest ones, which
    // would otherwise lie below it.
    const fMin = Math.min(...slots.map(s => s.value));
    const fRange = Math.max(...slots.map(s => s.value)) - fMin;
    const hasVariation = fRange > 0.001;

    // Bar height: if the values vary, scale proportionally.
    // If flat (e.g. fixed price fallback), use fixed heights.
    const barH = (v, charging) => {
      if (hasVariation) {
        const frac = 0.2 + 0.8 * ((v - fMin) / fRange);
        return Math.max(2, Math.round(frac * CH));
      }
      return charging ? CH : Math.round(CH * 0.7);
    };

    // X-axis hour labels — sequential, ~12 labels max
    const showEvery = Math.max(1, Math.ceil(n / 12));
    // Track label x positions to avoid overlaps
    let lastLabelX = -999;

    const bars = slots.map((s, i) => {
      const x0 = barX0(i);
      const cx = x0 + bw / 2;
      const R = bw >= 4 ? 1 : 0;
      const h = barH(s.value, s.charging);
      const y = MT + CH - h;
      const fill = s.charging ? "var(--evcc-green,#22c55e)" : "var(--secondary-text-color,#888)";
      const opacity = s.charging ? "1" : "0.35";

      const barRect = `<rect x="${x0}" y="${y}" width="${bw}" height="${h}"
        fill="${fill}" opacity="${opacity}" rx="${R}"/>`;

      // Hour labels — sequential, no dedup
      let labelSvg = "";
      if (i % showEvery === 0 && (cx - lastLabelX) > 18) {
        const hr = new Date(s.start).getHours();
        labelSvg = `<text x="${cx}" y="${MT + CH + 10}" text-anchor="middle" font-size="7"
             fill="var(--secondary-text-color,#888)">${hr}</text>`;
        lastLabelX = cx;
      }

      return `${barRect}${labelSvg}`;
    }).join("");

    // Target time marker (vertical line + label like evcc)
    let targetMarker = "";
    if (targetTs && slots.length > 1) {
      const slotsStart = slots[0].start;
      const slotsEnd = slots[slots.length - 1].end;
      if (targetTs >= slotsStart && targetTs <= slotsEnd) {
        const frac = (targetTs - slotsStart) / (slotsEnd - slotsStart);
        const tx = ML + xOffset + frac * totalBarW;
        const td = new Date(targetTs);
        const tLabel = `${this._t("weekday" + td.getDay())}, ${String(td.getHours()).padStart(2,"0")}:${String(td.getMinutes()).padStart(2,"0")}`;
        targetMarker = `
          <line x1="${tx}" y1="${MT + CH}" x2="${tx}" y2="${MT + CH + 14}"
            stroke="var(--evcc-green,#22c55e)" stroke-width="1.5"/>
          <text x="${tx}" y="${MT + CH + 24}" text-anchor="middle" font-size="8"
            fill="var(--evcc-green,#22c55e)" font-weight="600">${tLabel}</text>`;
      }
    }

    return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet"
      style="width:100%;height:auto;display:block">${bars}${targetMarker}</svg>`;
  },

  _renderPlanPreviewSummary(preview, unit) {
    const durStr  = fmtDuration(preview.duration ?? 0);
    const powerKw = fmtNum((preview.power ?? 0) / 1000, 1);

    // Average cost/emission of the plan's slots, weighted by their length and
    // without the slots that have no value, as evcc does (Preview.vue avgValue).
    let hours = 0, weighted = 0;
    for (const r of preview.plan || []) {
      const s = evccDate(r.start)?.getTime(), e = evccDate(r.end)?.getTime();
      if (!r.value || s == null || e == null || e <= s) continue;
      hours += (e - s) / 3600000; weighted += (e - s) / 3600000 * r.value;
    }
    const avgVal = hours ? weighted / hours : null;

    const isCo2 = preview.smartCostType === "co2";
    const currency = preview.currency || "€";
    const avgLabel = isCo2 ? this._t("planPreviewCo2") : `${this._t("planPreviewCost")} Ø`;
    const avgStr = avgVal === null ? "–" : isCo2
      ? `${Math.round(avgVal)} g/kWh`
      : escHtml(fmtPrice(avgVal, currency, this._lang()));

    return `<div class="plan-preview-header">
      <div class="plan-preview-left">
        <div class="plan-preview-label">${this._t("planPreviewDuration")}</div>
        <div class="plan-preview-value">${durStr} @ ${powerKw} kW</div>
      </div>
      <div class="plan-preview-right">
        <div class="plan-preview-label">${avgLabel}</div>
        <div class="plan-preview-value">${avgStr}</div>
      </div>
    </div>`;
  },

  _renderPlanMode(loadpoints) {
    if (Object.keys(loadpoints).length === 0) return this._renderEmpty(loadpoints);
    return Object.entries(loadpoints).map(([lpName, ents]) => {
      const planHtml    = this._renderPlanBlock(lpName, ents, true);
      const sessionHtml = this._renderSessionInfo(ents, !!ents.charging && isOn(this._hass, ents.charging));
      if (!planHtml) return "";
      return `
        <div class="loadpoint">
          <div class="lp-header">
            <span class="lp-name">${escHtml(this._config.title || lpName)}</span>
            ${this._renderDisabledWarn(ents, lpName, { planOnly: true })}
          </div>
          ${planHtml}
          ${sessionHtml}
        </div>`;
    }).join("");
  },

  // Repeating plans (ha-evcc 2026.6.1+) are vehicle-scoped switches
  // (switch.<prefix><vehicle>_repeating_plan_N) and therefore never land in the
  // loadpoint buckets of discoverEntities(). discoverVehicles() groups them by
  // vehicle and leaves out a second installation under a longer prefix
  // ("evcc_demo_" next to "evcc_").
  _discoverRepeatingPlans() {
    const groups = {};
    for (const [slug, vehicle] of Object.entries(discoverVehicles(this._hass, this._getPrefix()))) {
      for (const entityId of vehicle.repeating_plans) {
        const plan = this._readRepeatingPlan(entityId, parseInt(entityId.match(/_repeating_plan_(\d+)$/)[1], 10));
        if (!plan) continue;
        groups[slug] ??= { slug, vehicleName: this._vehicleNameForSlug(slug), plans: [] };
        groups[slug].plans.push(plan);
      }
    }

    let result = Object.values(groups)
      .map(g => ({ ...g, plans: g.plans.sort((x, y) => x.n - y.n) }))
      .filter(g => g.plans.length > 0)
      .sort((x, y) => x.vehicleName.localeCompare(y.vehicleName));

    // The card's vehicle (`vehicle`), or the list from before
    // (`repeating_plan_vehicles`), compared without case.
    const filter = repeatPlanFilter(this._config);
    if (filter) {
      const allowed = new Set(filter.map(v => v.toLowerCase()));
      result = result.filter(g => allowed.has(g.slug.toLowerCase()));
    }

    return result;
  },

  // One repeating plan switch as the row the plan list renders, or null when
  // the switch carries no schedule: ha-evcc creates the switches up front, the
  // ones without a plan in evcc stay unavailable.
  _readRepeatingPlan(entityId, n) {
    const st = this._hass.states[entityId];
    if (!st || st.state === "unavailable" || st.state === "unknown") return null;
    const a = st.attributes || {};
    if (!Array.isArray(a.weekdays) && a.time == null) return null;
    return {
      n,
      entityId,
      active:   st.state === "on",
      weekdays: Array.isArray(a.weekdays) ? a.weekdays.map(Number) : [],
      time:     a.time ?? null,
      soc:      a.soc ?? null,
    };
  },

  _vehicleNameForSlug(slug) {
    // ha-evcc does not expose the vehicle title on the repeating-plan switch,
    // so derive a readable label from the entity slug (e.g. "mein_auto" → "Mein Auto").
    return String(slug).replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase());
  },

  _renderWeekdayBadges(weekdays) {
    // evcc/Go weekday convention: 0 = Sunday … 6 = Saturday.
    // Displayed Monday-first (European order): 1,2,3,4,5,6,0.
    const order = [1, 2, 3, 4, 5, 6, 0];
    const set   = new Set(weekdays || []);
    return order.map(d =>
      `<span class="rplan-day${set.has(d) ? " on" : ""}">${this._t("weekday" + d)}</span>`
    ).join("");
  },

  _renderRepeatPlansBlock(group) {
    const clockSuffix = this._t("clockSuffix");
    const rows = group.plans.map(p => {
      const time = p.time ? `${p.time}${clockSuffix ? " " + clockSuffix : ""}` : "—";
      const soc  = (p.soc != null && p.soc !== "") ? `${p.soc} %` : "—";
      return `
        <div class="rplan-row">
          <div class="rplan-days">${this._renderWeekdayBadges(p.weekdays)}</div>
          <div class="rplan-line">
            <div class="rplan-info">
              <span class="rplan-field"><span class="rplan-label">${this._t("departure")}</span><span class="rplan-value">${time}</span></span>
              <span class="rplan-field"><span class="rplan-label">${this._t("targetSoc")}</span><span class="rplan-value">${soc}</span></span>
            </div>
            <button class="toggle ${p.active ? "on" : ""}" aria-pressed="${!!p.active}" aria-label="${escAttr([(p.weekdays || []).map(d => this._t("weekday" + d)).join(", "), time, soc].filter(Boolean).join(", "))}"
                    data-entity="${p.entityId}"
                    data-domain="switch"
                    data-on="${p.active}">
              ${p.active ? this._t("toggleOn") : this._t("toggleOff")}
            </button>
          </div>
        </div>`;
    }).join("");
    return `
      <div class="plan-block rplan-block">
        <div class="plan-header">
          <span class="session-title">${this._t("repeatingPlans")}</span>
          ${this._repeatPlansHint()}
        </div>
        <div class="rplan-list">${rows}</div>
      </div>`;
  },

  // The info icon beside the title: repeating plans are edited in evcc itself.
  _repeatPlansHint() {
    return `
          <span class="rplan-hint" title="${this._t("repeatingPlansHint")}" aria-label="${this._t("repeatingPlansHint")}">
            <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M11,9H13V7H11M12,20C7.59,20 4,16.41 4,12C4,7.59 7.59,4 12,4C16.41,4 20,7.59 20,12C20,16.41 16.41,20 12,20M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M11,17H13V11H11V17Z"/></svg>
          </span>`;
  },

  // One vehicle per card: the card's `vehicle`, else the only vehicle with
  // repeating plans. With several and none picked it asks which, like the
  // vehicle mode.
  _renderRepeatPlansMode() {
    const groups = this._discoverRepeatingPlans();
    if (groups.length === 0) {
      return `<div class="empty"><p>${this._t("noRepeatingPlans")}</p></div>`;
    }
    if (groups.length > 1) {
      const list = `<code>${groups.map(g => escHtml(g.slug)).join(", ")}</code>`;
      return `
        <div class="empty">
          <p>${this._t("vehiclePickOne")}</p>
          <p>${this._t("availableVehicles", { list })}</p>
        </div>`;
    }
    const g = groups[0];
    return `
        <div class="loadpoint">
          <div class="lp-header">
            <span class="lp-name">${escHtml(this._config.title || g.vehicleName)}</span>
          </div>
          ${this._renderRepeatPlansBlock(g)}
        </div>`;
  },

  // Tells every card on the page that a plan was saved or deleted: each one of
  // the same installation (`entryId`) resets its block for the loadpoint, as
  // two can have a loadpoint of the same name. A card Lovelace took off the page
  // meanwhile listens to nothing (disconnectedCallback): it applies the reset
  // to itself, and renders it when it comes back.
  _planReset(fields) {
    const detail = { ...fields, entryId: this._entryId };
    window.dispatchEvent(new CustomEvent("evcc-plan-reset", { detail }));
    if (this.isConnected) return;
    this._onPlanReset({ detail });
    this._lastRenderKey = null;
  },

  // Puts an outcome (`error`, `badge`) into the plan block. The answer can come
  // after Lovelace took the card off the page: it renders on its return.
  _planSay(lpName, fields) {
    if (this._planState[lpName]) Object.assign(this._planState[lpName], fields);
    this._lastRenderKey = null;
    this._render();
  },

  // Listeners of the charge plan block: precondition, target slider with its
  // direct input, time, vehicle, save and delete. Called by _attachListeners()
  // after every render.
  _attachPlanListeners() {
    this._fresh("select.plan-precondition-select").forEach(sel => {
      sel.addEventListener("change", () => {
        this._setSelectOption(sel.dataset.entity, sel.value);
        if (sel.dataset.lp) this._requestPlanPreview(sel.dataset.lp);
      });
    });

    this._fresh("input.plan-soc-range").forEach(input => {
      // The target before the drag, for a touch that turns out to be scrolling:
      // { state, key, value, dirty, error, moved }, held only while it lasts.
      let before = null;
      input.addEventListener("pointerdown", () => {
        this._isDragging    = true;
        this._pendingRender = false;
        const state = this._planState[input.dataset.lp];
        const key   = input.dataset.kind === "energy" ? "energy" : "soc";
        before = state ? { state, key, value: state[key], dirty: state.dirty, error: state.error, moved: null } : null;
      });
      input.addEventListener("input", () => {
        const lpName = input.dataset.lp;
        const energy = input.dataset.kind === "energy";
        const val    = parseInt(input.value, 10);
        if (this._planState[lpName]) Object.assign(this._planState[lpName], { [energy ? "energy" : "soc"]: val, dirty: true, error: null });
        if (before) before.moved = val;
        const span = input.nextElementSibling;
        const text = `${val} ${energy ? "kWh" : "%"}`;
        if (span) span.textContent = text;
        input.setAttribute("aria-valuetext", text);
      });
      // A finished change renders: the markup then carries the value the user
      // set, and a target the card sets later (another vehicle, a save, a new
      // plan from HA) reaches the slider even when it equals the one rendered
      // before (morph.js leaves a control alone while its markup stays). The
      // preview is asked for first, so the render primes none of its own.
      const settled = (preview) => {
        before = null;
        this._isDragging = false;
        if (preview) this._requestPlanPreview(input.dataset.lp);
        this._pendingRender = false;
        this._lastRenderKey = null; this._render();
      };
      input.addEventListener("pointerup", () => settled(true));
      // Scrolling, not a choice: the target goes back, unless a plan saved or
      // deleted elsewhere has set it anew meanwhile (_onPlanReset).
      input.addEventListener("pointercancel", () => {
        const b = before;
        before = null;
        if (b?.moved != null && this._planState[input.dataset.lp] === b.state && b.state.dirty && b.state[b.key] === b.moved) {
          Object.assign(b.state, { [b.key]: b.value, dirty: b.dirty, error: b.error });
        }
        this._sliderCancelled(input);
      });
      input.addEventListener("blur", () => { if (this._isDragging) settled(false); });
      // Keyboard changes update the state via "input" but never asked for a preview.
      input.addEventListener("keyup", (e) => {
        if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown"].includes(e.key)) {
          settled(true);
        }
      });
    });

    // Direct input for the plan target (local state, no entity behind it).
    this._fresh("button.plan-soc-val[data-plan-soc-edit]").forEach(btn => {
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        if (btn.classList.contains("editing")) { this._closeSliderEdit(); return; }
        const input  = btn.previousElementSibling;
        const lpName = input?.dataset.lp;
        const energy = input?.dataset.kind === "energy";
        this._openSliderEdit(btn, {
          unit:  energy ? "kWh" : "%",
          value: parseInt(input?.value, 10),
          onApply: (val) => {
            if (this._planState[lpName]) Object.assign(this._planState[lpName], { [energy ? "energy" : "soc"]: val, dirty: true, error: null });
            this._requestPlanPreview(lpName);
            // The panel closes right after this and renders what is pending:
            // the markup carries the value typed (see `settled` above).
            this._lastRenderKey = null; this._pendingRender = true;
          },
        });
      });
    });

    this._fresh("input.plan-time-input").forEach(input => {
      input.addEventListener("change", () => {
        const lpName = input.dataset.lp;
        // One segment emptied to be typed anew: the field has no value then, but
        // still shows the others. The render must not write the missing value
        // back, which would empty them too, so it counts as rendered (morph.js).
        if (input.validity?.badInput) input.__evccRendered = "";
        if (this._planState[lpName]) Object.assign(this._planState[lpName], { time: input.value, dirty: true, error: null });
        // The debounce first, so the render below finds it pending and asks
        // for no preview of its own; the note and the locked button follow
        // the time at once.
        this._requestPlanPreview(lpName);
        this._lastRenderKey = null; this._render();
      });
    });

    this._fresh("select.plan-vehicle-select").forEach(sel => {
      sel.addEventListener("change", () => {
        // Like the header select (loadpoint-view.js): evcc assigns the
        // vehicle, the block takes it once HA reports it (`picking` in
        // _renderPlanBlock).
        this._cancelPlanPreview(sel.dataset.lp);
        if (sel.dataset.entity && this._hass) this._setSelectOption(sel.dataset.entity, sel.value);
        this._lastRenderKey = null; this._render();
      });
    });

    this._fresh("button.plan-btn.save").forEach(btn => {
      btn.addEventListener("click", () => {
        const lpName  = btn.dataset.lp;
        const state   = this._planState[lpName] || {};
        const target  = this._planTarget(state);
        const dtValue = state.time || "";

        if (!dtValue) { alert(this._t("noTimeAlert")); return; }
        // The time can pass while the card shows it: checked again on the click.
        if (this._planTimePast(dtValue)) { this._lastRenderKey = null; this._render(); return; }

        // Error and badge are plan state the template renders (see the badge
        // in _renderPlanBlock); the error stands until the time or the target
        // changes, the plan is saved or deleted here, or another vehicle
        // comes. A change made in evcc does not end it.
        const showError   = (msg) => this._planSay(lpName, { error: msg });
        const showSuccess = () => this._planSay(lpName, { error: null, badge: this._planBadgeHeld(lpName, "planned") });

        const vehicleDbId = (state.vehicle && state.vehicle !== "null") ? state.vehicle : null;
        // The input runs on the browser's clock, ha-evcc reads the date on
        // HA's (set_plan): the same moment, written on HA's clock.
        const startdate = wallTimeIn(new Date(dtValue), this._hass?.config?.time_zone);

        // A SoC target goes to the vehicle, a kWh target to the loadpoint by its
        // evcc index. ha-evcc takes a call it cannot use without an error and
        // does nothing (set_plan() drops a loadpoint or energy that is not an
        // integer), so a missing index or vehicle is said here instead of
        // leaving a plan badge behind for a plan evcc never received.
        const lpIdx = this._lpIndex(lpName);
        const savePlan = async () => {
          if (!target) return;
          if (target.kind === "soc" && !vehicleDbId) { showError(`❌ ${this._t("planNoTarget")}`); return; }
          if (target.kind === "energy" && lpIdx == null) { showError(`❌ ${this._t("planNoTarget")}`); return; }
          try {
            if (target.kind === "soc") await this._setVehiclePlan(vehicleDbId, target.value, startdate);
            else                       await this._setLoadpointPlan(lpIdx, target.value, startdate);
            this._planReset({ lpName, energy: target.kind === "energy" ? target.value : null });
            showSuccess();
          } catch(e) {
            showError(`❌ ${e?.message || JSON.stringify(e) || "Unknown error"}`);
          }
        };
        savePlan();
      });
    });

    this._fresh("button.plan-btn.delete").forEach(btn => {
      btn.addEventListener("click", () => {
        const lpName      = btn.dataset.lp;
        const planSt      = this._planState[lpName] || {};
        // A kWh plan lives on the loadpoint, a SoC plan on the vehicle.
        const vehicleDbId = planSt.kind !== "energy" && planSt.vehicle && planSt.vehicle !== "null" ? planSt.vehicle : null;
        // Rendered by the plan reset that follows.
        const resetBadge  = () => {
          if (this._planState[lpName]) Object.assign(this._planState[lpName], { error: null, badge: this._planBadgeHeld(lpName, "none") });
        };
        const failed = (e) => {
          console.warn("[evcc-card] delete plan:", e);
          this._planSay(lpName, { error: `❌ ${e?.message || JSON.stringify(e) || "Unknown error"}` });
        };
        if (vehicleDbId) {
          this._deleteVehiclePlan(vehicleDbId)
            .then(() => { resetBadge(); this._planReset({ lpName, energy: null, cleared: true }); })
            .catch(failed);
        } else {
          // Deleting works without a kWh target, it only needs the evcc index.
          const lpIdx = this._lpIndex(lpName);
          if (lpIdx == null) { this._planSay(lpName, { error: `❌ ${this._t("planNoTarget")}` }); return; }
          this._deleteLoadpointPlan(lpIdx)
            .then(() => { resetBadge(); this._planReset({ lpName, energy: null, cleared: true }); })
            .catch(failed);
        }
      });
    });
  },
};

// Charge plan block, plan mode and repeating plans.
// Part of the card stylesheet, see src/styles.js.
export const planCss = `
      .plan-block { border-top: 1px solid var(--divider-color, #e5e7eb); margin-top: 10px; padding-top: 10px; }
      .plan-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
      .plan-badge { font-size: .7rem; font-weight: 600; padding: 2px 9px; border-radius: 999px; border: 1px solid var(--divider-color); color: var(--secondary-text-color); }
      .plan-badge.planned { background: rgba(0, 120, 180, 0.3); color: #60aaff; }
      .plan-badge.active  { background: color-mix(in srgb, var(--evcc-green) 15%, transparent); color: var(--evcc-green); border-color: var(--evcc-green); }
      .plan-projection { display: flex; flex-direction: column; gap: 3px; font-size: .78rem; color: var(--secondary-text-color); margin-bottom: 10px; padding: 7px 10px; background: var(--secondary-background-color, rgba(0,0,0,.08)); border-radius: 6px; }
      .plan-projection strong { color: var(--primary-text-color); }
      .plan-past { font-size: .78rem; color: var(--error-color, #ef4444); margin: 2px 0 10px; }
      .plan-warning { font-size: .78rem; color: var(--warning-color, #ff9800); margin-bottom: 10px; padding: 7px 10px; background: color-mix(in srgb, var(--warning-color, #ff9800) 10%, transparent); border-radius: 6px; }
      .plan-inputs { display: flex; flex-direction: column; gap: 8px; margin-bottom: 10px; }
      .plan-row { display: flex; align-items: center; gap: 8px; font-size: .83rem; flex-wrap: wrap; }
      .plan-row label { flex: 0 0 auto; min-width: 60px; white-space: nowrap; color: var(--secondary-text-color); }
      .plan-soc-control { display: flex; align-items: center; gap: 8px; flex: 1; }
      .plan-soc-range { flex: 1; accent-color: var(--primary-color); }
      .plan-soc-val { min-width: 42px; text-align: right; font-size: .8rem; }
      input.plan-time-input { flex: 1; padding: 4px 8px; border: 1px solid var(--divider-color, #4b5563); border-radius: 6px; background: var(--card-background-color); color: var(--primary-text-color); font-size: .82rem; color-scheme: dark light; }
      .plan-actions { display: flex; gap: 8px; }
      .plan-btn { flex: 1; padding: 7px 10px; border-radius: 7px; border: 1px solid var(--divider-color); font-size: .8rem; font-weight: 600; cursor: pointer; transition: all .15s; background: transparent; color: var(--primary-text-color); }
      .plan-btn.save { background: var(--primary-color); color: #fff; border-color: var(--primary-color); }
      .plan-btn.save:hover { filter: brightness(1.1); }
      .plan-btn:disabled { opacity: .5; cursor: not-allowed; filter: none; }
      .plan-inputs :disabled { opacity: .5; cursor: not-allowed; }
      .plan-btn.delete { color: #ef4444; border-color: #ef444466; }
      .plan-btn.delete:hover { background: #ef444422; }
      select.plan-vehicle-select,
      select.plan-precondition-select { flex: 1; padding: 4px 8px; border: 1px solid var(--divider-color, #4b5563); border-radius: 6px; background: var(--card-background-color); color: var(--primary-text-color); font-size: .82rem; }
      .plan-row .toggle { margin-left: auto; }
      .plan-error { margin-top: 8px; padding: 6px 10px; border-radius: 6px; background: #ef444422; color: #ef4444; font-size: .78rem; word-break: break-all; }
      .plan-preview { position: relative; margin: 10px 0 4px; }
      .plan-preview-space { visibility: hidden; }
      .plan-preview-loading { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; text-align: center; font-size: .78rem; color: var(--secondary-text-color); }
      .plan-preview-error, .plan-preview-info { padding: 8px 10px; border-radius: 6px; background: var(--secondary-background-color, rgba(0,0,0,.08)); color: var(--secondary-text-color); font-size: .78rem; }
      .plan-preview-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 6px; }
      .plan-preview-left, .plan-preview-right { display: flex; flex-direction: column; }
      .plan-preview-right { text-align: right; }
      .plan-preview-label { font-size: .65rem; text-transform: uppercase; letter-spacing: .03em; color: var(--secondary-text-color); }
      .plan-preview-value { font-size: .88rem; font-weight: 600; color: var(--evcc-green,#22c55e); }
      .rplan-block .plan-header { justify-content: flex-start; gap: 6px; }
      .rplan-hint { display: inline-flex; align-items: center; color: var(--secondary-text-color); cursor: help; }
      .rplan-list { display: flex; flex-direction: column; gap: 8px; }
      .rplan-row { display: flex; flex-direction: column; gap: 6px; padding: 8px 10px; border: 1px solid var(--divider-color); border-radius: 8px; }
      .rplan-days { display: flex; gap: 3px; flex-wrap: wrap; }
      .rplan-day { font-size: .68rem; font-weight: 600; line-height: 1; padding: 4px 5px; border-radius: 5px; min-width: 15px; text-align: center; background: var(--secondary-background-color, rgba(0,0,0,.08)); color: var(--secondary-text-color); border: 1px solid transparent; }
      .rplan-day.on { background: var(--primary-color); color: #fff; }
      .rplan-line { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
      .rplan-info { display: flex; align-items: baseline; gap: 16px; flex-wrap: wrap; }
      .rplan-field { display: inline-flex; align-items: baseline; gap: 5px; }
      .rplan-label { font-size: .68rem; text-transform: uppercase; letter-spacing: .04em; color: var(--secondary-text-color); }
      .rplan-value { font-size: .9rem; font-weight: 600; }
      .rplan-line .toggle { margin-left: auto; }
`;
