export const EVCC_CARD_VERSION = "0.10.5";

// The oldest ha-evcc the card supports: the first release whose WebSocket data
// API (evcc_intg/capabilities, sessions, plan_preview) also names the evcc index
// of each loadpoint, which the plan preview and plans in kWh need. 2026.6.3
// brought the API without that list. On an older ha-evcc each feature that
// misses something says so in its place.
export const HA_EVCC_MIN_VERSION = "2026.6.4";
// The optimizer mode reads evcc's optimizer result through evcc_intg/optimizer.
export const HA_EVCC_OPTIMIZER_VERSION = "2026.10.1";

export const FEATURES = [
  { suffix: "mode",                domain: "select",        type: "mode",          lp: true,  core: true },
  { suffix: "min_current",         domain: "select",        type: "select_slider", lp: true,  core: true },
  { suffix: "max_current",         domain: "select",        type: "select_slider", lp: true,  core: true },
  { suffix: "min_soc",             domain: "select",        type: "select_slider", lp: true  },
  // Only the number: ha-evcc's select of the same name is the vehicle's own
  // default limit (vehicles/<name>/limitsoc), not the limit of this charge.
  { suffix: "limit_soc",           domain: "number",        type: "slider",        lp: true,  core: true },
  { suffix: "limit_energy",        domain: "number",        type: "slider",        lp: true  },
  { suffix: "smart_cost_limit",    domain: "number",        type: "slider",        lp: true  },
  { suffix: "smart_feed_in_priority_limit", domain: "number", type: "slider",      lp: true  },
  { suffix: "priority",            domain: "number",        type: "slider",        lp: true  },
  // ha-evcc 2026.9.5+ (evcc 0.316): the share of the minimum charging power that
  // has to come from solar, 0 to 100 %. evcc locks it while a power threshold is set.
  { suffix: "solar_share",         domain: "number",        type: "slider",        lp: true  },
  { suffix: "enable_threshold",    domain: "number",        type: "info",          lp: true  },
  { suffix: "disable_threshold",   domain: "number",        type: "info",          lp: true  },
  { suffix: "phases_configured",   domain: "select",        type: "select",        lp: true  },
  { suffix: "vehicle_name",        domain: "select",        type: "select",        lp: true  },
  { suffix: "battery_boost_limit", domain: "select",        type: "select_slider", lp: true  },
  { suffix: "battery_boost",       domain: "switch",        type: "toggle",        lp: true  },
  { suffix: "plan_strategy_continuous",   domain: "switch", type: "toggle",        lp: true  },
  { suffix: "plan_strategy_precondition", domain: "select", type: "select",        lp: true  },
  // ha-evcc 2026.8.3+ (evcc PR 32490, still a draft): companion selector of the
  // new 'smart' mode, replaces the retired 'minpv' mode. Only exists when evcc
  // reports 'alwaysCharge' for the loadpoint, and never for switch devices.
  { suffix: "always_charge",       domain: "select",        type: "select",        lp: true  },
  { suffix: "phase_action",        domain: "sensor",        type: "info",          lp: true  },
  { suffix: "phase_remaining",     domain: "sensor",        type: "info",          lp: true  },
  { suffix: "pv_action",           domain: "sensor",        type: "info",          lp: true  },
  { suffix: "pv_remaining",        domain: "sensor",        type: "info",          lp: true  },

  { suffix: "charge_power",        domain: "sensor",        type: "power",         lp: true,  core: true },
  { suffix: "charge_current",      domain: "sensor",        type: "current",       lp: true,  core: true },
  { suffix: "charge_currents_0",   domain: "sensor",        type: "current",       lp: true  },
  { suffix: "charge_currents_1",   domain: "sensor",        type: "current",       lp: true  },
  { suffix: "charge_currents_2",   domain: "sensor",        type: "current",       lp: true  },
  { suffix: "charge_duration",     domain: "sensor",        type: "info",          lp: true  },
  { suffix: "charge_remaining_duration", domain: "sensor",  type: "info",          lp: true  },
  { suffix: "charged_energy",      domain: "sensor",        type: "energy",        lp: true  },
  { suffix: "effective_limit_soc", domain: "sensor",        type: "info",          lp: true  },
  { suffix: "vehicle_soc",         domain: "sensor",        type: "soc",           lp: true  },
  { suffix: "vehicle_range",       domain: "sensor",        type: "range",         lp: true  },
  { suffix: "vehicle_odometer",    domain: "sensor",        type: "info",          lp: true  },
  // The charge limit set in the vehicle itself (evcc's vehicleLimitSoc), 0 = none.
  { suffix: "vehicle_limit_soc",   domain: "sensor",        type: "info",          lp: true  },
  { suffix: "session_energy",          domain: "sensor", type: "info", lp: true },
  { suffix: "session_price",           domain: "sensor", type: "info", lp: true },
  { suffix: "session_price_per_kwh",   domain: "sensor", type: "info", lp: true },
  { suffix: "session_co2_per_kwh",     domain: "sensor", type: "info", lp: true },
  { suffix: "session_solar_percentage",domain: "sensor", type: "info", lp: true },
  { suffix: "phases_active",       domain: "sensor",        type: "info",          lp: true  },

  { suffix: "effective_plan_soc",      domain: "sensor", type: "info", lp: true },
  { suffix: "plan_energy",             domain: "sensor", type: "info", lp: true },
  { suffix: "effective_plan_time",     domain: "sensor", type: "info", lp: true },
  { suffix: "plan_projected_start",    domain: "sensor", type: "info", lp: true },
  { suffix: "plan_projected_end",      domain: "sensor", type: "info", lp: true },
  { suffix: "vehicle_plans_soc",       domain: "sensor", type: "info", lp: true },
  { suffix: "vehicle_plans_time",      domain: "sensor", type: "info", lp: true },

  { suffix: "repeating_plan_2",  domain: "switch", type: "toggle", lp: true },
  { suffix: "repeating_plan_3",  domain: "switch", type: "toggle", lp: true },
  { suffix: "repeating_plan_4",  domain: "switch", type: "toggle", lp: true },
  { suffix: "repeating_plan_5",  domain: "switch", type: "toggle", lp: true },
  { suffix: "repeating_plan_6",  domain: "switch", type: "toggle", lp: true },
  { suffix: "repeating_plan_7",  domain: "switch", type: "toggle", lp: true },
  { suffix: "repeating_plan_8",  domain: "switch", type: "toggle", lp: true },
  { suffix: "repeating_plan_9",  domain: "switch", type: "toggle", lp: true },
  { suffix: "repeating_plan_10", domain: "switch", type: "toggle", lp: true },

  { suffix: "charging",            domain: "binary_sensor", type: "status_bool",   lp: true,  core: true },
  { suffix: "connected",           domain: "binary_sensor", type: "status_bool",   lp: true  },
  { suffix: "enabled",             domain: "binary_sensor", type: "status_bool", lp: true,  core: true },
  // ha-evcc 2026.8.8+: reports whether the loadpoint is disabled in the evcc
  // configuration. A disabled loadpoint keeps ONLY this entity - everything
  // else (charging, mode, ...) is not created by the integration at all.
  { suffix: "disabled_in_config",  domain: "binary_sensor", type: "status_bool", lp: true  },
  { suffix: "smart_cost_active",   domain: "binary_sensor", type: "status_bool",   lp: true  },
  { suffix: "smart_feed_in_priority_active", domain: "binary_sensor", type: "status_bool", lp: true  },
  { suffix: "plan_active",         domain: "binary_sensor", type: "status_bool",   lp: true  },
  { suffix: "vehicle_detection_active", domain: "binary_sensor", type: "status_bool", lp: true },
  { suffix: "vehicle_climater_active",  domain: "binary_sensor", type: "status_bool", lp: true },
  { suffix: "vehicle_welcome_active",   domain: "binary_sensor", type: "status_bool", lp: true },

  { suffix: "grid_power",          domain: "sensor",        type: "power",         lp: false, core: true },
  { suffix: "pv_power",            domain: "sensor",        type: "power",         lp: false, core: true },
  { suffix: "pv_0_power",          domain: "sensor",        type: "power",         lp: false },
  { suffix: "pv_1_power",          domain: "sensor",        type: "power",         lp: false },
  { suffix: "pv_2_power",          domain: "sensor",        type: "power",         lp: false },
  { suffix: "pv_3_power",          domain: "sensor",        type: "power",         lp: false },
  { suffix: "home_power",          domain: "sensor",        type: "power",         lp: false, core: true },
  { suffix: "battery_power",        domain: "sensor",        type: "power",         lp: false },
  { suffix: "battery_0_power",     domain: "sensor",        type: "power",         lp: false },
  { suffix: "battery_1_power",     domain: "sensor",        type: "power",         lp: false },
  { suffix: "battery_2_power",     domain: "sensor",        type: "power",         lp: false },
  { suffix: "battery_3_power",     domain: "sensor",        type: "power",         lp: false },
  { suffix: "battery_soc",         domain: "sensor",        type: "soc",           lp: false },
  { suffix: "battery_0_soc",       domain: "sensor",        type: "soc",           lp: false },
  { suffix: "battery_1_soc",       domain: "sensor",        type: "soc",           lp: false },
  { suffix: "battery_2_soc",       domain: "sensor",        type: "soc",           lp: false },
  { suffix: "battery_3_soc",       domain: "sensor",        type: "soc",           lp: false },
  { suffix: "battery_capacity",    domain: "sensor",        type: "info",          lp: false },
  { suffix: "pv_energy",           domain: "sensor",        type: "info",          lp: false },
  { suffix: "pv_0_energy",         domain: "sensor",        type: "info",          lp: false },
  { suffix: "pv_1_energy",         domain: "sensor",        type: "info",          lp: false },
  { suffix: "pv_2_energy",         domain: "sensor",        type: "info",          lp: false },
  { suffix: "pv_3_energy",         domain: "sensor",        type: "info",          lp: false },
  // Site lifetime energy counters. grid_* and battery_* exist since
  // ha-evcc 2026.9.x and are disabled by default in the HA entity registry,
  // so they only show up once the user enables the sensors.
  { suffix: "grid_energy",           domain: "sensor",      type: "info",          lp: false },
  { suffix: "grid_return_energy",    domain: "sensor",      type: "info",          lp: false },
  { suffix: "battery_energy",        domain: "sensor",      type: "info",          lp: false },
  { suffix: "battery_return_energy", domain: "sensor",      type: "info",          lp: false },
  { suffix: "tariff_grid",         domain: "sensor",        type: "info",          lp: false },
  { suffix: "tariff_feed_in",      domain: "sensor",        type: "info",          lp: false },
  { suffix: "tariff_co2",          domain: "sensor",        type: "info",          lp: false },

  { suffix: "battery_mode",        domain: "select",        type: "select",        lp: false },
  { suffix: "priority_soc",        domain: "select",        type: "select_slider", lp: false },
  { suffix: "buffer_soc",          domain: "select",        type: "select_slider", lp: false },
  { suffix: "buffer_start_soc",    domain: "select",        type: "select_slider", lp: false },
  { suffix: "residual_power",      domain: "number",        type: "slider",        lp: false },
  { suffix: "battery_discharge_control", domain: "switch",  type: "toggle",        lp: false },
  { suffix: "battery_grid_charge_active", domain: "binary_sensor", type: "status_bool", lp: false },
  { suffix: "battery_grid_charge_limit",  domain: "number",        type: "slider",      lp: false },
  // Grid discharge, ha-evcc 2026.10.1+, disabled by default there
  { suffix: "battery_grid_discharge",        domain: "switch",        type: "toggle",      lp: false },
  { suffix: "battery_grid_discharge_active", domain: "binary_sensor", type: "status_bool", lp: false },
  { suffix: "battery_grid_discharge_limit",  domain: "number",        type: "slider",      lp: false },
  // evcc's "optimize" (POST /api/optimize), ha-evcc 2026.10.2+, disabled by default there
  { suffix: "optimize",                      domain: "button",        type: "button",      lp: false },
  // evcc's optimizer and its automatic control (off, battery, full), ha-evcc
  // 2026.11.2+, both disabled by default there. Since ha-evcc 2026.12.2 these
  // three exist only with the evcc admin password and an active evcc
  // sponsorship; without them ha-evcc creates none of them, not even disabled.
  { suffix: "optimizer",                     domain: "switch",        type: "toggle",      lp: false },
  { suffix: "optimizer_automatic",           domain: "select",        type: "select",      lp: false },
];

// Entities ha-evcc creates per vehicle, independent of any loadpoint:
// <domain>.<prefix><vehicle>_<suffix>, the vehicle part being the slug of the
// vehicle title in evcc. They are kept apart from FEATURES because that list
// sorts an entity into a loadpoint or the site, and a vehicle is neither. The
// configvehicle_* sensors need evcc's configuration, which ha-evcc only reads
// with the evcc admin password: with it they exist enabled while the extended
// vehicle data is switched on and not at all otherwise; without it ha-evcc
// creates them disabled, and they stay empty when enabled. `configvehicle_limitsoc`
// is the limit the vehicle itself reports (the loadpoint's vehicle_limit_soc).
// `config: true` marks these: only they carry the readings of the vehicle.
// The others (ha-evcc 2026.11.2+, enabled by default) are evcc's own settings of
// the vehicle, from its status: the limit evcc charges to (the loadpoint's
// limit_soc), the minimum charge and the capacity. evcc leaves an unset limit
// out, ha-evcc reports it unknown then.
export const VEHICLE_FEATURES = [
  { key: "soc",               suffix: "configvehicle_soc",      domain: "sensor", config: true },
  { key: "range",             suffix: "configvehicle_range",    domain: "sensor", config: true },
  { key: "odometer",          suffix: "configvehicle_odometer", domain: "sensor", config: true },
  { key: "vehicle_limit_soc", suffix: "configvehicle_limitsoc", domain: "sensor", config: true },
  { key: "limit_soc",         suffix: "limit_soc",              domain: "sensor" },
  { key: "min_soc",           suffix: "min_soc",                domain: "sensor" },
  { key: "capacity",          suffix: "vehicle_capacity",       domain: "sensor" },
];

// Session totals per vehicle sit under their own infix:
// sensor.<prefix>cstotal_<vehicle>_<suffix>
export const VEHICLE_SESSION_INFIX = "cstotal_";
export const VEHICLE_SESSION_FEATURES = [
  { key: "sessions_energy",   suffix: "charging_sessions_vehicle_chargedenergy",  domain: "sensor" },
  { key: "sessions_duration", suffix: "charging_sessions_vehicle_chargeduration", domain: "sensor" },
  { key: "sessions_cost",     suffix: "charging_sessions_vehicle_cost",           domain: "sensor" },
];

// Icon for the "smart" mode. Used twice: for the native 'smart' mode of evcc
// PR 32490, and for the "pv relabelled as Smart" pseudo-mode that older evcc
// versions need when PV is hidden but a dynamic tariff exists (Mode.vue).
export const SMART_MODE_ICON = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M12,6A6,6 0 0,1 18,12C18,14.22 16.79,16.16 15,17.2V19A1,1 0 0,1 14,20H10A1,1 0 0,1 9,19V17.2C7.21,16.16 6,14.22 6,12A6,6 0 0,1 12,6M14,21V22A1,1 0 0,1 13,23H11A1,1 0 0,1 10,22V21H14M20,11H23V13H20V11M1,11H4V13H1V11M13,1V4H11V1H13M4.92,3.5L7.05,5.64L5.63,7.05L3.5,4.93L4.92,3.5M16.95,5.63L19.07,3.5L20.5,4.93L18.37,7.05L16.95,5.63Z"/></svg>`;

// `stats_period`: month | year | total | none, as the editor writes it and the
// README documents it. Dashboards from before the sessions statistics may
// still carry 30d | 365d | thisYear; they are accepted and land on the month
// or the year, so an existing card keeps working. The fallback is the
// caller's, because the defaults differ: the stats mode opens on the most
// recent month, the compact footer under site/grid/flow summarises everything.
const STATS_PERIOD_ALIASES = {
  month: "month", "30d": "month",
  year:  "year",  "365d": "year", thisYear: "year",
  total: "total",
  none:  "none",
};

export function normalizeStatsPeriod(value, fallback = "total") {
  return STATS_PERIOD_ALIASES[value] ?? fallback;
}

// Fallback height per mode in Home Assistant's units (one unit is 50 px), used
// only before the card has rendered once; a rendered card measures itself. The
// numbers are the bare card: the detail table and the statistics footer are
// added below, because a configuration can switch both off and that moves a
// site card by a factor of five.
export const CARD_SIZES = {
  loadpoint:  16,
  compact:     6,
  plan:       10,
  repeatplan:  5,
  priority:    5,
  site:        3,
  flow:        6,
  grid:        7,
  stats:      10,
  battery:     8,
  optimizer:  12,
  forecast:    8,
  vehicle:     8,
  debug:      20,
};

// The expandable detail table under the flow bar (`site_details`), and the
// statistics footer (`stats_period: none` removes it). Both measured at 420 px.
export const CARD_SIZE_DETAILS = { site: 8, flow: 6 };
export const CARD_SIZE_FOOTER  = { site: 1, flow: 1, grid: 1 };

// Every mode the card renders, and the values the other enumerated options take.
// setConfig() rejects anything outside these lists. The modes are spelled out
// rather than read off CARD_SIZES: a mode is a view and a _render branch, the
// height table is an estimate that may or may not know it.
export const CARD_MODES = [
  "loadpoint", "compact", "plan", "repeatplan", "priority",
  "site", "flow", "grid", "stats", "battery", "optimizer", "forecast", "vehicle", "debug",
];
export const CARD_SIZE_OPTIONS        = ["small", "medium", "large"];
// What the forecast mode shows (`sections`), in the order it draws them.
export const FORECAST_SECTIONS        = ["solar", "price", "co2"];
export const DISABLED_LOADPOINT_MODES = ["hide", "dim", "show"];
export const STATS_PERIOD_OPTIONS     = Object.keys(STATS_PERIOD_ALIASES);

// `no_plan` / `no_pv` for one loadpoint: true for every loadpoint of the card
// (the way a card for one loadpoint writes it), or a list of names (a single
// name is shorthand for a list of one).
export function loadpointOption(config, key, lpName) {
  const v = config?.[key];
  if (v === true) return true;
  return Array.isArray(v) ? v.includes(lpName) : v === lpName;
}

// The modes that show one loadpoint per card. Like the vehicle mode, a card
// names its loadpoint with `loadpoint`; `loadpoints` with a single name from
// before still works, a list of several is rejected in validateCardConfig().
export const SINGLE_LOADPOINT_MODES = ["loadpoint", "compact", "plan"];

// The loadpoints a card is limited to, as a list, or null when it is not set:
// `loadpoint` (one) or `loadpoints` (a list, a single name is shorthand for a
// list of one). Every reader goes through here, so both spellings and "not
// set" mean the same thing everywhere; a value that is set but empty never
// gets past validateCardConfig().
export function loadpointFilter(config) {
  if (config?.loadpoint !== undefined && config?.loadpoint !== null) return [config.loadpoint];
  const raw = config?.loadpoints;
  if (raw === undefined || raw === null) return null;
  return Array.isArray(raw) ? raw : [raw];
}

// The vehicle a `repeatplan` card is limited to, as a list of one, or null
// when it is not set: `vehicle` (like the vehicle mode) or
// `repeating_plan_vehicles` from before with a single name; a list of several
// is rejected in validateCardConfig(). Compared without case by the readers.
export function repeatPlanFilter(config) {
  const one = config?.vehicle;
  if (typeof one === "string" && one.trim()) return [one.trim()];
  const raw = config?.repeating_plan_vehicles;
  if (raw === undefined || raw === null || raw === "") return null;
  const list = (Array.isArray(raw) ? raw : [raw]).map(String);
  return list.length ? list : null;
}

// The vehicle a `vehicle` card shows. One card shows one vehicle: everything it
// carries (device, picture, roles, functions) belongs to that one, and a
// household with several cars puts a card next to the other. `vehicles` was the
// list this mode started with and stays readable with a single entry, so an
// early configuration keeps working; several entries are rejected in
// validateCardConfig() rather than quietly showing one of them.
export function vehicleSlug(config) {
  const one = config?.vehicle;
  if (typeof one === "string" && one.trim()) return one.trim();
  const list = config?.vehicles;
  if (typeof list === "string" && list.trim()) return list.trim();
  if (Array.isArray(list) && list.length === 1 && typeof list[0] === "string" && list[0].trim()) return list[0].trim();
  return null;
}

// A picture of the real vehicle, per vehicle: an item of Home Assistant's media
// library (media-source://..., what the media picker in the editor writes), a
// path Home Assistant serves (/local/..., /api/image/serve/...) or an http(s)
// address. Nothing else, so a dashboard YAML cannot smuggle another scheme into
// the card.
export function isMediaSourceId(value) {
  return typeof value === "string" && /^media-source:\/\/\S+$/.test(value.trim());
}
export function isVehicleImageUrl(value) {
  return typeof value === "string" && /^(\/(?!\/)|https?:\/\/)\S+$/.test(value.trim());
}
export function isVehicleImage(value) {
  return isMediaSourceId(value) || isVehicleImageUrl(value);
}

// Home Assistant expects setConfig() to throw on a configuration the card cannot
// render: it catches the error and shows its own error card with the message, so
// a typo in the YAML is visible instead of quietly rendering something else. The
// messages are English because that is where they end up, in the HA error card.
export function validateCardConfig(config) {
  const c = config || {};
  const oneOf = (key, valid) => {
    if (c[key] === undefined || c[key] === null) return;
    if (!valid.includes(c[key])) {
      throw new Error(`evcc-card: ${key} "${c[key]}" is not valid. Use one of: ${valid.join(", ")}`);
    }
  };
  // `site2`, the former name of `grid`, went away in 0.10.0; the message says
  // what to write instead of listing every mode.
  if (c.mode === "site2") throw new Error("evcc-card: mode site2 is gone. Use mode: grid, the card looks the same");
  oneOf("mode",                CARD_MODES);
  oneOf("size",                CARD_SIZE_OPTIONS);
  oneOf("disabled_loadpoints", DISABLED_LOADPOINT_MODES);
  oneOf("stats_period",        STATS_PERIOD_OPTIONS);

  for (const key of ["prefix", "language"]) {
    const v = c[key];
    if (v === undefined || v === null) continue;
    if (typeof v !== "string" || !v.trim()) {
      throw new Error(`evcc-card: ${key} has to be a non-empty string`);
    }
  }

  if (c.sections !== undefined && c.sections !== null) {
    const list = Array.isArray(c.sections) ? c.sections : [c.sections];
    const bad  = list.filter(s => !FORECAST_SECTIONS.includes(s));
    if (bad.length) throw new Error(`evcc-card: sections "${bad.join(", ")}" is not valid. Use any of: ${FORECAST_SECTIONS.join(", ")}`);
  }

  if (c.loadpoint !== undefined && c.loadpoint !== null) {
    if (typeof c.loadpoint !== "string" || !c.loadpoint.trim()) throw new Error("evcc-card: loadpoint has to be the name of one loadpoint");
    if (c.loadpoints !== undefined && c.loadpoints !== null) throw new Error("evcc-card: use loadpoint for one loadpoint or loadpoints for a list, not both");
  }
  const list = loadpointFilter(c);
  if (list && (!list.length || list.some(lp => typeof lp !== "string" || !lp.trim()))) {
    throw new Error("evcc-card: loadpoints has to be a loadpoint name or a list of names");
  }
  // One loadpoint per loadpoint, compact or plan card since 0.10.0 (`mode`
  // defaults to loadpoint). Said like the vehicle mode says it.
  const mode = c.mode || "loadpoint";
  if (SINGLE_LOADPOINT_MODES.includes(mode) && list && list.length > 1) {
    throw new Error(`evcc-card: mode ${mode} shows one charge point. Use loadpoint: ${list[0]} and a card per charge point instead of loadpoints: [${list.join(", ")}]`);
  }
  for (const key of ["no_plan", "no_pv"]) {
    const v = c[key];
    if (v === undefined || v === null || v === true || v === false) continue;
    if (typeof v === "string" ? !v.trim() : (!Array.isArray(v) || v.some(lp => typeof lp !== "string"))) {
      throw new Error(`evcc-card: ${key} has to be true or a list of loadpoint names`);
    }
  }

  const excluded = c.stats_exclude_loadpoints;
  if (excluded !== undefined && excluded !== null
      && (!Array.isArray(excluded) || excluded.some(lp => typeof lp !== "string" || !lp.trim()))) {
    throw new Error("evcc-card: stats_exclude_loadpoints has to be a list of loadpoint names");
  }

  if (c.vehicle !== undefined && c.vehicle !== null && (typeof c.vehicle !== "string" || !c.vehicle.trim())) {
    throw new Error("evcc-card: vehicle has to be the name of one vehicle");
  }
  if (c.vehicle !== undefined && c.vehicle !== null && c.repeating_plan_vehicles !== undefined && c.repeating_plan_vehicles !== null) {
    throw new Error("evcc-card: use vehicle for one vehicle or repeating_plan_vehicles for a list, not both");
  }
  const rplan = repeatPlanFilter(c);
  if (mode === "repeatplan" && rplan && rplan.length > 1) {
    throw new Error(`evcc-card: mode repeatplan shows one vehicle. Use vehicle: ${rplan[0]} and a card per vehicle instead of repeating_plan_vehicles: [${rplan.join(", ")}]`);
  }
  // The mode showed a block per vehicle at first. It shows one, so a list of
  // several says something the card no longer does, and saying so is better
  // than showing the first of them.
  const many = c.vehicles;
  if (many !== undefined && many !== null) {
    if (Array.isArray(many) && many.length > 1) {
      throw new Error(`evcc-card: mode vehicle shows one vehicle. Use vehicle: ${many[0]} and a card per vehicle instead of vehicles: [${many.join(", ")}]`);
    }
    if (!vehicleSlug(c)) throw new Error("evcc-card: vehicles has to be the name of one vehicle; use vehicle instead");
  }
  for (const [gone, now] of [["vehicle_devices", "vehicle_device"], ["vehicle_images", "vehicle_image"]]) {
    if (c[gone] !== undefined) throw new Error(`evcc-card: ${gone} is gone, one card shows one vehicle. Use ${now} for this card's vehicle`);
  }

  if (c.vehicle_actions !== undefined && typeof c.vehicle_actions !== "boolean") {
    throw new Error("evcc-card: vehicle_actions has to be true or false");
  }

  for (const key of ["vehicle_image", "vehicle_image_connected", "vehicle_image_charging"]) {
    const image = c[key];
    if (image !== undefined && image !== null && !isVehicleImage(image)) {
      throw new Error(`evcc-card: ${key} has to be a media item (media-source://...), an image path (/local/...) or an http(s) address`);
    }
  }

  // vehicle_entities: the roles of the vehicle by hand, a map of role to entity
  // id ("none" switches a role off) plus `actions`, the list of functions. The
  // role names are not checked here: a name the card does not know does nothing,
  // and rejecting the whole card for it would be worse than ignoring it.
  const roles = c.vehicle_entities;
  if (roles !== undefined && roles !== null) {
    const entityId = v => typeof v === "string" && /^[a-z_]+\.[a-z0-9_]+$/.test(v.trim());
    const okRole = v => v === "none" || v === false || entityId(v);
    const ok = roles && typeof roles === "object" && !Array.isArray(roles)
      && Object.entries(roles).every(([key, v]) => key === "actions"
        ? (v === "none" || v === false || (Array.isArray(v) && v.every(entityId)))
        : okRole(v));
    if (!ok) {
      const perVehicle = roles && typeof roles === "object" && Object.values(roles).some(v => v && typeof v === "object" && !Array.isArray(v));
      throw new Error(perVehicle
        ? "evcc-card: vehicle_entities names the roles of this card's vehicle directly now, no longer one map per vehicle"
        : "evcc-card: vehicle_entities has to be a map of role to entity id (or \"none\"), with `actions` a list of entity ids");
    }
  }

  // slider_steps: a map of feature key to step. Keys are not checked, like the
  // roles above. A step is read the way the slider reads it (parseFloat, so
  // "5 %" is 5) and an empty one is skipped; one that can never be a step
  // would leave the slider on the entity's own step without a word, so that
  // one is rejected.
  const steps = c.slider_steps;
  if (steps !== undefined && steps !== null) {
    const ok = typeof steps === "object" && !Array.isArray(steps)
      && Object.values(steps).every(v => v === null || v === undefined || parseFloat(v) > 0);
    if (!ok) throw new Error("evcc-card: slider_steps has to be a map of slider to a step above 0, e.g. { limit_soc: 5 }");
  }

  // vehicle_device: the device of the vehicle's own integration, "none" (or
  // false) for a vehicle that is to stay without one.
  const device = c.vehicle_device;
  if (device !== undefined && device !== null && device !== false
      && !(typeof device === "string" && device.trim())) {
    throw new Error("evcc-card: vehicle_device has to be a device id or \"none\"");
  }
}

// Entity attributes the card reads while rendering. The render key is built from
// these next to the state, because HA hands out a new state object for a pure
// attribute change too: a select whose options change, a number whose min/max
// moves, a vehicle whose metadata arrives. Without them the card would keep
// showing the previous options or slider bounds.
//
// This list is not documentation, it is load bearing: an attribute missing here
// is an attribute whose change the card ignores. The test group `renderkey`
// proxies the attribute objects during a render of every mode and fails when
// something outside this list is read.
export const RENDER_ATTRS = [
  "options", "min", "max", "step", "unit_of_measurement", "device_class",
  "title", "loadpoint_title", "vehicle", "soc", "time", "weekdays",
  "state_class", "source_type", "entity_picture", "suggestion", "restored",
];

// Settings the user can drop from the loadpoint/compact card via
// `hide_settings: [...]`. Keys are the ha-evcc feature suffixes (plus the two
// non-slider controls); the label keys are shared with the card itself.
export const HIDEABLE_SETTINGS = [
  ["limit_soc",                    "targetSoc"],
  ["min_soc",                      "minSoc"],
  ["phases",                       "phases"],
  ["max_current",                  "maxCurrent"],
  ["min_current",                  "minCurrent"],
  ["battery_boost",                "batteryBoost"],
  ["solar_share",                  "solarShare"],
  ["priority",                     "priority"],
  ["smart_cost_limit",             "smartCostLimitPrice"],
  ["smart_feed_in_priority_limit", "feedInPriorityLimit"],
];

// The sliders `slider_steps` can set a step for, with the label keys of the
// card. ha-evcc provides min and max current as selects, whose slider walks the
// option list, so a step does not apply to them.
export const SLIDER_STEP_KEYS = [
  ["limit_soc",                    "targetSoc"],
  ["min_soc",                      "minSoc"],
  ["priority",                     "priority"],
  ["smart_cost_limit",             "smartCostLimitPrice"],
  ["smart_feed_in_priority_limit", "feedInPriorityLimit"],
];

// ha-evcc entities that are created disabled in the entity registry although a
// control of the loadpoint card depends on them. While one of them is off, the
// loadpoint header shows a warning triangle to administrators (unless
// `hide_disabled_hint`), and the debug view and the editor offer to enable it.
//   hide:   the hide_settings key that drops the control, and the triangle with it
//   needs:  the control only exists next to this entity, enabled or disabled
//   energy: only while the vehicle charges by energy instead of SoC
//   plan:   the target of a charge plan in kWh: only while the plan block plans
//           in kWh, also in the plan mode, never with `no_plan`
//   what:   translation key naming what the card is missing
//   vehicle: a sensor of a vehicle, not of a loadpoint; its triangle sits in the
//            header of the vehicle mode, and only for a vehicle without the
//            device of its own integration, which has the values anyway. ha-evcc
//            creates these disabled when it cannot read evcc's configuration
//            (no admin password), and enabled they then stay empty: the hint in
//            the vehicle block says so.
//   site:      a site entity; its triangle sits in the header of the battery mode
//   optimizer: only while evcc's optimizer delivers a forecast
// The entity a mode cannot do without, as <domain>.<suffix> under the site
// prefix: without it the mode shows only a note. The debug view reports its
// status for each mode here (found, disabled, renamed, missing).
export const MODE_REQUIRED = {
  battery: ["sensor.battery_soc"],
};

export const DISABLED_NEEDED = [
  { domain: "button", suffix: "smart_cost_limit",             hide: "smart_cost_limit",             needs: "number.smart_cost_limit",             what: "disabledWhatSmartCostClear" },
  { domain: "number", suffix: "smart_feed_in_priority_limit", hide: "smart_feed_in_priority_limit",                                               what: "disabledWhatFeedIn" },
  { domain: "button", suffix: "smart_feed_in_priority_limit", hide: "smart_feed_in_priority_limit", needs: "number.smart_feed_in_priority_limit", what: "disabledWhatFeedInClear" },
  // Site level: the battery mode shows nothing without the state of charge (#211).
  { domain: "sensor", suffix: "battery_soc",                  site: true,                                           what: "disabledWhatBattSoc" },
  // Site level: the switch "grid charging" of the battery mode clears the limit through it.
  { domain: "button", suffix: "battery_grid_charge_limit",    site: true, needs: "number.battery_grid_charge_limit", what: "disabledWhatBattGridChargeClear" },
  // Site level, only while evcc's optimizer delivers a forecast: the battery mode recomputes it through it.
  { domain: "button", suffix: "optimize",                     site: true, optimizer: true,                          what: "disabledWhatOptimize" },
  // Site level, only while evcc's optimizer delivers a forecast: whether it controls the battery itself.
  { domain: "select", suffix: "optimizer_automatic",          site: true, optimizer: true,                          what: "disabledWhatOptimizerAutomatic" },
  { domain: "number", suffix: "limit_energy",                 hide: "limit_soc",                    energy: true,                                   what: "disabledWhatLimitEnergy" },
  // The plan block reads the kWh target of a saved plan from it (#207).
  { domain: "sensor", suffix: "plan_energy",                  plan: true,                                                                           what: "disabledWhatPlanEnergy" },
  { domain: "sensor", suffix: "phase_action",                 needs: "select.phases_configured",                                              what: "disabledWhatPhaseAction" },
  { domain: "sensor", suffix: "charge_currents_0",            needs: "sensor.charge_current",                                                 what: "disabledWhatPhaseCurrents" },
  { domain: "sensor", suffix: "charge_currents_1",            needs: "sensor.charge_current",                                                 what: "disabledWhatPhaseCurrents" },
  { domain: "sensor", suffix: "charge_currents_2",            needs: "sensor.charge_current",                                                 what: "disabledWhatPhaseCurrents" },
  ...VEHICLE_FEATURES.filter(f => f.config).map(f => ({ domain: f.domain, suffix: f.suffix, vehicle: true, what: "disabledWhatVehicleData" })),
];

export const CHARGE_MODES = {
  "off":   { icon: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M13,3H11V13H13V3M17.83,5.17L16.41,6.59C17.99,7.86 19,9.81 19,12A7,7 0 0,1 12,19A7,7 0 0,1 5,12C5,9.81 6.01,7.86 7.58,6.58L6.17,5.17C4.23,6.82 3,9.26 3,12A9,9 0 0,0 12,21A9,9 0 0,0 21,12C21,9.26 19.77,6.82 17.83,5.17Z"/></svg>`,  tKey: "modeOff"  },
  // 'smart' replaces 'pv'/'minpv' with evcc PR 32490 (ha-evcc 2026.8.3+).
  // Rendered only when the mode entity actually offers it, so old and new
  // setups both keep exactly their own set of buttons.
  "smart": { icon: SMART_MODE_ICON, tKey: "modeSmart" },
  "pv":    { icon: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M12,7A5,5 0 0,1 17,12A5,5 0 0,1 12,17A5,5 0 0,1 7,12A5,5 0 0,1 12,7M12,9A3,3 0 0,0 9,12A3,3 0 0,0 12,15A3,3 0 0,0 15,12A3,3 0 0,0 12,9M12,2L14.39,5.42C13.65,5.15 12.84,5 12,5C11.16,5 10.35,5.15 9.61,5.42L12,2M3.34,7L7.5,6.65C6.9,7.16 6.36,7.78 5.94,8.5C5.5,9.24 5.25,10 5.11,10.79L3.34,7M3.36,17L5.12,13.23C5.26,14 5.53,14.78 5.95,15.5C6.37,16.24 6.91,16.86 7.5,17.37L3.36,17M20.65,7L18.88,10.79C18.74,10 18.47,9.23 18.05,8.5C17.63,7.78 17.1,7.15 16.5,6.64L20.65,7M20.64,17L16.5,17.36C17.09,16.85 17.62,16.22 18.04,15.5C18.46,14.77 18.73,14 18.87,13.21L20.64,17M12,22L9.59,18.56C10.33,18.83 11.14,19 12,19C12.82,19 13.63,18.83 14.37,18.56L12,22Z"/></svg>`,  tKey: "modePV"   },
  "minpv": { icon: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M11 15H6L13 1V9H18L11 23V15Z"/></svg><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="12" height="12" fill="currentColor" style="position:relative;top:4px;left:-6px;opacity:0.8"><path d="M12,7A5,5 0 0,1 17,12A5,5 0 0,1 12,17A5,5 0 0,1 7,12A5,5 0 0,1 12,7M12,9A3,3 0 0,0 9,12A3,3 0 0,0 12,15A3,3 0 0,0 15,12A3,3 0 0,0 12,9M12,2L14.39,5.42C13.65,5.15 12.84,5 12,5C11.16,5 10.35,5.15 9.61,5.42L12,2M3.34,7L7.5,6.65C6.9,7.16 6.36,7.78 5.94,8.5C5.5,9.24 5.25,10 5.11,10.79L3.34,7M3.36,17L5.12,13.23C5.26,14 5.53,14.78 5.95,15.5C6.37,16.24 6.91,16.86 7.5,17.37L3.36,17M20.65,7L18.88,10.79C18.74,10 18.47,9.23 18.05,8.5C17.63,7.78 17.1,7.15 16.5,6.64L20.65,7M20.64,17L16.5,17.36C17.09,16.85 17.62,16.22 18.04,15.5C18.46,14.77 18.73,14 18.87,13.21L20.64,17M12,22L9.59,18.56C10.33,18.83 11.14,19 12,19C12.82,19 13.63,18.83 14.37,18.56L12,22Z"/></svg>`, tKey: "modeMinPV"},
  "now":   { icon: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M11 15H6L13 1V9H18L11 23V15Z"/></svg>`,  tKey: "modeNow"  },
};
